# tests/unit/core/test_std_code_alias.py
"""标准代号归一/别名层（`pilotstd/core/std_code_alias.py`）单测。

覆盖用户 2026-12-04 确认的四类问题：
- 双体系（ANSI API = API）：`ANSI/API`/`ANSI API`/`API STD` → `API`；
- EN 采纳族：`BS EN`/`DIN EN` 保留自身，`BS EN ISO` → `EN ISO`，检索变体含 `ISO`；
- 团体/行业缩写：`NBSHT ↔ NB/SH/T`、`JBZQ ↔ JB/ZQ`、`T/CCSAS ↔ TCCSAS`；
- 噪音/脏数据：前导空格、`WORD ` 非法前缀（只标记 `dirty_prefix`，不猜标准号）。
"""

from __future__ import annotations

import pytest

from pilotstd.core.std_code_alias import (
    MAX_ALIAS_RETRY,
    MAX_PART_RETRY,
    alias_issue,
    canonical_code,
    canonicalize_std_number,
    code_variants,
    parser_code,
    part_fallback_candidates,
    query_code_candidates,
)
from pilotstd.core.std_utils import parse_std_number


class TestCanonicalCode:
    @pytest.mark.parametrize(
        "raw, expected",
        [
            ("ANSI/API", "API"),
            ("ANSI API", "API"),
            ("ansi api", "API"),
            ("API STD", "API"),
            ("API SPEC", "API"),
            ("NBSHT", "NB/SH/T"),
            ("NB/SH/T", "NB/SH/T"),
            ("JBZQ", "JB/ZQ"),
            ("JB/ZQ", "JB/ZQ"),
            ("TCCSAS", "T/CCSAS"),
            ("T/CCSAS", "T/CCSAS"),
            ("BS EN", "BS EN"),
            ("DIN EN", "DIN EN"),
            ("EN", "EN"),
            ("BS EN ISO", "EN ISO"),
            ("DIN EN ISO", "EN ISO"),
        ],
    )
    def test_known_aliases(self, raw: str, expected: str) -> None:
        assert canonical_code(raw) == expected

    def test_unknown_code_only_normalized(self) -> None:
        """未登记代号不猜：GB/T、ISO、ASME BPVC 原样（仅大小写/空白归一）。"""
        assert canonical_code("GB/T") == "GB/T"
        assert canonical_code("gb/t") == "GB/T"
        assert canonical_code("ISO") == "ISO"
        assert canonical_code("  BS   EN  ") == "BS EN"
        assert canonical_code("ASME BPVC") == "ASME BPVC"
        assert canonical_code("") == ""

    def test_canonical_is_idempotent(self) -> None:
        for raw in ("ANSI/API", "NBSHT", "JBZQ", "BS EN ISO", "GB/T"):
            once = canonical_code(raw)
            assert canonical_code(once) == once


class TestCodeVariants:
    def test_original_written_first_and_order_kept(self) -> None:
        assert code_variants("ANSI API") == ("ANSI API", "API", "ANSI/API", "API STD")
        assert code_variants("NBSHT") == ("NBSHT", "NB/SH/T")
        assert code_variants("JBZQ") == ("JBZQ", "JB/ZQ")

    def test_adoption_family_variants(self) -> None:
        """BS EN 规范写法不变，但检索变体覆盖 EN / 其它成员国前缀。"""
        assert code_variants("BS EN") == ("BS EN", "EN", "DIN EN", "NF EN")
        assert code_variants("BS EN ISO") == ("BS EN ISO", "EN ISO", "ISO", "DIN EN ISO")

    def test_no_alias_code_returns_single_variant(self) -> None:
        assert code_variants("GB/T") == ("GB/T",)
        assert code_variants("") == ()

    def test_dedup_and_bounded(self) -> None:
        variants = code_variants("ANSI/API")
        assert len(variants) == len(set(variants))
        assert query_code_candidates("ANSI/API", limit=2) == ("ANSI/API", "API")
        assert len(query_code_candidates("BS EN", limit=MAX_ALIAS_RETRY + 1)) == MAX_ALIAS_RETRY + 1


