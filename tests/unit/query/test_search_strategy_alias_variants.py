# tests/unit/query/test_search_strategy_alias_variants.py
"""别名归一接入共享查询链路（`query/search_strategy.py`）的契约测试。

覆盖：
- `build_code_variants` 在既有 ASME/API/DIN 变体之外追加**别名变体**（原始→canonical→家族）；
- `match_result` 的代号比对按 canonical 归一等价（站点写 `ANSI/API 610` / `NBSHT 137`
  时不再被判 mismatch）——P-04 同类回归；
- GB/T 常规查询不回归（不产生多余变体）。
"""

from __future__ import annotations

import pytest

from pilotstd.query.search_strategy import MATCH_SCORE, build_code_variants, match_result


class TestBuildCodeVariantsAlias:
    def test_dual_system_variant_terms(self) -> None:
        variants = build_code_variants("ANSI/API", 610, 2004)
        assert variants == ["API 610-2004", "API STD 610-2004"]

    def test_abbrev_variant_terms(self) -> None:
        assert build_code_variants("NBSHT", 137, 2013) == ["NB/SH/T 137-2013"]
        assert build_code_variants("JBZQ", 4763, 2006) == ["JB/ZQ 4763-2006"]

    def test_adoption_family_variant_terms(self) -> None:
        variants = build_code_variants("BS EN", 1092, 2018, part=1)
        assert "EN 1092.1-2018" in variants
        assert "DIN EN 1092.1-2018" in variants

    def test_gb_unchanged_no_alias_variants(self) -> None:
        """旧行为回归：GB/T 没有别名家族，不产生任何额外变体、不放大请求。"""
        assert build_code_variants("GB/T", 150, 2024) == []

    def test_existing_asme_api_din_variants_kept(self) -> None:
        """既有变体生成不得被别名逻辑挤掉（回归保护）。"""
        asme = build_code_variants("ASME", 8, 2025, num_prefix="VIII", part=1)
        assert asme[0] == "ASME BPVC.VIII.1-2025"
        api = build_code_variants("API", 610, 2004)
        assert "API Std 610-2004" in api and "API Spec 610-2004" in api
        din = build_code_variants("DIN", 1092, 2018)
        assert "DIN EN 1092-2018" in din


class TestMatchResultCanonical:
    @pytest.mark.parametrize(
        "local_code, result_number, expected",
        [
            ("API", "ANSI/API 610-2004", "exact"),
            ("API", "ANSI API 610-2004", "exact"),
            ("API", "API STD 610-2004", "exact"),
            ("NBSHT", "NB/SH/T 137-2013", "exact"),
            ("NB/SH/T", "NBSHT 137-2013", "exact"),
            ("JBZQ", "JB/ZQ 4763-2006", "exact"),
            ("JS", "JB/ZQ 4763-2006", "mismatch"),
        ],
    )
    def test_alias_result_matches(self, local_code: str, result_number: str, expected: str) -> None:
        number = {"API": 610, "NBSHT": 137, "NB/SH/T": 137, "JBZQ": 4763, "JS": 4763}[local_code]
        year = 2004 if local_code == "API" else {"NBSHT": 2013, "NB/SH/T": 2013, "JBZQ": 2006, "JS": 2006}[local_code]
        ok, status = match_result(local_code, number, year, result_number_str=result_number)
        assert ok is (expected != "mismatch")
        assert status == expected
        assert MATCH_SCORE[status] >= 0

    def test_gb_regular_match_unchanged(self) -> None:
        ok, status = match_result("GB/T", 150, 2024, result_number_str="GB/T 150.1-2024")
        assert ok is True and status == "exact"
