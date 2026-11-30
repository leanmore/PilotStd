# 模块：测试/管道逐条状态脚本
"""管道逐条状态机与失败分类（颗粒度审计批次3 D-01/D-05）表驱动测试。

覆盖：
1. 状态枚举/阶段归属的稳定性（API/DB/前端共用机器键，不允许随意改名）；
2. 批级 `partial` 判定（有成功且有失败 ⇒ partial；全失败 ⇒ failed；无失败 ⇒ completed）；
3. 归档/规范化失败分类：文案矩阵 → reason_code；
4. `reason_code` → 通知 4 列 `error_type` 的兼容映射（闭合在通知构建器已登记的 5 个取值内）；
5. 三语 i18n 文案齐备（缺键会退回机器键，用户不可读）。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pilotstd.task.item_status import (
    ALL_ITEM_STATUSES,
    ARCHIVE_REASONS,
    FAILURE_STATUSES,
    REASON_CONFLICT,
    REASON_FILE_MISSING,
    REASON_MOVE,
    REASON_OTHER,
    REASON_PARSE,
    REASON_PERMISSION,
    REASON_TIMEOUT,
    STATUS_ARCHIVED,
    STATUS_ARCHIVING,
    STATUS_DOWNLOADED,
    STATUS_DOWNLOADING,
    STATUS_FAILED,
    STATUS_FOUND,
    STATUS_NORMALIZED,
    STATUS_NORMALIZING,
    STATUS_NOT_FOUND,
    STATUS_PENDING,
    STATUS_QUERYING,
    STATUS_SKIPPED,
    SUCCESS_STATUSES,
    batch_status,
    classify_archive_exception,
    classify_archive_message,
    item_stage,
    legacy_error_type,
    normalize_status,
    reason_text,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
I18N_DIR = REPO_ROOT / "pilotstd" / "i18n"


# ── 一、状态机枚举 ──


def test_all_statuses_are_unique_and_complete() -> None:
    """状态集合无重复且覆盖审计要求的 12 态（多一个少一个都会让页面/API 漏态）。"""
    assert len(ALL_ITEM_STATUSES) == len(set(ALL_ITEM_STATUSES)) == 12
    assert {
        STATUS_PENDING,
        STATUS_QUERYING,
        STATUS_FOUND,
        STATUS_NOT_FOUND,
        STATUS_DOWNLOADING,
        STATUS_DOWNLOADED,
        STATUS_NORMALIZING,
        STATUS_NORMALIZED,
        STATUS_ARCHIVING,
        STATUS_ARCHIVED,
        STATUS_FAILED,
        STATUS_SKIPPED,
    } == set(ALL_ITEM_STATUSES)


@pytest.mark.parametrize(
    ("status", "stage"),
    [
        (STATUS_PENDING, "query"),
        (STATUS_QUERYING, "query"),
        (STATUS_FOUND, "query"),
        (STATUS_NOT_FOUND, "query"),
        (STATUS_DOWNLOADING, "download"),
        (STATUS_DOWNLOADED, "download"),
        (STATUS_NORMALIZING, "normalize"),
        (STATUS_NORMALIZED, "normalize"),
        (STATUS_ARCHIVING, "archive"),
        (STATUS_ARCHIVED, "archive"),
        (STATUS_FAILED, "other"),
        (STATUS_SKIPPED, "other"),
    ],
)
def test_item_stage_mapping(status: str, stage: str) -> None:
    assert item_stage(status) == stage


def test_normalize_status_falls_back_to_pending() -> None:
    """非法/空状态归一为 pending：宁可显示"待处理"，也不把脏值写进库。"""
    assert normalize_status("bogus") == STATUS_PENDING
    assert normalize_status(None) == STATUS_PENDING
    assert normalize_status(STATUS_ARCHIVED) == STATUS_ARCHIVED


def test_success_and_failure_sets_are_disjoint() -> None:
    """成功侧终态与失败侧不能重叠，否则批级 partial 判定自相矛盾。"""
    assert SUCCESS_STATUSES.isdisjoint(FAILURE_STATUSES)
    assert FAILURE_STATUSES == {STATUS_FAILED}


# ── 二、批级 partial（D-05）──


@pytest.mark.parametrize(
    ("by_status", "expected"),
    [
        ({"archived": 3}, "completed"),
        ({"archived": 2, "failed": 2}, "partial"),
        ({"normalized": 1, "failed": 1}, "partial"),
        ({"downloaded": 1, "failed": 1}, "partial"),
        ({"failed": 2}, "failed"),
        ({"archived": 0, "failed": 0}, "completed"),
        # 未命中/跳过不是失败：全部未收录仍是 completed（业务结论，不是链路故障）
        ({"not_found": 5}, "completed"),
        ({"skipped": 2, "archived": 1}, "completed"),
    ],
)
def test_batch_status_matrix(by_status: dict[str, int], expected: str) -> None:
    assert batch_status(by_status) == expected


# ── 三、归档/规范化失败分类（D-01）──


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("[Errno 13] Permission denied: 'D:/lib/a.pdf'", REASON_PERMISSION),
        ("权限不足：请关闭占用程序后重试", REASON_PERMISSION),
        ("跳过（无源文件）: GB/T 1-2020", REASON_FILE_MISSING),
        ("源文件不存在: /inbox/a.pdf", REASON_FILE_MISSING),
        ("归档超时：文件未被归档器登记进索引", REASON_TIMEOUT),
        ("Read timed out. (read timeout=30)", REASON_TIMEOUT),
        ("connection reset by peer", "network"),
        ("标准号无法解析: GB_T 5613-2026", REASON_PARSE),
        ("无法计算目标路径", REASON_MOVE),
        ("同名不同内容，待确认", REASON_CONFLICT),
        ("采标标准，版权受限，自动跳过", "adopted"),
        ("", REASON_OTHER),
        ("莫名其妙的其他失败", REASON_OTHER),
    ],
)
def test_classify_archive_message_matrix(message: str, expected: str) -> None:
    assert classify_archive_message(message) == expected


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (PermissionError("denied"), REASON_PERMISSION),
        (FileNotFoundError("no such file"), REASON_FILE_MISSING),
        (TimeoutError("timeout"), REASON_TIMEOUT),
        (ValueError("bad standard number"), REASON_PARSE),
        # 归档移动失败的典型形态就是 OSError，文案含 move → move_error（可操作原因）
        (OSError("move failed"), REASON_MOVE),
    ],
)
def test_classify_archive_exception_matrix(exc: BaseException, expected: str) -> None:
    """异常类型优先于文案：PermissionError/FileNotFoundError 比文本关键词更可靠。"""
    assert classify_archive_exception(exc) == expected


def test_classify_timeout_beats_parse_in_mixed_message() -> None:
    """生产样本「归档超时：…（标准号无法解析）」应归"超时"（用户处置=重试），不是解析。"""
    message = "归档超时：文件未被归档器登记进索引（标准号无法解析: GB/T 1-2020）"
    assert classify_archive_message(message) == REASON_TIMEOUT


# ── 四、通知 error_type 兼容映射 ──


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        (REASON_FILE_MISSING, "not_found"),
        (REASON_PARSE, "parse"),
        (REASON_TIMEOUT, "timeout"),
        ("network", "network"),
        ("not_found", "not_found"),
        (REASON_PERMISSION, "unknown"),
        (REASON_MOVE, "unknown"),
        ("no_adapter", "unknown"),
        ("", "unknown"),
    ],
)
def test_legacy_error_type_mapping(reason: str, expected: str) -> None:
    """error_type 必须落在通知构建器已登记的闭合集内（否则明细列退回"未知错误"）。"""
    assert legacy_error_type(reason) in {"not_found", "parse", "network", "timeout", "unknown"}
    assert legacy_error_type(reason) == expected


# ── 五、三语 i18n ──


def test_archive_reason_text_has_three_language_labels() -> None:
    """每个归档 reason 在三语包中都有文案；缺键会返回机器键（用户不可读）。"""
    packs = {
        lang: json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))
        for lang in ("zh_CN", "zh_TW", "en")
    }
    from pilotstd.i18n import get_language, set_language

    original = get_language()
    try:
        for lang in packs:
            set_language(lang)
            for reason in ARCHIVE_REASONS:
                key = f"notification.archive_failure_reason.{reason}"
                assert key in packs[lang], f"{lang} 缺 {key}"
                text = reason_text(reason)
                assert text and text != key, f"{lang} 的 {reason} 文案未翻译: {text!r}"
    finally:
        set_language(original)


def test_reason_text_unknown_falls_back_to_other() -> None:
    """未知 reason 不许把机器键漏给用户：回退 other 文案。"""
    from pilotstd.i18n import set_language

    original_text = reason_text("definitely-not-a-reason")
    assert original_text and "definitely" not in original_text
    set_language("en")
    try:
        assert reason_text("definitely-not-a-reason") == reason_text(REASON_OTHER)
    finally:
        set_language("zh_CN")
