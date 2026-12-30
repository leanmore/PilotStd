"""归档 PDF 队列重试策略（纯函数，不读写数据库）。

策略基线（M4）：可重试失败最多自动重试 3 次（总尝试 4 次）；失败后按已用尝试
次数等待 30/60/120 秒；`PARTIAL` 不自动重试；`PERMANENT` 与次数耗尽的 `FAILED`
不再自动重试。时间判断集中在本模块，便于测试注入固定时间。
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

# 自动重试次数上限；初始尝试不计入，总尝试次数为 1 + 3。
MAX_AUTO_RETRIES = 3
MAX_ATTEMPTS = MAX_AUTO_RETRIES + 1
# 按已用尝试次数索引：第 1 次失败后等 30 秒，第 2 次 60 秒，第 3 次 120 秒。
# 逐次退避等待，避免瞬时故障立刻重试；30/60/120 秒按已用尝试次数取值。
RETRY_DELAYS_SECONDS: tuple[int, ...] = (30, 60, 120)


def parse_iso_timestamp(value: Any) -> datetime | None:
    """解析 ISO 时间；空值/非法值返回 `None`（调用方按不可判定处理）。"""
    text = str(value or "").strip()
    # 空时间戳返回 None，由调用方按不可判定处理而非猜测当前时间。
    if not text:
        return None
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    # 非法 ISO 时间返回 None，避免把坏值当成有效重试时间。
    except ValueError:
        parsed = None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        # 历史数据可能不带时区；按本机时区解释，保证与带时区时间可比较。
        return parsed.astimezone()
    return parsed


def retry_delay_seconds(attempt_count: Any) -> int | None:
    """返回已用尝试次数对应的重试等待秒数；次数耗尽/非法返回 `None`。"""
    used: int | None = None
    try:
        used = int(attempt_count)
    # 非整数尝试次数按耗尽处理，避免错误地安排重试。
    except (TypeError, ValueError):
        used = None
    if used is None:
        return None
    index = used - 1
    if 0 <= index < len(RETRY_DELAYS_SECONDS):
        return RETRY_DELAYS_SECONDS[index]
    return None


def is_retry_exhausted(attempt_count: Any) -> bool:
    """尝试次数是否已达上限（初始 1 次 + 自动重试 3 次 = 4 次）。"""
    used: int | None = None
    try:
        used = int(attempt_count)
    # 非整数尝试次数按耗尽处理，避免错误地安排重试。
    except (TypeError, ValueError):
        used = None
    return used is not None and used >= MAX_ATTEMPTS


def retry_due_at(finished_at: Any, attempt_count: Any) -> datetime | None:
    """计算失败作业的到期时间；时间非法或次数耗尽/不支持时返回 `None`。"""
    delay = retry_delay_seconds(attempt_count)
    if delay is None:
        return None
    base = parse_iso_timestamp(finished_at)
    if base is None:
        return None
    return base + timedelta(seconds=delay)


def is_auto_retry_candidate(job: dict[str, Any], now: Any) -> bool:
    """判断失败作业此刻是否应被 worker 自动领取重试。

    why：`FAILED/RETRYABLE` 在等待期内保持原终态（不新增状态/字段），到期由 worker
    重新领取；`PARTIAL`、`PERMANENT`、次数耗尽、时间非法均不自动重试。
    """
    # 仅 FAILED 作业可能自动重试，避免对进行中/已完成作业重复领取。
    if str(job.get("status") or "") != "FAILED":
        return False
    # 仅 RETRYABLE 失败可自动重试，永久失败/未知类型不重试。
    if str(job.get("failure_kind") or "") != "RETRYABLE":
        return False
    attempt_count: int | None = None
    try:
        attempt_count = int(job.get("attempt_count") or 0)
    # 坏尝试次数字段按不可判定处理，避免把非法值当成 0 次重试。
    except (TypeError, ValueError):
        attempt_count = None
    if attempt_count is None:
        return False
    due = retry_due_at(job.get("finished_at"), attempt_count)
    now_dt = parse_iso_timestamp(now)
    if due is None or now_dt is None:
        return False
    return now_dt >= due


def is_final_failure(job: dict[str, Any]) -> bool:
    """是否已到最终失败（永久失败或自动重试次数耗尽）。"""
    # 仅 FAILED 作业参与最终失败判定，避免把进行中/已完成误判为失败。
    if str(job.get("status") or "") != "FAILED":
        return False
    if str(job.get("failure_kind") or "") == "PERMANENT":
        return True
    return is_retry_exhausted(job.get("attempt_count"))


def should_notify_terminal(job: dict[str, Any]) -> bool:
    """终态通知触发条件：`PARTIAL` 或最终 `FAILED`（中间可重试失败不通知）。"""
    return str(job.get("status") or "") == "PARTIAL" or is_final_failure(job)
