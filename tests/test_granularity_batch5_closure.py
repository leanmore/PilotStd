"""颗粒度收口：跨模块回归断言（C-04，2026-12-01，v0.245.0）。

目的：31 条缺陷分散在输入层/查询模型/通知构建/逐条状态/聚合 API，单模块单测各自为政。
本文件每条断言**至少贯穿两层**，作为"清零验收"的最小防线：

1. 输入形态矩阵：`core.query_input` × `scan.parser`（Q-09）；
2. 四分类统计：`core.query_input` × `query.models.BatchQueryStats`（Q-03/Q-10）；
3. 通知 body 契约 × 失败级别：构建出口 `manager._build_message` + `renderer_base.ensure_body`（N-02/N-03）；
4. 逐条状态/批级 partial：`task.item_status` × `task.pipeline_items.PipelineItemStore`（D-05）；
5. 管道批级 partial + 失败原因：`docker/api/_pipeline` × 逐条存储 × 失败分类（D-01/D-05；
   0.244 任务历史扩展复用同一 `batch_status`/reason 语义，证据见 `tests/test_task_history_partial.py`）；
6. 聚合 item 能力字段：聚合 API 内联字段 × `download.capability_service`（C-03）。

对应矩阵：`docs/plans/2026-12-01-granularity-acceptance-matrix.md` §五/§七。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.core.query_input import (
    KIND_MIXED,
    KIND_NAME_ONLY,
    KIND_NUMBER,
    KIND_UNRECOGNIZED,
    parse_query_input,
)
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.query.models import (
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
    QueryResult,
)
from pilotstd.scan.parser import StandardParser
from pilotstd.task.item_status import (
    STATUS_DOWNLOADED,
    STATUS_FAILED,
    batch_status,
    classify_archive_exception,
    legacy_error_type,
)

# ── 1. 输入形态矩阵（输入层 × 扫描解析器）──


@pytest.mark.parametrize(
    ("raw", "kind"),
    [
        ("GB/T 1234-2020", KIND_NUMBER),
        ("TSG 23—2021", KIND_NUMBER),
        ("TSG 气瓶安全技术规程 23-2021", KIND_MIXED),
        ("气瓶安全技术规程", KIND_NAME_ONLY),
        ("!!!", KIND_UNRECOGNIZED),
    ],
)
def test_input_shape_matrix_across_layers(raw: str, kind: str) -> None:
    """同一输入在「查询输入层」与「扫描解析器」上口径一致（形态矩阵回归锚点）。"""
    parsed = parse_query_input(raw)
    assert parsed.kind == kind
    if kind not in (KIND_NUMBER, KIND_MIXED):
        return
    assert parsed.parsed and parsed.parsed.get("code")
    # 扫描解析器对同一规范号的结构化结果必须同源（代号/编号/年份）
    info = StandardParser(build_code_mapping()).parse(f"{parsed.normalized}.pdf")
    assert info is not None
    assert info.logical_code.replace(" ", "") == str(parsed.parsed["raw_code"]).replace(" ", "")
    assert info.number == parsed.parsed["number"]
    assert info.year == parsed.parsed["year"]


# ── 2. 四分类统计（输入层 × 查询模型）──


def test_four_classification_total_equals_sum_of_parts() -> None:
    """输入行 → 逐条 `result_kind` → `BatchQueryStats`：total 恒等于四类之和。"""
    results: list[QueryResult] = []
    for raw in ("GB/T 1.1-2020", "压力容器", "!!! ???", "TSG 气瓶安全技术规程 23-2021"):
        query_input = parse_query_input(raw)
        if query_input.kind in (KIND_NUMBER, KIND_MIXED):
            results.append(QueryResult(standard_number=query_input.normalized, standard_name="测试标准"))
        else:
            results.append(
                QueryResult(
                    standard_number=raw,
                    result_kind=RESULT_KIND_UNRECOGNIZED,
                    input_kind=query_input.kind,
                    raw_input=raw,
                )
            )
    results.append(QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"))
    results.append(QueryResult(standard_number="GB/T 3-2020", error_message="网络错误"))

    stats = BatchQueryStats.from_results(results)
    assert stats.total == len(results)
    assert stats.total == stats.found + stats.not_found + stats.unrecognized + stats.failed
    assert stats.unrecognized == 2  # 纯名称（name_only）+ 噪声串：均按"未识别/引导"归类
    assert stats.not_found == 1
    assert stats.failed == 1
    assert stats.errors == stats.failed  # 兼容旧字段同口径


# ── 3. 通知 body 契约 × 失败级别（构建出口 × renderer 契约）──


def test_body_contract_and_failure_level() -> None:
    """批次查询汇总有失败：级别升 warning，body 非空且不含标题/级别前缀。"""
    from pilotstd.core.notification.manager import NotificationManager
    from tests.test_notification_stage2b_enable_grey import ALL_EVENT_PAYLOADS

    manager = NotificationManager.__new__(NotificationManager)
    manager._cfg = {}
    manager._init_event_builders()
    payload = dict(ALL_EVENT_PAYLOADS.get("batch_query_summary") or {"total": 1})
    payload.update(
        {
            "found": 3,
            "not_found": 2,
            "failed": 2,
            "failed_items": [
                {
                    "standard_number": "GB/T 1-2020",
                    "standard_name": "测试标准",
                    "error_type": "network",
                    "error_message": "网络错误",
                }
            ],
        }
    )
    message = manager._build_message("batch_query_summary", payload)

    assert message.level == "error"  # N-02 口径：有站点失败 ⇒ error（未收录/未识别才 warning）
    body = str(message.body or "")
    assert body.strip(), "body 不得为空（日志/仅正文渠道会只剩标题）"
    first_line = body.lstrip().splitlines()[0].strip()
    assert first_line != str(message.title or "").strip(), "body 首行不得是标题"
    assert not first_line.startswith(("⚠️", "✅", "❌")), "body 不得以级别前缀开头"


# ── 4. 逐条状态 / 批级 partial（状态机 × 落库存储）──


def test_item_status_partial_through_store(tmp_path) -> None:
    """逐条状态落库后汇总：有成功且有失败 ⇒ partial（状态机与存储同一口径）。"""
    from pilotstd.core.db import Database
    from pilotstd.task.pipeline_items import PipelineItemStore

    db = Database(str(tmp_path / "closure_items.db"))
    try:
        store = PipelineItemStore(db)
        store.mark("run-closure", "GB/T 1-2020", "found")
        store.mark("run-closure", "GB/T 1-2020", STATUS_DOWNLOADED)
        store.mark("run-closure", "GB/T 2-2020", STATUS_FAILED, reason_code="timeout")
        summary = store.summary("run-closure")
        assert summary["by_status"][STATUS_FAILED] == 1
        assert summary["batch_status"] == "partial"
        assert batch_status(summary["by_status"]) == "partial"
        # 失败分类与通知 4 列映射同口径（D-01）
        assert classify_archive_exception(TimeoutError("归档超时")) == "timeout"
        assert legacy_error_type("timeout") == "timeout"
    finally:
        db.close_all()


# ── 5. 管道批级 partial + 失败原因（API 收尾 helper × 逐条存储）──


def test_pipeline_batch_partial_and_reason_through_api_helper(tmp_path) -> None:
    """归档收尾按逐条汇总写 run 终态：有成功有失败 ⇒ partial，并带 item_summary 明细。"""
    from docker.api._pipeline import safe_update_batch_status
    from pilotstd.core.db import Database
    from pilotstd.task.pipeline_items import PipelineItemStore

    db = Database(str(tmp_path / "closure_pipeline.db"))
    try:
        items = PipelineItemStore(db)
        items.mark("run-closure-p", "GB/T 1-2020", STATUS_DOWNLOADED)
        items.mark("run-closure-p", "GB/T 2-2020", STATUS_FAILED, reason_code="file_missing")

        class _RunStore:
            def __init__(self) -> None:
                self.items = items
                self.calls: list[tuple[str, dict]] = []

            def update_step(self, run_id, step, status, percent, **kwargs) -> None:
                self.calls.append((status, kwargs))

        store = _RunStore()
        outcome = safe_update_batch_status(SimpleNamespace(pipeline_store=store), "run-closure-p", "archive", 100)
        assert outcome == "partial"
        assert store.calls[0][0] == "partial"
        item_summary = store.calls[0][1]["step_results"]["item_summary"]
        assert item_summary["failed"] == 1 and item_summary["succeeded"] == 1
        # 失败原因保留细分类（0.244 任务历史扩展复用同一 reason 语义）
        rows = db.fetchall(
            "SELECT reason_code FROM pipeline_items WHERE run_id=? AND status='failed'",
            ("run-closure-p",),
        )
        assert rows[0]["reason_code"] == "file_missing"
    finally:
        db.close_all()


# ── 6. 聚合 item 能力字段（聚合 API × 下载能力服务）──


def test_aggregate_item_capability_matches_capability_service() -> None:
    """聚合响应内联的三字段与 `/api/download/capabilities` 同源（一致率 100% 的回归锚点）。"""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from docker.api import query_aggregate
    from pilotstd.download.capability_service import resolve

    class _Adapter:
        site_name = "fake_site"

        def _search_candidates(self, term: str) -> list[QueryResult]:
            return [QueryResult(standard_number="GB/T 1.1-2020", standard_name="导则", status="现行")]

    class _Engine:
        def get_all_sites(self) -> list[str]:
            return ["fake_site"]

        def get_adapter(self, site: str):
            return _Adapter() if site == "fake_site" else None

    class _Cfg:
        def get(self, key: str, default: object = None) -> object:
            return True if key == "query.aggregate.enabled" else default

    app = FastAPI()
    app.include_router(query_aggregate.router)
    manager = SimpleNamespace(query_engine=_Engine(), cfg=_Cfg(), db=None)
    app.dependency_overrides[query_aggregate.get_manager_dep] = lambda: manager
    payload = TestClient(app).get(
        "/api/query/aggregate", params={"query": "压力容器", "max_sites": 1}
    ).json()
    item = payload["items"][0]
    expected = resolve(item["standard_number"], item["sources"][0], db=None)
    assert item["downloadable"] is expected.downloadable
    assert item["download_type"] == expected.download_type
    assert item["requires_hcno"] is expected.requires_hcno
