# tests/test_pipeline_run_metrics.py
"""颗粒度审计批次4 T-02：管道链路指标（阶段耗时/计数/终态）与只读 API。

覆盖的用户可见行为：
- 一次自动批处理（扫描→查询→下载→归档）在 `pipeline_runs` 可见 5 阶段记录，
  每阶段有起止时间与非空耗时；
- run 终态区分 success/partial/failed/stopped；有失败阶段时能定位到阶段；
- Web 管道（四个端点逐阶段 update_step）无需改调用点即可获得阶段指标；
- `GET /api/monitor/pipeline-runs` 与 `/pipeline-runs/{run_id}` 为只读 admin 接口；
- 历史行没有阶段指标时返回空 stages 与 outcome=unknown（不伪造历史）。
"""

from __future__ import annotations

import tempfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.monitor import router as monitor_router
from docker.manager import get_manager_dep
from pilotstd.core.db import Database
from pilotstd.manager.facade._auto import AutoPipeline
from pilotstd.task.pipeline_store import PipelineRunStore
from tests._auth_helpers import admin_cookies, user_cookies

# ── 夹具：真实迁移链建库 + 假 facade 部件 ──────────────────


@pytest.fixture(scope="module")
def metrics_db():
    tmpdir = tempfile.mkdtemp(prefix="pipeline_metrics_")
    db = Database(tmpdir + "/metrics.db")
    yield db
    db.close()


@pytest.fixture()
def store(metrics_db: Database):
    metrics_db.execute("DELETE FROM pipeline_runs")
    return PipelineRunStore(metrics_db)


class _QueryStats:
    """查询阶段统计替身。"""

    def __init__(self, total: int, found: int, downloadable: int, not_found: int):
        self.total = total
        self.found = found
        self.downloadable = downloadable
        self.not_found = not_found


class _DownloadStats:
    """下载阶段统计替身。"""

    def __init__(self, success: int, failed: int, skipped_exists: int = 0):
        self.success = success
        self.failed = failed
        self.skipped_exists = skipped_exists


class _FakeCore:
    """facade 核心替身：只提供自动管道用到的字段。"""

    def __init__(self, store: PipelineRunStore):
        self.pipeline_store = store
        self.cfg = {"storage.mirror_skipped_dirs": False, "storage.mirror_fallback": False}
        self.notification_mgr = None
        self.download_list = [1]
        self.last_skipped_dirs = []


class _FakeScan:
    def __init__(self, items, exc: Exception | None = None):
        self._items = items
        self._exc = exc

    def _run(self):
        if self._exc is not None:
            raise self._exc
        return list(self._items)

    def scan_directory(self, root_path: str):
        return self._run()

    def scan_directory_stream(self, root_path: str, on_progress=None, on_batch=None):
        return self._run()


class _FakeQuery:
    def __init__(self, found: int = 4):
        self._found = found

    def query(self, parsed, progress_callback=None, result_callback=None):
        return [], _QueryStats(total=len(parsed), found=self._found, downloadable=self._found, not_found=0)


class _FakeDownload:
    def __init__(self, success: int = 4, failed: int = 0):
        self._success = success
        self._failed = failed
        self._stats = _DownloadStats(success=success, failed=failed)

    def download(self):
        return [], self._stats

    def download_stream(self, on_progress=None, on_result=None):
        return [], self._stats


class _FakeOrganize:
    def __init__(self, moved: int = 4, failed: int = 0):
        self._moved = moved
        self._failed = failed

    def archive_standards(self, parsed, on_result=None, word_source_root: str = ""):
        return {
            "moved": self._moved,
            "failed": self._failed,
            "skipped_exists": 0,
            "conflict_pending": 0,
            "skipped_source": 0,
            "dedup_skipped": 0,
        }


def _auto_pipeline(store: PipelineRunStore, *, items=None, scan_exc=None, moved=4, failed=0):
    """构造一个自动管道（真实 AutoPipeline + 假阶段部件）。"""
    core = _FakeCore(store)
    return AutoPipeline(
        core,
        _FakeScan(items if items is not None else [object()] * 5, exc=scan_exc),
        _FakeQuery(found=4),
        _FakeDownload(success=4, failed=failed),
        _FakeOrganize(moved=moved, failed=failed),
    )


