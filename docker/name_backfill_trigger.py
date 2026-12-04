# 容器/脚本—有效性名称回填手动触发（后台单飞）
"""有效性名称回填的运维手动触发入口（v0.262.0）。

为什么需要：v0.261.0 的轮转修复后，下一轮要等默认 6 小时（`validity.name_backfill_interval_hours`），
运维无法在部署后立即验证「found 是否恢复 >0」。`POST /api/validity/name-backfill/run` 调本模块，
在**后台线程**跑一轮，HTTP 立即返回、不占用请求线程。

边界：
- **单飞**：进程内锁 `acquire(blocking=False)`，已有一轮在跑时返回
  `{"started": False, "reason": "already_running"}`，不并发、不排队（避免连点打满 L2 配额）；
- **复用调度口径**：实际执行委托 `docker.scheduler._backfill_validity_names(trigger="manual")`，
  与定时任务同一选行/补名/任务历史逻辑，不另写一套；
- **静默**：后台线程异常只记日志（`_backfill_validity_names` 内部已吞异常，此处再兜一层），
  不向上抛、不发通知。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

# 进程级单飞锁：acquire(blocking=False) 失败即代表已有一轮在跑。
_BACKFILL_LOCK = threading.Lock()
# 进行中时返回的跳过原因（API 契约字段 `reason` 的稳定取值）。
REASON_RUNNING = "already_running"


def is_running() -> bool:
    """当前是否有手动回填在跑（只读观测；不改变锁状态）。"""
    if _BACKFILL_LOCK.acquire(blocking=False):
        _BACKFILL_LOCK.release()
        return False
    return True


def _run_once() -> None:
    """在后台线程执行一轮并落任务历史（异常只记日志，静默边界）。"""
    from .scheduler import _backfill_validity_names

    try:
        _backfill_validity_names(trigger="manual")
    except Exception:  # noqa: BLE001 — 后台线程无调用方接收异常，必须就地降级
        logger.warning("名称回填手动触发执行异常（已静默降级）", exc_info=True)  # i18n-allow: 内部运维日志


def trigger_name_backfill_now() -> dict[str, Any]:
    """后台启动一轮名称回填，返回 `{"started": bool, "reason": str}`。

    - `started=True`：已启动后台线程，`reason=""`；
    - `started=False`：本进程已有一轮在跑，`reason="already_running"`。
    """
    if not _BACKFILL_LOCK.acquire(blocking=False):
        logger.info("名称回填手动触发跳过：已有一轮在跑")  # i18n-allow: 内部运维日志
        return {"started": False, "reason": REASON_RUNNING}

    def _worker() -> None:
        try:
            _run_once()
        finally:
            _BACKFILL_LOCK.release()

    threading.Thread(target=_worker, daemon=True, name="name-backfill-manual").start()
    logger.info("名称回填手动触发已启动（后台执行，结果见任务历史）")  # i18n-allow: 内部运维日志
    return {"started": True, "reason": ""}
