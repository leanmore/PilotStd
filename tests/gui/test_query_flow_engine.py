# tests/gui/test_query_flow_engine.py
"""QueryFlowEngine 纯逻辑单元测试 — 不依赖 Qt，纯 pytest。

覆盖所有 11 个方法，目标覆盖率 ≥ 90%。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from unittest.mock import MagicMock

import pytest

from pilotstd.core.status import Status
from pilotstd.models import ParsedStdInfo
from pilotstd.ui.core.handlers.query_flow_engine import QueryFlowEngine
from pilotstd.ui.table_constants import COL_INPUT_KIND

# ── 测试辅助 ─────────────────────────────────────────────────


@dataclass
class _MockResult:
    """模拟 QueryResult 的最小字段集。"""

    standard_name: str = ""
    status: str = ""
    replaces: str = ""
    publish_date: str = ""
    implementation_date: str = ""
    responsible_dept: str = ""
    is_adopted: bool = False
    is_downloadable: bool = True
    source_site: str = "mock"
    # B1：工作状态/输入形态消费共享四分类字段（不再靠 UI 猜类别）
    result_kind: str = "matched"
    input_kind: str = ""
    raw_input: str = ""
    error_message: str = ""
    guidance: str = ""


def _make_parsed(logical_code: str = "GB/T", number: int = 1, year: int = 2020) -> ParsedStdInfo:
    return ParsedStdInfo(
        raw_filename=f"{logical_code} {number}-{year}.pdf",
        logical_code=logical_code,
        number=number,
        year=year,
        std_name="测试标准",
    )


_SENTINEL = object()


def _make_parse_fn(returns=_SENTINEL):
    """创建可控的 parse_fn：接收 "标准号.pdf"，返回指定值或 ParsedStdInfo。"""

    def _parse(filename: str) -> Any:
        if returns == "raise":
            raise ValueError("模拟解析异常")
        if returns is None:
            return None
        if callable(returns):
            return returns(filename)
        return _make_parsed()

    if returns is _SENTINEL:
        # 默认：对任意输入都返回有效 ParsedStdInfo
        return _parse
    return _parse


# ── Fixture ───────────────────────────────────────────────────


@pytest.fixture
def engine():
    cfg = MagicMock()
    return QueryFlowEngine(cfg)


# ════════════════════════════════════════════════════════════════
# validate_standard
# ════════════════════════════════════════════════════════════════


class TestValidateStandard:
    def test_valid_standard(self, engine):
        assert engine.validate_standard("GB/T 1.1-2020") is True

    def test_empty_string(self, engine):
        assert engine.validate_standard("") is False

    def test_none_standard(self, engine):
        assert engine.validate_standard("") is False

    def test_whitespace_only(self, engine):
        assert engine.validate_standard("   ") is False

    def test_no_digit(self, engine):
        assert engine.validate_standard("ABC-DEF") is False

    def test_with_digit(self, engine):
        assert engine.validate_standard("ABC1") is True


# ════════════════════════════════════════════════════════════════
# determine_status_color
# ════════════════════════════════════════════════════════════════


class TestDetermineStatusColor:
    """状态着色：语义令牌名登记 + 当前主题解析（v0.263.0 视觉令牌收口）。

    旧实现返回写死 hex（#008000/#0000ff/...），既不随主题切换，也与 Web 语义色漂移；
    现返回「当前主题下 Web 语义令牌」的颜色（*Text 变体，对 surface ≥4.5:1）。
    """

    @staticmethod
    def _expected(token: str, theme: str = "light") -> str:
        from pilotstd.ui import tokens_generated as T

        return T.color(theme, token)

    def test_current(self, engine):
        assert engine.determine_status_color(Status.ACTIVE.value, True) == self._expected("successText")

    def test_about_to_implement(self, engine):
        assert engine.determine_status_color(Status.UPCOMING.value, True) == self._expected("infoText")

    def test_abolished(self, engine):
        assert engine.determine_status_color(Status.WITHDRAWN.value, True) == self._expected("dangerText")

    def test_abolished_variant(self, engine):
        assert engine.determine_status_color(Status.WITHDRAWN_NORMALIZED.value, True) == self._expected(
            "dangerText"
        )

    def test_cancelled(self, engine):
        assert engine.determine_status_color(Status.VOIDED.value, True) == self._expected("dangerText")

    def test_pending(self, engine):
        assert engine.determine_status_color(Status.PENDING.value, True) == self._expected("warnText")

    def test_unknown_status(self, engine):
        assert engine.determine_status_color("未知状态", True) == ""

    def test_current_not_downloadable(self, engine):
        assert engine.determine_status_color(Status.ACTIVE.value, False) == self._expected("warnText")

    def test_about_to_implement_not_downloadable(self, engine):
        assert engine.determine_status_color(Status.UPCOMING.value, False) == self._expected("warnText")

    def test_abolished_not_downloadable(self, engine):
        # 废止不受 is_downloadable 覆盖
        assert engine.determine_status_color(Status.WITHDRAWN.value, False) == self._expected("dangerText")

    def test_pending_not_downloadable(self, engine):
        # 待确认不受 is_downloadable 覆盖
        assert engine.determine_status_color(Status.PENDING.value, False) == self._expected("warnText")

    def test_colors_follow_current_theme(self, engine):
        """主题切换后状态色必须跟随（旧实现写死 hex，切主题不会变）。"""
        from pilotstd.ui.theme_state import set_theme

        set_theme("dark")
        try:
            dark = engine.determine_status_color(Status.ACTIVE.value, True)
            assert dark == self._expected("successText", "dark")
            set_theme("light")
            light = engine.determine_status_color(Status.ACTIVE.value, True)
            assert light == self._expected("successText", "light")
            assert dark != light, "四主题 successText 应不同，状态色未跟随主题"
        finally:
            set_theme("light")

    def test_colors_are_not_fill_base(self, engine):
        """文字色必须是 *Text 变体，不能直接用 success/danger/info 填充基色。"""
        from pilotstd.ui import tokens_generated as T

        colors = T.THEME_COLORS["light"]
        assert engine.determine_status_color(Status.ACTIVE.value, True) != colors["success"]
        assert engine.determine_status_color(Status.WITHDRAWN.value, True) != colors["danger"]
        assert engine.determine_status_color(Status.UPCOMING.value, True) != colors["info"]

    # ── BUG-3：被代替/过期两态 + 全枚举覆盖（表驱动）──────────────────

    def test_superseded_and_expired_are_danger(self, engine):
        """BUG-3：被代替/过期此前缺映射不着红，现与 Web 同口径（danger 红）。"""
        for status in (Status.SUPERSEDED.value, Status.EXPIRED.value):
            assert engine.determine_status_color(status, True) == self._expected("dangerText"), status
            # 废止族不受"不可下载"覆盖（与既有 废止 行为一致）
            assert engine.determine_status_color(status, False) == self._expected("dangerText"), status

    def test_every_status_enum_has_mapping(self):
        """表驱动：`Status` 枚举的每个取值都必须在着色映射里登记（不硬编码旧枚举）。"""
        from pilotstd.core.status import Status
        from pilotstd.ui.core.handlers.query_flow_engine import _STATUS_TOKEN_MAP

        missing = [member.value for member in Status if member.value not in _STATUS_TOKEN_MAP]
        assert not missing, f"状态着色映射缺枚举值：{missing}"

    def test_unknown_maps_to_no_color(self):
        """未知态显式映射为空串（无特殊着色），而不是靠 dict 缺键兜底。"""
        from pilotstd.core.status import Status
        from pilotstd.ui.core.handlers.query_flow_engine import _STATUS_TOKEN_MAP

        assert _STATUS_TOKEN_MAP[Status.UNKNOWN.value] == ""

    def test_mapping_records_token_names_not_hex(self):
        """映射表只登记语义令牌名（不写颜色），具体色值由 theme_tokens 按主题解析。"""
        import re

        from pilotstd.ui.core.handlers.query_flow_engine import _STATUS_TOKEN_MAP

        for status, token in _STATUS_TOKEN_MAP.items():
            if not token:
                continue
            assert not re.search(r"#[0-9a-fA-F]{3,8}", token), f"{status} 仍映射到 hex: {token}"
            assert token in {
                "successText", "infoText", "dangerText", "warnText",
            }, f"{status} 映射了非文字语义令牌: {token}"


# ════════════════════════════════════════════════════════════════
# build_result_cells
# ════════════════════════════════════════════════════════════════


class TestBuildResultCells:
    def test_normal_result(self, engine):
        result = _MockResult(
            standard_name="标准化导则",
            status=Status.ACTIVE.value,
            replaces="GB/T 1.1-2009",
            publish_date="2020-03-06",
            implementation_date="2020-10-01",
            responsible_dept="全国标准化技术委员会",
            is_adopted=False,
            source_site="mock_query",
        )
        parsed = _make_parsed()
        cells = engine.build_result_cells(result, parsed, "mock_query")

        assert cells[0] == (1, "已查询(mock_query)")
        assert cells[1] == (3, "标准化导则")
        assert cells[2] == (4, Status.ACTIVE.value)
        assert cells[3] == (5, "GB/T 1.1-2009")
        assert cells[4] == (6, "2020-03-06")
        assert cells[5] == (7, "2020-10-01")
        assert cells[6] == (8, "全国标准化技术委员会")
        assert cells[7] == (9, "")

    def test_adopted_result(self, engine):
        result = _MockResult(is_adopted=True, source_site="ahbz")
        parsed = _make_parsed()
        cells = engine.build_result_cells(result, parsed, "ahbz")
        assert cells[7] == (9, "采标")

    def test_website_no_category_replaces(self, engine):
        result = _MockResult(
            replaces="网站无此分类",
            publish_date="网站无此分类",
            implementation_date="网站无此分类",
            responsible_dept="网站无此分类",
            source_site="mock",
        )
        parsed = _make_parsed()
        cells = engine.build_result_cells(result, parsed, "mock")
        assert cells[3] == (5, "")
        assert cells[4] == (6, "")
        assert cells[5] == (7, "")
        assert cells[6] == (8, "")

    def test_fallback_to_parsed_std_name(self, engine):
        result = _MockResult(standard_name="", source_site="mock")
        parsed = _make_parsed()
        parsed.std_name = "备选名称"
        cells = engine.build_result_cells(result, parsed, "mock")
        assert cells[1] == (3, "备选名称")

    def test_all_name_sources_empty_uses_i18n_fallback(self, engine):
        """共享结果名/解析名/扫描原串都空时显示「（名称未获取）」，不留空白（B3）。"""
        from pilotstd.i18n import _

        parsed = _make_parsed()
        parsed.std_name = ""
        parsed.source_name = ""
        cells = dict(engine.build_result_cells(_MockResult(standard_name=""), parsed, "mock"))
        assert cells[3] == _("name_not_available")

    # ── B1：四分类工作状态 + 输入形态列（消费共享语义，不重新分类）──────

    def test_four_kind_work_status(self, engine):
        """四分类 → 工作状态文本：命中保持既有「已查询(站点)」，其余显示分类名。"""
        parsed = _make_parsed()
        cases = [
            (_MockResult(result_kind="matched", source_site="mock"), "已查询(mock)"),
            (_MockResult(result_kind="not_found"), "未收录"),
            (_MockResult(result_kind="unrecognized", input_kind="name_only"), "未识别"),
            (_MockResult(result_kind="site_failed", error_message="连接超时"), "站点失败"),
        ]
        for result, expected in cases:
            cells = dict(engine.build_result_cells(result, parsed, result.source_site))
            assert cells[1] == expected, result.result_kind

    def test_input_kind_column(self, engine):
        """输入形态列：number/mixed_with_name/name_only/unrecognized → 三语文案。"""
        parsed = _make_parsed()
        expected = {
            "number": "编号",
            "mixed_with_name": "名称+编号",
            "name_only": "纯名称",
            "unrecognized": "未识别",
            "": "",
        }
        for kind, label in expected.items():
            cells = dict(engine.build_result_cells(_MockResult(input_kind=kind), parsed, "mock"))
            assert cells[COL_INPUT_KIND] == label, kind

    def test_name_falls_back_to_scan_source_name(self, engine):
        """网站未返回名称时回显扫描保留的原串（名称+编号混输文件名，B1 输入容错）。"""
        parsed = _make_parsed()
        parsed.std_name = ""
        parsed.source_name = "TSG 气瓶安全技术规程 23-2021"
        cells = dict(engine.build_result_cells(_MockResult(standard_name=""), parsed, "mock"))
        assert cells[3] == "TSG 气瓶安全技术规程 23-2021"


# ════════════════════════════════════════════════════════════════
# parse_csv_content
# ════════════════════════════════════════════════════════════════


class TestParseCsvContent:
    def test_valid_csv(self, engine, tmp_path):
        csv_path = tmp_path / "pending.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,标准化导则\nNB/T 47013-2021,无损检测\n",
            encoding="utf-8-sig",
        )
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn())
        assert len(parsed_list) == 2
        assert failed == []
        assert parsed_list[0].std_name == "标准化导则"
        assert parsed_list[1].std_name == "无损检测"

    def test_empty_csv(self, engine, tmp_path):
        csv_path = tmp_path / "empty.csv"
        csv_path.write_text("", encoding="utf-8-sig")
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn())
        assert parsed_list == []
        assert failed == []

    def test_header_only_csv(self, engine, tmp_path):
        csv_path = tmp_path / "header_only.csv"
        csv_path.write_text("标准编号,标准名称\n", encoding="utf-8-sig")
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn())
        assert parsed_list == []
        assert failed == []

    def test_invalid_standard(self, engine, tmp_path):
        csv_path = tmp_path / "mixed.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,有效\nINVALID-!!,无效\n",
            encoding="utf-8-sig",
        )

        # 自定义 parse_fn：INVALID 标准返回 None
        def _selective_parse(filename: str) -> Any:
            if "INVALID" in filename:
                return None
            return _make_parsed()

        parsed_list, failed = engine.parse_csv_content(str(csv_path), _selective_parse)
        assert len(parsed_list) == 1  # 只有第一个有效
        assert "INVALID-!!" in failed

    def test_parse_fn_returns_none(self, engine, tmp_path):
        csv_path = tmp_path / "none.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,名称\n",
            encoding="utf-8-sig",
        )
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn(returns=None))
        assert parsed_list == []
        assert "GB/T 1.1-2020" in failed

    def test_parse_fn_raises_exception(self, engine, tmp_path):
        csv_path = tmp_path / "error.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,异常测试\n",
            encoding="utf-8-sig",
        )
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn(returns="raise"))
        assert parsed_list == []
        assert "GB/T 1.1-2020" in failed

    def test_skip_empty_lines(self, engine, tmp_path):
        csv_path = tmp_path / "with_gaps.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,有效\n\n,,\nNB/T 47013-2021,无损检测\n",
            encoding="utf-8-sig",
        )
        parsed_list, failed = engine.parse_csv_content(str(csv_path), _make_parse_fn())
        assert len(parsed_list) == 2

    def test_no_std_name_in_csv(self, engine, tmp_path):
        csv_path = tmp_path / "no_name.csv"
        csv_path.write_text(
            "标准编号,标准名称\nGB/T 1.1-2020,\n",
            encoding="utf-8-sig",
        )
        parsed_list, _ = engine.parse_csv_content(str(csv_path), _make_parse_fn())
        # CSV 中名称为空 → 保留 parsed 对象原有的 std_name（不回填空字符串覆盖）
        assert parsed_list[0].std_name == "测试标准"


# ════════════════════════════════════════════════════════════════
# filter_empty_standards
# ════════════════════════════════════════════════════════════════


class TestFilterEmptyStandards:
    def test_mixed(self, engine):
        result = engine.filter_empty_standards(["GB/T 1", "", "  ", "NB/T 2", None])  # type: ignore[arg-type]
        assert result == ["GB/T 1", "NB/T 2"]

    def test_all_valid(self, engine):
        assert engine.filter_empty_standards(["A", "B"]) == ["A", "B"]

    def test_all_empty(self, engine):
        assert engine.filter_empty_standards(["", "  "]) == []

    def test_empty_list(self, engine):
        assert engine.filter_empty_standards([]) == []


# ════════════════════════════════════════════════════════════════
# extract_year_from_std_number
# ════════════════════════════════════════════════════════════════


class TestExtractYear:
    def test_with_year(self, engine):
        assert engine.extract_year_from_std_number("GB/T 1.1-2020") == "2020"

    def test_en_dash(self, engine):
        assert engine.extract_year_from_std_number("ISO 9001–2015") == "2015"

    def test_no_year(self, engine):
        assert engine.extract_year_from_std_number("GB/T 1.1") == ""

    def test_year_not_at_end(self, engine):
        assert engine.extract_year_from_std_number("2020-GB/T") == ""

    def test_empty_string(self, engine):
        assert engine.extract_year_from_std_number("") == ""


# ════════════════════════════════════════════════════════════════
# build_pending_csv_row
# ════════════════════════════════════════════════════════════════


class TestBuildPendingCsvRow:
    def test_full_row(self, engine):
        row = {
            "standard_number": "GB/T 1.1-2020",
            "std_name": "标准化导则",
            "found_name": "Guides",
            "found_number": "GB/T 1.1",
            "effect_status": Status.ACTIVE.value,
            "score": 95,
            "source_site": "std_gov",
        }
        result = engine.build_pending_csv_row(row)
        assert result[0] == "GB/T 1.1-2020"
        assert result[1] == "标准化导则"
        assert result[2] == "Guides"
        assert result[3] == "2020"  # 年份提取
        assert result[4] == "GB/T 1.1"
        assert result[5] == Status.ACTIVE.value
        assert result[6] == "95"

    def test_empty_row(self, engine):
        result = engine.build_pending_csv_row({})
        assert result == ["", "", "", "", "", "", "", ""]


# ════════════════════════════════════════════════════════════════
# build_pending_csv_headers
# ════════════════════════════════════════════════════════════════


class TestBuildPendingCsvHeaders:
    def test_returns_8_columns(self, engine):
        headers = engine.build_pending_csv_headers()
        assert len(headers) == 8

    def test_all_non_empty(self, engine):
        headers = engine.build_pending_csv_headers()
        assert all(h for h in headers)


# ════════════════════════════════════════════════════════════════
# deduplicate_standards
# ════════════════════════════════════════════════════════════════


class TestDeduplicateStandards:
    def test_with_duplicates(self, engine):
        result = engine.deduplicate_standards(["A", "B", "A", "C", "B"])
        assert result == ["A", "B", "C"]

    def test_no_duplicates(self, engine):
        assert engine.deduplicate_standards(["A", "B", "C"]) == ["A", "B", "C"]

    def test_empty_list(self, engine):
        assert engine.deduplicate_standards([]) == []

    def test_all_same(self, engine):
        assert engine.deduplicate_standards(["X", "X", "X"]) == ["X"]


# ════════════════════════════════════════════════════════════════
# batch_parse_standards
# ════════════════════════════════════════════════════════════════


class TestBatchParseStandards:
    def test_all_success(self, engine):
        results = engine.batch_parse_standards(["GB/T 1.1-2020", "NB/T 47013-2021"], _make_parse_fn())
        assert len(results) == 2
        assert results[0]["parsed"] is not None
        assert results[0]["error"] is None
        assert results[1]["parsed"] is not None
        assert results[1]["error"] is None

    def test_mixed_success_failure(self, engine):
        def _mixed_parse(filename: str) -> Any:
            if "INVALID" in filename:
                raise ValueError("bad")
            return _make_parsed()

        results = engine.batch_parse_standards(["GB/T 1.1-2020", "INVALID", "NB/T 47013-2021"], _mixed_parse)
        assert len(results) == 3
        assert results[0]["error"] is None
        assert results[1]["error"] == "bad"
        assert results[2]["error"] is None

    def test_all_failure(self, engine):
        results = engine.batch_parse_standards(["A", "B"], _make_parse_fn(returns="raise"))
        assert all(r["error"] is not None for r in results)

    def test_empty_list(self, engine):
        assert engine.batch_parse_standards([], _make_parse_fn()) == []

    def test_preserves_standard_string(self, engine):
        results = engine.batch_parse_standards(["GB/T 1.1-2020"], _make_parse_fn())
        assert results[0]["standard"] == "GB/T 1.1-2020"
