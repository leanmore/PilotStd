# 模块：测试/归档失败分类与逐条结果脚本
"""归档/规范化失败分类（D-01）与结构化逐条结果（D-06）。

覆盖：
1. `failed_items` 4 列契约不变，`error_type` 不再是恒 `unknown`（映射到通知已登记枚举）；
2. 扩展键 `number / reason_code / reason` 供 notif-hardening 合并后接线；
3. `organizer.organize()` 产出 `result["items"]`（moved / failed / skipped_no_source / 待确认）；
4. `archive_complete` 载荷透出 `items` / `failed_items` / `partial`（D-05/D-06 数据已备好）。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pilotstd.manager.facade._organize_notify import notify_archive_complete
from pilotstd.manager.facade._organize_payloads import build_failed_item
from pilotstd.manager.organize.organizer import OrganizerCore
from pilotstd.manager.organize.result_items import (
    OUTCOME_FAILED,
    OUTCOME_MOVED,
    OUTCOME_NO_SOURCE,
    OUTCOME_PENDING_CONFIRM,
    build_failed_payload,
)
from pilotstd.models import ParsedStdInfo


def _parsed(number: int = 1, code: str = "GB/T", year: int = 2020, source: str = "") -> ParsedStdInfo:
    return ParsedStdInfo(
        raw_filename="GB_T 1-2020.pdf",
        source_path=source,
        logical_code=code,
        number=number,
        year=year,
        std_name="测试标准",
    )


# ── 一、failed_items 分类（D-01）──


@pytest.mark.parametrize(
    ("message", "expected_type", "expected_reason"),
    [
        ("跳过（无源文件）", "not_found", "file_missing"),
        ("标准号无法解析: GB_T xx", "parse", "parse_error"),
        ("归档超时：文件未被归档器登记进索引", "timeout", "timeout"),
        ("网络异常: connection reset", "network", "network"),
        ("权限不足：文件被占用", "unknown", "permission"),
        ("无法计算目标路径", "unknown", "move_error"),
        ("其他未知异常", "unknown", "other"),
    ],
)
def test_failed_item_classification(message: str, expected_type: str, expected_reason: str) -> None:
    item = build_failed_item(_parsed(), message)
    assert item is not None
    # 4 列契约保持不变（通知构建器按这些键渲染）
    assert {"standard_number", "standard_name", "error_type", "error_message"} <= set(item)
    assert item["error_type"] == expected_type
    # 扩展键：真实分类机器码 + 可读原因
    assert item["reason_code"] == expected_reason
    assert item["reason"]
    assert item["number"] == "GB/T 1-2020"


def test_failed_payload_keeps_standard_name_fallback() -> None:
    """名称缺失时 4 列口径用 '-'（与既有 failed_items 行渲染一致）。"""
    parsed = _parsed()
    parsed.std_name = ""
    item = build_failed_payload(parsed, "权限不足")
    assert item is not None
    assert item["standard_name"] == "-"


def test_failed_item_without_parsed_returns_none() -> None:
    assert build_failed_item(None, "x") is None


# ── 二、organizer 结构化逐条结果（D-06）──


class _FakeMover:
    """最小 mover：normalize/filename + move（可注入失败）。"""

    def __init__(self, root: Path, fail_numbers: set[int] | None = None) -> None:
        self.root = root
        self.fail_numbers = fail_numbers or set()

    def normalize_filename(self, parsed: ParsedStdInfo) -> str:
        return str(self.root / f"GB_{parsed.number}-{parsed.year}.pdf")

    def move_to_code_dir(self, src: str, parsed: ParsedStdInfo, on_exists: str = "skip") -> str | None:
        if parsed.number in self.fail_numbers:
            return None
        dst = self.normalize_filename(parsed)
        Path(dst).parent.mkdir(parents=True, exist_ok=True)
        Path(src).rename(dst)
        return dst


def _organizer(tmp_path: Path, mover: _FakeMover) -> OrganizerCore:
    cfg = {"storage.root_dir": str(tmp_path / "lib"), "scan.code_mapping": {}}
    return OrganizerCore(cfg, file_index=None, dir_builder=None, file_mover=mover)


def test_organize_emits_structured_items(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("STANDARD_ROOT", str(tmp_path / "lib"))
    src_ok = tmp_path / "ok.pdf"
    src_ok.write_bytes(b"%PDF-1.4 ok")
    src_fail = tmp_path / "fail.pdf"
    src_fail.write_bytes(b"%PDF-1.4 fail")

    mover = _FakeMover(tmp_path / "lib", fail_numbers={2})
    org = _organizer(tmp_path, mover)
    moved = _parsed(number=1, source=str(src_ok))
    failed = _parsed(number=2, source=str(src_fail))
    no_source = _parsed(number=3, source=str(tmp_path / "missing.pdf"))
    pending = _parsed(number=4, source=str(tmp_path / "pending.pdf"))
    pending.next_action = "pending"

    result = org.organize([moved, failed, no_source, pending])
    items = {item["number"]: item for item in result["items"]}

    assert items["GB/T 1-2020"]["outcome"] == OUTCOME_MOVED
    assert items["GB/T 1-2020"]["status"] == "archived"
    assert items["GB/T 1-2020"]["to"].endswith("GB_1-2020.pdf")
    assert items["GB/T 1-2020"]["duration_ms"] >= 0

    assert items["GB/T 2-2020"]["outcome"] == OUTCOME_FAILED
    assert items["GB/T 2-2020"]["status"] == "failed"
    assert items["GB/T 2-2020"]["reason_code"] == "move_error"

    assert items["GB/T 3-2020"]["outcome"] == OUTCOME_NO_SOURCE
    assert items["GB/T 3-2020"]["reason_code"] == "file_missing"
    assert items["GB/T 4-2020"]["outcome"] == OUTCOME_PENDING_CONFIRM

    # 旧的字符串 details 仍保留（向后兼容：API/日志消费方不必一次性切换）
    assert any("无源文件" in detail for detail in result["details"])


def test_organize_word_permission_error_is_classified(tmp_path: Path, monkeypatch) -> None:
    """Word 归档 PermissionError：失败明细 error_type 不再恒 unknown（D-01 关键出口）。"""
    monkeypatch.setenv("STANDARD_ROOT", str(tmp_path / "lib"))
    monkeypatch.setattr(
        "pilotstd.manager.organize.organizer._is_word_or_template", lambda src: src.endswith(".doc")
    )
    src = tmp_path / "word.doc"
    src.write_bytes(b"doc")
    org = _organizer(tmp_path, _FakeMover(tmp_path / "lib"))

    def _boom(*args, **kwargs):
        raise PermissionError("[Errno 13] Permission denied")

    monkeypatch.setattr("pilotstd.manager.organize.organizer.safe_move", _boom)
    result = org.organize([_parsed(number=9, source=str(src))])

    assert result["failed"] == 1
    failed_item = result["failed_items"][0]
    assert failed_item["reason_code"] == "permission"
    assert failed_item["error_type"] in {"not_found", "parse", "network", "timeout", "unknown"}
    # 逐条结果同样带分类，供 API/UI 展示"为什么失败"
    assert result["items"][0]["reason_code"] == "permission"
    assert result["items"][0]["outcome"] == OUTCOME_FAILED


# ── 三、归档完成通知载荷（数据已备好，构建器待接线）──


def _fake_core() -> SimpleNamespace:
    notification_mgr = MagicMock()
    return SimpleNamespace(notification_mgr=notification_mgr)


def test_archive_complete_payload_carries_structured_items(tmp_path: Path) -> None:
    core = _fake_core()
    result = {
        "moved": 1,
        "failed": 1,
        "skipped_exists": 0,
        "details": [],
        "failed_items": [
            {
                "standard_number": "GB/T 2-2020",
                "standard_name": "乙",
                "error_type": "unknown",
                "reason_code": "permission",
                "reason": "权限不足",
            }
        ],
        "items": [
            {"number": "GB/T 1-2020", "name": "甲", "outcome": "moved"},
            {"number": "GB/T 2-2020", "name": "乙", "outcome": "failed", "reason_code": "permission"},
        ],
    }
    notify_archive_complete(
        core,
        [_parsed(number=1), _parsed(number=2)],
        result,
        SimpleNamespace(),
        "arch:test",
        elapsed_ms=1234,
    )
    core.notification_mgr.send_event.assert_called_once()
    event, payload = core.notification_mgr.send_event.call_args[0]
    assert event == "archive_complete"
    # D-06：结构化逐条结果随载荷发出（构建器接线前即可被日志/下游消费）
    assert payload["items"] == result["items"]
    assert payload["failed_items"] == result["failed_items"]
    # D-05：partial 派生标记（级别语义由 notif-hardening 的 N-02 分支接线）
    assert payload["partial"] is True
    assert payload["total"] == 2
    assert payload["success"] == 1
    assert payload["failed"] == 1


def test_archive_complete_payload_not_partial_when_all_moved() -> None:
    core = _fake_core()
    notify_archive_complete(
        core,
        [_parsed(number=1)],
        {"moved": 1, "failed": 0, "details": [], "failed_items": [], "items": []},
        SimpleNamespace(),
        "arch:test2",
        elapsed_ms=10,
    )
    payload = core.notification_mgr.send_event.call_args[0][1]
    assert payload["partial"] is False
