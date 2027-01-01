# tests/gui/test_query_result_semantics.py
"""B1：查询结果四分类 UI 消费层单元测试（纯 Python，零 Qt）。

锁定「只消费共享语义」契约：
  - 分类读 `QueryResult.resolved_kind()`，计数读 `BatchQueryStats.from_results()`；
  - 展示文案走三语 i18n，不在 UI 侧硬编码中文/重新分类。
"""

from __future__ import annotations

import json
import os

import pytest

from pilotstd.core.query_input import (
    KIND_MIXED,
    KIND_NAME_ONLY,
    KIND_NUMBER,
    KIND_UNRECOGNIZED,
)
from pilotstd.i18n import _ as tr
from pilotstd.query.models import (
    CACHE_STATE_STALE,
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    RESULT_KIND_UNRECOGNIZED,
    QueryResult,
)
from pilotstd.query.result_meta import GUIDANCE_KEY, apply_guidance
from pilotstd.ui.core.handlers.query_result_semantics import (
    INPUT_KIND_LABEL_KEYS,
    RESULT_KIND_LABEL_KEYS,
    build_cell_tooltip,
    build_counts_text,
    build_result_summary,
    failure_lines,
    failure_reason,
    guidance_lines,
    guidance_placeholder,
    guidance_text,
    input_kind_label,
    result_kind,
    result_kind_label,
    work_status_text,
)

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
I18N_DIR = os.path.join(REPO_ROOT, "pilotstd", "i18n")


def _result(kind: str, **kwargs) -> QueryResult:
    """构造最小 QueryResult（显式 result_kind，避免测试依赖推断口径）。"""
    result = QueryResult(
        standard_number=kwargs.pop("standard_number", "GB/T 1-2020"),
        result_kind=kind,
        **kwargs,
    )
    return result


def _four_kinds() -> list[QueryResult]:
    """四类各一条：命中 / 未收录 / 未识别 / 站点失败。"""
    unmatched = _result(
        RESULT_KIND_UNRECOGNIZED,
        standard_number="气瓶安全技术规程",
        input_kind=KIND_NAME_ONLY,
        raw_input="气瓶安全技术规程",
    )
    apply_guidance([unmatched])  # 共享层填 guidance（与 Web/API 同一实现）
    return [
        _result(
            RESULT_KIND_MATCHED,
            standard_name="标准化导则",
            status="现行",
            source_site="mock_site",
            input_kind=KIND_NUMBER,
            raw_input="GB/T 1-2020",
        ),
        _result(
            RESULT_KIND_NOT_FOUND,
            error_message="未找到该标准",
            source_site="mock_site",
            input_kind=KIND_NUMBER,
            raw_input="GB/T 2-2020",
        ),
        unmatched,
        _result(
            RESULT_KIND_SITE_FAILED,
            standard_number="GB/T 3-2020",
            error_message="连接超时",
            source_site="ahbz",
            input_kind=KIND_NUMBER,
            raw_input="GB/T 3-2020",
        ),
    ]


class TestKindLabels:
    def test_result_kind_only_consumes_shared_resolver(self):
        """分类来自共享 `resolved_kind()`；UI 不读 error_message 自行判断。"""
        result = _result(RESULT_KIND_NOT_FOUND, error_message="连接超时")
        assert result_kind(result) == RESULT_KIND_NOT_FOUND
        # 若 UI 自行按 error_message 猜测会误判为 site_failed，这里锁定不重新分类
        assert result_kind_label(result) == tr("query.result.kind.not_found")

    def test_four_result_kind_labels(self):
        expected = {
            RESULT_KIND_MATCHED: "成功",
            RESULT_KIND_NOT_FOUND: "未收录",
            RESULT_KIND_UNRECOGNIZED: "未识别",
            RESULT_KIND_SITE_FAILED: "站点失败",
        }
        for kind, label in expected.items():
            assert result_kind_label(_result(kind)) == label

    def test_four_input_kind_labels(self):
        expected = {
            KIND_NUMBER: "编号",
            KIND_MIXED: "名称+编号",
            KIND_NAME_ONLY: "纯名称",
            KIND_UNRECOGNIZED: "未识别",
        }
        for kind, label in expected.items():
            result = QueryResult(standard_number="X", input_kind=kind)
            assert input_kind_label(result) == label

    def test_unknown_input_kind_not_rendered_as_raw_enum(self):
        """未知/空输入形态返回空串（不把内部英文枚举直接甩给用户）。"""
        assert input_kind_label(QueryResult(standard_number="X", input_kind="")) == ""
        assert input_kind_label(QueryResult(standard_number="X", input_kind="weird_kind")) == ""

    def test_legacy_fixture_without_resolver_uses_explicit_field(self):
        """旧替身没有 resolved_kind 时只认显式 result_kind，不做推断。"""
        from types import SimpleNamespace

        stub = SimpleNamespace(result_kind=RESULT_KIND_NOT_FOUND)
        assert result_kind(stub) == RESULT_KIND_NOT_FOUND
        assert result_kind_label(stub) == "未收录"


