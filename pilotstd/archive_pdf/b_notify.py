"""归档 PDF 队列终态通知：复用现有 `archive_failed` 事件，不新增事件/表/接口。

只在任务进入 `PARTIAL` 或最终 `FAILED` 时发出；载荷仅使用该事件已登记的键
（`count`/`error`/`standard_number`），把任务标识、状态、简要原因与时间写入
`error`，不写路径/正文/凭证。发送失败只告警，不改变任务终态。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from pilotstd.core.notification import notify_system
from pilotstd.core.std_utils import build_standard_number

from .b_retry import should_notify_terminal
from .state import PARTIAL

logger = logging.getLogger(__name__)
# 复用既有通知事件名，不新增事件登记/表/接口。
EVENT_ARCHIVE_FAILED = "archive_failed"


def _standard_number_for_job(db: Any, job: dict[str, Any]) -> str:
    """尽力从 `file_index` 拼标准号；无元数据/异常返回空串（不阻断通知）。"""
    job_id = str(job.get("job_id") or "")
    # 无 job_id 无法定位元数据，直接返回空串以免无意义查询。
    if not job_id:
        return ""
    try:
        row = db.fetchone(
            "SELECT fi.logical_code, fi.number, fi.year, fi.part FROM archive_pdf_job j "
            "JOIN archive_pdf_lineage l ON l.lineage_id = j.lineage_id "
            "LEFT JOIN file_index fi ON fi.file_path = l.current_path WHERE j.job_id=?",
            (job_id,),
        )
        # 无 file_index 元数据时返回空串，仅影响标准号展示，不阻断通知。
        if not row or row.get("logical_code") in (None, ""):
            return ""
        part = row.get("part")
        year = row.get("year")
        number = row.get("number") or 0
        return str(
            build_standard_number(
                str(row.get("logical_code") or ""),
                number,
                int(part) if part not in (None, -1) else None,
                int(year) if year else None,
            )
            or ""
        )
    except Exception as exc:  # noqa: BLE001 — 标准号只是附加信息，失败不阻断通知
        # 降级为可见告警：完整通知仍发送，仅标准号留空。
        logger.warning(
            "archive_pdf 通知取标准号失败: job=%s err=%s",  # i18n-allow: 内部日志
            job_id,
            type(exc).__name__,
        )
        return ""


def build_archive_failed_payload(
    job: dict[str, Any], *, standard_number: str = "", now: str | None = None
) -> dict[str, Any]:
    """构造 `archive_failed` 载荷（只用现有允许键；含任务标识/状态/原因/时间）。"""
    status = str(job.get("status") or "")
    job_id = str(job.get("job_id") or "")
    occurred = str(job.get("finished_at") or job.get("updated_at") or now or "")
    if status == PARTIAL:
        reason = "partial_pages_failed"
    else:
        reason = str(job.get("failure_code") or "unknown")
    # 字段标签用 ASCII 键值文本，避免新增 i18n 键；展示标题/正文仍由既有通知构建器本地化。
    error = f"job={job_id}; state={status}; reason={reason}; at={occurred}"
    return {"count": 1, "error": error, "standard_number": standard_number or ""}


def notify_terminal_job(
    db: Any, job: dict[str, Any], notifier: Callable[[str, dict[str, Any]], None] | None = None
) -> bool:
    """按需发送 `archive_failed`；返回是否实际调用发送器。发送异常只告警。"""
    # 非终态通知条件直接跳过，避免 PARTIAL/最终 FAILED 之外的作业误通知。
    if not should_notify_terminal(job):
        return False
    payload = build_archive_failed_payload(job, standard_number=_standard_number_for_job(db, job))
    # 默认走全局通知钩子；Win 端由宿主显式注入既有通知管理器回调。
    send = notifier if notifier is not None else notify_system
    try:
        send(EVENT_ARCHIVE_FAILED, payload)
        return True
    except Exception as exc:  # noqa: BLE001 — 通知失败不得影响任务终态或 worker 循环
        logger.warning(
            "archive_pdf 终态通知发送失败: job=%s state=%s err=%s",  # i18n-allow: 内部日志
            job.get("job_id"),
            job.get("status"),
            type(exc).__name__,
        )
        return False
