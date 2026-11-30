# 模块：测试/单元/管理器/门面/查询收尾通知分类
"""`_finalize_query` 四分类通知路由（0.240.0，fix/query-input-classification）。

锁定生产缺陷的修复语义：
- **只有 site_failed 发 `query_failed`(error)**——未收录（适配器「未找到匹配结果」）
  与未识别（用户输入问题）不再冒充"标准查询失败"；
- 未收录进 `batch_query_summary` 明细；未识别汇总为一条引导（全未识别 → `query_empty` 引导形态）；
- 成功批次不发 error、不误发 warning。
"""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from pilotstd.manager.facade._query_subsystem import QuerySubsystem
from pilotstd.query.models import RESULT_KIND_UNRECOGNIZED, BatchQueryStats, QueryResult


@pytest.fixture
def core() -> MagicMock:
    """最小 ManagerCore 替身：只保留 `_finalize_query` 走到的协作者。"""
    c = MagicMock()
    c.notification_mgr = MagicMock()
    c.classifier = MagicMock()
    c.pending_svc = MagicMock()
    c.parsed_results = []
    c.queried_items = []
    c.query_results = []
    c.download_list = []
    c.expire_list = []
    c.pending_list = []
    return c


@pytest.fixture
def qs(core: MagicMock) -> QuerySubsystem:
    return QuerySubsystem(core)


def _events(core: MagicMock) -> list[str]:
    return [call.args[0] for call in core.notification_mgr.send_event.call_args_list]


def _payload(core: MagicMock, event: str) -> dict[str, Any]:
    return next(
        call.args[1] for call in core.notification_mgr.send_event.call_args_list if call.args[0] == event
    )


def _items(count: int) -> list[MagicMock]:
    return [MagicMock(logical_code="GB") for _ in range(count)]


class TestSiteFailedOnlyFiresQueryFailed:
    """未收录/未识别不得进 `query_failed`；站点失败才进。"""

    def test_not_found_does_not_fire_query_failed(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲"),
            QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"),
        ]
        _results, stats = qs._finalize_query(_items(2), results)
        assert stats.found == 1 and stats.not_found == 1
        assert "query_failed" not in _events(core)
        assert "batch_query_summary" in _events(core)
        payload = _payload(core, "batch_query_summary")
        assert payload["not_found"] == 1
        assert payload["not_found_items"] == ["GB/T 2-2020"]

    def test_site_failed_fires_query_failed(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲"),
            QueryResult(standard_number="GB/T 2-2020", error_message="网络错误"),
        ]
        _results, stats = qs._finalize_query(_items(2), results)
        assert stats.failed == 1
        assert "query_failed" in _events(core)
        payload = _payload(core, "query_failed")
        assert payload["standard_number"] == "GB/T 2-2020"
        assert payload["error"] == "网络错误"
        assert _payload(core, "batch_query_summary")["failed"] == 1

    def test_all_matched_only_info_summary(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲"),
            QueryResult(standard_number="GB/T 2-2020", standard_name="乙"),
        ]
        _results, stats = qs._finalize_query(_items(2), results)
        assert (stats.found, stats.not_found, stats.unrecognized, stats.failed) == (2, 0, 0, 0)
        assert "query_failed" not in _events(core)
        payload = _payload(core, "batch_query_summary")
        assert payload["failed"] == 0

        # 同一载荷交给生产构建器：级别必须是 info（成功批次不误报 warning/error）
        from pilotstd.core.notification._builders_batch import _build_batch_query_summary_message

        assert _build_batch_query_summary_message(payload).level == "info"


class TestUnrecognized:
    """未识别输入：一条引导通知 + 不参与分类路由。"""

    def test_unrecognized_in_batch_is_listed_not_error(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲"),
            QueryResult(
                standard_number="TSG 气瓶安全技术规程 23-2021",
                raw_input="TSG 气瓶安全技术规程 23-2021",
                input_kind="mixed_with_name",
                result_kind=RESULT_KIND_UNRECOGNIZED,
            ),
        ]
        _results, stats = qs._finalize_query(_items(2), results)
        assert stats.unrecognized == 1
        assert "query_failed" not in _events(core)
        payload = _payload(core, "batch_query_summary")
        assert payload["unrecognized_items"] == ["TSG 气瓶安全技术规程 23-2021"]
        # 未识别结果不参与分类路由（避免把用户原文当实体）
        classify_args = core.classifier.classify.call_args.args
        assert len(classify_args[0]) == 1, classify_args

    def test_all_unrecognized_sends_single_guidance(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [
            QueryResult(
                standard_number="气瓶安全技术规程",
                raw_input="气瓶安全技术规程",
                input_kind="name_only",
                result_kind=RESULT_KIND_UNRECOGNIZED,
            ),
            QueryResult(
                standard_number="压力容器规程",
                raw_input="压力容器规程",
                input_kind="name_only",
                result_kind=RESULT_KIND_UNRECOGNIZED,
            ),
        ]
        _results, stats = qs._finalize_query(_items(2), results)
        assert stats.unrecognized == 2
        assert "query_failed" not in _events(core)
        assert "batch_query_summary" not in _events(core)
        assert _events(core) == ["query_empty"], "全部未识别 ⇒ 只发一条引导通知"
        payload = _payload(core, "query_empty")
        assert payload["unrecognized_total"] == 2
        assert payload["name_only"] is True


class TestEmptyAndStats:
    """全未命中仍走 query_empty；stats 四分类与旧字段兼容。"""

    def test_all_not_found_keeps_query_empty(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [QueryResult(standard_number="GB/T 1-2020", error_message="未找到匹配结果")]
        _results, stats = qs._finalize_query(_items(1), results)
        assert stats.not_found == 1 and stats.failed == 0
        assert "query_failed" not in _events(core)
        assert _events(core) == ["query_empty"]
        assert _payload(core, "query_empty")["standards"] == ["GB/T 1-2020"]

    def test_stats_errors_alias_failed(self, qs: QuerySubsystem, core: MagicMock) -> None:
        results = [QueryResult(standard_number="GB/T 1-2020", error_message="网络错误")]
        _results, stats = qs._finalize_query(_items(1), results)
        assert isinstance(stats, BatchQueryStats)
        assert stats.errors == stats.failed == 1
