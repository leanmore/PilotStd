# 容器/脚本—有效性名称回填手动触发（后台单飞）
"""有效性名称回填的运维手动触发入口（v0.262.0；2026-12-06 统一到全局单飞锁）。

为什么需要：v0.261.0 的轮转修复后，下一轮要等默认 6 小时（`validity.name_backfill_interval_hours`），
运维无法在部署后立即验证「found 是否恢复 >0」。`POST /api/validity/name-backfill/run` 调本模块，
在**后台线程**跑一轮，HTTP 立即返回、不占用请求线程。

边界（2026-12-06 单飞修复后）
----------------------------
- **与 cron 互斥**：单飞锁不再在本模块自建，而是统一用
  `pilotstd/core/task_single_flight.py` 的**进程级按任务名锁**（`TASK_VALIDITY_NAME_BACKFILL`）。
  cron 轮次与手动触发抢的是**同一把锁**，因此生产上「cron 正在跑 + 运维点手动」不会并发写；
- **started 语义保持**：请求线程先 `acquire(blocking=False)`，拿不到（cron 或上一轮 manual 在跑）
  立刻返回 `{"started": False, "reason": "already_running"}`，**不执行、不排队、不落执行历史行**
  （本轮从未启动；抢先那轮自己的任务历史行已能解释空名变化，避免双记录）；
- **锁交接**：请求线程 acquire、后台线程 finally release（`threading.Lock` 允许非持有线程释放），
  后台线程调用 `docker.scheduler._backfill_validity_names(..., lock_held=True)` 告知
  「锁已在手」，统一观测入口不再二次获取（非重入锁二次获取会被误判成 locked）；
- **复用调度口径**：实际执行委托 `docker.scheduler._backfill_validity_names(trigger="manual")`，
  与定时任务同一选行/补名/任务历史逻辑，不另写一套；
- **静默**：后台线程异常只记日志（`_backfill_validity_names` 内部已吞异常，此处再兜一层），
  不向上抛、不发通知。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from pilotstd.core import task_single_flight
from pilotstd.core.task_status import TASK_VALIDITY_NAME_BACKFILL

logger = logging.getLogger(__name__)

# 进行中时返回的跳过原因（API 契约字段 `reason` 的稳定取值）。
REASON_RUNNING = "already_running"


def is_running() -> bool:
    """当前是否有名称回填在跑（cron 与 manual 共用全局锁；只读观测，不改变锁状态）。"""
    return task_single_flight.is_running(TASK_VALIDITY_NAME_BACKFILL)


def _record_manual_failure(exc: BaseException) -> None:
    """调度器入口不可用/抛错时的**同步兜底记录**：manual + error 必须落库。

    v0.267.0：`from .scheduler import ...` 等发生在 `observe_task_run` 之外；若此阶段失败，
    调度器侧没有任何记录点，手动触发会「返回 started=true 却查不到任何 manual 行」。
    这里直接用任务历史唯一写入口补一条 error 行（该入口自带直连/spool 兜底，不重复建链）。
    """
    try:
        from pilotstd.core.config import get_db_path
        from pilotstd.core.task_history import write_execution_record
        from pilotstd.core.task_history_fallback import flush_execution_record_spool

        flush_execution_record_spool(get_db_path())
        write_execution_record(
            TASK_VALIDITY_NAME_BACKFILL,
            "error",
            f"manual trigger failed: {exc}",
            trigger="manual",
        )
    except Exception as record_exc:  # noqa: BLE001 — 兜底记录自身失败只记 ERROR，不再向上抛
        logger.error("名称回填手动触发兜底记录失败: %s", record_exc, exc_info=True)  # i18n-allow: 内部运维日志


def _run_once() -> None:
    """在后台线程执行一轮并落任务历史（异常只记日志，静默边界；调用方已持全局单飞锁）。"""
    try:
        from pilotstd.core.config import get_db_path
        from pilotstd.core.task_history_fallback import flush_execution_record_spool
    except Exception:  # noqa: BLE001 — 补写 import 失败不影响主流程
        flush_execution_record_spool = None  # type: ignore[assignment]
        get_db_path = None  # type: ignore[assignment]
    if flush_execution_record_spool is not None and get_db_path is not None:
        try:
            # 上一轮写库失败留下的补偿记录：手动入口开跑前先尝试补写（非静默、可自愈）
            flush_execution_record_spool(get_db_path())
        except Exception as exc:  # noqa: BLE001 — 补写失败不影响本轮回填
            logger.warning("名称回填手动触发前补写执行历史失败: %s", exc)  # i18n-allow: 内部运维日志
    try:
        from .scheduler import _backfill_validity_names
    except Exception as exc:  # noqa: BLE001 — 导入失败也必须有 manual error 行
        _record_manual_failure(exc)
        return
    try:
        # lock_held=True：全局单飞锁已由 trigger_name_backfill_now() 在请求线程获取，
        # 后台线程只转交观测入口，避免非重入锁被二次获取而误落 skipped=locked。
        _backfill_validity_names(trigger="manual", lock_held=True)
    except Exception as exc:  # noqa: BLE001 — 后台线程无调用方接收异常，必须就地降级并留痕
        logger.warning("名称回填手动触发执行异常（已静默降级）", exc_info=True)  # i18n-allow: 内部运维日志
        _record_manual_failure(exc)


def trigger_name_backfill_now() -> dict[str, Any]:
    """后台启动一轮名称回填，返回 `{"started": bool, "reason": str}`。

    - `started=True`：已启动后台线程，`reason=""`；
    - `started=False`：cron 或上一轮手动回填正在跑（同一把进程级单飞锁），
      `reason="already_running"`；本轮**不执行、不落执行历史**。
    """
    if not task_single_flight.acquire(TASK_VALIDITY_NAME_BACKFILL):
        logger.info("名称回填手动触发跳过：已有一轮在跑")  # i18n-allow: 内部运维日志
        return {"started": False, "reason": REASON_RUNNING}

    def _worker() -> None:
        try:
            _run_once()
        finally:
            # 请求线程 acquire、后台线程 release：threading.Lock 允许跨线程释放（有意交接）
            task_single_flight.release(TASK_VALIDITY_NAME_BACKFILL)

    threading.Thread(target=_worker, daemon=True, name="name-backfill-manual").start()
    logger.info("名称回填手动触发已启动（后台执行，结果见任务历史）")  # i18n-allow: 内部运维日志
    return {"started": True, "reason": ""}
