# 模块：测试/集成/查询输入容错
"""查询输入容错端到端链路（0.240.0，fix/query-input-classification）。

链路：用户原串 → `ScheduledService.query_by_numbers` → `parse_query_input` → 查询引擎条目 →
适配器检索 → 四分类结果/统计。只把「对外查询引擎」换成"真实 MockQueryAdapter 的同步代理"，
其余（输入解析、条目拼装、结果回填、统计）全部走生产实现。

生产真机用例：`TSG 气瓶安全技术规程 23-2021` 旧实现解析失败被静默丢弃，
用户只看到"查询失败：未找到匹配结果"。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

from pilotstd.manager.scheduled_service import ScheduledService
from pilotstd.query.adapters.mock import MockQueryAdapter
from pilotstd.query.models import (
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
    QueryResult,
)


class _AdapterBackedEngine:
    """查询引擎替身：把引擎条目**原样**交给真实适配器（路由/并发被替换，检索逻辑是真的）。"""

    def __init__(self) -> None:
        self.adapter = MockQueryAdapter()
        self.items: list[tuple[Any, ...]] = []

    def query_standards(self, items: list[tuple[Any, ...]], **kwargs: Any) -> list[QueryResult]:
        del kwargs  # 仅签名兼容
        self.items = list(items)
        return [
            self.adapter.query_with_strategy(
                item[0], item[1], item[2], item[3], item[4], num_prefix=item[5], num_suffix=item[6]
            )
            for item in items
        ]


def _service() -> tuple[ScheduledService, _AdapterBackedEngine]:
    engine = _AdapterBackedEngine()
    svc = ScheduledService(
        cfg=MagicMock(),
        scanner=MagicMock(),
        parser=MagicMock(),
        query_engine=engine,
        file_index=MagicMock(),
        quota_tracker=MagicMock(),
        download_engine=MagicMock(),
    )
    return svc, engine


class TestMixedInputEndToEnd:
    """名称+编号混输 → 成功查询（生产缺陷 1 的回归）。"""

    def test_name_and_number_mixed_hits(self) -> None:
        """`信息技术 测试标准规范 GB/T 12345-2024` → 引擎收到 GB/T 12345-2024 并命中 Mock 数据。"""
        svc, engine = _service()

        results, stats = svc.query_by_numbers(["信息技术 测试标准规范 GB/T 12345-2024"])

        assert engine.items == [("GB/T", 12345, 2024, "", None, "", "")], engine.items
        assert len(results) == 1
        assert results[0].is_found()
        assert results[0].standard_number == "GB/T 12345-2024"
        assert results[0].resolved_kind() == RESULT_KIND_MATCHED
        # 0.246.0：命中行也必须带输入元数据（生产 v0.245 此处为空串）
        assert results[0].raw_input == "信息技术 测试标准规范 GB/T 12345-2024"
        assert results[0].input_kind == "mixed_with_name"
        assert isinstance(stats, BatchQueryStats)
        assert stats.found == 1 and stats.total == 1

    def test_production_case_is_not_silently_dropped(self) -> None:
        """`TSG 气瓶安全技术规程 23-2021`：不再静默丢弃，而是以未收录（非失败）返回。"""
        svc, engine = _service()

        results, stats = svc.query_by_numbers(["TSG 气瓶安全技术规程 23-2021"])

        assert engine.items == [("TSG", 23, 2021, "", None, "", "")], engine.items
        assert len(results) == 1, "每条输入都必须有对应结果（旧实现会静默少一条）"
        assert results[0].resolved_kind() == RESULT_KIND_NOT_FOUND
        # 0.246.0：未收录行同样回填原文与输入形态（生产缺陷：matched/not_found 行为空）
        assert results[0].raw_input == "TSG 气瓶安全技术规程 23-2021"
        assert results[0].input_kind == "mixed_with_name"
        assert stats.not_found == 1 and stats.failed == 0

    def test_all_result_kinds_carry_input_meta(self) -> None:
        """matched/not_found/unrecognized/site_failed 四类结果行都带 input_kind/raw_input。"""
        svc, _engine = _service()
        raw = ["GB/T 12345-2024", "GB/T 99999-2020", "气瓶安全技术规程"]

        results, _stats = svc.query_by_numbers(raw)

        kinds = [r.resolved_kind() for r in results]
        assert kinds == [RESULT_KIND_MATCHED, RESULT_KIND_NOT_FOUND, RESULT_KIND_UNRECOGNIZED]
        assert [r.raw_input for r in results] == raw, "raw_input 必须是用户原始输入"
        assert [r.input_kind for r in results] == ["number", "number", "name_only"]
        # 未识别行给名称搜索引导 + 聚合页深链（Q-07）
        assert results[2].guidance
        assert results[2].guidance_url.startswith("/aggregate?q=")
        # 命中/未收录行不是未识别，不应带名称搜索引导
        assert results[0].guidance == "" and results[1].guidance == ""

    def test_unrecognized_keeps_order_and_kind(self) -> None:
        """混合输入：可解析项走查询，纯名称/空号按原顺序回填 unrecognized。"""
        svc, engine = _service()

        results, stats = svc.query_by_numbers(
            ["GB/T 12345-2024", "气瓶安全技术规程", "GB/T 99999-2020"]
        )

        assert engine.items == [("GB/T", 12345, 2024, "", None, "", ""), ("GB/T", 99999, 2020, "", None, "", "")]
        assert [r.resolved_kind() for r in results] == [
            RESULT_KIND_MATCHED,
            RESULT_KIND_UNRECOGNIZED,
            RESULT_KIND_NOT_FOUND,
        ]
        assert results[1].raw_input == "气瓶安全技术规程"
        assert results[1].input_kind == "name_only"
        assert (stats.total, stats.found, stats.unrecognized, stats.not_found) == (3, 1, 1, 1)
