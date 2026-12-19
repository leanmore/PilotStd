# tests/test_task_history_partial.py
"""颗粒度审计批次4 T-01/T-03：执行历史维度矩阵、partial 判定、原因分类、脱敏。

覆盖的用户可见行为：
- 任务有成功也有失败时不再落 `success`（消除"全绿假象"），而是 `partial` + 四计数；
- 失败任务落稳定 `reason_code` 与可读摘要，`error_message` 对外脱敏；
- 历史行新列保持 NULL（不可统计），不按当前规则伪造历史计数；
- `/api/monitor/task-health` 的停滞原因结构化（code/message_key/detail），
  连续失败带最近失败原因；
- `/api/monitor/task-runs` 返回批次4新字段，并对历史失败行做只读原因回放。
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
from pilotstd.core.db._migrate_v81_task_chain_metrics import _migrate_v81_task_chain_metrics
from pilotstd.core.task_history import _set_db_override
from pilotstd.core.task_reason import (
    ALL_REASON_CODES,
    classify_error,
    reason_message_key,
    redact_error,
)
from pilotstd.core.task_status import (
    capture_task_error,
    mark_task_counts,
    mark_task_failed,
    mark_task_partial,
    observe_task_run,
)
from tests._auth_helpers import admin_cookies, user_cookies

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def obs_db():
    """真实迁移链（含 v79）建库；DB 覆盖供 task_history 使用。"""
    tmpdir = tempfile.mkdtemp(prefix="obs_dims_")
    db = Database(tmpdir + "/dims.db")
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


def _rows(db: Database, task_name: str = "") -> list[dict]:
    """按任务名读原始记录（新→旧），供断言用。"""
    if task_name:
        rows = db.fetchall(
            "SELECT * FROM task_execution_history WHERE task_name = ? ORDER BY id DESC",
            (task_name,),
        )
    else:
        rows = db.fetchall("SELECT * FROM task_execution_history ORDER BY id DESC")
    return [dict(row) for row in rows]


# ── v81 迁移 ─────────────────────────────────────────────


class TestMigrationV81:
    """v81 加列/放宽枚举/幂等/历史行不伪造。"""

    def test_fresh_schema_has_dimension_columns(self, obs_db: Database) -> None:
        cols = {r["name"] for r in obs_db.fetchall("PRAGMA table_info(task_execution_history)")}
        assert {
            "reason_code",
            "summary",
            "processed_count",
            "succeeded_count",
            "failed_count",
            "skipped_count",
        } <= cols
        pipeline_cols = {r["name"] for r in obs_db.fetchall("PRAGMA table_info(pipeline_runs)")}
        assert {"stage_metrics", "outcome", "finished_at", "trigger"} <= pipeline_cols

    def test_partial_status_allowed_by_check(self, db: Database) -> None:
        db.execute(
            "INSERT INTO task_execution_history (task_name, status, finished_at)"
            " VALUES ('auto_scan', 'partial', '2026-12-01T00:00:00+00:00')"
        )
        assert _rows(db, "auto_scan")[0]["status"] == "partial"

    def test_idempotent_and_legacy_rows_stay_unknown(self, db: Database) -> None:
        db.execute(
            "INSERT INTO task_execution_history (task_name, status, finished_at, trigger)"
            " VALUES ('legacy_task', 'success', '2026-11-01T00:00:00+00:00', 'cron')"
        )
        _migrate_v81_task_chain_metrics(db)
        _migrate_v81_task_chain_metrics(db)
        row = _rows(db, "legacy_task")[0]
        assert row["status"] == "success"
        assert row["processed_count"] is None
        assert row["reason_code"] is None
        assert row["summary"] is None


# ── 状态矩阵：success / partial / error / skipped 与计数 ──


class TestStatusMatrix:
    """装饰器统一产出：计数、partial 判定、显式标记优先级。"""

    def test_counts_partial_when_mixed(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            mark_task_counts(processed=10, succeeded=7, failed=3, skipped=0)

        job()
        row = _rows(db, "auto_scan")[0]
        assert row["status"] == "partial"
        counts = (row["processed_count"], row["succeeded_count"], row["failed_count"], row["skipped_count"])
        assert counts == (10, 7, 3, 0)
        assert row["summary"]

    def test_counts_all_failed_is_error(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            mark_task_counts(processed=4, succeeded=0, failed=4)

        job()
        assert _rows(db, "auto_scan")[0]["status"] == "error"

    def test_counts_all_success_is_success(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            mark_task_counts(processed=4, succeeded=4)

        job()
        row = _rows(db, "auto_scan")[0]
        assert row["status"] == "success"
        assert row["processed_count"] == 4

    def test_counts_auto_extracted_from_result_dict(self, db: Database) -> None:
        """调度任务只返回计数 dict 即可自动产出维度，无需逐个改任务函数。"""

        @capture_task_error("auto_scan")
        def job():
            return {"indexed": 5, "skipped": 1, "failed": 2}

        job()
        row = _rows(db, "auto_scan")[0]
        assert row["status"] == "partial"
        assert row["processed_count"] == 8
        assert row["succeeded_count"] == 5
        assert row["failed_count"] == 2
        assert row["skipped_count"] == 1

    def test_explicit_partial_without_counts(self, db: Database) -> None:
        @capture_task_error("backup_drill")
        def job():
            mark_task_partial("only 2 of 3 targets reachable")

        job()
        row = _rows(db, "backup_drill")[0]
        assert row["status"] == "partial"
        assert row["processed_count"] is None

    def test_no_counts_stays_success_without_fabricated_zero(self, db: Database) -> None:
        @capture_task_error("notification_cleanup")
        def job():
            return {"deleted": 3}

        job()
        row = _rows(db, "notification_cleanup")[0]
        assert row["status"] == "success"
        assert row["processed_count"] is None

    def test_failed_marker_wins_over_counts(self, db: Database) -> None:
        @capture_task_error("auto_backup")
        def job():
            mark_task_counts(processed=1, succeeded=1)
            mark_task_failed("backup returned false")

        job()
        assert _rows(db, "auto_backup")[0]["status"] == "error"

    def test_observe_task_run_supports_counts(self, db: Database) -> None:
        with observe_task_run("maintenance_op_apply", trigger="manual"):
            mark_task_counts(processed=3, succeeded=2, failed=1)
        row = _rows(db, "maintenance_op_apply")[0]
        assert row["status"] == "partial"
        assert row["trigger"] == "manual"

    def test_explicit_summary_overrides_auto_summary(self, db: Database) -> None:
        """任务自带摘要口径（如名称回填「补名/无名称/失败/剩余」）时覆盖自动模板。"""
        summary = "处理 50 条：补名 0 / 无名称 50 / 失败 0 / 剩余 364"

        @capture_task_error("validity_name_backfill")
        def job():
            mark_task_counts(processed=50, succeeded=0, failed=0, skipped=50, summary=summary)

        job()
        row = _rows(db, "validity_name_backfill")[0]
        assert row["summary"] == summary
        assert row["status"] == "success"

    def test_explicit_summary_does_not_leak_to_next_run(self, db: Database) -> None:
        """显式摘要随观测上下文清空，不得串到同一线程的下一次任务。"""

        @capture_task_error("name_backfill_second")
        def job_with_summary():
            mark_task_counts(processed=1, succeeded=1, summary="自定义摘要")

        @capture_task_error("auto_scan")
        def job_plain():
            mark_task_counts(processed=2, succeeded=2)

        job_with_summary()
        job_plain()
        assert _rows(db, "name_backfill_second")[0]["summary"] == "自定义摘要"
        plain = _rows(db, "auto_scan")[0]
        assert plain["summary"] != "自定义摘要"
        assert plain["summary"].startswith("处理 2 条")  # i18n-allow: 摘要模板断言

    def test_explicit_summary_does_not_mask_error(self, db: Database) -> None:
        """显式摘要只在成功/部分成功采用：异常状态仍落标准错误摘要。"""

        @capture_task_error("auto_backup")
        def job():
            mark_task_counts(processed=1, succeeded=1, summary="不应覆盖异常摘要")
            raise RuntimeError("backup boom")

        job()
        row = _rows(db, "auto_backup")[0]
        assert row["status"] == "error"
        assert row["summary"] != "不应覆盖异常摘要"
        assert row["summary"].startswith("执行异常")  # i18n-allow: 摘要模板断言


# ── 原因分类 + 脱敏 ──────────────────────────────────────


class TestReasonClassification:
    """失败原因稳定机器键与展示侧脱敏。"""

    @pytest.mark.parametrize(
        ("message", "expected"),
        [
            ("connect timeout after 30s", "timeout"),
            ("Connection refused by peer", "network"),
            ("401 Unauthorized", "auth"),
            ("403 permission denied", "permission"),
            ("file not found: report.pdf", "data_missing"),
            ("totally opaque internal error", "unknown"),
            ("", "unknown"),
        ],
    )
    def test_classify_error(self, message: str, expected: str) -> None:
        assert classify_error(message) == expected

    def test_all_reason_codes_have_message_keys(self) -> None:
        assert ALL_REASON_CODES == (
            "network",
            "outbound_blocked",
            "auth",
            "timeout",
            "data_missing",
            "permission",
            "unknown",
        )
        for code in ALL_REASON_CODES:
            assert reason_message_key(code) == f"monitor_tasks.run_reason.{code}"

    def test_wrapper_persists_reason_code_and_summary(self, db: Database) -> None:
        @capture_task_error("auto_scan")
        def job():
            raise TimeoutError("connect timeout after 30s")

        job()
        row = _rows(db, "auto_scan")[0]
        assert row["status"] == "error"
        assert row["reason_code"] == "timeout"
        assert row["summary"].startswith("执行异常")  # i18n-allow: 摘要模板断言

    def test_redaction_masks_sensitive_error(self, db: Database) -> None:
        @capture_task_error("auto_archive_retry")
        def job():
            raise RuntimeError("download https://example.com/f?token=secret123 failed at C:\\Users\\me\\a.pdf")

        job()
        raw = _rows(db, "auto_archive_retry")[0]
        # 落库存真（排障需要），对外展示必须脱敏
        assert "secret123" in raw["error_message"]
        masked = redact_error(raw["error_message"])
        assert "secret123" not in masked
        assert "C:\\Users" not in masked


# ── API 契约 ─────────────────────────────────────────────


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


class TestTaskRunsApiDimensions:
    """/api/monitor/task-runs 返回批次4新字段且脱敏。"""

    def test_returns_partial_counts_reason_summary(self, api_client: TestClient, db: Database) -> None:
        task_history.write_execution_record(
            "auto_scan",
            "partial",
            error_message="connect timeout",
            trigger="cron",
            reason_code="timeout",
            summary="processed 10: 7 ok / 3 failed",
            counts={"processed": 10, "succeeded": 7, "failed": 3, "skipped": 0},
        )
        r = api_client.get("/api/monitor/task-runs", params={"task_id": "auto_scan"})
        assert r.status_code == 200
        item = r.json()["items"][0]
        assert item["status"] == "partial"
        assert item["result"] == "partial"
        assert item["reason_code"] == "timeout"
        assert item["reason_key"] == "monitor_tasks.run_reason.timeout"
        assert item["summary"].startswith("processed 10")
        assert item["counts"] == {"processed": 10, "succeeded": 7, "failed": 3, "skipped": 0}

    def test_history_failure_classified_at_read_time(self, api_client: TestClient, db: Database) -> None:
        """历史行无 reason_code 时按文案只读回放分类（不回写 DB）。"""
        for status, message in (("error", "401 Unauthorized"), ("failed", "file not found")):
            db.execute(
                "INSERT INTO task_execution_history (task_name, status, error_message, finished_at, trigger)"
                " VALUES ('auto_announce', ?, ?, '2026-12-01T00:00:00+00:00', 'cron')",
                (status, message),
            )
        items = api_client.get("/api/monitor/task-runs", params={"task_id": "auto_announce"}).json()["items"]
        codes = {item["reason_code"] for item in items}
        assert codes == {"auth", "data_missing"}
        assert _rows(db, "auto_announce")[0]["reason_code"] is None

    def test_requires_admin(self, db: Database) -> None:
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=user_cookies())
        assert client.get("/api/monitor/task-runs").status_code == 403


class TestTaskHealthReasonsApi:
    """/api/monitor/task-health 的 reasons 结构化 + 连续失败最近原因。"""

    def test_structured_reason_and_last_failure_reason(self, api_client: TestClient, db: Database) -> None:
        for ago in (60, 120, 180):
            task_history.write_execution_record(
                "auto_scan",
                "error",
                "connect timeout",
                trigger="cron",
                reason_code="timeout",
                started_at=(NOW - timedelta(days=2)).isoformat(),
            )
        body = api_client.get("/api/monitor/task-health").json()
        task = next(t for t in body["tasks"] if t["task_id"] == "auto_scan")
        codes = [item["code"] for item in task["reasons"]]
        assert "consecutive_failures" in codes
        reason = next(item for item in task["reasons"] if item["code"] == "consecutive_failures")
        assert reason["message_key"] == "monitor_tasks.reason.consecutive_failures"
        assert reason["detail"]
        assert task["consecutive_failures"] == 3
        assert task["last_failure_reason_code"] == "timeout"
        assert task["last_failure_reason_key"] == "monitor_tasks.run_reason.timeout"
        assert task["reason_codes"] == codes

    def test_partial_count_exposed(self, api_client: TestClient, db: Database) -> None:
        counts = {"processed": 2, "succeeded": 1, "failed": 1}
        task_history.write_execution_record("auto_scan", "partial", counts=counts)
        tasks = api_client.get("/api/monitor/task-health").json()["tasks"]
        task = next(t for t in tasks if t["task_id"] == "auto_scan")
        assert task["partial_count"] == 1
        assert task["last_status"] == "partial"

    def test_requires_admin(self, db: Database) -> None:
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=user_cookies())
        assert client.get("/api/monitor/task-health").status_code == 403


# ── T-05：两个历史入口口径统一 ───────────────────────────


class TestHistoryCaliberUnity:
    """`/api/scheduler/history` 与 `/api/monitor/task-runs` 同源同口径。"""

    @staticmethod
    def _clients() -> tuple[TestClient, TestClient]:
        from docker.api.scheduler import router as scheduler_router

        monitor_app = FastAPI()
        monitor_app.include_router(monitor_router)
        scheduler_app = FastAPI()
        scheduler_app.include_router(scheduler_router)
        return (
            TestClient(monitor_app, cookies=admin_cookies()),
            TestClient(scheduler_app, cookies=admin_cookies()),
        )

    def test_same_run_same_result_and_reason(self, db: Database) -> None:
        task_history.write_execution_record(
            "auto_announce",
            "error",
            "401 Unauthorized",
            trigger="manual",
            reason_code="auth",
            summary="run failed: auth",
            counts={"processed": 2, "succeeded": 1, "failed": 1},
        )
        monitor, scheduler = self._clients()
        monitor_items = monitor.get("/api/monitor/task-runs", params={"task_id": "auto_announce"}).json()["items"]
        scheduler_items = scheduler.get("/api/scheduler/history", params={"task_name": "auto_announce"}).json()["items"]
        monitor_item, scheduler_item = monitor_items[0], scheduler_items[0]
        for key in ("task_id", "status", "result", "trigger", "reason_code", "reason_key", "summary", "counts"):
            assert scheduler_item[key] == monitor_item[key], key
        # 两页对同一 run 都显示归一 failed（而不是一页 error 一页 failed）
        assert scheduler_item["result"] == "failed"

    def test_same_ordering_with_id_tiebreak(self, db: Database) -> None:
        task_history.write_execution_record("auto_scan", "success")
        task_history.write_execution_record("auto_scan", "error", "boom")
        monitor, _ = self._clients()
        items = monitor.get("/api/monitor/task-runs", params={"task_id": "auto_scan"}).json()["items"]
        assert [item["result"] for item in items] == ["failed", "success"]
        assert items[0]["id"] > items[1]["id"]