def _run_row(store: PipelineRunStore) -> dict:
    rows = store.list_runs(limit=1)["items"]
    assert rows, "自动管道应创建 pipeline_runs 记录"
    return store.get(rows[0]["run_id"])


# ── 自动管道链路指标 ─────────────────────────────────────


class TestAutoPipelineMetrics:
    """自动管道（此前完全不写 pipeline_runs）的链路可观测性。"""

    def test_creates_run_with_stage_metrics(self, store: PipelineRunStore) -> None:
        pipeline = _auto_pipeline(store)
        report = pipeline.auto_run("/inbox")
        assert report["scan"] == 5

        row = _run_row(store)
        import json

        metrics = json.loads(row["stage_metrics"])
        assert set(metrics) == {"scan", "query", "download", "archive"}
        for step in ("scan", "query", "download", "archive"):
            stage = metrics[step]
            assert stage["status"] == "completed"
            assert stage["started_at"]
            assert stage["finished_at"]
            assert stage["duration_ms"] is not None
        assert metrics["scan"]["counts"]["total"] == 5
        assert row["outcome"] == "success"
        assert row["trigger"] == "auto"
        assert row["finished_at"]

    def test_partial_outcome_when_some_archive_failed(self, store: PipelineRunStore) -> None:
        pipeline = _auto_pipeline(store, moved=3, failed=2)
        pipeline.auto_run("/inbox")
        row = _run_row(store)
        assert row["outcome"] == "partial"
        import json

        archive = json.loads(row["stage_metrics"])["archive"]
        assert archive["counts"]["moved"] == 3
        assert archive["counts"]["failed"] == 2

    def test_failed_outcome_and_error_summary(self, store: PipelineRunStore) -> None:
        pipeline = _auto_pipeline(store, scan_exc=TimeoutError("connect timeout"))
        with pytest.raises(TimeoutError):
            pipeline.auto_run("/inbox")
        row = _run_row(store)
        assert row["outcome"] == "failed"
        assert "timeout" in row["error_message"].lower()
        assert row["finished_at"]

    def test_stream_pipeline_creates_run(self, store: PipelineRunStore) -> None:
        pipeline = _auto_pipeline(store)
        report = pipeline.auto_run_stream("/inbox")
        assert report["scan"] == 5
        assert _run_row(store)["outcome"] == "success"


# ── Web 管道逐阶段 update_step ───────────────────────────


class TestWebPipelineMetrics:
    """四个 Web 端点不改调用签名即获得阶段耗时/计数。"""

    def test_update_step_records_duration_and_counts(self, store: PipelineRunStore) -> None:
        run_id = store.create()
        store.update_step(run_id, "scan", "running", 20, step_results={"count": 3})
        store.update_step(run_id, "scan", "completed", 20, step_results={"total": 3})
        import json

        metrics = json.loads(store.get(run_id)["stage_metrics"])
        assert metrics["scan"]["started_at"]
        assert metrics["scan"]["duration_ms"] is not None
        assert metrics["scan"]["counts"]["count"] == 3
        assert metrics["scan"]["counts"]["total"] == 3

    def test_archive_completion_derives_outcome(self, store: PipelineRunStore) -> None:
        run_id = store.create()
        results = {"count": 2, "results": {"moved": 1, "failed": 1}}
        store.update_step(run_id, "archive", "completed", 100, step_results=results)
        row = store.get(run_id)
        assert row["outcome"] == "partial"
        assert row["finished_at"]

    def test_failed_stage_marks_run_failed(self, store: PipelineRunStore) -> None:
        run_id = store.create()
        store.update_step(run_id, "query", "failed", 20, error="boom")
        row = store.get(run_id)
        assert row["outcome"] == "failed"
        assert "boom" in row["error_message"]

    def test_stop_flow_marks_outcome_stopped(self, store: PipelineRunStore) -> None:
        run_id = store.create()
        assert store.request_stop(run_id) is True
        assert store.finish_stop(run_id) is True
        row = store.get(run_id)
        assert row["outcome"] == "stopped"
        assert row["status"] == "stopped"

    def test_mark_interrupted_sets_outcome(self, store: PipelineRunStore) -> None:
        run_id = store.create()
        assert store.mark_interrupted() >= 1
        assert store.get(run_id)["outcome"] == "interrupted"

    def test_legacy_row_stage_metrics_unknown(self, store: PipelineRunStore, metrics_db: Database) -> None:
        """历史行（无阶段指标）返回空 stages / outcome=unknown，不伪造。"""
        metrics_db.execute(
            "INSERT INTO pipeline_runs (run_id, current_step, status, progress, step_results, error_message,"
            " created_at, updated_at, stage_metrics, outcome, finished_at, trigger)"
            " VALUES ('legacy-run', 'scan', 'completed', 20, '{}', '', '2026-11-01 00:00:00',"
            " '2026-11-01 00:00:00', '{}', '', NULL, '')"
        )
        row = store.get("legacy-run")
        assert row["outcome"] == ""
        assert row["stage_metrics"] == "{}"


