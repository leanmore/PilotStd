# tests/gui/test_aggregate_search_semantics.py
"""B2：聚合搜索展示语义单元测试（纯 Python，零 Qt）。

锁定「机器键只翻译、不改写」契约：
  - `rank_reason` 语法解析（status/Nsites/downloadable）与未知键原样回显；
  - 状态/置信度/失败分类/能力文案走三语 i18n；
  - 空结果三态差异（未收录 / 全站失败 + 失败明细 / 无可用站点）；
  - 三语文件键齐备（G-047；新增键不得只在 zh_CN 存在）。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pilotstd.i18n import _ as tr
from pilotstd.i18n import language
from pilotstd.query.aggregation_input import (
    REASON_ALL_FAILED,
    REASON_NOT_FOUND,
    REASON_PARTIAL,
)
from pilotstd.query.aggregation_models import AggregateItem, AggregateResult, SiteOutcome
from pilotstd.ui.pages import aggregate_search_semantics as sem

REPO_ROOT = Path(__file__).resolve().parents[2]
I18N_DIR = REPO_ROOT / "pilotstd" / "i18n"


def _item(**kwargs) -> AggregateItem:
    """构造一条聚合结果（可覆盖状态/置信度/来源）。"""
    return AggregateItem(
        standard_number=kwargs.pop("standard_number", "GB/T 1-2020"),
        standard_name=kwargs.pop("standard_name", "标准化导则"),
        status=kwargs.pop("status", "现行"),
        status_key=kwargs.pop("status_key", "active"),
        confidence=kwargs.pop("confidence", "exact"),
        sources=list(kwargs.pop("sources", ["std_gov"])),
        rank_score=kwargs.pop("rank_score", 0.8),
        rank_reason=kwargs.pop("rank_reason", "active/2sites"),
        **kwargs,
    )


class TestRankReason:
    def test_three_token_syntax_localized(self):
        """`active/3sites/downloadable` → 三语三段，机器键不直接暴露。"""
        text = sem.rank_reason_text("active/3sites/downloadable")
        assert tr("aggregate_search.status.active") in text
        assert tr("aggregate_search.rank_reason.sites").format(n=3) in text
        assert tr("aggregate_search.rank_reason.downloadable") in text
        assert "/" in text

    def test_unknown_token_echoed_verbatim(self):
        """后端新增排序因子时原样回显（前向兼容，不误译、不白屏）。"""
        assert sem.rank_reason_text("active/future_factor") == (
            f"{tr('aggregate_search.status.active')} / future_factor"
        )

    def test_empty_reason_returns_empty(self):
        assert sem.rank_reason_text("") == ""
        assert sem.rank_reason_text("   ") == ""

    def test_score_appended_when_given(self):
        """传入排序分时附加「排序分」提示（可解释性，排查用）。"""
        text = sem.rank_reason_text("active", 0.91)
        assert tr("aggregate_search.rank_reason.score").format(score="0.91") in text


class TestLabels:
    def test_status_text_known_and_unknown(self):
        assert sem.status_text(_item(status_key="superseded")) == tr("aggregate_search.status.superseded")
        assert sem.status_text(_item(status_key="weird", status="自定义状态")) == "自定义状态"
        assert sem.status_text(_item(status_key="", status="")) == tr("aggregate_search.status.unknown")

    def test_raw_status_text_localizes_file_index_status_and_unknown(self):
        """P2-04：本地命中 file_index 状态（中文/英文）走三语映射；未知值原样回显。"""
        with language("en"):
            assert sem.raw_status_text("现行") == "Active"
            assert sem.raw_status_text("废止") == "Withdrawn"
            assert sem.raw_status_text("已废止") == "Withdrawn"
            assert sem.raw_status_text("未生效") == "Upcoming"
            assert sem.raw_status_text("active") == "Active"
            assert sem.raw_status_text("自定义状态") == "自定义状态"
            assert sem.raw_status_text("") == "Unknown"
        with language("zh_TW"):
            assert sem.raw_status_text("现行") == tr("aggregate_search.status.active")

    def test_confidence_text(self):
        assert sem.confidence_text(_item(confidence="exact")) == tr("aggregate_search.confidence.exact")
        assert sem.confidence_text(_item(confidence="keyword")) == tr("aggregate_search.confidence.keyword")
        assert sem.confidence_text(_item(confidence="future")) == "future"

    def test_query_kind_text(self):
        assert sem.query_kind_text("number") == tr("aggregate_search.query_kind.number")
        assert sem.query_kind_text("keyword") == tr("aggregate_search.query_kind.keyword")
        assert sem.query_kind_text("mixed") == tr("aggregate_search.query_kind.mixed")
        assert sem.query_kind_text("future") == "future"

    def test_error_kind_text_never_exposes_raw_unknown_key(self):
        assert sem.error_kind_text("timeout") == tr("aggregate_search.error_kind.timeout")
        assert sem.error_kind_text("adapter_unavailable") == tr(
            "aggregate_search.error_kind.adapter_unavailable"
        )
        assert sem.error_kind_text("exception") == tr("aggregate_search.error_kind.exception")
        assert sem.error_kind_text("brand_new") == tr("aggregate_search.error_kind.unknown")

    def test_capability_text(self):
        full = SimpleNamespace(downloadable=True, download_type="full_text", requires_hcno=False)
        assert sem.capability_text(full) == tr("aggregate_search.capability.full_text")
        hcno = SimpleNamespace(downloadable=True, download_type="full_text", requires_hcno=True)
        assert tr("aggregate_search.capability.requires_hcno") in sem.capability_text(hcno)
        meta = SimpleNamespace(downloadable=False, download_type="metadata_only", requires_hcno=False)
        assert sem.capability_text(meta) == tr("aggregate_search.capability.metadata_only")
        assert sem.capability_text(None) == "-"


class TestSummaryAndShape:
    def test_summary_uses_stats_and_elapsed(self):
        result = AggregateResult(
            query="x",
            enabled=True,
            items=[_item()],
            elapsed_ms=456,
            stats={"sites_total": 3, "sites_ok": 2, "items": 1},
        )
        text = sem.summary_text(result)
        assert "1" in text and "2" in text and "3" in text and "456" in text

    def test_input_shape_contains_kind_and_normalized_query(self):
        result = AggregateResult(
            query="gb/t 1.1-2020",
            enabled=True,
            query_kind="number",
            normalized_query="GB/T 1.1-2020",
        )
        text = sem.input_shape_text(result)
        assert tr("aggregate_search.query_kind.number") in text
        assert "GB/T 1.1-2020" in text


class TestEmptyStates:
    def _rows(self, *outcomes):
        """把站点结果转成共享明细行（与窗口同源）。"""
        from pilotstd.query.aggregation_input import site_detail

        return [site_detail(outcome) for outcome in outcomes]

    def test_not_found_any(self):
        rows = self._rows(SiteOutcome(site="std_gov", ok=True, elapsed_ms=10, count=0))
        title, hint, failures = sem.empty_state(REASON_NOT_FOUND, rows, sites_total=1)
        assert title == tr("aggregate_search.empty")
        assert hint == tr("aggregate_search.empty_hint")
        assert failures == []

    def test_all_sites_failed_lists_each_failure(self):
        rows = self._rows(
            SiteOutcome(
                site="ahbz", ok=False, elapsed_ms=8000, error="timeout", error_kind="timeout"
            ),
            SiteOutcome(
                site="dbba",
                ok=False,
                elapsed_ms=20,
                error="exception",
                error_kind="exception",
                detail="RuntimeError: boom",
            ),
        )
        title, _hint, failures = sem.empty_state(REASON_ALL_FAILED, rows, sites_total=2)
        assert title == tr("aggregate_search.empty_all_failed")
        assert len(failures) == 2
        assert any("ahbz" in line and tr("aggregate_search.error_kind.timeout") in line for line in failures)
        assert any("RuntimeError: boom" in line for line in failures)

    def test_no_candidate_sites_is_distinguished(self):
        title, hint, failures = sem.empty_state(REASON_NOT_FOUND, [], sites_total=0)
        assert title == tr("aggregate_search.empty_no_sites")
        assert hint == tr("aggregate_search.empty_no_sites_hint")
        assert failures == []

    def test_partial(self):
        assert sem.is_partial(REASON_PARTIAL) is True
        assert sem.is_partial(REASON_NOT_FOUND) is False
        assert sem.is_partial("") is False


class TestI18nCoverage:
    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_all_b2_keys_exist_in_three_dicts(self, lang):
        """B2 新增/引用的键三语齐备（缺键会回显机器键，用户不可读）。"""
        dictionary = json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))
        keys = {
            "toolbar_aggregate",
            "toolbar_aggregate_tooltip",
            "menu_aggregate_search",
            "aggregate_disabled_hint",
            "query.result.summary.name_search_button",
            "query.result.summary.aggregate_placeholder",
        }
        for prefix in ("title", "subtitle", "placeholder", "search", "searching", "cancel"):
            keys.add(f"aggregate_search.{prefix}")
        keys |= {key for key in dictionary if key.startswith("aggregate_search.")}
        missing = sorted(key for key in keys if key not in dictionary)
        assert not missing, f"{lang} 缺键: {missing}"

    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_status_keys_cover_shared_status_enum(self, lang):
        """状态键闭集与共享 `STATUS_EN_KEYS` 对齐（新增状态必须同批登记三语文案）。"""
        from pilotstd.core.status import STATUS_EN_KEYS

        dictionary = json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))
        for status_key in set(STATUS_EN_KEYS.values()):
            assert f"aggregate_search.status.{status_key}" in dictionary
