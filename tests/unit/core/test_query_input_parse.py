# 模块：测试/单元/核心/查询输入解析
"""`query_input.parse_query_input` 输入形态矩阵（fix/query-input-classification，0.240.0）。

生产真机证据：`TSG 气瓶安全技术规程 23-2021` 旧实现 `parse_std_number` 返回 None，
查询被静默丢弃并报成「标准查询失败：未找到匹配结果」。本文件锁定：
- 编号前置/后置/名称+编号混输/全角破折号/全角空格/NFKC 全角数字/子类型前缀；
- 噪声前缀（`【公告】`、英文前缀）；
- 纯名称 → `name_only`（引导名称搜索，不报失败）；
- 空/纯数字/残缺编号 → `unrecognized` 且带可读原因；
- 多行粘贴逐行独立解析。
"""

from __future__ import annotations

import pytest

from pilotstd.core.query_input import (
    KIND_MIXED,
    KIND_NAME_ONLY,
    KIND_NUMBER,
    KIND_UNRECOGNIZED,
    QUERY_INPUT_KINDS,
    normalize_query_text,
    parse_query_input,
    split_query_inputs,
)
from pilotstd.core.std_utils import parse_std_number


class TestNumberOnly:
    """纯编号形态：kind=number，parsed 可用，normalized 为规范号。"""

    @pytest.mark.parametrize(
        ("text", "code", "number", "year"),
        [
            ("TSG 23-2021", "TSG", 23, 2021),
            ("GB/T 99999-2020", "GB/T", 99999, 2020),
            ("GB/T 22101.1-2026", "GB/T", 22101, 2026),
            ("DB35/T 1234-2020", "DB35/T", 1234, 2020),
        ],
    )
    def test_plain_number(self, text: str, code: str, number: int, year: int) -> None:
        result = parse_query_input(text)
        assert result.kind == KIND_NUMBER
        assert result.queryable
        assert result.parsed is not None
        assert result.parsed["raw_code"] == code
        assert result.parsed["number"] == number
        assert result.parsed["year"] == year
        assert result.normalized == text
        assert result.original == text

    @pytest.mark.parametrize(
        ("text", "expected"),
        [
            ("TSG 23—2021", "TSG 23-2021"),  # 全角/em dash
            ("TSG\u300023-2021", "TSG 23-2021"),  # 全角空格
            ("  TSG   23 - 2021  ", "TSG 23-2021"),  # 多余空白
            ("TSG ２３－２０２１", "TSG 23-2021"),  # NFKC 全角数字/连字符
        ],
    )
    def test_width_normalization(self, text: str, expected: str) -> None:
        result = parse_query_input(text)
        assert result.kind == KIND_NUMBER
        assert result.normalized == expected

    def test_subtype_prefix(self) -> None:
        """TSG 的子类型字母前缀是编号的一部分（Z/Q 不是代号）。"""
        z = parse_query_input("TSG Z 8001-2021")
        q = parse_query_input("TSG Q 7015-2018")
        assert z.kind == KIND_NUMBER and z.parsed is not None
        assert z.parsed["num_prefix"] == "Z"
        assert z.normalized == "TSG Z8001-2021"
        assert q.parsed is not None and q.parsed["num_prefix"] == "Q"
        assert q.normalized == "TSG Q7015-2018"


