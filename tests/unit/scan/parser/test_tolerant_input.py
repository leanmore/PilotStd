# tests/unit/scan/parser/test_tolerant_input.py
"""B1：解析器接入 0.241 输入容错（名称+编号混输文件名）回归。

背景：Win 扫描/CSV 链走 `StandardParser.parse`，此前对
`TSG 气瓶安全技术规程 23-2021.pdf` 返回 None（严格通道要求代号紧邻编号）；
0.241 的容错只进 `std_utils.parse_std_number`。B1 在解析器严格通道全部失败后
回退该唯一实现，命中则用规范编号构建 ParsedStdInfo，并保留原文件名用于展示。
"""

from __future__ import annotations

from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser


def _parser() -> StandardParser:
    return StandardParser(build_code_mapping())


class TestMixedWithName:
    def test_name_before_number_is_parsed(self) -> None:
        """`TSG 气瓶安全技术规程 23-2021.pdf` → 规范编号 `TSG 23-2021`（B1 核心用例）。"""
        parsed = _parser().parse("TSG 气瓶安全技术规程 23-2021.pdf")
        assert parsed is not None
        assert parsed.logical_code == "TSG"
        assert parsed.number == 23
        assert parsed.year == 2021
        assert parsed.get_full_number() == "TSG 23-2021"

    def test_original_filename_kept_for_display(self) -> None:
        """命中后保留原串（raw_filename/source_name）用于展示，std_name 不写入混输串。"""
        parsed = _parser().parse("TSG 气瓶安全技术规程 23-2021.pdf")
        assert parsed is not None
        assert parsed.raw_filename == "TSG 气瓶安全技术规程 23-2021"
        assert parsed.source_name == "TSG 气瓶安全技术规程 23-2021"
        assert parsed.std_name == ""

    def test_noise_prefix_with_name_is_parsed(self) -> None:
        """噪声+名称+编号：内嵌编号抽取后仍命中规范编号。"""
        parsed = _parser().parse("【公告】TSG 气瓶安全技术规程 23-2021.pdf")
        assert parsed is not None
        assert parsed.get_full_number() == "TSG 23-2021"


class TestExistingBehaviourUnchanged:
    def test_pure_number_filename(self) -> None:
        """纯编号文件名走严格通道，行为不变。"""
        parsed = _parser().parse("GB/T 1.1-2020.pdf")
        assert parsed is not None
        assert parsed.get_full_number() == "GB/T 1.1-2020"

    def test_name_after_number_keeps_std_name(self) -> None:
        """编号后带名称的既有解析（尾部名称）行为不变。"""
        parsed = _parser().parse("GB/T 1.1-2020 标准化导则.pdf")
        assert parsed is not None
        assert parsed.get_full_number() == "GB/T 1.1-2020"
        assert parsed.std_name == "标准化导则"

    def test_pure_name_still_unrecognized(self) -> None:
        """纯名称不含编号 → 仍返回 None（名称查询属 B2 聚合搜索，不在解析链硬猜）。"""
        assert _parser().parse("气瓶安全技术规程.pdf") is None
        assert _parser().parse("标准名称 2020.pdf") is None

    def test_unmatchable_still_none(self) -> None:
        """完全无法识别的输入保持 None（失败日志契约不变）。"""
        assert _parser().parse("___unmatchable___.xyz") is None
