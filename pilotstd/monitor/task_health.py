# 模块：项目/监控—后台任务健康度与停滞检测
"""任务执行健康度：把「最近一次成功时间 + 预期周期」变成可读的停滞判定。

设计要点（2026-11-29，任务可观测性）：

- **纯函数**：输入是执行历史行（dict），输出是每任务健康摘要；不读 DB、不写 DB，
  便于单测固定时间点，也避免把「判定规则」和「取数」耦合在一起。
- **预期周期来源**：优先用 APScheduler 触发器的真实周期（`IntervalTrigger.interval`
  或对 `CronTrigger` 采样两次点火时间差），取不到时回退静态默认表；这样改 cron
  配置后停滞判定会跟着变，而不是永远按默认值算。
- **停滞判据**：锚点取「最近一次成功」；没有成功记录时退化为「最近一次执行」。
  超过 `预期周期 × OVERDUE_FACTOR` 判超期；连续失败达到阈值（默认 3）同时判停滞。
  只报告，不自动重启任务（本模块无任何副作用）。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Optional

from ..core.task_reason import classify_failure, reason_message_key, redact_error

logger = logging.getLogger(__name__)

# 预期周期默认值（秒）：配置改 `cron` 后由触发器实际周期覆盖，这里只是兜底
DEFAULT_INTERVALS: dict[str, int] = {
    "task_progress_report": 60,
    "release_suppressed": 300,
    "validity_queue_drain": 60,
    "auto_health_check": 3600,
    "adapter_health": 3600,
    "auto_scan": 86400,
    "auto_announce": 86400,
    "auto_archive_retry": 86400,
    "date_reminder": 86400,
    "notification_cleanup": 86400,
    "retention_cleanup": 86400,
    "pending_missing_check": 86400,
    "defense_probe": 86400,
    "auto_backup": 7 * 86400,
    "backup_drill": 31 * 86400,
    "validity_check": 7 * 86400,
}

# 超期倍数：留 50% 余量，避免单次晚点几秒就误报停滞
OVERDUE_FACTOR = 1.5
# 连续失败阈值：达到即判停滞（任务在反复失败，等同一个卡住的循环）
FAILURE_THRESHOLD = 3
# 健康度观察窗口（天）：与执行历史 30 天清理策略一致
WINDOW_DAYS = 30

# 归一化结果：DB 历史值 `error` 与后续可能写入的 `failed` 都算失败；
# 批次4新增 `partial`（有成功也有失败），健康度单独计数，不再并入 success 制造全绿假象。
_FAILED_STATUSES = {"error", "failed"}
_SUCCESS_STATUS = "success"
_SKIPPED_STATUS = "skipped"
_PARTIAL_STATUS = "partial"

# 停滞原因 → 前端三语 message_key（与 web/src/locales `monitor_tasks.reason.*` 同键）
_REASON_MESSAGE_KEYS: dict[str, str] = {
    "never_run": "monitor_tasks.reason.never_run",
    "overdue": "monitor_tasks.reason.overdue",
    "consecutive_failures": "monitor_tasks.reason.consecutive_failures",
}


def normalize_result(status: Optional[str]) -> str:
    """把 DB 原始状态归一为 success / partial / failed / skipped / unknown。"""
    value = (status or "").strip().lower()
    if value == _SUCCESS_STATUS:
        return "success"
    if value == _PARTIAL_STATUS:
        return "partial"
    if value in _FAILED_STATUSES:
        return "failed"
    if value == _SKIPPED_STATUS:
        return "skipped"
    return "unknown"


def parse_ts(value: Any) -> Optional[datetime]:
    """解析执行历史时间（兼容带时区 ISO、Z 结尾与不带时区的旧格式）。

    无法解析返回 None；不带时区的按 UTC 处理（执行记录本来就是 UTC 写入口径）。
    """
    if not value or not isinstance(value, str):
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed: Optional[datetime] = None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            parsed = None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def expected_interval_from_trigger(trigger: Any, now: Optional[datetime] = None) -> Optional[int]:
    """从 APScheduler 触发器推导预期周期（秒）；推导失败返回 None。

    - `IntervalTrigger`：直接取 `interval.total_seconds()`；
    - `CronTrigger`：以 `now` 起算采样两次点火时间，取差值（周/日/月 cron 都适用）；
    - 其他触发器（如 DateTrigger）：无法给周期，返回 None 交给默认表兜底。
    """
    interval = getattr(trigger, "interval", None)
    if interval is not None:
        try:
            return max(1, int(interval.total_seconds()))
        except (TypeError, ValueError, AttributeError):
            logger.warning("interval trigger seconds invalid: %r", interval)
        return None
    get_next = getattr(trigger, "get_next_fire_time", None)
    if not callable(get_next):
        return None
    seconds: Optional[int] = None
    try:
        first = get_next(None, now or datetime.now(trigger.timezone))
        if first is not None:
            second = get_next(first, first + timedelta(seconds=1))
            if second is not None:
                seconds = max(1, int((second - first).total_seconds()))
    except Exception as exc:  # noqa: BLE001 - 触发器语义差异大，推导失败按默认表兜底
        logger.warning("expected interval from trigger failed: %s", exc)
    return seconds


def _duration_of(row: dict[str, Any]) -> Optional[int]:
    """取单条记录耗时（毫秒）；非法值返回 None。"""
    value = row.get("duration_ms")
    parsed: Optional[int] = None
    if value is not None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            parsed = None
    return parsed


def _first_with_status(rows: Iterable[dict[str, Any]], wanted: str) -> Optional[dict[str, Any]]:
    """按输入顺序（新→旧）找第一条指定归一状态的行。"""
    for row in rows:
        if normalize_result(row.get("status")) == wanted:
            return row
    return None


def _consecutive_failures(rows: list[dict[str, Any]]) -> int:
    """从最新一条向前数连续失败次数（遇到 success/partial/skipped/unknown 中断）。"""
    count = 0
    for row in rows:
        if normalize_result(row.get("status")) != "failed":
            break
        count += 1
    return count


def _failure_reason(row: Optional[dict[str, Any]]) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """失败行 → (reason_code, message_key, 脱敏摘要)。

    优先用落库的稳定 reason_code（批次4起写入）；历史行没有该列时按文案分类，
    保证 30 天回放也能得到原因分布（只读推导，不回写 DB）。
    """
    if not row:
        return None, None, None
    raw_code = str(row.get("reason_code") or "").strip() or classify_failure(row.get("error_message"), "error")
    code: Optional[str] = raw_code or None
    detail = redact_error(row.get("error_message")) or None
    return code, (reason_message_key(code) if code else None), detail


def _analyze_one(
    task_id: str,
    rows: list[dict[str, Any]],
    interval: Optional[int],
    registered: bool,
    now: datetime,
    overdue_factor: float,
    failure_threshold: int,
) -> dict[str, Any]:
    """聚合单任务健康摘要（输入行已按新→旧排序）。"""
    success_count = sum(1 for r in rows if normalize_result(r.get("status")) == "success")
    partial_count = sum(1 for r in rows if normalize_result(r.get("status")) == "partial")
    failure_count = sum(1 for r in rows if normalize_result(r.get("status")) == "failed")
    skipped_count = sum(1 for r in rows if normalize_result(r.get("status")) == "skipped")
    executed = success_count + partial_count + failure_count
    durations = [d for d in (_duration_of(r) for r in rows) if d is not None]
    avg_duration = int(sum(durations) / len(durations)) if durations else None

    last_row = rows[0] if rows else None
    last_success = _first_with_status(rows, "success")
    last_failure = _first_with_status(rows, "failed")
    last_success_at = last_success.get("finished_at") if last_success else None
    last_failure_at = last_failure.get("finished_at") if last_failure else None
    last_run_at = last_row.get("finished_at") if last_row else None
    consecutive = _consecutive_failures(rows)
    fail_code, fail_key, fail_detail = _failure_reason(last_failure)

    overdue = False
    reasons: list[str] = []
    reason_details: list[dict[str, str]] = []
    if registered and not rows:
        reasons.append("never_run")
        reason_details.append(
            {"code": "never_run", "message_key": _REASON_MESSAGE_KEYS["never_run"], "detail": ""}
        )
    # 锚点：优先最近成功（成功说明任务真的干活了），没有成功才看最近任意执行
    anchor = parse_ts(last_success_at) or parse_ts(last_run_at)
    if interval and anchor is not None and registered:
        age_seconds = (now - anchor).total_seconds()
        if age_seconds > interval * overdue_factor:
            overdue = True
            reasons.append("overdue")
            reason_details.append(
                {
                    "code": "overdue",
                    "message_key": _REASON_MESSAGE_KEYS["overdue"],
                    "detail": last_success_at or last_run_at or "",
                }
            )
    if consecutive >= failure_threshold:
        reasons.append("consecutive_failures")
        reason_details.append(
            {
                "code": "consecutive_failures",
                "message_key": _REASON_MESSAGE_KEYS["consecutive_failures"],
                # 连续失败必须能回答"最近为什么失败"：脱敏摘要 + 稳定原因码
                "detail": fail_detail or fail_code or "",
            }
        )

    return {
        "task_id": task_id,
        "registered": bool(registered),
        "expected_interval_seconds": interval,
        "last_run_at": last_run_at,
        "last_status": normalize_result(last_row.get("status")) if last_row else None,
        "last_error": last_failure.get("error_message") if last_failure else None,
        "last_success_at": last_success_at,
        "last_failure_at": last_failure_at,
        "last_failure_reason_code": fail_code,
        "last_failure_reason_key": fail_key,
        "last_failure_reason_detail": fail_detail,
        "total_runs": len(rows),
        "success_count": success_count,
        "partial_count": partial_count,
        "failure_count": failure_count,
        "skipped_count": skipped_count,
        "success_rate": round(success_count / executed, 4) if executed else None,
        "consecutive_failures": consecutive,
        "avg_duration_ms": avg_duration,
        "overdue": overdue,
        "stalled": overdue or consecutive >= failure_threshold,
        "reasons": reasons,
        "reason_details": reason_details,
    }


def analyze_task_health(
    rows: Iterable[dict[str, Any]],
    now: Optional[datetime] = None,
    intervals: Optional[dict[str, Optional[int]]] = None,
    active_task_ids: Optional[Iterable[str]] = None,
    window_days: int = WINDOW_DAYS,
    overdue_factor: float = OVERDUE_FACTOR,
    failure_threshold: int = FAILURE_THRESHOLD,
) -> dict[str, Any]:
    """聚合全部任务的健康摘要（纯函数，只读）。

    - `rows`：执行历史行（任意顺序，内部按结束时间排序）；
    - `intervals`：任务→预期周期（秒），None 表示未知周期（不做超期判定）；
      未给出的任务回退 `DEFAULT_INTERVALS`；
    - `active_task_ids`：当前仍在注册表中的任务；None 表示不区分（全部视为已注册）；
    - 窗口外的旧记录会被忽略（默认 30 天，与清理策略一致）。
    """
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    window_start = moment - timedelta(days=max(1, int(window_days)))
    interval_map: dict[str, Optional[int]] = dict(DEFAULT_INTERVALS)
    if intervals:
        interval_map.update(intervals)
    active: Optional[set[str]] = set(active_task_ids) if active_task_ids is not None else None

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        finished = parse_ts(row.get("finished_at"))
        if finished is not None and finished < window_start:
            continue
        task_id = str(row.get("task_name") or "").strip()
        if not task_id:
            continue
        grouped.setdefault(task_id, []).append(row)

    for bucket in grouped.values():
        bucket.sort(
            key=lambda r: parse_ts(r.get("finished_at")) or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )

    task_ids = set(grouped) | set(interval_map)
    if active is not None:
        task_ids |= active

    tasks = []
    for task_id in sorted(task_ids):
        registered = True if active is None else task_id in active
        # 已从注册表移除、且没有历史的任务不展示（避免列表里堆死任务）
        if not registered and task_id not in grouped:
            continue
        tasks.append(
            _analyze_one(
                task_id,
                grouped.get(task_id, []),
                interval_map.get(task_id),
                registered,
                moment,
                overdue_factor,
                failure_threshold,
            )
        )
    return {
        "generated_at": moment.isoformat(),
        "overdue_factor": overdue_factor,
        "failure_threshold": failure_threshold,
        "window_days": window_days,
        "tasks": tasks,
    }
