# tests/test_monitor_task_runs.py
"""任务可观测性（阶段3）：执行记录写入 / v78 迁移 / 停滞判定 / 只读 API 契约。

覆盖的用户可见行为：
- 定时任务无论成功、异常还是被跳过，都要落一条执行历史（含触发方式、开始/结束、耗时、错误摘要）；
- 手动触发（立即执行）与定时触发在历史里可区分；
- 停滞检测规则：超期未成功、连续失败、从未执行；
- 只读 API 的分页/过滤/鉴权契约。
"""

from __future__ import annotations

import tempfile
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.monitor import router as monitor_router
from pilotstd.core import task_history
from pilotstd.core.db import Database
from pilotstd.core.db._constants import CURRENT_SCHEMA_VERSION
from pilotstd.core.db.migrations import _migrate_v78_task_run_observability
from pilotstd.core.task_history import _set_db_override
from pilotstd.core.task_status import (
    capture_task_error,
    mark_task_failed,
    mark_task_skipped,
    observe_task_error,
    observe_task_run,
    task_trigger,
)
from pilotstd.monitor.task_health import (
    DEFAULT_INTERVALS,
    analyze_task_health,
    expected_interval_from_trigger,
    normalize_result,
    parse_ts,
)
from tests._auth_helpers import admin_cookies, user_cookies

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)


# ── 夹具：整文件共享一个临时库，逐用例清表 ──────────────────


@pytest.fixture(scope="module")
def obs_db():
    """真实迁移链建库（含 v78），整文件复用；DB 覆盖供 task_history 使用。"""
    tmpdir = tempfile.mkdtemp(prefix="obs_task_runs_")
    db = Database(tmpdir + "/obs.db")
    _set_db_override(db)
    yield db
    _set_db_override(None)
    db.close()


@pytest.fixture()
def db(obs_db: Database):
    """逐用例清空历史并复位清理节流计数。"""
    obs_db.execute("DELETE FROM task_execution_history")
    task_history._write_count = 0
    return obs_db


def _fetch_runs(db: Database, task_name: str = "") -> list[dict]:
    """按任务名读原始记录（新→旧），供断言用。"""
    if task_name:
        rows = db.fetchall(
            "SELECT * FROM task_execution_history WHERE task_name = ? ORDER BY id DESC",
            (task_name,),
        )
    else:
        rows = db.fetchall("SELECT * FROM task_execution_history ORDER BY id DESC")
    return [dict(r) for r in rows]


# ── v78 迁移 ──────────────────────────────────────────────


class TestMigrationV78:
    """v78 补列与历史回填。"""

    def test_fresh_schema_has_observability_columns(self) -> None:
        tmpdir = tempfile.mkdtemp(prefix="obs_mig_")
        fresh = Database(tmpdir + "/fresh.db")
        try:
            # 版本号随迁移链推进，不断言具体数字（避免每次加迁移都改测试）
            assert fresh.schema_version == CURRENT_SCHEMA_VERSION
            cols = {r["name"] for r in fresh.fetchall("PRAGMA table_info(task_execution_history)")}
            assert {"started_at", "trigger"} <= cols
        finally:
            fresh.close()

    def test_migration_idempotent_and_backfills_trigger(self, db: Database) -> None:
        db.execute(
            "INSERT INTO task_execution_history (task_name, status, finished_at, trigger)"
            " VALUES ('legacy_task', 'success', '2026-11-01T00:00:00+00:00', '')"
        )
        _migrate_v78_task_run_observability(db)
        _migrate_v78_task_run_observability(db)  # 二次执行不得抛错
        rows = _fetch_runs(db, "legacy_task")
        assert rows[0]["trigger"] == "cron"

    def test_sparse_legacy_db_without_history_table(self) -> None:
        """跳跃升级库：版本标记 v1~v77 已执行但 v47 表实际不存在时，v78 不得炸表。"""
        import sqlite3

        tmpdir = tempfile.mkdtemp(prefix="obs_mig_sparse_")
        db_path = tmpdir + "/sparse.db"
        raw = sqlite3.connect(db_path)
        try:
            raw.execute(
                "CREATE TABLE _schema_version (version INTEGER PRIMARY KEY, checksum TEXT NOT NULL DEFAULT '')"
            )
            for v in range(1, 78):
                raw.execute(
                    "INSERT OR REPLACE INTO _schema_version (version, checksum) VALUES (?, '')",
                    (v,),
                )
            raw.commit()
        finally:
            raw.close()
        db = Database(db_path)
        try:
            assert db.schema_version == CURRENT_SCHEMA_VERSION
            cols = {r["name"] for r in db.fetchall("PRAGMA table_info(task_execution_history)")}
            assert {"started_at", "trigger"} <= cols
        finally:
            db.close()
        reopened = Database(db_path)  # 二次打开：建表后仍幂等
        try:
            assert reopened.schema_version == CURRENT_SCHEMA_VERSION
        finally:
            reopened.close()


