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
            "validity_name_backfill",
            "error",
            f"manual trigger failed: {exc}",
            trigger="manual",
        )
    except Exception as record_exc:  # noqa: BLE001 — 兜底记录自身失败只记 ERROR，不再向上抛
        logger.error("名称回填手动触发兜底记录失败: %s", record_exc, exc_info=True)  # i18n-allow: 内部运维日志


def _run_once() -> None:
    """在后台线程执行一轮并落任务历史（异常只记日志，静默边界）。"""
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
        _backfill_validity_names(trigger="manual")
    except Exception as exc:  # noqa: BLE001 — 后台线程无调用方接收异常，必须就地降级并留痕
        logger.warning("名称回填手动触发执行异常（已静默降级）", exc_info=True)  # i18n-allow: 内部运维日志
        _record_manual_failure(exc)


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