# ── 只读 API ─────────────────────────────────────────────


class _FakeManager:
    """只提供 `pipeline_store` 的管理器替身（监控只读端点用）。"""

    def __init__(self, store: PipelineRunStore):
        self.pipeline_store = store


@pytest.fixture()
def api_client(store: PipelineRunStore):
    app = FastAPI()
    app.include_router(monitor_router)
    app.dependency_overrides[get_manager_dep] = lambda: _FakeManager(store)
    return TestClient(app, cookies=admin_cookies())


class TestPipelineRunsApi:
    """GET /api/monitor/pipeline-runs[/{run_id}]。"""

    def test_list_returns_stage_summary(self, api_client: TestClient, store: PipelineRunStore) -> None:
        _auto_pipeline(store).auto_run("/inbox")
        r = api_client.get("/api/monitor/pipeline-runs", params={"limit": 5})
        assert r.status_code == 200
        body = r.json()
        assert body["total"] == 1
        item = body["items"][0]
        assert item["outcome"] == "success"
        assert item["trigger"] == "auto"
        assert [stage["step"] for stage in item["stages"]] == ["scan", "query", "download", "archive"]
        assert item["duration_ms"] is not None
        assert item["stages"][0]["duration_ms"] is not None

    def test_detail_returns_stage_results(self, api_client: TestClient, store: PipelineRunStore) -> None:
        _auto_pipeline(store).auto_run("/inbox")
        run_id = _run_row(store)["run_id"]
        r = api_client.get(f"/api/monitor/pipeline-runs/{run_id}")
        assert r.status_code == 200
        body = r.json()
        assert body["run_id"] == run_id
        assert body["step_results"]["scan"]["total"] == 5

    def test_list_consumes_pipeline_items_summary(
        self, api_client: TestClient, store: PipelineRunStore
    ) -> None:
        """链路视图复用主线 v80 `pipeline_items` 汇总（不重复建表）。

        主线 0.243 已把逐条状态写进 `pipeline_items` 子表；监控链路视图的
        `items_summary` 与阶段 `items` 计数都取自该表，故这里直接调
        `store.items.mark()` 造数据即可验证接线（不依赖主线的归档实现）。
        """
        run_id = store.create(trigger="web")
        store.items.mark(run_id, "GB/T 1000", "archived")
        store.items.mark(run_id, "GB/T 2000", "failed", reason_code="move_error")
        store.update_step(run_id, "archive", "completed", 100, step_results={"moved": 1, "failed": 1})

        r = api_client.get("/api/monitor/pipeline-runs", params={"limit": 5})
        assert r.status_code == 200
        item = r.json()["items"][0]
        assert item["items_summary"]["total"] == 2
        assert item["items_summary"]["failed"] == 1
        # by_status 经主线 item_status.item_stage() 折算成阶段逐条计数：
        # archived → archive；failed → other（不塞进归档阶段，避免误读成"失败也归档了"）
        archive_stage = next(stage for stage in item["stages"] if stage["step"] == "archive")
        assert archive_stage["items"] == 1
        assert archive_stage["counts"] == {"moved": 1, "failed": 1}

    def test_detail_missing_run_is_404(self, api_client: TestClient) -> None:
        assert api_client.get("/api/monitor/pipeline-runs/nope").status_code == 404

    def test_requires_admin(self, store: PipelineRunStore) -> None:
        app = FastAPI()
        app.include_router(monitor_router)
        client = TestClient(app, cookies=user_cookies())
        assert client.get("/api/monitor/pipeline-runs").status_code == 403

    def test_limit_validation(self, api_client: TestClient) -> None:
        assert api_client.get("/api/monitor/pipeline-runs", params={"limit": 0}).status_code == 422
        assert api_client.get("/api/monitor/pipeline-runs", params={"limit": 101}).status_code == 422