# ── 记录写入：write_execution_record ─────────────────────


class TestWriteExecutionRecord:
    """落库字段：开始时间、触发方式、错误摘要截断。"""

    def test_persists_trigger_and_started_at(self, db: Database) -> None:
        task_history.write_execution_record(
            "auto_scan",
            "success",
            duration_ms=42,
            started_at="2026-11-29T10:00:00+00:00",
            trigger="cron",
        )
        row = _fetch_runs(db, "auto_scan")[0]
        assert row["trigger"] == "cron"
        assert row["started_at"] == "2026-11-29T10:00:00+00:00"
        assert row["duration_ms"] == 42

    def test_error_summary_truncated(self, db: Database) -> None:
        task_history.write_execution_record("auto_scan", "error", "x" * 1500)
        row = _fetch_runs(db, "auto_scan")[0]
        assert len(row["error_message"]) == 1000

    def test_trigger_normalized(self, db: Database) -> None:
        task_history.write_execution_record("auto_scan", "success", trigger="  MANUAL ")
        assert _fetch_runs(db, "auto_scan")[0]["trigger"] == "manual"


# ── 记录写入：装饰器 / 上下文管理器 ──────────────────────


class TestRecorderDecorator:
    """capture_task_error：成功 / 异常 / 跳过 / 触发方式。"""

    def test_success_records_cron_run(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            return "ok"

        assert job() == "ok"
        row = _fetch_runs(db, "auto_scan")[0]
        assert row["status"] == "success"
        assert row["trigger"] == "cron"
        assert row["started_at"]
        assert row["duration_ms"] is not None

    def test_failure_records_error_summary(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            raise ValueError("simulated timeout")

        assert job() is None
        row = _fetch_runs(db, "auto_scan")[0]
        assert row["status"] == "error"
        assert "simulated timeout" in row["error_message"]

    def test_skipped_marker(self, db: Database) -> None:
        @capture_task_error("pending_missing_check")
        def job():
            mark_task_skipped("mount guard")
            return None

        job()
        row = _fetch_runs(db, "pending_missing_check")[0]
        assert row["status"] == "skipped"
        assert "mount guard" in row["error_message"]

    def test_manual_trigger_context(self, db: Database) -> None:
        @capture_task_error("auto_backup")
        def job():
            return True

        with task_trigger("manual"):
            job()
        assert _fetch_runs(db, "auto_backup")[0]["trigger"] == "manual"

    def test_observe_task_error_records_and_reraises(self, db: Database) -> None:
        @observe_task_error("validity_check")
        def job():
            raise RuntimeError("boom")

        with pytest.raises(RuntimeError):
            job()
        row = _fetch_runs(db, "validity_check")[0]
        assert row["status"] == "error"
        assert "boom" in row["error_message"]


class TestManualObserveContext:
    """observe_task_run：手动立即执行入口的记录。"""

    def test_success_is_manual(self, db: Database) -> None:
        with observe_task_run("backup_drill", trigger="manual"):
            pass
        row = _fetch_runs(db, "backup_drill")[0]
        assert row["status"] == "success"
        assert row["trigger"] == "manual"

    def test_exception_recorded_then_raised(self, db: Database) -> None:
        with pytest.raises(RuntimeError):
            with observe_task_run("backup_drill"):
                raise RuntimeError("drill exploded")
        row = _fetch_runs(db, "backup_drill")[0]
        assert row["status"] == "error"
        assert "drill exploded" in row["error_message"]

    def test_mark_failed_without_exception(self, db: Database) -> None:
        with observe_task_run("backup_drill"):
            mark_task_failed("report not ok")
        row = _fetch_runs(db, "backup_drill")[0]
        assert row["status"] == "error"
        assert "report not ok" in row["error_message"]


# ── 分页查询：get_task_runs ──────────────────────────────


class TestGetTaskRuns:
    """limit/offset/task_id 契约。"""

    def test_pagination_and_filter(self, db: Database) -> None:
        for i in range(5):
            task_history.write_execution_record("auto_scan", "success", duration_ms=i)
        for _ in range(2):
            task_history.write_execution_record("auto_annotate", "error", "e")

        page = task_history.get_task_runs(task_name="auto_scan", limit=2, offset=1)
        assert page["total"] == 5
        assert page["limit"] == 2
        assert page["offset"] == 1
        assert len(page["items"]) == 2
        assert all(item["task_name"] == "auto_scan" for item in page["items"])

        all_rows = task_history.get_task_runs(limit=100)
        assert all_rows["total"] == 7

    def test_limits_clamped(self, db: Database) -> None:
        task_history.write_execution_record("auto_scan", "success")
        assert task_history.get_task_runs(limit=0)["limit"] == 1
        assert task_history.get_task_runs(limit=999)["limit"] == 100
        assert task_history.get_task_runs(offset=-5)["offset"] == 0


# ── 停滞检测：纯函数 ─────────────────────────────────────


def _run(
    status: str,
    ago_seconds: int,
    *,
    duration_ms: int | None = 10,
    error: str | None = None,
) -> dict:
    """构造一条执行历史行（相对固定 NOW 的偏移）。"""
    finished = NOW - timedelta(seconds=ago_seconds)
    return {
        "task_name": "auto_scan",
        "status": status,
        "error_message": error,
        "finished_at": finished.isoformat(),
        "started_at": (finished - timedelta(seconds=1)).isoformat(),
        "duration_ms": duration_ms,
        "trigger": "cron",
    }


def _analyze(rows: list[dict], active: set[str], intervals: dict[str, int | None] | None = None):
    """以固定 NOW 跑一次健康度分析。"""
    return analyze_task_health(
        rows,
        now=NOW,
        intervals=intervals if intervals is not None else {"auto_scan": 86400},
        active_task_ids=active,
    )


def _task(report: dict, task_id: str) -> dict:
    return next(t for t in report["tasks"] if t["task_id"] == task_id)


class TestHealthRules:
    """超期 / 连续失败 / 从未执行 / 窗口过滤。"""

    def test_overdue_when_last_success_too_old(self) -> None:
        report = _analyze([_run("success", 3 * 86400)], {"auto_scan"})
        task = _task(report, "auto_scan")
        assert task["overdue"] is True
        assert task["stalled"] is True
        assert "overdue" in task["reasons"]

    def test_recent_success_not_overdue(self) -> None:
        report = _analyze([_run("success", 3600)], {"auto_scan"})
        task = _task(report, "auto_scan")
        assert task["overdue"] is False
        assert task["stalled"] is False

    def test_consecutive_failures_mark_stalled(self) -> None:
        rows = [
            _run("error", 60, error="e1"),
            _run("error", 120, error="e2"),
            _run("error", 180, error="e3"),
            _run("success", 3600),
        ]
        # 预期周期给 40 天，隔离「连续失败」这一条判据
        report = analyze_task_health(rows, now=NOW, intervals={"auto_scan": 40 * 86400}, active_task_ids={"auto_scan"})
        task = _task(report, "auto_scan")
        assert task["consecutive_failures"] == 3
        assert task["stalled"] is True
        assert "consecutive_failures" in task["reasons"]
        assert task["overdue"] is False

    def test_never_run_is_reason_not_stalled(self) -> None:
        report = _analyze([], {"auto_scan"})
        task = _task(report, "auto_scan")
        assert task["reasons"] == ["never_run"]
        assert task["stalled"] is False
        assert task["last_status"] is None

    def test_skipped_breaks_failure_streak(self) -> None:
        rows = [
            _run("error", 60),
            _run("error", 120),
            _run("skipped", 180),
            _run("error", 240),
        ]
        report = analyze_task_health(rows, now=NOW, intervals={"auto_scan": 40 * 86400}, active_task_ids={"auto_scan"})
        assert _task(report, "auto_scan")["consecutive_failures"] == 2

    def test_success_rate_ignores_skipped(self) -> None:
        rows = [
            _run("success", 60),
            _run("success", 120),
            _run("error", 180),
            _run("skipped", 240),
        ]
        report = analyze_task_health(rows, now=NOW, intervals={"auto_scan": 40 * 86400}, active_task_ids={"auto_scan"})
        task = _task(report, "auto_scan")
        assert abs(task["success_rate"] - 2 / 3) < 1e-3
        assert task["avg_duration_ms"] == 10

    def test_inactive_task_has_no_overdue_alarm(self) -> None:
        report = _analyze([_run("success", 30 * 86400)], set())
        task = _task(report, "auto_scan")
        assert task["registered"] is False
        assert task["overdue"] is False
        assert task["stalled"] is False

    def test_rows_outside_window_ignored(self) -> None:
        report = _analyze([_run("success", 40 * 86400)], {"auto_scan"})
        task = _task(report, "auto_scan")
        assert task["total_runs"] == 0
        assert task["reasons"] == ["never_run"]

    def test_registry_includes_default_task_without_history(self) -> None:
        report = _analyze([], {"auto_backup"})
        task_ids = {t["task_id"] for t in report["tasks"]}
        assert "auto_backup" in task_ids
        assert DEFAULT_INTERVALS["auto_backup"] == 7 * 86400


class TestHealthHelpers:
    """时间解析 / 触发器周期推导 / 状态归一。"""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("2026-11-29T12:00:00+00:00", NOW),
            ("2026-11-29T12:00:00Z", NOW),
            ("2026-11-29 12:00:00", NOW),
            ("not-a-time", None),
            (None, None),
        ],
    )
    def test_parse_ts(self, raw, expected) -> None:
        assert parse_ts(raw) == expected

    def test_interval_trigger(self) -> None:
        from apscheduler.triggers.interval import IntervalTrigger

        assert expected_interval_from_trigger(IntervalTrigger(seconds=120)) == 120

    def test_cron_trigger_daily(self) -> None:
        from apscheduler.triggers.cron import CronTrigger

        trigger = CronTrigger(hour=1, minute=0, timezone=timezone.utc)
        assert expected_interval_from_trigger(trigger) == 86400

    def test_normalize_result(self) -> None:
        assert normalize_result("success") == "success"
        assert normalize_result("error") == "failed"
        assert normalize_result("failed") == "failed"
        assert normalize_result("skipped") == "skipped"
        assert normalize_result("weird") == "unknown"


