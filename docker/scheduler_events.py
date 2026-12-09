# 容器/调度器—任务事件监听（从 scheduler.py 拆出，守 G-010）
"""APScheduler 任务事件 → 通知/执行历史。

两类事件：

- `EVENT_JOB_ERROR`：任务执行异常 → `task_execution_failed` 通知（沿用旧行为）；
- `EVENT_JOB_MAX_INSTANCES` / `EVENT_JOB_MISSED`：重叠/错过触发 → 落
  `skipped + reason_code=overlap|missed` 历史（B3 / HM-05），让“空窗”可解释。

只做事件映射，不参与调度器装配；`register_scheduler_listeners()` 由 scheduler.py 调用。
"""

from __future__ import annotations

import logging
from typing import Any

from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MAX_INSTANCES, EVENT_JOB_MISSED

logger = logging.getLogger(__name__)


def _scheduler_error_listener(event: Any) -> None:
    """APScheduler 任务异常监听器：任务执行异常时发送通知。"""
    try:
        from .manager import get_manager

        mgr = get_manager()
        if hasattr(mgr, "notification_mgr") and mgr.notification_mgr:
            job_id = getattr(event, "job_id", None) or "unknown"
            exception = getattr(event, "exception", None) if event else None
            error_msg = str(exception) if exception else "未知异常"  # i18n-allow: 内部通知正文
            mgr.notification_mgr.send_event(
                "task_execution_failed",
                {"task_name": job_id, "error": error_msg[:500]},
            )
    except Exception as e:
        logger.warning("定时任务失败通知发送失败: %s", e)  # i18n-allow: 内部运维日志


def _scheduler_skip_listener(event: Any) -> None:
    """把 `EVENT_JOB_MAX_INSTANCES` / `EVENT_JOB_MISSED` 写成 skipped 历史行。"""
    from pilotstd.core.task_history import write_execution_record
    from pilotstd.core.task_reason import REASON_MISSED, REASON_OVERLAP

    job_id = str(getattr(event, "job_id", "") or "unknown")
    code = int(getattr(event, "code", 0) or 0)
    reason = REASON_OVERLAP if code == EVENT_JOB_MAX_INSTANCES else REASON_MISSED
    try:
        write_execution_record(
            job_id,
            "skipped",
            f"APScheduler event code={code}",
            reason_code=reason,
            trigger="cron",
        )
    except Exception as e:
        # 跳过记录失败不得影响调度器本身
        logger.warning("scheduler skip history write failed: %s", e)


def register_scheduler_listeners(scheduler: Any) -> None:
    """挂载错误与跳过监听器。"""
    scheduler.add_listener(_scheduler_error_listener, EVENT_JOB_ERROR)
    scheduler.add_listener(
        _scheduler_skip_listener, EVENT_JOB_MAX_INSTANCES | EVENT_JOB_MISSED
    )
