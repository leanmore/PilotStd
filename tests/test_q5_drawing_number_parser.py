# tests/test_q5_drawing_number_parser.py
"""P2-18：工程图号不得被 StandardParser 判为标准号（0.274.13）。"""

from __future__ import annotations

from pilotstd.organizer.industry_lookup import build_code_mapping, get_folder_name
from pilotstd.scan.parser import StandardParser


def test_40_drawing_numbers_are_not_standard() -> None:
    parser = StandardParser(build_code_mapping())
    names = [f"{45000 + i}CV-DP01-{i:04d}.pdf" for i in range(40)]
    assert all(parser.parse(name) is None for name in names)


def test_normal_standard_still_parses() -> None:
    parser = StandardParser(build_code_mapping())
    info = parser.parse("GBT 1-2020 标准化工作导则.pdf")
    assert info is not None
    assert info.logical_code == "GB/T"


def test_t_folder_renamed() -> None:
    assert get_folder_name("T") == "T 团体标准"
    assert get_folder_name("T/CECS") == "T 团体标准"