class TestParserCode:
    def test_dual_system_and_abbrev_snap_to_canonical(self) -> None:
        assert parser_code("ANSI API") == "API"
        assert parser_code("NBSHT") == "NB/SH/T"
        assert parser_code("JBZQ") == "JB/ZQ"
        assert parser_code("TCCSAS") == "T/CCSAS"

    def test_adoption_family_keeps_prefix(self) -> None:
        """`BS EN ISO` 是合法独立写法（也是既有 DB 键），扫描入库不得改写成 EN ISO。"""
        assert parser_code("BS EN") == "BS EN"
        assert parser_code("BS EN ISO") == "BS EN ISO"
        assert parser_code("DIN EN ISO") == "DIN EN ISO"


class TestAliasIssue:
    def test_dirty_leading_space(self) -> None:
        assert alias_issue(" 19001-2020", "") == "dirty_spacing"

    def test_dirty_extra_space(self) -> None:
        assert alias_issue("GB/T  150-2024", "GB/T") == "dirty_spacing"

    def test_dirty_illegal_prefix_not_guessed(self) -> None:
        assert alias_issue("WORD 3503-2017", "WORD") == "dirty_prefix"

    def test_dirty_dash(self) -> None:
        assert alias_issue("GB/T 150—2024", "GB/T") == "dirty_dash"

    def test_alias_and_adoption_family(self) -> None:
        assert alias_issue("NBSHT 137-2013", "NBSHT") == "alias"
        assert alias_issue("BS EN 1092-1-2018", "BS EN") == "adoption_family"
        assert alias_issue("GB/T 150-2024", "GB/T") == ""


class TestParseStdNumberEnriched:
    def test_old_keys_unchanged_new_fields_added(self) -> None:
        parsed = parse_std_number("GB/T 22101.1-2026")
        assert parsed is not None
        assert parsed["raw_code"] == "GB/T"
        assert parsed["code"] == "GBT"
        assert parsed["number"] == 22101
        assert parsed["part"] == 1
        assert parsed["year"] == 2026
        assert parsed["canonical_code"] == "GB/T"
        assert parsed["code_variants"] == ("GB/T",)
        assert parsed["alias_issue"] == ""

    def test_dual_system_parse(self) -> None:
        parsed = parse_std_number("ANSI API 610-2004")
        assert parsed is not None
        assert parsed["raw_code"] == "ANSI API"
        assert parsed["canonical_code"] == "API"
        assert parsed["alias_issue"] == "alias"

    def test_abbrev_parse(self) -> None:
        parsed = parse_std_number("NBSHT 137-2013")
        assert parsed is not None
        assert parsed["canonical_code"] == "NB/SH/T"
        parsed_jb = parse_std_number("JBZQ 4763-2006")
        assert parsed_jb is not None and parsed_jb["canonical_code"] == "JB/ZQ"

    def test_dirty_prefix_is_marked_but_not_guessed(self) -> None:
        parsed = parse_std_number("WORD 3503-2017")
        assert parsed is not None
        assert parsed["raw_code"] == "WORD"
        assert parsed["alias_issue"] == "dirty_prefix"

    def test_unparseable_returns_none(self) -> None:
        assert parse_std_number(" 19001-2020") is None


class TestCanonicalizeStdNumber:
    def test_fullwidth_dash_normalized(self) -> None:
        parsed = canonicalize_std_number("GB/T 150—2024")
        assert parsed is not None
        assert parsed["number"] == 150 and parsed["year"] == 2024
        assert parsed["alias_issue"] == "dirty_dash"

    def test_alias_fields_present(self) -> None:
        parsed = canonicalize_std_number("NBSHT 137-2013")
        assert parsed is not None
        assert parsed["canonical_code"] == "NB/SH/T"
        assert parsed["code_variants"][0] == "NBSHT"

    def test_empty_returns_none(self) -> None:
        assert canonicalize_std_number("") is None
        assert canonicalize_std_number("   ") is None


class TestPartFallbackCandidates:
    def test_prefer_part_one_then_ordered(self) -> None:
        assert part_fallback_candidates([2, 1, 3]) == (1, 2)
        assert part_fallback_candidates([5, 3]) == (3, 5)

    def test_at_most_two(self) -> None:
        assert len(part_fallback_candidates([1, 2, 3, 4])) <= MAX_PART_RETRY

    def test_invalid_inputs_return_empty(self) -> None:
        assert part_fallback_candidates(None) == ()
        assert part_fallback_candidates([]) == ()
        assert part_fallback_candidates([0, -1, True, "1", 2.5]) == ()
