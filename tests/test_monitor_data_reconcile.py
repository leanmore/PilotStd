"""0.218.0 数据完整性周巡检：四组对账正/反例、通知载荷、cron 注册、API 权限与响应。

只读优先：除 `fix_safe` 用例与报告落库外，全部断言不改业务数据；
`--fix-safe` 用例显式打开修复并验证其可逆语义（只改 `reason`，不删行/不改 status）。
"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.monitor import router as monitor_router
from docker.manager import get_manager_dep
from pilotstd.core.db import Database
from pilotstd.monitor.data_reconcile import (
    GROUP_ANNOUNCE_MISSING_FILE,
    GROUP_ANNOUNCE_UNPARSABLE,
    GROUP_FAVORITE_DONE_INVALID,
    GROUP_FAVORITE_ORPHAN,
    GROUP_FAVORITE_STALE,
    GROUP_FILE_INDEX_MISSING,
    GROUP_PENDING_MISSING_UNMARKED,
    GROUP_PENDING_NOT_CLOSED,
    STATE_KEY,
    build_alert_payload,
    load_latest_report,
    run_reconcile,
    run_scheduled,
    store_report,
)
from tests._auth_helpers import admin_cookies, user_cookies

ROOT = Path(__file__).resolve().parent.parent


class _FakeCfg:
    """最小 ConfigManager 替身：点分隔键 get，缺键走调用方默认值。"""

    def __init__(self, data: dict | None = None) -> None:
        self._data = dict(data or {})

    def get(self, key, default=None):
        return self._data.get(key, default)


class _FakeNotification:
    """记录 send_event 调用的通知管理器替身。"""

    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def send_event(self, event: str, data: dict) -> None:
        self.events.append((event, data))


def _make_db(tmp_path: Path) -> Database:
    """建真实迁移库（空库自带全部表）。"""
    return Database(str(tmp_path / "pilotstd.db"))


def _insert_user_and_record(db: Database, standard_number: str = "GB/T 1234-2020") -> int:
    """插入 users + announcement_record，返回 record_id（满足 favorite_downloads 外键）。"""
    db.execute("INSERT INTO users (username, password_hash, salt) VALUES ('t', 'h', 's')")
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at) "
        "VALUES ('s', 'p', ?, datetime('now'))",
        (standard_number,),
    )
    row = db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")
    return int(row["id"])


def _insert_record(db: Database, standard_number: str) -> int:
    """再插入一条公告记录（favorite_downloads 的 UNIQUE(favorite_id, record_id) 需要不同记录）。"""
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at) "
        "VALUES ('s', ?, ?, datetime('now'))",
        (standard_number, standard_number),
    )
    row = db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")
    return int(row["id"])


def _insert_favorite(db: Database, record_id: int, *, status: str, local_path: str = "", updated_at: str = "") -> int:
    """插入 user_favorites + favorite_downloads 一行，返回 favorite_downloads.id。"""
    user = db.fetchone("SELECT id FROM users ORDER BY id LIMIT 1")
    db.execute(
        "INSERT INTO user_favorites (user_id, record_id, status) VALUES (?, ?, 'pending')",
        (int(user["id"]), record_id),
    )
    fav = db.fetchone("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1")
    db.execute(
        "INSERT INTO favorite_downloads (favorite_id, record_id, user_id, status, local_path, updated_at) "
        "VALUES (?, ?, ?, ?, ?, COALESCE(NULLIF(?, ''), datetime('now')))",
        (int(fav["id"]), record_id, int(user["id"]), status, local_path, updated_at),
    )
    row = db.fetchone("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1")
    return int(row["id"])


def _insert_file_index(db: Database, path: str, *, number: int = 1234, year: int = 2020) -> None:
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status) "
        "VALUES (?, 'GB/T', ?, ?, -1, '测试标准', '现行')",
        (path, number, year),
    )


def _groups(report: dict) -> dict[str, dict]:
    return {group["group"]: group for group in report["groups"]}


def _seed_clean(db: Database, tmp_path: Path) -> Path:
    """造一组完全自洽的数据：索引文件存在、公告可命中、下载终态路径有效。"""
    valid = tmp_path / "standards" / "GBT 1234-2020.pdf"
    valid.parent.mkdir(parents=True, exist_ok=True)
    valid.write_bytes(b"%PDF-1.7")
    _insert_file_index(db, str(valid))
    record_id = _insert_user_and_record(db)
    _insert_favorite(db, record_id, status="done", local_path=str(valid))
    return valid


# ── 四组对账：正例（无漂移）与反例（逐组检出）──────────────────


def test_all_consistent_reports_no_drift(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        _seed_clean(db, tmp_path)
        report = run_reconcile(db=db, cfg=_FakeCfg())
    finally:
        db.close()
    assert report["drift_total"] == 0, report["groups"]
    assert report["severity"] == "ok"
    assert {group["group"] for group in report["groups"]} >= {
        GROUP_FILE_INDEX_MISSING,
        GROUP_PENDING_NOT_CLOSED,
        GROUP_FAVORITE_DONE_INVALID,
        GROUP_ANNOUNCE_MISSING_FILE,
    }
    assert all(group["drift"] == 0 for group in report["groups"])


def test_detects_each_relation_group(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        valid = _seed_clean(db, tmp_path)
        missing_index = str(tmp_path / "standards" / "indexed_but_absent.pdf")
        _insert_file_index(db, missing_index, number=5555, year=2021)
        pure_missing = str(tmp_path / "standards" / "pending_gone.pdf")
        # pending 2a：已有索引文件却仍 pending
        db.execute(
            "INSERT INTO pending_lookup (standard_number, file_path, status) VALUES ('GB/T 1234-2020', ?, 'pending')",
            (str(valid),),
        )
        # pending 2b：文件已丢失且未标 reason（且不在索引里，避免与 2a 重叠）
        db.execute(
            "INSERT INTO pending_lookup (standard_number, file_path, status) VALUES ('GB/T 5555-2021', ?, 'pending')",
            (pure_missing,),
        )
        # favorite 3a：done 但 local_path 为空
        _insert_favorite(db, _insert_record(db, "GB/T 2000-2020"), status="done", local_path="")
        # favorite 3c：failed 长期停滞
        _insert_favorite(
            db, _insert_record(db, "GB/T 3000-2020"), status="failed", updated_at="2020-01-01 00:00:00"
        )
        # announcement 4a：近期 matched 但索引无对应；4b：标准号不可解析
        db.execute(
            "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, matched) "
            "VALUES ('s', 'p2', 'GB/T 9999-2021', datetime('now'), 1)"
        )
        db.execute(
            "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, matched) "
            "VALUES ('s', 'p3', '!!!bad', datetime('now'), 1)"
        )
        # favorite 3b：孤儿 record_id（外键默认开启，用独立连接临时关闭以构造坏数据）
        raw = sqlite3.connect(db.path)
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.execute(
            "INSERT INTO favorite_downloads (favorite_id, record_id, user_id, status) VALUES (1, 999999, 1, 'pending')"
        )
        raw.commit()
        raw.close()
        report = run_reconcile(db=db, cfg=_FakeCfg())
    finally:
        db.close()
    groups = _groups(report)
    assert groups[GROUP_FILE_INDEX_MISSING]["drift"] == 1
    assert groups[GROUP_PENDING_NOT_CLOSED]["drift"] == 1
    assert groups[GROUP_PENDING_MISSING_UNMARKED]["drift"] == 1
    assert groups[GROUP_FAVORITE_DONE_INVALID]["drift"] == 1
    assert groups[GROUP_FAVORITE_ORPHAN]["drift"] >= 1
    assert groups[GROUP_FAVORITE_STALE]["drift"] >= 1
    assert groups[GROUP_ANNOUNCE_MISSING_FILE]["drift"] >= 1
    assert groups[GROUP_ANNOUNCE_UNPARSABLE]["drift"] >= 1
    assert report["severity"] == "warning"


# ── 组 4b 判定口径：必须与写入 `matched=1` 的 matcher 同口径 ─────────────────
# 2026-11-30 生产取证：旧口径（代号+编号+分部+年份精确相等）把 450/844 判成"索引已无对应"，
# 其中 273 处是分部号命名差异、159 处是新版未下载、17 处是被代替号命中、1 处疑似真实索引丢失。


def _announce_group(db: Database) -> dict:
    report = run_reconcile(db=db, cfg=_FakeCfg())
    return _groups(report)[GROUP_ANNOUNCE_MISSING_FILE]


def _insert_matched_announce(db: Database, standard_number: str, superseded_by: str = "") -> None:
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, matched, superseded_by)"
        " VALUES ('s', ?, ?, datetime('now'), 1, ?)",
        (standard_number, standard_number, superseded_by),
    )


def test_announce_group_aligns_with_matcher_semantics(tmp_path) -> None:
    """分部号差异/新版未下载/被代替号命中都不算漂移（与 matcher._find_in_file_index 同口径）。"""
    db = _make_db(tmp_path)
    try:
        # 分部号：索引只有合并编号行 GB 4053-2025，公告列 GB 4053.3-2025（同一物理标准）
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
            " VALUES (?, 'GB', 4053, 2025, -1, '固定式金属梯及平台安全要求 第3部分', '现行')",
            (str(tmp_path / "gb4053.pdf"),),
        )
        # 新版未下载：索引只有 2010 版，公告 2026 新版（matcher 走"发现新版"路径，matched=1）
        _insert_file_index(db, str(tmp_path / "gbt7607.pdf"), number=7607, year=2010)
        # 被代替号命中：公告新标准不在索引，但它的 superseded_by（旧标准）在索引
        _insert_file_index(db, str(tmp_path / "gbt30000.pdf"), number=30000, year=2023)
        # 代号变体：索引存 GBT，公告写 GB/T（归一后同键）
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
            " VALUES (?, 'GBT', 1234, 2020, -1, '测试', '现行')",
            (str(tmp_path / "gbt1234.pdf"),),
        )
        for name in ("gb4053.pdf", "gbt7607.pdf", "gbt30000.pdf", "gbt1234.pdf"):
            (tmp_path / name).write_bytes(b"x")
        for number, superseded in (
            ("GB 4053.3-2025", ""),
            ("GB/T 7607-2026", ""),
            ("GB/T 21617-2023", "GB/T 30000.31-2023"),
            ("GB/T 1234-2020", ""),
        ):
            _insert_matched_announce(db, number, superseded)
        group = _announce_group(db)
    finally:
        db.close()
    assert group["drift"] == 0, group


def test_announce_group_reports_true_index_loss(tmp_path) -> None:
    """连同编号标准都不在索引（且无被代替号回退）才是真漂移，需人工确认索引行为何消失。"""
    db = _make_db(tmp_path)
    try:
        _insert_matched_announce(db, "GB/T 713.7-2023")
        _insert_matched_announce(db, "GB/T 1111-2020", "!!不可解析")
        group = _announce_group(db)
    finally:
        db.close()
    assert group["drift"] == 2, group
    assert set(group["samples"]) == {"GB/T 713.7-2023", "GB/T 1111-2020"}



def test_fix_safe_marks_reason_without_deleting_rows(tmp_path) -> None:
    db = _make_db(tmp_path)
    missing = str(tmp_path / "gone.pdf")
    try:
        db.execute(
            "INSERT INTO pending_lookup (standard_number, file_path, status, reason) "
            "VALUES ('GB/T 1-2020', ?, 'pending', '')",
            (missing,),
        )
        # 默认关闭：只报告，不改数据
        report = run_reconcile(db=db, cfg=_FakeCfg())
        row = db.fetchone("SELECT reason FROM pending_lookup WHERE standard_number='GB/T 1-2020'")
        assert row["reason"] == "", "默认必须零写入"
        assert report["fixes"] == []
        # 显式打开：只把 reason 标成 file_missing，行仍在
        fixed = run_reconcile(db=db, cfg=_FakeCfg({"monitor.data_reconcile.fix_safe": True}))
        row = db.fetchone("SELECT reason, status FROM pending_lookup WHERE standard_number='GB/T 1-2020'")
        assert row["reason"] == "file_missing"
        assert row["status"] == "pending", "fix-safe 不得改 status/删行"
        assert fixed["fixes"] and fixed["fixes"][0]["ok"] is True
    finally:
        db.close()


# ── 报告持久化 + 通知载荷 ─────────────────────────────────────


def test_store_and_load_latest_report(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        assert load_latest_report(db)["available"] is False
        assert store_report({"drift_total": 0, "severity": "ok", "groups": []}, db=db) is True
        loaded = load_latest_report(db)
        assert loaded["available"] is True
        assert loaded["drift_total"] == 0
        row = db.fetchone("SELECT config_value FROM cache_config WHERE config_key=?", (STATE_KEY,))
        assert row and "drift_total" in row["config_value"]
    finally:
        db.close()


def test_alert_payload_only_contains_drifted_groups(tmp_path) -> None:
    db = _make_db(tmp_path)
    try:
        report = {
            "drift_total": 5,
            "groups": [
                {"group": "a", "drift": 3},
                {"group": "b", "drift": 0},
                {"group": "c", "drift": 2},
            ],
            "db_health": {"db_size_mb": 12.5},
        }
        payload = build_alert_payload(report)
    finally:
        db.close()
    assert payload == {
        "drift_total": 5,
        "groups": [{"key": "a", "drift": 3}, {"key": "c", "drift": 2}],
        "db_size_mb": 12.5,
    }


def test_scheduled_run_sends_one_summary_alert(tmp_path) -> None:
    db = _make_db(tmp_path)
    notification = _FakeNotification()
    try:
        missing = str(tmp_path / "gone.pdf")
        _insert_file_index(db, missing)
        summary = run_scheduled(notification_mgr=notification, db=db, cfg=_FakeCfg())
    finally:
        db.close()
    assert summary["drift_total"] == 1
    assert summary["stored"] is True
    assert summary["alerted"] is True
    assert len(notification.events) == 1, "有漂移只发 1 条汇总，不逐组刷屏"
    event, data = notification.events[0]
    assert event == "data_reconcile_alert"
    assert set(data) == {"drift_total", "groups", "db_size_mb"}
    assert data["groups"] == [{"key": GROUP_FILE_INDEX_MISSING, "drift": 1}]

    from pilotstd.core.notification._builders_monitor import _build_data_reconcile_alert_message

    message = _build_data_reconcile_alert_message(data)
    assert message.event_type == "data_reconcile_alert"
    assert message.level == "warning"
    assert message.title and message.title != "notification.system.data_reconcile_alert.title"
    assert len(message.blocks) >= 2


def test_scheduled_run_is_silent_when_clean(tmp_path) -> None:
    db = _make_db(tmp_path)
    notification = _FakeNotification()
    try:
        _seed_clean(db, tmp_path)
        summary = run_scheduled(notification_mgr=notification, db=db, cfg=_FakeCfg())
    finally:
        db.close()
    assert summary["severity"] == "ok"
    assert summary["alerted"] is False
    assert notification.events == []


# ── cron 注册 ─────────────────────────────────────────────────


def _scheduler_cron_jobs() -> dict[str, str]:
    """解析 docker/scheduler.py 的 cron 注册表：任务 id → (cron_key, enabled_key)。"""
    tree = ast.parse((ROOT / "docker" / "scheduler.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "start_scheduler":
            continue
        for stmt in ast.walk(node):
            if not isinstance(stmt, ast.For) or not isinstance(stmt.iter, ast.List):
                continue
            jobs = {}
            for item in stmt.iter.elts:
                if isinstance(item, ast.Tuple) and len(item.elts) == 3:
                    values = [elt.value for elt in item.elts if isinstance(elt, ast.Constant)]
                    if len(values) == 3:
                        jobs[str(values[0])] = (str(values[1]), str(values[2]))  # type: ignore[assignment]
            if jobs:
                return jobs  # type: ignore[return-value]
    raise AssertionError("未解析到 docker/scheduler.py 的 cron 注册表")


def test_cron_registration_defaults_sunday_0300(tmp_path) -> None:
    from pilotstd.monitor.data_reconcile import CONFIG_DEFAULTS

    jobs = _scheduler_cron_jobs()
    assert jobs["data_reconcile"] == ("monitor.data_reconcile.cron", "monitor.data_reconcile.enabled")
    assert CONFIG_DEFAULTS["monitor.data_reconcile.enabled"] is True, "默认开启"
    assert CONFIG_DEFAULTS["monitor.data_reconcile.cron"] == "0 3 * * 0", "默认每周日 03:00"

    # 与 JSON 配置默认值（FACTORY_DEFAULTS）保持一致：调用点读 ConfigManager，两处漂移会让
    # “文档写的默认值”与“实际生效默认值”分叉（2026-11-29 合并 main 时登记进 FACTORY_DEFAULTS）。
    from pilotstd.core.config.defaults import FACTORY_DEFAULTS
    from pilotstd.monitor.db_health import CONFIG_DEFAULTS as DB_HEALTH_DEFAULTS

    for key, value in {**CONFIG_DEFAULTS, **DB_HEALTH_DEFAULTS}.items():
        assert FACTORY_DEFAULTS[key] == value, f"{key} 默认值在 FACTORY_DEFAULTS 与模块间漂移"
    # app.py 必须把 job 函数注册进调度器（否则 cron 有 id 无实现）
    app_src = (ROOT / "docker" / "app.py").read_text(encoding="utf-8")
    tree = ast.parse(app_src)
    registered = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and getattr(node.func, "id", "") == "register_job_func"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and node.args[0].value == "data_reconcile"
    ]
    assert registered, "docker/app.py 未注册 data_reconcile job 函数"


# ── API 权限与响应（G-051 写端点显式 admin）────────────────────


def _client(fake_mgr: SimpleNamespace, cookies: dict[str, str]) -> TestClient:
    app = FastAPI()
    app.include_router(monitor_router)
    app.dependency_overrides[get_manager_dep] = lambda: fake_mgr
    return TestClient(app, cookies=cookies)


def _fake_mgr() -> SimpleNamespace:
    return SimpleNamespace(db=object(), notification_mgr=_FakeNotification())


def test_report_endpoint_admin_only() -> None:
    report = {
        "available": True,
        "generated_at": "2026-11-29T03:00:00",
        "drift_total": 2,
        "severity": "warning",
        "guard_checks": [{"name": "backup_age", "status": "ok", "value": {"age_hours": 1.0}}],
    }
    with patch("docker.api.monitor.load_latest_report", return_value=report):
        ok = _client(_fake_mgr(), admin_cookies()).get("/api/monitor/data-reconcile/report")
        denied = _client(_fake_mgr(), user_cookies()).get("/api/monitor/data-reconcile/report")
    assert ok.status_code == 200
    assert ok.json()["drift_total"] == 2
    assert ok.json()["available"] is True
    assert ok.json()["guard_checks"][0]["name"] == "backup_age"
    assert denied.status_code == 403, "GET 报告也是 admin-only（暴露库体积/路径）"


def test_run_endpoint_runs_and_audits() -> None:
    report = {"available": True, "drift_total": 3, "severity": "warning", "groups": []}
    with (
        patch("docker.api.monitor.run_reconcile", return_value=report) as mock_run,
        patch("docker.api.monitor.store_report", return_value=True),
        patch("docker.api.monitor.write_audit") as mock_audit,
    ):
        ok = _client(_fake_mgr(), admin_cookies()).post("/api/monitor/data-reconcile/run")
        denied = _client(_fake_mgr(), user_cookies()).post("/api/monitor/data-reconcile/run")
    assert ok.status_code == 200
    assert ok.json()["drift_total"] == 3
    mock_run.assert_called_once()
    assert mock_audit.call_args.kwargs["action"] == "DATA_RECONCILE_RUN"
    assert denied.status_code == 403, "写端点必须显式 admin（G-051）"
