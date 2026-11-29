"""0.218.0 SQLite 增长治理：只读体检、VACUUM 守卫成功/失败路径、离线脚本 dry-run 零写。"""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

from pilotstd.core.db import Database
from pilotstd.monitor.db_health import (
    collect_db_health,
    file_size_mb,
    load_db_config,
    vacuum_database,
)

ROOT = Path(__file__).resolve().parent.parent


class _FakeCfg:
    """最小 ConfigManager 替身（点分隔键 get，缺键走调用方默认值）。"""

    def __init__(self, data: dict | None = None) -> None:
        self._data = dict(data or {})

    def get(self, key, default=None):
        return self._data.get(key, default)


def _make_db(tmp_path: Path) -> Database:
    return Database(str(tmp_path / "pilotstd.db"))


def _load_ops_script():
    """按文件路径加载 `scripts/ops/data_reconcile.py`（scripts 不是包）。"""
    path = ROOT / "scripts" / "ops" / "data_reconcile.py"
    spec = importlib.util.spec_from_file_location("ops_data_reconcile", path)
    assert spec and spec.loader, "无法加载 scripts/ops/data_reconcile.py"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ── 体检报告 ───────────────────────────────────────────────────


def test_db_health_reports_size_tables_and_retention(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        db.execute(
            "INSERT INTO notification_log (event_type, channel, sent_at) VALUES ('x', 'wechat', '2020-01-01 00:00:00')"
        )
        db.execute(
            "INSERT INTO audit_logs (action, resource, timestamp) VALUES ('A', 'r', '2020-01-01 00:00:00')"
        )
        size_before_close = file_size_mb(db.path)
        report = collect_db_health(db, cfg=_FakeCfg())
    finally:
        db.close()
    assert report["db_size_mb"] == size_before_close, "报告体积口径 = 主文件 + WAL + SHM"
    assert report["db_size_mb"] > 0
    assert report["level"] == "ok"
    assert report["tables"]["table_count"] > 0
    assert any(item["table"] == "file_index" for item in report["tables"]["top"]) or report["tables"][
        "table_count"
    ] > report["tables"]["top"].__len__()
    retention = {item["table"]: item for item in report["retention"]}
    assert retention["notification_log"]["over_retention"] >= 1, "2020 年的通知日志早于 30 天保留期"
    assert retention["audit_logs"]["over_retention"] >= 1, "2020 年的审计日志早于 180 天保留期"
    assert retention["query_metrics"]["exists"] is False or "rows" in retention["query_metrics"]


def test_db_health_thresholds_escalate_level(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        warn_cfg = _FakeCfg({"monitor.db_size.warn_mb": 0.0001})
        critical_cfg = _FakeCfg({"monitor.db_size.warn_mb": 0.0001, "monitor.db_size.critical_mb": 0.0001})
        assert collect_db_health(db, cfg=warn_cfg)["level"] == "warning"
        assert collect_db_health(db, cfg=critical_cfg)["level"] == "error"
    finally:
        db.close()


def test_load_db_config_coerces_and_orders_thresholds() -> None:
    cfg = load_db_config(_FakeCfg({"monitor.db_size.warn_mb": "600", "monitor.db_size.critical_mb": "100"}))
    assert cfg["warn_mb"] == 600.0
    assert cfg["critical_mb"] == 600.0, "critical 不得低于 warn（自动抬平）"
    assert cfg["top_n"] >= 1


# ── VACUUM：成功 + 三条失败路径 ───────────────────────────────


def _write_backup(tmp_path: Path) -> Path:
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir(exist_ok=True)
    (backup_dir / "pilotstd_20260101_030000.bak").write_bytes(b"backup")
    return backup_dir


def test_vacuum_success_with_backup(tmp_path) -> None:
    db = _make_db(tmp_path)
    db.execute("INSERT INTO notification_log (event_type, channel) VALUES ('x', 'wechat')")
    path = db.path
    db.close()
    _write_backup(tmp_path)
    result = vacuum_database(path)
    assert result["ok"] is True, result
    assert result["reason"] == ""
    assert result["size_before_mb"] > 0
    assert result["size_after_mb"] >= 0
    assert result["backup_count"] == 1
    check = sqlite3.connect(path)
    try:
        assert check.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        check.close()


def test_vacuum_refuses_without_backup(tmp_path) -> None:
    db = _make_db(tmp_path)
    path = db.path
    db.close()
    result = vacuum_database(path)
    assert result["ok"] is False
    assert result["reason"] == "backup_missing"


def test_vacuum_refuses_when_db_busy(tmp_path) -> None:
    db = _make_db(tmp_path)
    path = db.path
    _write_backup(tmp_path)
    holder = sqlite3.connect(path)
    try:
        holder.execute("BEGIN IMMEDIATE")
        result = vacuum_database(path, lock_timeout_ms=100)
        assert result["ok"] is False
        assert result["reason"] == "db_busy"
    finally:
        holder.rollback()
        holder.close()
        db.close()


def test_vacuum_refuses_when_db_missing(tmp_path) -> None:
    result = vacuum_database(str(tmp_path / "nope.db"))
    assert result["ok"] is False
    assert result["reason"] == "db_missing"


# ── 离线脚本：dry-run 零写；非 dry-run 落报告；VACUUM 分支 ────────


def _seed_pending_missing(db: Database, tmp_path: Path) -> str:
    missing = str(tmp_path / "gone.pdf")
    db.execute(
        "INSERT INTO pending_lookup (standard_number, file_path, status, reason) "
        "VALUES ('GB/T 1-2020', ?, 'pending', '')",
        (missing,),
    )
    return missing


def test_offline_script_dry_run_writes_nothing(tmp_path) -> None:
    module = _load_ops_script()
    db_path = str(tmp_path / "pilotstd.db")
    db = Database(db_path)
    try:
        _seed_pending_missing(db, tmp_path)
    finally:
        db.close()
    out = tmp_path / "report.json"
    code = module.main(["--db-path", db_path, "--dry-run", "--json", str(out)])
    assert code == 0
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["drift_total"] >= 1
    assert "stored" not in report, "dry-run 不得落报告"
    db = Database(db_path)
    try:
        row = db.fetchone("SELECT config_value FROM cache_config WHERE config_key LIKE 'monitor_state.%'")
        assert row is None, "dry-run 不允许写 cache_config"
        pending = db.fetchone("SELECT reason FROM pending_lookup WHERE standard_number='GB/T 1-2020'")
        assert pending["reason"] == "", "dry-run 不允许做修复"
    finally:
        db.close()


def test_offline_script_default_stores_report(tmp_path) -> None:
    module = _load_ops_script()
    db_path = str(tmp_path / "pilotstd.db")
    db = Database(db_path)
    try:
        _seed_pending_missing(db, tmp_path)
    finally:
        db.close()
    assert module.main(["--db-path", db_path]) == 0
    from pilotstd.monitor.data_reconcile import STATE_KEY, load_latest_report

    db = Database(db_path)
    try:
        report = load_latest_report(db)
    finally:
        db.close()
    assert report["available"] is True, f"默认模式应落报告（键 {STATE_KEY}）"
    assert report["drift_total"] >= 1


def test_offline_script_rejects_conflicting_flags(tmp_path) -> None:
    module = _load_ops_script()
    assert module.main(["--dry-run", "--fix-safe"]) == 2


def test_offline_script_vacuum_branch(tmp_path) -> None:
    module = _load_ops_script()
    db_path = str(tmp_path / "pilotstd.db")
    db = Database(db_path)
    db.close()
    # 无备份 → 守卫拒绝，退出码 1
    assert module.main(["--db-path", db_path, "--vacuum"]) == 1
    _write_backup(tmp_path)
    assert module.main(["--db-path", db_path, "--vacuum"]) == 0