# ── 只读 API 契约 ────────────────────────────────────────


@pytest.fixture()
def api_client(db: Database, monkeypatch):
    """挂载 monitor 路由的隔离 app，admin cookie 直连。"""
    import docker.api.monitor as monitor_api

    monkeypatch.setattr(
        monitor_api,
        "_scheduler_snapshot",
        lambda: {"auto_scan": {"next_run_at": None, "expected_interval_seconds": 86400}},
    )
    app = FastAPI()
    app.include_router(monitor_router)
    return TestClient(app, cookies=admin_cookies())


class TestTaskRunsApi:
    """GET /api/monitor/task-runs。"""

    def test_contract_and_pagination(self, api_client: TestClient, db: Database) -> None:
        for i in range(3):
            task_history.write_execution_record(
                "auto_scan", "success", duration_ms=i, trigger="cron", started_at="2026-11-29T10:00:00+00:00"
            )
        task_history.write_execution_record("auto_announce", "error", "boom")

        r = api_client.get("/api/monitor/task-runs", params={"task_id": "auto_scan", "limit": 2, "offset": 1})
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 3
        assert body["limit"] == 2
        assert body["offset"] == 1
        assert len(body["items"]) == 2
        item = body["items"][0]
        assert item["task_id"] == "auto_scan"
        assert item["result"] == "success"
        assert item["trigger"] == "cron"
        assert item["started_at"] == "2026-11-29T10:00:00+00:00"

        failed = api_client.get("/api/monitor/task-runs", params={"task_id": "auto_announce"}).json()["items"][0]
        assert failed["status"] == "error"
        assert failed["result"] == "failed"
        assert failed["error_summary"] == "boom"

    def test_rejects_out_of_range_limit(self, api_client: TestClient) -> None:
        assert api_client.get("/api/monitor/task-runs", params={"limit": 0}).status_code == 422
        assert api_client.get("/api/monitor/task-runs", params={"limit": 101}).status_code == 422

    def test_requires_admin(self, db: Database) -> None:
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=user_cookies())
        assert client.get("/api/monitor/task-runs").status_code == 403


