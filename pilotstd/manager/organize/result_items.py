# 模块：项目/管理器/归类/逐条结果脚本
"""归档逐条结果与失败分类（2026-11-30 颗粒度审计 D-01/D-06）。

**为什么独立成模块**：`organizer.py` 已接近 G-010 警告档，而"逐条结果从哪里来、
失败怎么分类、4 列失败明细长什么样"需要被归档器、门面载荷、API 三处共用——
放一处（本模块）才不会被复制成两套口径。

产出两种结构：

- `result["items"]`（D-06）：`[{number, name, from, to, outcome, reason_code, reason, duration_ms}]`，
  一次归档的**完整逐条结果**，API/UI 从结构化条目取数，不再反解析 `"a -> b"` 字符串。
- `failed_items`（D-01，通知 4 列契约）：`standard_number / standard_name / error_type /
  error_message` **加上**扩展键 `number / reason_code / reason`。扩展键当前被通知构建器忽略，
  待 notif-hardening 合并后由主线接线（详见报告"00.242 需接线点"）。

失败分类复用 `pilotstd.task.item_status`（归档/规范化 7 类）与
`pilotstd/download/failures`（下载 7 类），机器键 `reason_code` 不翻译、可统计。
"""

from __future__ import annotations

from typing import Any

from pilotstd.core.time_utils import iso_now
from pilotstd.task.item_status import (
    REASON_OTHER,
    classify_archive_exception,
    classify_archive_message,
    legacy_error_type,
    reason_text,
)

# 逐条结果 outcome（稳定机器键；API/前端共用）
OUTCOME_MOVED = "moved"
OUTCOME_WORD_MIRRORED = "word_mirrored"
OUTCOME_FAILED = "failed"
OUTCOME_SKIPPED = "skipped_exists"
OUTCOME_DEDUP = "dedup_skipped"
OUTCOME_CONFLICT = "conflict_pending"
OUTCOME_NO_SOURCE = "skipped_no_source"
OUTCOME_PENDING_CONFIRM = "skipped_pending"

# outcome → 展示/统计分组（前端状态徽标：archived / failed / skipped）
OUTCOME_STATUS: dict[str, str] = {
    OUTCOME_MOVED: "archived",
    OUTCOME_WORD_MIRRORED: "archived",
    OUTCOME_FAILED: "failed",
    OUTCOME_SKIPPED: "skipped",
    OUTCOME_DEDUP: "skipped",
    OUTCOME_CONFLICT: "skipped",
    OUTCOME_NO_SOURCE: "skipped",
    OUTCOME_PENDING_CONFIRM: "skipped",
}


def item_number(parsed: Any) -> str:
    """逐条结果的规范标准号（优先 `get_full_number()`；缺失时按四要素拼）。"""
    getter = getattr(parsed, "get_full_number", None)
    if callable(getter):
        try:
            number = str(getter() or "").strip()
        except Exception:  # pragma: no cover - 测试替身可能抛异常
            number = ""
        if number:
            return number
    code = str(getattr(parsed, "logical_code", "") or "").strip()
    raw = str(getattr(parsed, "raw_number", "") or getattr(parsed, "number", "") or "").strip()
    year = str(getattr(parsed, "year", "") or "").strip()
    base = f"{code} {raw}".strip()
    if not base:
        return str(getattr(parsed, "source_path", "") or "")
    return f"{base}-{year}" if year else base


def item_name(parsed: Any) -> str:
    """逐条结果的标准名（回退链：final_name → found_name → std_name → '-'）。"""
    for attr in ("final_name", "found_name", "std_name"):
        value = str(getattr(parsed, attr, "") or "").strip()
        if value:
            return value
    return "-"


def build_item(
    parsed: Any,
    outcome: str,
    *,
    src: str = "",
    dst: str = "",
    reason_code: str = "",
    reason: str = "",
    duration_ms: int = 0,
) -> dict[str, Any]:
    """构造一条结构化归档结果（D-06：API/UI 直接消费，不反解析字符串）。"""
    return {
        "number": item_number(parsed),
        "name": item_name(parsed),
        "from": str(src or getattr(parsed, "source_path", "") or ""),
        "to": str(dst or ""),
        "outcome": outcome,
        "status": OUTCOME_STATUS.get(outcome, "skipped"),
        "reason_code": reason_code,
        "reason": str(reason or (reason_text(reason_code) if reason_code else ""))[:200],
        "duration_ms": int(duration_ms or 0),
        "at": iso_now(),
    }


def build_failed_payload(
    parsed: Any,
    error_message: str,
    *,
    number: str = "",
    name: str = "",
    reason_code: str = "",
) -> dict[str, str] | None:
    """构造一条 `failed_items` 明细（D-01：错误类型真实分类 + 扩展机器键）。

    4 列契约（`standard_number/standard_name/error_type/error_message`）保持不变；
    `error_type` 映射到通知构建器**已登记**的五个取值之一（不改 core/notification），
    细分类放 `reason_code`，可读原文放 `reason`。
    """
    if parsed is None and not number:
        return None
    text = str(error_message or "")
    code = reason_code or classify_archive_message(text, default=REASON_OTHER)
    purpose = text or reason_text(code)
    return {
        "standard_number": number or item_number(parsed),
        "standard_name": name or item_name(parsed),
        "error_type": legacy_error_type(code),
        "error_message": text[:120],
        # 扩展键（notif-hardening 合并后接线；当前构建器忽略未知键，向后兼容）
        "number": number or item_number(parsed),
        "reason_code": code,
        "reason": purpose[:200],
    }


def classify_failure(error_message: str = "", exc: BaseException | None = None) -> str:
    """失败分类入口：有异常按类型/文案，纯文案按关键词；判不出归 other。"""
    if exc is not None:
        return classify_archive_exception(exc)
    return classify_archive_message(error_message) or REASON_OTHER