class TestSummaryCounts:
    def test_counts_come_from_shared_batch_stats(self):
        summary = build_result_summary(_four_kinds())
        assert summary.total == 4
        assert summary.stats.found == 1
        assert summary.stats.not_found == 1
        assert summary.stats.unrecognized == 1
        assert summary.stats.failed == 1
        assert summary.stats.errors == summary.stats.failed

    def test_failed_and_unrecognized_detailed_lists(self):
        summary = build_result_summary(_four_kinds())
        assert [item.standard_number for item in summary.failed] == ["GB/T 3-2020"]
        assert [item.standard_number for item in summary.unrecognized] == ["气瓶安全技术规程"]
        assert summary.has_issues is True

    def test_counts_text_reuses_shared_notification_template(self):
        """四类计数文案复用共享模板（UI 与通知同一措辞，不新增第二套计数文案）。"""
        summary = build_result_summary(_four_kinds())
        expected = tr("notification.query.batch_query_summary.body.stats").format(
            found=1, not_found=1, unrecognized=1, failed=1
        )
        assert build_counts_text(summary) == expected

    def test_empty_results(self):
        summary = build_result_summary([])
        assert summary.total == 0
        assert summary.has_issues is False
        assert build_result_summary(None).total == 0
        assert failure_lines(summary) == []
        assert guidance_lines(summary) == []


class TestDisplayHelpers:
    def test_work_status_text_four_kinds(self):
        matched, not_found, unrecognized, site_failed = _four_kinds()
        assert work_status_text(matched) == "已查询(mock_site)"
        assert work_status_text(not_found) == "未收录"
        assert work_status_text(unrecognized) == "未识别"
        assert work_status_text(site_failed) == "站点失败"

    def test_tooltip_contains_raw_input_and_kind(self):
        matched = _four_kinds()[0]
        tooltip = build_cell_tooltip(matched)
        assert "分类：成功" in tooltip
        assert "输入形态：编号" in tooltip
        assert "原始输入：GB/T 1-2020" in tooltip

    def test_tooltip_site_failed_contains_reason(self):
        site_failed = _four_kinds()[3]
        tooltip = build_cell_tooltip(site_failed)
        assert "站点失败" in tooltip
        assert "连接超时" in tooltip

    def test_tooltip_unrecognized_contains_guidance(self):
        unrecognized = _four_kinds()[2]
        tooltip = build_cell_tooltip(unrecognized)
        assert "名称搜索引导" in tooltip
        assert "聚合页按名称搜索" in tooltip

    def test_tooltip_cached_at_follows_language(self, monkeypatch):
        """GOV-03a：缓存时间在 tooltip 中按当前语言格式化，并转成本地时区。"""
        from pilotstd.i18n import language

        monkeypatch.setenv("TZ", "Asia/Shanghai")
        stale = _result(
            RESULT_KIND_MATCHED,
            cache_state=CACHE_STATE_STALE,
            cached_at="2026-12-19T02:30:45+00:00",
        )
        with language("en"):
            tooltip = build_cell_tooltip(stale)
        assert "Cached at: 12/19/2026 10:30:45" in tooltip
        assert "2026-12-19T02:30:45+00:00" not in tooltip

    def test_guidance_falls_back_to_shared_i18n_key(self):
        """共享 guidance 未填充时回退共享 i18n 键（同一键，不复制文案）。"""
        result = _result(RESULT_KIND_UNRECOGNIZED, raw_input="某标准名称")
        assert guidance_text(result) == tr(GUIDANCE_KEY)

    def test_guidance_only_for_unrecognized(self):
        assert guidance_text(_four_kinds()[0]) == ""

    def test_failure_reason_collapses_whitespace(self):
        result = _result(RESULT_KIND_SITE_FAILED, error_message="  连接超时\n 重试失败 ")
        assert failure_reason(result) == "连接超时 重试失败"

    def test_failure_lines_contain_number_site_reason(self):
        lines = failure_lines(build_result_summary(_four_kinds()))
        assert len(lines) == 1
        assert "GB/T 3-2020" in lines[0]
        assert "ahbz" in lines[0]
        assert "连接超时" in lines[0]
        # B1：站点失败必须带稳定原因码标签（"超时"），不能只有原文
        assert "超时：" in lines[0]

    def test_guidance_lines_contain_raw_and_guidance(self):
        lines = guidance_lines(build_result_summary(_four_kinds()))
        assert len(lines) == 1
        assert "气瓶安全技术规程" in lines[0]
        assert "聚合页按名称搜索" in lines[0]

    def test_guidance_placeholder_is_actionable_not_deferred(self):
        """B2 起回退说明不再承诺「后续版本」：名称入口已可用（按钮由宿主回调提供）。"""
        text = guidance_placeholder()
        assert "聚合搜索" in text
        assert "后续版本" not in text


class TestI18nCoverage:
    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_all_new_keys_exist_in_three_dicts(self, lang):
        with open(os.path.join(I18N_DIR, f"{lang}.json"), encoding="utf-8") as f:
            dictionary = json.load(f)
        needed = set(RESULT_KIND_LABEL_KEYS.values()) | set(INPUT_KIND_LABEL_KEYS.values())
        needed |= {
            "query.result.work_status.matched",
            "query.result.source_unknown",
            "query.result.failure_reason_unknown",
            "query.result.tooltip.kind",
            "query.result.tooltip.input_kind",
            "query.result.tooltip.raw_input",
            "query.result.tooltip.failure_reason",
            "query.result.tooltip.guidance",
            "query.result.summary.title",
            "query.result.summary.failed_heading",
            "query.result.summary.failed_item",
            "query.result.summary.unrecognized_heading",
            "query.result.summary.unrecognized_item",
            "query.result.summary.aggregate_placeholder",
            "query.result.summary.name_search_button",
            "col_input_kind",
        }
        missing = sorted(key for key in needed if key not in dictionary)
        assert not missing, f"{lang} 缺键: {missing}"
