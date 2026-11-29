# 模块：项目/下载/失败队列脚本
"""下载失败重试队列：失败分类落库 → 指数退避排队 → 到期重试 → 只读统计/手动重试。

**复用现有设施，不新增表/依赖**：队列状态寄存在 `task_queue`（`task_type='download'`）的
`result_json` 里（`reason_code` / `retryable` / `next_retry_at` / `queue_attempts`），
到期消费由 `docker/scheduler.py` 的每分钟 interval job（`download_retry_drain`）驱动。

重试预算与引擎内重试是两个独立口径：
- 引擎内（`engine._execute_retry_batch`）：同一次调用内的短退避 2s/4s，只针对网络异常；
- 队列级（本模块）：30s → 2min → 10min，最多 3 次，跨请求/重启存活，只收可重试 reason。
因此「不可重试原因」（no_adapter / requires_hcno / adopted / not_found）不会占用任何队列预算。
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any, Optional, cast

from ..core.time_utils import now as now_dt
from ..core.time_utils import parse_iso
from .failures import (
    ALL_REASONS,
    MAX_QUEUE_ATTEMPTS,
    REASON_OTHER,
    RETRY_BACKOFF_SECONDS,
    classify_message,
    classify_task,
    failure_reason_text,
    is_retryable,
    retry_backoff_seconds,
)
from .models import DownloadStatus, DownloadTask
from .task_store import DownloadTaskStore

logger = logging.getLogger(__name__)

# 调度器消费间隔（秒）：与 `docker/scheduler.py` 的 interval job 同值；仅作文档/测试锚点。
RETRY_QUEUE_INTERVAL_SECONDS = 60
# 单次 drain 最多扫描的失败行数；超过后按 updated_at 轮转，避免一次扫全表。
_SCAN_LIMIT = 200
# 手动重试单次最多条数（与 API 契约一致）
MANUAL_RETRY_MAX = 50
# drain 互斥：调度器与手动重试可能并发触发，同一时刻只跑一个（非阻塞，抢不到就跳过）
_drain_lock = threading.Lock()


def _retry_at(now: Optional[datetime], delay_seconds: int) -> str:
    """当前时间 + 退避秒数，返回带时区 ISO（与 `core/time_utils.iso_now` 同格式）。"""
    base = now or now_dt()
    return (base + timedelta(seconds=delay_seconds)).isoformat(timespec="seconds")


def prepare_task_for_persist(task: DownloadTask, now: Optional[datetime] = None) -> None:
    """落库前统一打分类并按退避安排下一次队列重试（纯字段计算，不碰 DB）。

    - 失败任务：`reason_code` 归一；仅可重试 reason 且预算未用尽时写 `next_retry_at`；
    - 成功/采标跳过：清空 `next_retry_at`（终态）；
    - 文件已存在等**非失败跳过**：不打分类、不排队。
    """
    reason = classify_task(task)
    if reason:
        task.reason_code = reason
    if task.status != DownloadStatus.FAILED:
        task.next_retry_at = ""
        return
    task.retryable = is_retryable(task.reason_code)
    delay = retry_backoff_seconds(int(getattr(task, "queue_attempts", 0) or 0))
    task.next_retry_at = _retry_at(now, delay) if task.retryable and delay is not None else ""


def _rebuild_task(row: dict[str, Any]) -> Optional[DownloadTask]:
    """把 task_queue 行还原成可执行任务；缺标准号或行损坏返回 None。"""
    number = str(row.get("standard_number", "") or "").strip()
    if not number:
        return None
    standard_name = str(row.get("standard_name", "") or "")
    return DownloadTask(
        standard_number=number,
        source_site=str(row.get("source_site", "") or ""),
        download_url=str(row.get("download_url", "") or ""),
        query_result=SimpleNamespace(standard_name=standard_name, std_name=standard_name, is_adopted=False),
        retry_count=int(row.get("retry_count", 0) or 0),
        max_retries=int(row.get("max_retries", 3) or 3),
        queue_attempts=int(row.get("queue_attempts", 0) or 0),
    )


def drain_due_retries(engine: Any, limit: int = 20, now: Optional[datetime] = None) -> int:
    """消费到期的可重试失败任务：重建 → 执行 → 结果照常落库（失败会再排下一次）。

    返回本次执行的任务数（0 = 无可消费任务）。无 db / 无任务 / 另一 drain 在跑时安全返回 0。
    """
    store = getattr(engine, "_task_store", None)
    if store is None or not _drain_lock.acquire(blocking=False):
        return 0
    try:
        current = now or now_dt()
        due: list[DownloadTask] = []
        for row in store.load_failed_rows(limit=_SCAN_LIMIT):
            retry_at = parse_iso(row.get("next_retry_at"))
            if retry_at is None or retry_at > current:
                continue  # 未排队的旧行 / 未到期：本轮不消费
            reason = str(row.get("reason_code", "") or "") or classify_message(str(row.get("error_message", "")))
            if not is_retryable(reason or REASON_OTHER):
                continue
            attempts = int(row.get("queue_attempts", 0) or 0)
            if attempts >= MAX_QUEUE_ATTEMPTS:
                continue  # 队列预算已用尽：保持终态（prepare 也不会再排）
            task = _rebuild_task(row)
            if task is None:
                continue
            task.queue_attempts = attempts + 1
            due.append(task)
            if len(due) >= limit:
                break
        if not due:
            return 0
        # i18n-allow: 内部运维日志
        logger.info("[download-retry] 消费到期重试 %d 条（队列级退避 %s）", len(due), RETRY_BACKOFF_SECONDS)
        engine.download_batch(due)
        return len(due)
    finally:
        _drain_lock.release()


def _failure_item(row: dict[str, Any]) -> dict[str, Any]:
    """task_queue 失败行 → API/统计条目（reason 缺省时按历史 error_message 兜底分类）。"""
    message = str(row.get("error_message", "") or row.get("error_log", "") or "")
    reason = str(row.get("reason_code", "") or "") or classify_message(message) or REASON_OTHER
    return {
        "task_id": str(row.get("task_id", "") or ""),
        "standard_number": str(row.get("standard_number", "") or ""),
        "standard_name": str(row.get("standard_name", "") or ""),
        "reason": reason,
        "reason_text": failure_reason_text(reason),
        "retryable": is_retryable(reason),
        "attempts": int(row.get("queue_attempts", 0) or 0),
        "next_retry_at": str(row.get("next_retry_at", "") or ""),
        "error": message[:200],
        "updated_at": str(row.get("updated_at", "") or ""),
    }


def list_failures(db: Any, limit: int = 20, reason: str = "") -> dict[str, Any]:
    """只读失败统计：全量按 reason 计数（固定含全部枚举键）+ 最近明细（可按 reason 过滤）。

    `reason` 只影响 `recent`；`counts` 始终是全局口径，便于面板同时看到占比与明细。
    """
    empty_counts = {item: 0 for item in ALL_REASONS}
    if db is None:
        return {"total": 0, "counts": empty_counts, "recent": []}
    rows = DownloadTaskStore(db).load_failed_rows(limit=_SCAN_LIMIT)
    items = [_failure_item(row) for row in rows]
    counts = dict(empty_counts)
    for item in items:
        counts[item["reason"]] = counts.get(item["reason"], 0) + 1
    recent = [item for item in items if not reason or item["reason"] == reason][: max(0, limit)]
    return {"total": len(items), "counts": counts, "recent": recent}


def retry_failures_now(engine: Any, db: Any, task_ids: list[str], limit: int = MANUAL_RETRY_MAX) -> list[DownloadTask]:
    """手动重试指定失败行：重置预算后同步执行，返回逐条结果（写端点负责鉴权+审计）。"""
    store = DownloadTaskStore(db)
    rows = store.load_rows_by_ids([str(i) for i in task_ids if i][:limit])
    tasks: list[DownloadTask] = []
    for row in rows:
        if str(row.get("status", "")) != "failed":
            continue
        task = _rebuild_task(row)
        if task is None:
            continue
        # 手动重试 = 人明确要求再试一次：清空队列/引擎预算与上次分类，重新判定
        task.retry_count = 0
        task.queue_attempts = 0
        task.reason_code = ""
        task.error_message = ""
        task.status = DownloadStatus.PENDING
        tasks.append(task)
    if not tasks:
        return []
    logger.info("[download-retry] 手动重试 %d 条失败任务", len(tasks))  # i18n-allow: 内部运维日志
    completed, _stats = engine.download_batch(tasks)
    return cast(list[DownloadTask], completed)
