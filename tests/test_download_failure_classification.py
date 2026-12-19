# 模块：测试/下载失败分类脚本
"""下载失败分类矩阵 / 可重试判定 / 引擎失败出口打标（推荐#6，2026-11-29）。

覆盖：
1. 文案 → reason_code 全矩阵（no_adapter / requires_hcno / adopted / network / auth /
   not_found / other）与未知文案归 other；
2. 可重试白名单（network/auth/other 可重试，其余不占重试预算）与退避参数 30s/2min/10min；
3. `DownloadTask.status` 语义：成功/跳过/采标跳过/文件已存在不误判为失败分类；
4. 引擎失败出口 `download_single` 统一产出 `reason_code`，未知异常归 other 且**不吞栈**；
5. 失败分组汇总（reason 计数 + 样本标准号）与三语 i18n 文案齐备。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from pilotstd.download.engine import DownloadEngine
from pilotstd.download.failures import (
    ALL_REASONS,
    MAX_QUEUE_ATTEMPTS,
    NON_RETRYABLE_REASONS,
    REASON_ADOPTED,
    REASON_AUTH,
    REASON_NETWORK,
    REASON_NO_ADAPTER,
    REASON_NOT_FOUND,
    REASON_OTHER,
    REASON_OUTBOUND_BLOCKED,
    REASON_REQUIRES_HCNO,
    RETRY_BACKOFF_SECONDS,
    RETRYABLE_REASONS,
    build_failure_groups,
    classify_message,
    classify_task,
    failure_reason_text,
    is_retryable,
    retry_backoff_seconds,
)
from pilotstd.download.models import (
    ADOPTED_SKIP_MESSAGE,
    DownloadStatus,
    DownloadTask,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
I18N_DIR = REPO_ROOT / "pilotstd" / "i18n"


# ── 1. 文案分类矩阵 ──


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # 能力边界 / 业务终态（不可重试）
        ("无法获取下载标识(hcno): GB/T 1-2020（openstd 搜索页未匹配到该标准号）", REASON_REQUIRES_HCNO),
        (ADOPTED_SKIP_MESSAGE, REASON_ADOPTED),
        ("采标标准版权受限（GB/T 7584.1-2026, source_site=cssn），无下载适配器", REASON_ADOPTED),
        ("非国标标准（代号=AQ/T, source_site=hbba），无下载适配器", REASON_NO_ADAPTER),
        ("国标 GB 未匹配到下载适配器（source_site=cssn）：openstd 下载适配器未注册", REASON_NO_ADAPTER),
        ("viewGb 第 1 轮返回非 PDF 内容", ""),
        # 瞬时故障（可重试）
        ("网络异常，将重试 (1/2): connection reset by peer", REASON_NETWORK),
        ("Read timed out. (read timeout=30)", REASON_NETWORK),
        ("HTTPSConnectionPool: Max retries exceeded with url", REASON_NETWORK),
        ("验证码提交失败（已重试）", REASON_AUTH),
        ("viewGb 返回空内容（会话未通过验证码，或该标准暂无全文）", REASON_AUTH),
        ("登录态失效，请重新登录", REASON_AUTH),
        # 不存在（不可重试）
        ("viewGb HTTP 404", REASON_NOT_FOUND),
        ("标准未收录", REASON_NOT_FOUND),
        # 无法判定
        ("", ""),
        ("莫名其妙的失败", ""),
    ],
)
def test_classify_message_matrix(message: str, expected: str) -> None:
    assert classify_message(message) == expected


def test_classify_task_status_semantics() -> None:
    """成功/待处理/文件已存在不算失败；采标跳过归 adopted；失败无文案归 other。"""
    success = DownloadTask(standard_number="GB/T 1-2020", status=DownloadStatus.SUCCESS)
    assert classify_task(success) == ""
    pending = DownloadTask(standard_number="GB/T 1-2020")
    assert classify_task(pending) == ""
    skipped_exists = DownloadTask(
        standard_number="GB/T 1-2020", status=DownloadStatus.SKIPPED, error_message="文件已存在，跳过下载"
    )
    assert classify_task(skipped_exists) == ""
    skipped_adopted = DownloadTask(
        standard_number="GB/T 1-2020", status=DownloadStatus.SKIPPED, error_message=ADOPTED_SKIP_MESSAGE
    )
    assert classify_task(skipped_adopted) == REASON_ADOPTED
    failed_no_message = DownloadTask(standard_number="GB/T 1-2020", status=DownloadStatus.FAILED)
    assert classify_task(failed_no_message) == REASON_OTHER
    # 已打标幂等（reason_code 优先）
    preset = DownloadTask(
        standard_number="GB/T 1-2020", status=DownloadStatus.FAILED, reason_code=REASON_AUTH, error_message="boom"
    )
    assert classify_task(preset) == REASON_AUTH


# ── 2. 可重试判定 / 退避参数 ──


def test_retryable_whitelist() -> None:
    assert RETRYABLE_REASONS == frozenset({REASON_NETWORK, REASON_AUTH, REASON_OTHER})
    assert NON_RETRYABLE_REASONS == frozenset(
        {REASON_NO_ADAPTER, REASON_REQUIRES_HCNO, REASON_ADOPTED, REASON_NOT_FOUND, REASON_OUTBOUND_BLOCKED}
    )
    for reason in (REASON_NETWORK, REASON_AUTH, REASON_OTHER):
        assert is_retryable(reason) is True
    for reason in (
        REASON_NO_ADAPTER,
        REASON_REQUIRES_HCNO,
        REASON_ADOPTED,
        REASON_NOT_FOUND,
        REASON_OUTBOUND_BLOCKED,
    ):
        assert is_retryable(reason) is False
    # 未知 reason 不浪费重试预算
    assert is_retryable("weird_new_reason") is False


def test_backoff_schedule_is_30s_2min_10min() -> None:
    assert MAX_QUEUE_ATTEMPTS == 3
    assert RETRY_BACKOFF_SECONDS == (30, 120, 600)
    assert [retry_backoff_seconds(i) for i in range(3)] == [30, 120, 600]
    # 超出上限 = 终态，不再排队
    assert retry_backoff_seconds(MAX_QUEUE_ATTEMPTS) is None
    assert retry_backoff_seconds(-1) is None


# ── 3. 引擎失败出口打标 ──


class _FixedAdapter:
    """最小适配器：按构造参数决定 download() 行为。"""

    def __init__(self, *, content=None, error=None, exception=None, site="mock_failure"):
        self.site_name = site
        self._content = content
        self._error = error
        self._exception = exception

    def can_handle(self, task) -> bool:  # noqa: ARG002 - 契约要求
        return True

    def download(self, task):
        if self._exception is not None:
            raise self._exception
        if self._error is not None:
            task.error_message = self._error
        return self._content


def _engine(tmp_path, adapter, max_retries: int = 0) -> DownloadEngine:
    return DownloadEngine([adapter], _session_mgr(), save_root=str(tmp_path), max_retries=max_retries)


def _session_mgr():
    from pilotstd.download.session import SessionManager

    return SessionManager(min_delay=0.001, max_delay=0.002)


def _task(number: str = "GB/T 1-2020", **kwargs) -> DownloadTask:
    return DownloadTask(
        standard_number=number,
        query_result=SimpleNamespace(standard_name="测试标准", is_adopted=False),
        **kwargs,
    )


def test_engine_no_adapter_marks_no_adapter(tmp_path) -> None:
    engine = DownloadEngine([], _session_mgr(), save_root=str(tmp_path))
    task = engine.download_single(_task("AQ/T 9007-2019"))
    assert task.status == DownloadStatus.FAILED
    assert task.reason_code == REASON_NO_ADAPTER
    assert is_retryable(task.reason_code) is False


def test_engine_network_failure_marks_network_retryable(tmp_path) -> None:
    adapter = _FixedAdapter(exception=requests.ConnectionError("connection reset by peer"))
    engine = _engine(tmp_path, adapter, max_retries=0)
    task = engine.download_single(_task())
    assert task.status == DownloadStatus.FAILED
    assert task.reason_code == REASON_NETWORK
    assert task.retryable is True


def test_engine_unknown_exception_marks_other_and_keeps_traceback(tmp_path, caplog) -> None:
    """未知异常归 other，但必须 logger.exception 保留堆栈（不吞栈）。"""
    adapter = _FixedAdapter(exception=RuntimeError("adapter boom"))
    engine = _engine(tmp_path, adapter, max_retries=0)
    with caplog.at_level(logging.ERROR, logger="pilotstd.download.engine"):
        task = engine.download_single(_task())
    assert task.status == DownloadStatus.FAILED
    assert task.reason_code == REASON_OTHER
    assert task.retryable is True
    records = [r for r in caplog.records if "下载未知异常" in r.getMessage()]
    assert records, "未知异常必须留 ERROR 日志"
    assert records[0].exc_info is not None, "未知异常日志必须带堆栈（不吞栈）"


def test_engine_adopted_adapter_marks_adopted(tmp_path) -> None:
    adapter = _FixedAdapter(content=None, error=ADOPTED_SKIP_MESSAGE)
    engine = _engine(tmp_path, adapter)
    task = engine.download_single(_task("GB/T 7584.1-2026"))
    assert task.status == DownloadStatus.SKIPPED
    assert task.reason_code == REASON_ADOPTED
    assert is_retryable(task.reason_code) is False


def test_engine_business_failure_marks_reason_from_message(tmp_path) -> None:
    adapter = _FixedAdapter(content=None, error="验证码提交失败（已重试）")
    engine = _engine(tmp_path, adapter)
    task = engine.download_single(_task())
    assert task.status == DownloadStatus.FAILED
    assert task.reason_code == REASON_AUTH


# ── 4. 失败分组汇总 + 三语文案 ──


def _failed(number: str, message: str) -> DownloadTask:
    return DownloadTask(
        standard_number=number, status=DownloadStatus.FAILED, error_message=message, query_result=None
    )


def test_build_failure_groups_counts_and_samples() -> None:
    tasks = [
        _failed("GB/T 1-2020", "connection reset by peer"),
        _failed("GB/T 2-2020", "Read timed out"),
        _failed("GB/T 3-2020", "connection reset by peer"),
        _failed("AQ/T 9-2019", "非国标标准（代号=AQ/T），无下载适配器"),
        DownloadTask(standard_number="GB/T 4-2020", status=DownloadStatus.SUCCESS),
        DownloadTask(standard_number="GB/T 5-2020", status=DownloadStatus.SKIPPED, error_message=ADOPTED_SKIP_MESSAGE),
    ]
    groups = build_failure_groups(tasks)
    by_reason = {g["reason"]: g for g in groups}
    assert set(by_reason) == {REASON_NETWORK, REASON_NO_ADAPTER}
    assert by_reason[REASON_NETWORK]["count"] == 3
    assert by_reason[REASON_NETWORK]["samples"] == ["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"]
    assert by_reason[REASON_NO_ADAPTER]["count"] == 1
    # 按 count 降序
    assert groups[0]["reason"] == REASON_NETWORK


def test_failure_reason_text_has_three_language_labels() -> None:
    """每个 reason 在三语词典里都有非键名文案（构建器/API 共用命名约定）。"""
    packs = {
        lang: json.loads((I18N_DIR / f"{lang}.json").read_text(encoding="utf-8"))
        for lang in ("zh_CN", "zh_TW", "en")
    }
    from pilotstd.i18n import set_language

    original = None
    from pilotstd.i18n import get_language

    original = get_language()
    try:
        for lang in ("zh_CN", "zh_TW", "en"):
            set_language(lang)
            for reason in ALL_REASONS:
                key = f"notification.failure_reason.{reason}"
                assert key in packs[lang], f"{lang} 缺 {key}"
                text = failure_reason_text(reason)
                assert text and text != key, f"{lang} 的 {reason} 文案未翻译: {text!r}"
    finally:
        if original:
            set_language(original)


# ── 5. 通知/日报 builder：分组计数 + 样本，不逐条刷屏 ──


def _message_text(message) -> str:
    return "\n".join(getattr(block, "text", "") for block in message.blocks)


def test_batch_download_complete_renders_failure_groups_instead_of_item_flood() -> None:
    """有 failure_groups 时正文渲染「分类计数 + 样本」，不再逐条列 details。"""
    from pilotstd.core.notification._builders_batch_download import _build_batch_download_complete_message

    message = _build_batch_download_complete_message(
        {
            "total": 4,
            "success": 2,
            "failed": 2,
            "skipped": 0,
            "failure_groups": [
                {"reason": REASON_NETWORK, "count": 2, "samples": ["GB/T 1-2020", "GB/T 2-2020"]},
            ],
            "details": ["GB/T 1-2020: connection reset", "GB/T 2-2020: Read timed out"],
        }
    )
    text = _message_text(message)
    assert "网络异常" in text, "reason 文案必须走 i18n 而不是机器键"
    assert "×2" in text, "必须展示分组计数"
    assert "GB/T 1-2020" in text, "必须带样本标准号"
    assert text.count("GB/T 1-2020") == 1, "有分组汇总时不得再逐条重复失败明细"
    assert message.level == "warning"


def test_batch_download_complete_keeps_legacy_details_without_groups() -> None:
    """向后兼容：无 failure_groups 的旧载荷仍按 details 渲染（收藏链等）。"""
    from pilotstd.core.notification._builders_batch_download import _build_batch_download_complete_message

    message = _build_batch_download_complete_message(
        {"total": 2, "success": 1, "failed": 1, "skipped": 0, "details": ["GB/T 9-2020: boom"]}
    )
    assert "GB/T 9-2020: boom" in _message_text(message)
