# tests/unit/scan/parser/test_alias_canonical.py
"""扫描解析器对双体系/采纳族/团体缩写的识别与归一（v0.265.0）。

契约：
- 文件名里的 `ANSI API` / `ANSI/API` 归一到 `API`；`NBSHT`→`NB/SH/T`、`JBZQ`→`JB/ZQ`；
- 原始代号写 `raw_logical_code`（展示/回查），canonical 写 `canonical_code`（检索）；
- EN 采纳族（`BS EN`/`BS EN ISO`）**保留原前缀**（既有 DB 键），只在 canonical_code 暴露 EN ISO；
- 常规 GB/T 解析不回归。
"""

from __future__ import annotations

import pytest

from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser


@pytest.fixture(scope="module")
def parser() -> StandardParser:
    return StandardParser(build_code_mapping())


class TestDualSystem:
    @pytest.mark.parametrize("filename", ["ANSI API 610-2004.pdf", "ANSI/API 610-2004.pdf"])
    def test_ansi_api_snaps_to_api(self, parser: StandardParser, filename: str) -> None:
        info = parser.parse(filename)
        assert info is not None
        assert info.logical_code == "API"
        assert info.raw_logical_code in ("ANSI API", "ANSI/API")
        assert info.canonical_code == "API"
        assert info.number == 610 and info.year == 2004

    def test_api_std_noise_still_num_prefix(self, parser: StandardParser) -> None:
        info = parser.parse("API STD 610-2004.pdf")
        assert info is not None
        assert info.logical_code == "API"
        assert info.num_prefix == "STD"


class TestAbbrevCodes:
    def test_nbsht_canonical(self, parser: StandardParser) -> None:
        info = parser.parse("NBSHT 137-2013.pdf")
        assert info is not None
        assert info.logical_code == "NB/SH/T"
        assert info.raw_logical_code == "NBSHT"
        assert info.canonical_code == "NB/SH/T"

    def test_jbzq_canonical(self, parser: StandardParser) -> None:
        info = parser.parse("JBZQ 4763-2006.pdf")
        assert info is not None
        assert info.logical_code == "JB/ZQ"
        assert info.raw_logical_code == "JBZQ"

    def test_tccsas_canonical(self, parser: StandardParser) -> None:
        info = parser.parse("TCCSAS 15-2022.pdf")
        assert info is not None
        assert info.logical_code == "T/CCSAS"
        assert info.canonical_code == "T/CCSAS"


class TestAdoptionFamily:
    def test_bs_en_keeps_prefix(self, parser: StandardParser) -> None:
        info = parser.parse("BS EN 1092.1-2018.pdf")
        assert info is not None
        assert info.logical_code == "BS EN"
        assert info.canonical_code == "BS EN"
        assert info.number == 1092 and info.part == 1

    def test_bs_en_iso_keeps_prefix_but_canonical_en_iso(self, parser: StandardParser) -> None:
        info = parser.parse("BS EN ISO 16852-2016.pdf")
        assert info is not None
        assert info.logical_code == "BS EN ISO"
        assert info.canonical_code == "EN ISO"


class TestRegression:
    def test_gb_t_normal_unchanged(self, parser: StandardParser) -> None:
        info = parser.parse("GBT 150.1-2024.pdf")
        assert info is not None
        assert info.logical_code == "GB/T"
        assert info.canonical_code == "GB/T"
        assert info.part == 1 and info.year == 2024

    def test_unknown_code_untouched(self, parser: StandardParser) -> None:
        info = parser.parse("ISO 9001-2015.pdf")
        assert info is not None
        assert info.logical_code == "ISO"
        assert info.canonical_code == "ISO"


class TestScanMatchCandidates:
    """扫描四要素匹配：归一后代号 + 原始代号都要能对上存量 `standards.code`。"""

    def test_nbsht_candidates_include_both_forms(self, parser: StandardParser) -> None:
        from pilotstd.manager.scheduled_service import _scan_code_candidates

        info = parser.parse("NBSHT 137-2013.pdf")
        assert info is not None
        assert _scan_code_candidates(info) == ["NB/SH/T", "NBSHT"]

    def test_gb_candidates_single(self, parser: StandardParser) -> None:
        from pilotstd.manager.scheduled_service import _scan_code_candidates

        info = parser.parse("GBT 150.1-2024.pdf")
        assert info is not None
        assert _scan_code_candidates(info) == ["GB/T"]