class TestTaskHealthApi:
    """GET /api/monitor/task-health。"""

    def test_reports_stalled_task(self, api_client: TestClient, db: Database) -> None:
        finished = datetime.now(timezone.utc) - timedelta(days=3)
        db.execute(
            "INSERT INTO task_execution_history (task_name, status, finished_at, started_at, duration_ms, trigger)"
            " VALUES ('auto_scan', 'success', ?, ?, 5, 'cron')",
            (finished.isoformat(), (finished - timedelta(seconds=5)).isoformat()),
        )
        r = api_client.get("/api/monitor/task-health")
        assert r.status_code == 200
        body = r.json()
        assert body["failure_threshold"] == 3
        assert body["overdue_factor"] == 1.5
        task = next(t for t in body["tasks"] if t["task_id"] == "auto_scan")
        assert task["registered"] is True
        assert task["expected_interval_seconds"] == 86400
        assert task["overdue"] is True
        assert task["stalled"] is True
        # T-03：API 的 reasons 已结构化（{code, message_key, detail}），纯码列表保留兼容
        assert task["reason_codes"] == ["overdue"]
        assert [item["code"] for item in task["reasons"]] == ["overdue"]
        assert task["reasons"][0]["message_key"] == "monitor_tasks.reason.overdue"

    def test_scheduler_down_hides_never_run_tasks(self, db: Database, monkeypatch) -> None:
        import docker.api.monitor as monitor_api

        monkeypatch.setattr(monitor_api, "_scheduler_snapshot", lambda: {})
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=admin_cookies())
        body = client.get("/api/monitor/task-health").json()
        assert body["tasks"] == []

    def test_requires_admin(self, db: Database) -> None:
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=user_cookies())
        assert client.get("/api/monitor/task-health").status_code == 403
