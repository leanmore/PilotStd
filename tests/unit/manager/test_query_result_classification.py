# 模块：测试/单元/管理器/查询结果四分类
"""`QueryResult.resolved_kind` / `BatchQueryStats.from_results` 四分类口径（0.240.0）。

生产真机背景：旧 `_finalize_query` 把任何 `error_message` 一律当失败发 `query_failed`(error)，
「站点未收录」与「输入无法识别」都被报成「标准查询失败」。本文件锁定：
- 显式 `result_kind` 优先；旧构造按 `error_message` 关键字推断（未找到→not_found，其余→site_failed）；
- 引擎兜底结果显式标注（`_step_not_found`→not_found、`_step_quota_exhausted`→site_failed）；
- `BatchQueryStats.from_results` 是唯一统计来源：total = found + not_found + unrecognized + failed。
"""

from __future__ import annotations

from pilotstd.query.engine._single import SingleQueryHandler
from pilotstd.query.models import (
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    RESULT_KIND_UNRECOGNIZED,
    RESULT_KINDS,
    BatchQueryStats,
    QueryResult,
)


class TestResolvedKind:
    """单条结果分类。"""

    def test_matched(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020", standard_name="标准化工作导则")
        assert result.resolved_kind() == RESULT_KIND_MATCHED

    def test_not_found_from_adapter_message(self) -> None:
        """适配器「未找到匹配结果」是未收录，不是站点故障。"""
        result = QueryResult(standard_number="GB/T 1-2020", error_message="未找到匹配结果")
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_not_found_from_engine_message(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020", error_message="所有来源均未找到该标准")
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_not_found_from_chain_exhausted(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020", error_message="查询未完成（无结果）")
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_empty_error_without_name_is_not_found(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020")
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_site_failed_from_network_message(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020", error_message="网络错误")
        assert result.resolved_kind() == RESULT_KIND_SITE_FAILED

    def test_site_failed_from_unreachable_message(self) -> None:
        """集成测试既有夹具「外部站点不可达」必须仍归站点失败（继续发 query_failed）。"""
        result = QueryResult(standard_number="GB/T 1-2020", error_message="外部站点不可达")
        assert result.resolved_kind() == RESULT_KIND_SITE_FAILED

    def test_site_failed_from_quota_message(self) -> None:
        result = QueryResult(standard_number="GB/T 1-2020", error_message="所有站点今日配额已用尽，请明日再试")
        assert result.resolved_kind() == RESULT_KIND_SITE_FAILED

    def test_explicit_kind_wins(self) -> None:
        result = QueryResult(
            standard_number="TSG 气瓶安全技术规程 23-2021",
            result_kind=RESULT_KIND_UNRECOGNIZED,
            input_kind="name_only",
            raw_input="TSG 气瓶安全技术规程 23-2021",
        )
        assert result.resolved_kind() == RESULT_KIND_UNRECOGNIZED

    def test_kinds_closed_set(self) -> None:
        assert set(RESULT_KINDS) == {
            RESULT_KIND_MATCHED,
            RESULT_KIND_NOT_FOUND,
            RESULT_KIND_UNRECOGNIZED,
            RESULT_KIND_SITE_FAILED,
        }


class TestEngineFallbacks:
    """引擎兜底结果的显式分类（不依赖 error_message 关键字推断）。"""

    def test_step_not_found(self) -> None:
        result = SingleQueryHandler._step_not_found("GB/T 1-2020", ["std_gov"])
        assert result.result_kind == RESULT_KIND_NOT_FOUND
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_step_quota_exhausted(self) -> None:
        result = SingleQueryHandler._step_quota_exhausted("GB/T 1-2020")
        assert result.result_kind == RESULT_KIND_SITE_FAILED
        assert result.resolved_kind() == RESULT_KIND_SITE_FAILED


class TestBatchQueryStats:
    """`from_results` 四分类统计（total 恒等于四类之和）。"""

    def _mixed_results(self) -> list[QueryResult]:
        return [
            QueryResult(standard_number="GB/T 1-2020", standard_name="甲", match_status="exact"),
            QueryResult(standard_number="GB/T 2-2020", error_message="未找到匹配结果"),
            QueryResult(
                standard_number="TSG 气瓶 23-2021",
                result_kind=RESULT_KIND_UNRECOGNIZED,
                input_kind="name_only",
                raw_input="TSG 气瓶 23-2021",
            ),
            QueryResult(standard_number="GB/T 3-2020", error_message="网络错误"),
        ]

    def test_four_category_counts(self) -> None:
        stats = BatchQueryStats.from_results(self._mixed_results())
        assert (stats.total, stats.found, stats.not_found, stats.unrecognized, stats.failed) == (
            4,
            1,
            1,
            1,
            1,
        )
        assert stats.errors == stats.failed, "旧字段 errors 必须与 failed 同口径（兼容）"
        assert stats.total == stats.found + stats.not_found + stats.unrecognized + stats.failed

    def test_downloadable_and_exact_unchanged(self) -> None:
        stats = BatchQueryStats.from_results(self._mixed_results())
        assert stats.downloadable == 4, "未命中项 is_downloadable 默认 True，沿用既有口径"
        assert stats.exact == 1

    def test_all_matched(self) -> None:
        stats = BatchQueryStats.from_results(
            [QueryResult(standard_number="GB/T 1-2020", standard_name="甲")]
        )
        assert (stats.found, stats.not_found, stats.unrecognized, stats.failed) == (1, 0, 0, 0)
