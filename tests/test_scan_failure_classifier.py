# 模块：测试/扫描未识别文件原因分类（Defect-2）
"""扫描"无法识别"原因分类器契约（2026-12-02，v0.254.0）。

生产 scan_complete（804 文件 / 757 成功 / 29 无法识别）把 PDF/DOC/DOCX 全部写成
"文件格式无法识别"，但这些格式本就被支持——真实原因是标准号识别失败。本测试用生产
取证中的 10 个文件形态做表驱动：

- 6 个（0.250 的 B1 容错解析已生效）：ANSI API 610-2004 / API 617 / HG 20592-1997 /
  TSG 07-2019 / TSG Z8002 / TSG ZC001 → **应解析成功**，不进 failed_files；
- 4 个：标准号缺年份（TSG 21 …）、公告/文号、非标准资料 → 应被**分类**，而不是"格式错误"。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from pilotstd.i18n import t
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.filename_classifier import (
    REASON_ANNOUNCEMENT_DOCUMENT,
    REASON_MISSING_YEAR,
    REASON_NON_STANDARD_MATERIAL,
    REASON_UNRECOGNIZED_STANDARD_NUMBER,
    REASON_UNSUPPORTED_EXTENSION,
    classify_reason_code,
    classify_reason_text,
    reason_text,
)
from pilotstd.scan.parser import StandardParser

_PARSER = StandardParser(build_code_mapping())

# (文件名, 解析器是否命中, 期望原因码或 None)
_PROD_FILES = [
    ("ANSI API 610-2004 离心泵.pdf", True, None),
    ("API 617 轴流压缩机.pdf", True, None),
    ("HG 20592-1997 钢制管法兰.pdf", True, None),
    ("TSG 07-2019 特种设备生产和充装单位许可规则.pdf", True, None),
    ("TSG Z8002-2022 特种设备检验人员考核规则.docx", True, None),
    ("TSG ZC001-2009 锅炉压力容器专用钢板.pdf", True, None),
    ("TSG 21 固定式压力容器安全技术监察规程.pdf", False, REASON_MISSING_YEAR),
    ("关于征求国家标准意见的函〔2024〕15号.pdf", False, REASON_ANNOUNCEMENT_DOCUMENT),
    ("2023年第5号公告.pdf", False, REASON_ANNOUNCEMENT_DOCUMENT),
    ("压力容器标准对照表.pdf", False, REASON_NON_STANDARD_MATERIAL),
]


@pytest.mark.parametrize(
    ("filename", "parses", "expected_reason"),
    _PROD_FILES,
    ids=[case[0] for case in _PROD_FILES],
)
def test_production_ten_files(filename: str, parses: bool, expected_reason: str | None) -> None:
    """生产 10 文件表驱动：6 个可解析；4 个按真实原因分类（非"格式错误"）。"""
    parsed = _PARSER.parse(filename) is not None
    assert parsed is parses, f"{filename} 解析结果应={parses}"
    if expected_reason is None:
        return
    assert classify_reason_code(filename) == expected_reason


def test_unsupported_extension_is_not_standard_number_problem() -> None:
    """.zip/.rar/.xls/.png 等扩展名 → "文件格式不支持"（与标准号识别失败区分）。"""
    for filename in ("标准资料.zip", "标准打包.rar", "对照表.xls", "截图.png"):
        assert classify_reason_code(filename) == REASON_UNSUPPORTED_EXTENSION


def test_supported_extensions_override() -> None:
    """调用方传入 scan.extensions 时按实际配置判定（.txt 默认支持）。"""
    assert classify_reason_code("说明.txt") == REASON_UNRECOGNIZED_STANDARD_NUMBER
    assert classify_reason_code("说明.txt", [".pdf", ".doc"]) == REASON_UNSUPPORTED_EXTENSION


def test_fallback_reason_for_unknown_name() -> None:
    """无标准号/无资料/公告特征的普通文件名 → 兜底"标准号无法识别"。"""
    assert classify_reason_code("未命名扫描件 20240115.pdf") == REASON_UNRECOGNIZED_STANDARD_NUMBER


def test_reason_text_is_localized_and_not_machine_key() -> None:
    """原因码不直接展示；文案来自三语 i18n，且不出现"格式无法识别"的旧误报。"""
    text = reason_text(REASON_MISSING_YEAR)
    assert text == t("notification.scan.scan_complete.reason.missing_year")
    assert text != REASON_MISSING_YEAR
    assert "文件格式无法识别" not in text


# ════════════════════════════════════════════════════════════════════
# _scan.py 集成：两条扫描路径都使用分类器（不再硬编码原因）
# ════════════════════════════════════════════════════════════════════


def _make_file(filename: str):
    file_info = MagicMock()
    file_info.filename = filename
    file_info.full_path = f"/scan/{filename}"
    return file_info


def _make_handler(parse_results: list):
    from pilotstd.manager.facade._scan import ScanHandler

    core = MagicMock()
    core.scanner = MagicMock()
    core.scanner.supported_exts = [".pdf", ".doc", ".docx", ".txt"]
    core.scanner.scan.return_value = MagicMock(
        files=[_make_file(name) for name, _ in parse_results],
        skipped_dirs=[],
    )
    core.parser = MagicMock()
    core.parser.parse.side_effect = [result for _, result in parse_results]
    core.notification_mgr = MagicMock()
    core.last_skipped_dirs = []
    core.parsed_results = []
    core.db = MagicMock()
    core.cfg = MagicMock()
    return ScanHandler(core), core


def _scan_complete_payload(core) -> dict:
    for call in core.notification_mgr.send_event.call_args_list:
        if call[0][0] == "scan_complete":
            return call[0][1]
    raise AssertionError("未发送 scan_complete")


def _parsed_info():
    info = MagicMock()
    info.logical_code = "GB"
    info.number = 50517
    info.year = 2010
    info.part = None
    return info


def test_scan_directory_uses_classifier_reasons() -> None:
    """scan_directory：失败原因来自分类器（缺年份/公告），不再是"文件格式无法识别"。"""
    handler, core = _make_handler(
        [
            ("GB 50517-2010 管道验收规范.pdf", _parsed_info()),
            ("TSG 21 固定式压力容器安全技术监察规程.pdf", None),
            ("2023年第5号公告.pdf", None),
        ]
    )
    handler.scan_directory("/scan")
    payload = _scan_complete_payload(core)
    reasons = {item["path"]: item["reason"] for item in payload["failed_files"]}
    assert reasons["/scan/TSG 21 固定式压力容器安全技术监察规程.pdf"] == t(
        "notification.scan.scan_complete.reason.missing_year"
    )
    assert reasons["/scan/2023年第5号公告.pdf"] == t(
        "notification.scan.scan_complete.reason.announcement_document"
    )
    assert "文件格式无法识别" not in reasons.values()
    assert payload["failed"] == 2


def test_scan_directory_stream_uses_same_classifier() -> None:
    """流式扫描与普通扫描共用同一分类器（两条路径契约一致）。"""
    handler, core = _make_handler(
        [
            ("压力容器标准对照表.pdf", None),
            ("TSG Z8002-2022 检验人员考核规则.pdf", _parsed_info()),
        ]
    )
    handler.scan_directory_stream("/scan")
    payload = _scan_complete_payload(core)
    reasons = {item["path"]: item["reason"] for item in payload["failed_files"]}
    assert reasons["/scan/压力容器标准对照表.pdf"] == t(
        "notification.scan.scan_complete.reason.non_standard_material"
    )


def test_failed_files_contract_only_path_and_reason() -> None:
    """`failed_files` 只保留 path/reason 契约（不把分类中间字段漏给通知载荷）。"""
    handler, core = _make_handler(
        [
            ("GB 50517-2010 管道验收规范.pdf", _parsed_info()),
            ("未命名扫描件.pdf", None),
        ]
    )
    handler.scan_directory("/scan")
    payload = _scan_complete_payload(core)
    assert payload["failed_files"] == [
        {"path": "/scan/未命名扫描件.pdf", "reason": classify_reason_text("未命名扫描件.pdf")}
    ]
    assert set(payload["failed_files"][0]) == {"path", "reason"}


# 让 `classify_reason_text` 契约在 `_scan.py` 之外也可被独立测试
def test_classify_reason_text_matches_code_and_text() -> None:
    filename = "TSG 21 固定式压力容器安全技术监察规程.pdf"
    assert classify_reason_text(filename) == reason_text(classify_reason_code(filename))
