# tests/test_backup_drill.py
"""备份可恢复性演练（`pilotstd/manager/backup_drill.py`）的受控测试。

覆盖任务要求的六类路径：正常恢复、损坏备份、缺表、元数据不符、`integrity_check`
失败、无可用备份；另加：抽样空值、恢复失败、报告落盘、生产库/备份文件零修改、
通知载荷、调度注册与配置默认值、三语 i18n 渲染。

所有用例只在 `tmp_path` 下造备份并用临时目录恢复，**绝不触碰真实 `data/` 数据库**。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import pilotstd.manager.backup_drill as drill
from pilotstd import i18n
from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.core.notification._builders_auto_backup import BACKUP_SLOW_MS
from pilotstd.core.notification._builders_backup_drill import _build_backup_drill_message
from pilotstd.core.notification._builders_system import _build_auto_backup_message
from pilotstd.manager.backup_paths import get_backup_dir


def _db_path(tmp_path: Path) -> str:
    """数据库路径只用于推算目录，文件本身无需存在。"""
    return str(tmp_path / "pilotstd.db")


def _make_backup(
    tmp_path: Path,
    *,
    tables: tuple[str, ...] = ("file_index", "standards", "notification_log"),
    empty_file_path: bool = False,
) -> Path:
    """用真实迁移链建库后备份，得到结构完整的备份文件。

    不用手写 `CREATE TABLE`：Schema 一致性门禁要求测试里的建表语句与生产 schema 完全
    一致，手写最小表必然缺列；用 `Database` 走真实迁移链既满足门禁，也让"正常恢复"
    用例面对真实结构（含索引/约束）。
    """
    from pilotstd.core.db import Database

    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    live = Database(str(data_dir / "pilotstd.db"))
    try:
        file_paths = [""] if empty_file_path else ["D:/a.pdf", "D:/b.pdf"]
        for path in file_paths:
            live.execute("INSERT INTO file_index (file_path, logical_code) VALUES (?, ?)", (path, "GB/T 1"))
        live.execute(
            "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
            ("hash-1", "GB/T 1-2024", "导则", 1),
        )
        live.execute(
            "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
            ("hash-2", "GB/T 2-2024", "示例", 2),
        )
        live.execute("INSERT INTO notification_log (event_type, channel) VALUES (?, ?)", ("auto_backup", "wechat"))
        backup_dir = Path(get_backup_dir(_db_path(tmp_path)))
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup_path = backup_dir / "pilotstd_20260101_050000.bak"
        assert live.backup(str(backup_path)), "真实迁移库备份失败"
    finally:
        live.close()
    missing = set(drill.CRITICAL_TABLES) - set(tables)
    if missing:
        conn = sqlite3.connect(backup_path)
        try:
            for table in sorted(missing):
                conn.execute(f"DROP TABLE {table}")
            conn.commit()
        finally:
            conn.close()
    return backup_path


def _run(tmp_path: Path, **kwargs) -> dict:
    """以 dry_run 以外的默认参数执行一次演练（报告写到 tmp_path 内）。"""
    kwargs.setdefault("report_path", str(tmp_path / "report.json"))
    return drill.run_backup_drill(_db_path(tmp_path), **kwargs)


class TestDrillVerdicts:
    """五类失败原因必须能被区分，正常备份必须通过。"""

    def test_valid_backup_passes(self, tmp_path):
        backup = _make_backup(tmp_path)
        report = _run(tmp_path)
        assert report["ok"] is True
        assert report["reason"] == drill.REASON_OK
        assert report["backup_file"] == str(backup)
        assert report["integrity_check"] == "ok"
        assert report["table_count"] >= len(drill.CRITICAL_TABLES)
        assert report["key_row_counts"]["file_index"] == 2
        assert report["key_row_counts"]["standards"] == 2
        assert report["key_row_counts"]["notification_log"] >= 1
        assert all(check["ok"] for check in report["checks"])
        assert report["elapsed_ms"] >= 0

    def test_no_backup_fails(self, tmp_path):
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_NO_BACKUP

    def test_corrupted_backup_fails(self, tmp_path):
        backup_dir = Path(get_backup_dir(_db_path(tmp_path)))
        backup_dir.mkdir(parents=True)
        (backup_dir / "pilotstd_20260101_050000.bak").write_bytes(b"not a sqlite database")
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_CORRUPTED

    def test_missing_tables_fails(self, tmp_path):
        _make_backup(tmp_path, tables=("file_index",))
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_MISSING_TABLES
        failed = [check for check in report["checks"] if not check["ok"]]
        assert failed and failed[0]["name"] == "critical_tables"

    def test_metadata_mismatch_fails(self, tmp_path, monkeypatch):
        _make_backup(tmp_path)
        real_probe = drill.probe_metadata
        calls = {"n": 0}

        def fake_probe(path: str) -> dict:
            meta = real_probe(path)
            calls["n"] += 1
            if calls["n"] == 1:  # 备份侧元数据与恢复结果不一致
                meta["key_row_counts"] = dict(meta["key_row_counts"])
                meta["key_row_counts"]["standards"] += 1
            return meta

        monkeypatch.setattr(drill, "probe_metadata", fake_probe)
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_METADATA_MISMATCH

    def test_integrity_check_failure(self, tmp_path, monkeypatch):
        _make_backup(tmp_path)
        monkeypatch.setattr(drill, "_integrity_check", lambda path: "*** in database main ***")
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_INTEGRITY_FAILED
        assert report["integrity_check"].startswith("***")

    def test_sample_invalid_fails(self, tmp_path):
        _make_backup(tmp_path, empty_file_path=True)
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_SAMPLE_INVALID

    def test_empty_standards_code_or_name_is_not_corruption(self, tmp_path):
        """生产 714 行空 code / 14 行空 name 是合法数据态，不得把正常备份判 sample_invalid。"""
        backup = _make_backup(tmp_path)
        conn = sqlite3.connect(backup)
        try:
            conn.execute("UPDATE standards SET code='', name=''")
            conn.commit()
        finally:
            conn.close()
        report = _run(tmp_path)
        assert report["ok"] is True
        assert report["reason"] == drill.REASON_OK

    def test_restore_failure(self, tmp_path, monkeypatch):
        _make_backup(tmp_path)

        def boom(src: str, dst: str) -> None:
            raise sqlite3.DatabaseError("disk image is malformed")

        monkeypatch.setattr(drill, "_restore_backup", boom)
        report = _run(tmp_path)
        assert report["ok"] is False
        assert report["reason"] == drill.REASON_RESTORE_FAILED


class TestDrillSafetyAndReporting:
    """演练的隔离性（不碰生产库/备份）与报告落盘/读取。"""

    def test_production_db_and_backup_untouched(self, tmp_path):
        backup = _make_backup(tmp_path)
        backup_hash = hashlib.sha256(backup.read_bytes()).hexdigest()
        db_file = tmp_path / "pilotstd.db"
        db_file.write_bytes(b"production-db-sentinel")
        _run(tmp_path)
        assert db_file.read_bytes() == b"production-db-sentinel", "演练不得打开/修改生产数据库"
        assert hashlib.sha256(backup.read_bytes()).hexdigest() == backup_hash, "演练不得修改备份文件"

    def test_report_written_and_readable(self, tmp_path):
        _make_backup(tmp_path)
        report_path = str(tmp_path / "report.json")
        report = drill.run_backup_drill(_db_path(tmp_path), report_path=report_path)
        saved = json.loads(Path(report_path).read_text(encoding="utf-8"))
        assert saved["ok"] is True and saved["reason"] == drill.REASON_OK
        assert drill.read_last_report(report_path) == saved
        assert report["finished_at"]

    def test_default_report_path(self, tmp_path):
        report_path = drill.default_report_path("/data/pilotstd.db")
        assert Path(report_path).name == "backup_drill_report.json"
        assert Path(report_path).parent == Path("/data")
        _make_backup(tmp_path)
        drill.run_backup_drill(_db_path(tmp_path))
        assert Path(drill.default_report_path(_db_path(tmp_path))).is_file()

    def test_read_last_report_handles_missing_and_broken(self, tmp_path):
        assert drill.read_last_report(str(tmp_path / "absent.json")) is None
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")
        assert drill.read_last_report(str(broken)) is None

    def test_notification_payload_uses_auto_backup_drill_mode(self, tmp_path):
        _make_backup(tmp_path)
        mgr = MagicMock()
        _run(tmp_path, notification_mgr=mgr)
        mgr.send_event.assert_called_once()
        event_type, payload = mgr.send_event.call_args[0]
        assert event_type == "auto_backup"
        assert payload["mode"] == "drill"
        assert payload["success"] is True
        assert payload["backup_path"].endswith(".bak")

    def test_failure_notification_carries_reason_code(self, tmp_path):
        mgr = MagicMock()
        _run(tmp_path, notification_mgr=mgr)
        _, payload = mgr.send_event.call_args[0]
        assert payload["success"] is False
        assert payload["error"] == drill.REASON_NO_BACKUP


class TestSchedulerAndConfig:
    """调度注册与配置默认值（接入现有 cron 机制、默认开启可关）。"""

    def test_job_registered(self):
        import docker.scheduler as sched

        assert "backup_drill" in sched._job_funcs

    def test_cron_tuple_and_default_expression(self):
        """`start_scheduler()` 的注册表与默认 cron 表达式必须存在（AST 口径，避免真启动调度器）。"""
        import ast

        source = (Path(__file__).resolve().parent.parent / "docker" / "scheduler.py").read_text(encoding="utf-8")
        rows: list[tuple] = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.For) and isinstance(node.iter, ast.List):
                for elt in node.iter.elts:
                    if isinstance(elt, ast.Tuple):
                        rows.append(ast.literal_eval(elt))
        assert ("backup_drill", "monitor.backup_drill.cron", "monitor.backup_drill.enabled") in rows
        tree = ast.parse(source)
        start = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "start_scheduler")
        branches = [node for node in ast.walk(start) if isinstance(node, ast.If)]
        drill_branch = [node for node in branches if "backup_drill" in ast.unparse(node.test)]
        assert drill_branch, "start_scheduler 缺少 backup_drill 的默认 cron 分支"
        assert "0 5 1 * *" in ast.unparse(drill_branch[0])

    def test_wrapper_passes_db_path_and_notification_mgr(self, monkeypatch):
        import docker.scheduler as sched

        monkeypatch.setattr(sched, "_get_db", lambda: SimpleNamespace(path="/tmp/x/pilotstd.db"))
        called: dict = {}
        monkeypatch.setattr(
            "pilotstd.manager.backup_drill.run_backup_drill",
            lambda db_path, **kwargs: called.update({"db_path": db_path, **kwargs}) or {"ok": True},
        )
        mgr = MagicMock()
        assert sched._run_backup_drill(notification_mgr=mgr) == {"ok": True}
        assert called["db_path"] == "/tmp/x/pilotstd.db"
        assert called["notification_mgr"] is mgr

    def test_factory_defaults_enable_monthly_drill(self):
        assert FACTORY_DEFAULTS["monitor.backup_drill.enabled"] is True
        assert FACTORY_DEFAULTS["monitor.backup_drill.cron"] == "0 5 1 * *"


class TestI18nAndBuilder:
    """演练结果走既有 `auto_backup` 事件，但三语文案必须齐备且不暴露原始键名。"""

    REASON_CODES = (
        "ok",
        "no_backup",
        "corrupted",
        "restore_failed",
        "integrity_check_failed",
        "missing_tables",
        "metadata_mismatch",
        "sample_invalid",
        "unexpected_error",
    )

    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_all_reason_codes_translated(self, lang):
        with i18n.language(lang):
            for code in self.REASON_CODES:
                message = _build_backup_drill_message({"success": False, "error": code})
                body = message.blocks[0].text
                assert "notification.system.backup_drill" not in body, f"{lang}/{code}: 文案键回显"

    def test_title_and_level_reflect_verdict(self):
        passed = _build_backup_drill_message({"success": True})
        failed = _build_backup_drill_message({"success": False, "error": "no_backup"})
        assert passed.level == "info" and failed.level == "error"
        assert passed.title != failed.title
        assert passed.event_type == "auto_backup"

    def test_auto_backup_builder_delegates_for_drill_mode(self):
        message = _build_auto_backup_message({"mode": "drill", "success": True})
        assert message.event_type == "auto_backup"
        assert "备份" in message.title or "Backup" in message.title or "備份" in message.title


# (载荷, 期望级别, 期望块数)；N-02 失败语义：失败/校验未通过 ⇒ error；
# 成功但有告警（大小异常/耗时异常/非致命错误）⇒ warning；成功 ⇒ info。
_AUTO_BACKUP_LEVEL_CASES = [
    (
        {"success": True, "backup_path": "/b/pilotstd.bak", "size_mb": 12.5},
        "info",
        2,
    ),
    (
        # 大小告警：调度器读取文件大小失败时传 0.0（`except OSError: size_mb = 0.0`）
        {"success": True, "backup_path": "/b/pilotstd.bak", "size_mb": 0},
        "warning",
        3,
    ),
    (
        {"success": True, "backup_path": "/b/pilotstd.bak", "size_mb": 12.5, "elapsed_ms": BACKUP_SLOW_MS},
        "warning",
        3,
    ),
    (
        {"success": True, "backup_path": "/b/pilotstd.bak", "size_mb": 12.5, "error": "post-check failed"},
        "warning",
        3,
    ),
    ({"success": False, "error": "disk full"}, "error", 1),
]


class TestAutoBackupLevelMatrix:
    """`auto_backup` 三态级别（N-02 口径）+ 事件规格闭集 + 演练同族一致性（0.246.0）。"""

    @pytest.mark.parametrize(("payload", "level", "blocks"), _AUTO_BACKUP_LEVEL_CASES)
    def test_three_state_levels(self, payload, level, blocks):
        message = _build_auto_backup_message(payload)
        assert message.level == level, payload
        assert message.event_type == "auto_backup"
        assert len(message.blocks) == blocks, payload

    def test_success_title_differs_from_warning_title(self):
        ok = _build_auto_backup_message({"success": True, "backup_path": "/b", "size_mb": 1.5})
        warn = _build_auto_backup_message({"success": True, "backup_path": "/b", "size_mb": 0})
        assert ok.title != warn.title
        assert warn.title != _build_auto_backup_message({"success": False, "error": "x"}).title

    def test_drill_failure_level_matches_auto_backup_failure(self):
        """同族一致性：演练 `ok=false` 与备份失败同为 error（此前日志行出现 warning 的根因之一）。"""
        drill_msg = _build_auto_backup_message({"mode": "drill", "success": False, "error": "no_backup"})
        backup_msg = _build_auto_backup_message({"success": False, "error": "no_backup"})
        assert drill_msg.level == "error" == backup_msg.level
        assert drill_msg.level == _build_backup_drill_message({"success": False, "error": "no_backup"}).level

    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_warning_copy_translated_in_three_languages(self, lang):
        """三语对齐：告警标题/正文不得回显 i18n 键名。"""
        with i18n.language(lang):
            message = _build_auto_backup_message(
                {"success": True, "backup_path": "/b", "size_mb": 0}
            )
            text = message.title + "\n" + "\n".join(str(getattr(b, "text", "")) for b in message.blocks)
            assert message.level == "warning"
            assert "notification.system" not in text
            assert "auto_backup" not in text

class TestManualTriggerNotificationChain:
    """手动触发与定时触发的通知口径一致，且失败结果必须落 `error` 行（0.247.0）。

    背景：手动端点此前用 `getattr(mgr, "notification_mgr", None)` 取通知管理器，
    门面形态变化后可能静默拿到 None ⇒ 演练报告照常落盘但**无任何通知行**，
    "校验未通过应为 error" 在生产无法验收。这里从通知载荷到真实通知管理器落库
    两层都钉住，防止回归。
    """

    def test_manual_and_scheduled_payloads_are_identical(self, tmp_path):
        _make_backup(tmp_path, empty_file_path=True)
        manual, scheduled = MagicMock(), MagicMock()
        manual_report = _run(tmp_path, notification_mgr=manual, trigger="manual")
        scheduled_report = _run(tmp_path, notification_mgr=scheduled, trigger="scheduled")
        assert manual_report["trigger"] == "manual"
        assert scheduled_report["trigger"] == "scheduled"
        assert manual_report["reason"] == scheduled_report["reason"] == drill.REASON_SAMPLE_INVALID
        assert manual_report["ok"] is False
        manual_event = manual.send_event.call_args[0]
        assert manual_event == scheduled.send_event.call_args[0], "手动/定时通知载荷必须同口径"
        event_type, payload = manual_event
        assert event_type == "auto_backup"
        assert payload["mode"] == "drill"
        assert payload["success"] is False
        assert _build_auto_backup_message(payload).level == "error"

    def test_real_notification_manager_records_error_row(self, tmp_path):
        """端到端：临时库 + 真实 `NotificationManager`，失败演练必须落 `level=error` 行。"""
        from pilotstd.core.db import Database
        from pilotstd.core.notification.manager import NotificationManager

        _make_backup(tmp_path, empty_file_path=True)

        class _Cfg:
            """最小配置桩：开通知、关聚合与投递健康（无需渠道/网络）。"""

            def __init__(self) -> None:
                self._filepath = str(tmp_path / "config.json")

            def get(self, key, default=None):
                return {
                    "notification.enabled": True,
                    "notification.aggregate_enabled": False,
                    "notification.delivery_health_enabled": False,
                }.get(key, default)

        db = Database(str(tmp_path / "live.db"))
        try:
            db.execute(
                "INSERT OR REPLACE INTO users (id, username, password_hash, salt, role) VALUES (?, ?, ?, ?, ?)",
                (1, "drill_admin", "x", "s", "admin"),
            )
            nmgr = NotificationManager(_Cfg(), db, user_id=1)
            report = _run(tmp_path, notification_mgr=nmgr, trigger="manual")
            assert report["ok"] is False
            rows = db.fetchall(
                "SELECT event_type, level FROM notification_log WHERE event_type='auto_backup' ORDER BY id"
            )
            assert rows, "手动演练失败未落任何通知行（通知链路断了）"
            assert rows[-1]["event_type"] == "auto_backup"
            assert rows[-1]["level"] == "error"
        finally:
            db.close()


def test_scheduler_registers_backup_drill_default_cron():
    """合并后回归：start_scheduler 必须注册 backup_drill 且默认 cron 为每月 1 日 05:00。"""
    source = (
        Path(__file__).resolve().parent.parent / "docker" / "scheduler.py"
    ).read_text(encoding="utf-8")
    assert '_add_cron_job("backup_drill"' in source
    assert "0 5 1 * *" in source