class TestMixedWithName:
    """名称+编号混输（生产用例核心）。"""

    @pytest.mark.parametrize(
        "text",
        [
            "TSG 气瓶安全技术规程 23-2021",  # 名称在代号与编号之间（生产真机输入）
            "气瓶安全技术规程 TSG 23-2021",  # 名称在前
            "TSG 23-2021 气瓶安全技术规程",  # 编号后置名称（旧实现已支持，保持）
            "TSG 气瓶安全技术规程 23—2021",  # 混输 + 全角破折号
            "【公告】GB/T 1234-2020",  # 中文噪声前缀
            "Standard GB/T 1234-2020 issued",  # 英文噪声
        ],
    )
    def test_extracts_embedded_number(self, text: str) -> None:
        result = parse_query_input(text)
        assert result.kind == KIND_MIXED, f"{text} 应判名称+编号混输，实际 {result.kind}"
        assert result.queryable
        assert result.parsed is not None
        assert result.original == text, "original 必须保留用户原文"
        assert result.normalized.startswith(result.parsed["raw_code"])

    def test_production_case_normalized(self) -> None:
        """生产用例：解析出 TSG 23-2021（而不是 None）。"""
        result = parse_query_input("TSG 气瓶安全技术规程 23-2021")
        assert result.parsed is not None
        assert result.parsed["raw_code"] == "TSG"
        assert result.parsed["number"] == 23
        assert result.parsed["year"] == 2021
        assert result.normalized == "TSG 23-2021"

    def test_parse_std_number_tolerates_embedded_number(self) -> None:
        """`parse_std_number` 本身也做内嵌兜底（公告/对账等既有调用方同受益）。"""
        parsed = parse_std_number("TSG 气瓶安全技术规程 23-2021")
        assert parsed is not None
        assert (parsed["code"], parsed["number"], parsed["year"]) == ("TSG", 23, 2021)


class TestNameOnly:
    """纯名称：不判失败，kind=name_only 并带「使用名称搜索」引导。"""

    @pytest.mark.parametrize("text", ["气瓶安全技术规程", "压力容器安全技术监察规程", "steel pipe specification"])
    def test_pure_name(self, text: str) -> None:
        result = parse_query_input(text)
        assert result.kind == KIND_NAME_ONLY
        assert not result.queryable
        assert result.parsed is None
        assert result.reason, "纯名称必须给出可读原因/引导"
        assert result.normalized == text.strip()


class TestUnrecognized:
    """无法识别：空/纯数字/残缺，带可读原因；无年份的「代号+数字」仍可查询（沿用旧兜底）。"""

    @pytest.mark.parametrize(
        ("text", "reason_token"),
        [
            ("", "空"),
            ("   ", "空"),
            ("12345", "数字"),
            ("@@@###", "未找到"),
        ],
    )
    def test_unrecognized_with_reason(self, text: str, reason_token: str) -> None:
        result = parse_query_input(text)
        assert result.kind == KIND_UNRECOGNIZED
        assert result.reason, "未识别必须给出可读原因"
        assert reason_token in result.reason, f"{text} 原因应含「{reason_token}」: {result.reason}"

    def test_code_and_number_without_year_still_queryable(self) -> None:
        """`GB/T 12` 无年份：沿用 `_try_parse_fallback` 旧口径，可查询（year=0）。"""
        result = parse_query_input("GB/T 12")
        assert result.kind == KIND_NUMBER
        assert result.queryable
        assert result.parsed is not None and result.parsed["year"] == 0


class TestMultiline:
    """多行粘贴：每行一个条目，分别解析且保持顺序。"""

    def test_split_each_line(self) -> None:
        raw = "GB/T 1-2020\n\nTSG 气瓶安全技术规程 23-2021\n气瓶安全技术规程\n12345"
        items = split_query_inputs(raw)
        assert [item.kind for item in items] == [
            KIND_NUMBER,
            KIND_MIXED,
            KIND_NAME_ONLY,
            KIND_UNRECOGNIZED,
        ]
        assert items[1].original == "TSG 气瓶安全技术规程 23-2021"
        assert items[1].normalized == "TSG 23-2021"

    def test_empty_raw(self) -> None:
        assert split_query_inputs(None) == []
        assert split_query_inputs("") == []
        assert split_query_inputs("\n \n\t\n") == []


class TestContract:
    """形态闭集与归一化契约。"""

    def test_kinds_closed_set(self) -> None:
        assert set(QUERY_INPUT_KINDS) == {KIND_NUMBER, KIND_MIXED, KIND_NAME_ONLY, KIND_UNRECOGNIZED}

    def test_normalize_query_text(self) -> None:
        assert normalize_query_text("ＡＢ／Ｔ　１—２０２０") == "AB/T 1-2020"
