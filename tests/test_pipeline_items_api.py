# 模块：测试/管道逐条状态 API 脚本
"""逐条状态 API + 四个阶段写入点 + 批级 partial（颗粒度审计批次3 D-01/D-04/D-05/D-06）。

覆盖：
1. `GET /api/pipeline/{run_id}/items`：只读契约、404、状态校验 422、分页/分布；
2. 写入点：查询→下载→规范化→归档 各阶段把逐条状态落 `pipeline_items`；
3. 批级 `partial`：归档收尾按逐条汇总把 run 置 partial，并写 `item_summary`；
4. `GET /api/tasks` 的 `result` 字段（D-04 后端部分）。
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from jose import jwt
from starlette.requests import Request

from docker.auth import ADMIN_ROLE, COOKIE_NAME, SECRET
from pilotstd.core.db import Database
from pilotstd.download.models import ADOPTED_SKIP_MESSAGE, DownloadStatus, DownloadTask
from pilotstd.query.models import BatchQueryStats, QueryResult
from pilotstd.task.pipeline_store import PipelineRunStore


@pytest.fixture()
def db(tmp_path) -> Database:
    database = Database(str(tmp_path / "items.db"))
    try:
        yield database
    finally:
        database.close_all()


class FakeManager:
    """最小 manager 替身：只提供端点用到的属性/方法（pipeline_store 为真实存储）。"""

    def __init__(self, database: Database) -> None:
        self.db = database
        self.pipeline_store = PipelineRunStore(database)
        self.cfg = {}

    # ── 查询 ──
    def query_by_numbers(self, numbers, force_refresh=False):
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲", match_status="exact"),
            QueryResult(standard_number="GB/T 2-2020", standard_name="", match_status="none"),
            QueryResult(standard_number="GB/T 3-2020", standard_name="丙", is_adopted=True),
        ]
        return results, BatchQueryStats.from_results(results)

    # ── 下载 ──
    def download_by_numbers(self, numbers):
        tasks = [
            DownloadTask(standard_number="GB/T 1-2020", status=DownloadStatus.SUCCESS),
            DownloadTask(
                standard_number="GB/T 2-2020",
                status=DownloadStatus.FAILED,
                error_message="网络异常，将重试 (1/3): connection reset",
                reason_code="network",
            ),
        ]
        return tasks, SimpleNamespace(
            total=len(numbers), success=1, failed=1, skipped_adopted=1, skipped_exists=0
        )

    # ── 规范化 ──
    def normalize_files_stream(self, parsed_list):
        return [
            {"source": getattr(item, "source_path", ""), "normalized": f"norm-{index}.pdf"}
            for index, item in enumerate(parsed_list)
        ]

    # ── 归档（返回结构化逐条结果，模拟 organizer 新版契约）──
    def archive_standards(self, parsed_list, word_source_root=None, context=None):
        return {
            "moved": 1,
            "failed": 1,
            "skipped_exists": 0,
            "details": ["a.pdf -> /lib/GB/a.pdf"],
            "failed_items": [
                {
                    "standard_number": "GB/T 2-2020",
                    "standard_name": "乙",
                    "error_type": "unknown",
                    "error_message": "权限不足",
                    "number": "GB/T 2-2020",
                    "reason_code": "permission",
                    "reason": "权限不足",
                }
            ],
            "items": [
                {
                    "number": "GB/T 1-2020",
                    "name": "甲",
                    "from": "/inbox/a.pdf",
                    "to": "/lib/GB/a.pdf",
                    "outcome": "moved",
                    "status": "archived",
                    "reason_code": "",
                    "reason": "",
                    "duration_ms": 12,
                },
                {
                    "number": "GB/T 2-2020",
                    "name": "乙",
                    "from": "/inbox/b.pdf",
                    "to": "",
                    "outcome": "failed",
                    "status": "failed",
                    "reason_code": "permission",
                    "reason": "权限不足",
                    "duration_ms": 5,
                },
            ],
        }


def _req(path: str = "/api/pipeline/r1/items", method: str = "GET") -> Request:
    token = jwt.encode({"sub": "1", "role": ADMIN_ROLE}, SECRET, algorithm="HS256")
    return Request(
        {
            "type": "http",
            "method": method,
            "path": path,
            "headers": [(b"cookie", f"{COOKIE_NAME}={token}".encode())],
            "query_string": b"",
            "server": ("testserver", 80),
            "client": ("127.0.0.1", 1234),
            "scheme": "http",
        }
    )


# ── 一、GET items 契约 ──


def test_list_pipeline_items_404_for_unknown_run(db: Database) -> None:
    from docker.api.tasks import list_pipeline_items

    mgr = FakeManager(db)
    resp = list_pipeline_items(_req(), "no-such-run", status=None, limit=50, offset=0, mgr=mgr)
    assert resp.status_code == 404


def test_list_pipeline_items_rejects_unknown_status(db: Database) -> None:
    from docker.api.tasks import list_pipeline_items

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-status")
    resp = list_pipeline_items(_req(), run_id, status="bogus", limit=50, offset=0, mgr=mgr)
    assert resp.status_code == 422


def test_list_pipeline_items_contract_and_pagination(db: Database) -> None:
    from docker.api.tasks import list_pipeline_items

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-items")
    for index in range(5):
        mgr.pipeline_store.items.mark(run_id, f"GB/T 10{index}-2020", "archived")
    mgr.pipeline_store.items.mark(run_id, "GB/T 199-2020", "failed", reason_code="move_error")

    payload = list_pipeline_items(_req(), run_id, status=None, limit=2, offset=0, mgr=mgr)
    assert payload["run_id"] == run_id
    assert payload["total"] == 6
    assert payload["run_total"] == 6
    assert payload["limit"] == 2
    assert len(payload["items"]) == 2
    # 分布固定含全部状态键
    assert set(payload["by_status"]) >= {"pending", "archived", "failed"}
    assert payload["by_status"]["archived"] == 5

    filtered = list_pipeline_items(_req(), run_id, status="failed", limit=10, offset=0, mgr=mgr)
    assert filtered["total"] == 1
    assert filtered["items"][0]["standard_number"] == "GB/T 199-2020"
    assert filtered["by_status"]["archived"] == 5  # 分布不受过滤影响


def test_list_pipeline_items_degrades_without_item_store(db: Database) -> None:
    """旧 manager/测试替身无 items 子存储时返回空页而不是 500。"""
    from docker.api.tasks import list_pipeline_items

    mgr = SimpleNamespace(pipeline_store=SimpleNamespace(get=lambda run_id: {"run_id": run_id}))
    payload = list_pipeline_items(_req(), "r1", status=None, limit=50, offset=0, mgr=mgr)
    assert payload["items"] == []
    assert payload["run_total"] == 0


# ── 二、四阶段写入点 ──


def test_query_stage_writes_found_not_found_skipped(db: Database) -> None:
    from docker.api.query import query_standards

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-query")
    payload = query_standards(
        numbers=["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"],
        force_refresh=False,
        run_id=run_id,
        mgr=mgr,
    )
    assert payload["stats"]["found"] == 2
    items = mgr.pipeline_store.items.list_items(run_id)["items"]
    statuses = {item["standard_number"]: item["status"] for item in items}
    assert statuses["GB/T 1-2020"] == "found"
    assert statuses["GB/T 2-2020"] == "not_found"
    # 采标标准在下载阶段必然跳过 ⇒ 查询阶段直接落 skipped（不虚增成功数）
    assert statuses["GB/T 3-2020"] == "skipped"
    item3 = next(item for item in items if item["standard_number"] == "GB/T 3-2020")
    assert item3["reason_code"] == "adopted"


def test_download_stage_writes_per_item_reason(db: Database) -> None:
    from docker.api.download import download_standards

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-download")
    payload = download_standards(
        _req("/api/download", "POST"),
        numbers=["GB/T 1-2020", "GB/T 2-2020"],
        run_id=run_id,
        mgr=mgr,
    )
    assert payload["stats"]["failed"] == 1
    by_number = {
        item["standard_number"]: item for item in mgr.pipeline_store.items.list_items(run_id)["items"]
    }
    assert by_number["GB/T 1-2020"]["status"] == "downloaded"
    assert by_number["GB/T 2-2020"]["status"] == "failed"
    assert by_number["GB/T 2-2020"]["reason_code"] == "network"
    assert "connection reset" in by_number["GB/T 2-2020"]["reason"]
    # 阶段历史：先 downloading 再 failed（失败发生在下载阶段，可定位卡点）
    history = [entry["status"] for entry in by_number["GB/T 2-2020"]["stage_history"]]
    assert history == ["downloading", "failed"]


def test_normalize_stage_marks_items_and_parse_failure(db: Database) -> None:
    from fastapi import HTTPException

    from docker.api.normalize import normalize_files

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-normalize")
    payload = normalize_files(
        _req("/api/normalize", "POST"),
        items=[
            {"logical_code": "GB/T", "number": 1, "year": 2020, "source_path": "/inbox/a.pdf"},
            {"logical_code": "GB/T", "number": 2, "year": 2020, "source_path": "/inbox/b.pdf"},
        ],
        run_id=run_id,
        mgr=mgr,
    )
    assert len(payload["results"]) == 2
    items = {item["standard_number"]: item for item in mgr.pipeline_store.items.list_items(run_id)["items"]}
    assert items["GB/T 1-2020"]["status"] == "normalized"
    assert items["GB/T 2-2020"]["status"] == "normalized"

    # 单条校验失败：保留 HTTP 400 契约，但对应条目落 failed + parse_error（D-01）
    run_bad = mgr.pipeline_store.create("r-normalize-bad")
    with pytest.raises(HTTPException) as exc_info:
        normalize_files(
            _req("/api/normalize", "POST"),
            items=[{"logical_code": "", "number": 1, "year": 2020, "source_path": "/inbox/x.pdf"}],
            run_id=run_bad,
            mgr=mgr,
        )
    assert exc_info.value.status_code == 400
    bad_items = mgr.pipeline_store.items.list_items(run_bad)["items"]
    assert bad_items[0]["status"] == "failed"
    assert bad_items[0]["reason_code"] == "parse_error"


def test_archive_stage_structured_items_and_partial_run(db: Database) -> None:
    """D-05/D-06：归档逐条结果结构化落库；有成功有失败 ⇒ run 状态 partial。"""
    from docker.api.archive import archive_files

    mgr = FakeManager(db)
    run_id = mgr.pipeline_store.create("r-archive")
    payload = archive_files(
        _req("/api/archive", "POST"),
        items=[
            {"logical_code": "GB/T", "number": 1, "year": 2020, "source_path": ""},
            {"logical_code": "GB/T", "number": 2, "year": 2020, "source_path": ""},
        ],
        run_id=run_id,
        word_source_root="",
        mgr=mgr,
    )
    # 归档响应透出结构化逐条结果（D-06）
    assert len(payload["items"]) == 2
    assert {item["outcome"] for item in payload["items"]} == {"moved", "failed"}

    items = {item["standard_number"]: item for item in mgr.pipeline_store.items.list_items(run_id)["items"]}
    assert items["GB/T 1-2020"]["status"] == "archived"
    assert items["GB/T 2-2020"]["status"] == "failed"
    assert items["GB/T 2-2020"]["reason_code"] == "permission"

    run = mgr.pipeline_store.get(run_id)
    assert run["status"] == "partial"  # D-05
    step_results = json.loads(run["step_results"])
    assert step_results["archive"]["item_summary"]["failed"] == 1
    assert step_results["archive"]["item_summary"]["succeeded"] == 1
    assert step_results["archive"]["items_written"] == 2


# ── 三、D-04：任务列表 result 字段 ──


def test_list_tasks_parses_result_json(db: Database) -> None:
    from docker.api.tasks import list_tasks

    mgr = SimpleNamespace(
        task_queue=SimpleNamespace(
            get_all=lambda status_filter=None, limit=1000: [
                {
                    "task_id": "download:x",
                    "task_type": "download",
                    "status": "failed",
                    "created_at": "2026-11-30T00:00:00",
                    "error_log": "非国标标准",
                    "result_json": json.dumps(
                        {
                            "standard_number": "GB/T 1-2020",
                            "reason_code": "no_adapter",
                            "error_message": "非国标标准（代号=AQ/T），无下载适配器",
                            "retry_count": 2,
                        },
                        ensure_ascii=False,
                    ),
                }
            ]
        )
    )
    payload = list_tasks(_req("/api/tasks"), status=None, page=1, page_size=10, mgr=mgr)
    item = payload["items"][0]
    assert item["result"]["reason_code"] == "no_adapter"
    assert item["result"]["retry_count"] == 2
    assert item["error_log"] == "非国标标准"


def test_list_tasks_tolerates_broken_result_json() -> None:
    from docker.api.tasks import _result_of

    assert _result_of("") is None
    assert _result_of("{bad json") is None
    assert _result_of("[1,2,3]") is None  # 非对象同样降级
    assert _result_of('{"a": 1}') == {"a": 1}


# ── 四、采标跳过文案 ──


def test_adopted_skip_keeps_skipped_status(db: Database) -> None:
    """采标跳过写入 reason=adopted，不得被记为 failed（D-01 业务终态口径）。"""
    from docker.api.download import download_standards

    class AdoptedManager(FakeManager):
        def download_by_numbers(self, numbers):
            tasks = [
                DownloadTask(
                    standard_number="GB/T 9-2020",
                    status=DownloadStatus.SKIPPED,
                    error_message=ADOPTED_SKIP_MESSAGE,
                )
            ]
            return tasks, SimpleNamespace(
                total=1, success=0, failed=0, skipped_adopted=1, skipped_exists=0
            )

    mgr = AdoptedManager(db)
    run_id = mgr.pipeline_store.create("r-adopted")
    download_standards(_req("/api/download", "POST"), numbers=["GB/T 9-2020"], run_id=run_id, mgr=mgr)
    item = mgr.pipeline_store.items.list_items(run_id)["items"][0]
    assert item["status"] == "skipped"
    assert item["reason_code"] == "adopted"
