"""WG-10 下载队列只读投影：仅 task_queue 的 download 行；坏负载保留、不写/不重试。"""

from __future__ import annotations

import json
import logging
from typing import Any, cast

from pilotstd.download.failure_queue import classify_message, is_retryable

logger = logging.getLogger(__name__)

_KNOWN_STATUSES = (
    "pending",
    "running",
    "retrying",
    "success",
    "failed",
    "skipped",
    "paused",
    "completed",
    "cancelled",
)


# 计数字段可能为空串或坏文本，单字段非法按零显示但不丢整行。
def _int(value: Any) -> int:
    """数据库/JSON计数允许为空或字符串；非法值按0显示，不因为一条坏字段丢整行。"""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        # 类型异常是坏队列字段的可见告警，不能静默；返回值只供单行展示兜底。
        logger.warning("download queue integer field invalid: %r", value)  # i18n-allow: 内部日志
        return 0


# 负载只接受字典；坏文本或数组由调用方保留原始列，不能静默消失。
def _decode(raw: Any) -> dict[str, Any] | None:
    """result_json只接受字典负载；损坏/非字典返回None，由调用方保留原始列。"""
    if isinstance(raw, dict):
        return raw
    # 空负载没有可解析字典，直接返回空让上层用列值兜底而非报错丢行。
    if not raw:
        return None
    try:
        value = json.loads(str(raw))
    except (TypeError, ValueError, json.JSONDecodeError):
        # 坏JSON必须留下告警并保留原行，不能把它当空队列静默丢弃。
        logger.warning("download queue payload JSON invalid; keeping raw row")  # i18n-allow: 内部日志
        return None
    return value if isinstance(value, dict) else None


# 任务列与下载负载只读合成，错误原因只按既有分类兜底，不改预算。
def _project(row: Any) -> dict[str, Any]:
    """任务列+下载负载只读合成；缺失字段给空值，坏负载标记且保留task_id/status/error。"""
    data = dict(row)
    payload = _decode(data.get("result_json"))
    valid = payload is not None
    payload = payload or {}
    message = str(payload.get("error_message") or data.get("error_log") or "")
    reason = str(payload.get("reason_code") or data.get("reason_code") or "").strip()
    if not reason and message:
        reason = str(classify_message(message) or "")
    return {
        "task_id": str(data.get("task_id") or ""),
        "status": str(data.get("status") or "").strip().lower(),
        "total_items": _int(data.get("total_items")),
        "completed_items": _int(data.get("completed_items")),
        "failed_items": _int(data.get("failed_items")),
        "created_at": str(data.get("created_at") or ""),
        "updated_at": str(data.get("updated_at") or ""),
        "standard_number": str(payload.get("standard_number") or ""),
        "standard_name": str(payload.get("standard_name") or ""),
        "source_site": str(payload.get("source_site") or ""),
        "retry_count": _int(payload.get("retry_count")),
        "max_retries": _int(payload.get("max_retries")),
        "queue_attempts": _int(payload.get("queue_attempts")),
        "reason_code": reason,
        "retryable": bool(reason and is_retryable(reason)),
        "error_message": message,
        "error_log": str(data.get("error_log") or ""),
        "next_retry_at": str(payload.get("next_retry_at") or ""),
        "saved_path": str(payload.get("saved_path") or ""),
        "payload_valid": valid,
    }


# 摘要与筛选共用完整下载行集，先取全量再筛选，摘要不受筛选影响。
def _rows(db_or_service: Any) -> list[Any]:
    """完整download行集（全量摘要与筛选共用同一数据源，摘要不随筛选改变）。"""
    db = getattr(db_or_service, "db", db_or_service)
    return cast(
        "list[Any]",
        db.fetchall(
            "SELECT task_id,task_type,status,total_items,completed_items,failed_items,created_at,updated_at,"
            "error_log,result_json FROM task_queue WHERE task_type='download' ORDER BY updated_at DESC,task_id DESC"
        ),
    )


# 摘要始终按全量下载行统计，成功与跳过分开、坏负载只计数不丢弃。
def download_queue_summary(db_or_service: Any) -> dict[str, Any]:
    """全量download摘要：按实际状态计数，不把筛选子集或其它task_type混入。"""
    rows = [_project(row) for row in _rows(db_or_service)]
    by_status = {name: 0 for name in _KNOWN_STATUSES}
    bad_payload = 0
    retryable_failed = 0
    for item in rows:
        status = item["status"] or "unknown"
        by_status[status] = by_status.get(status, 0) + 1
        if not item["payload_valid"]:
            bad_payload += 1
        if item["status"] == "failed" and item["retryable"]:
            retryable_failed += 1
    return {
        "total": len(rows),
        "by_status": by_status,
        "bad_payload": bad_payload,
        "failed_retryable": retryable_failed,
    }


# 先投影全量再按状态和关键词筛选，最后内存切页，避免总数错位。
def list_download_queue(
    db_or_service: Any, *, status: str = "", keyword: str = "", page: int = 1, page_size: int = 100
) -> dict[str, Any]:
    """只读分页/筛选：先投影全量，再筛状态与标准号/名称/任务标识关键词。"""
    items = [_project(row) for row in _rows(db_or_service)]
    wanted_status = str(status or "").strip().lower()
    q = str(keyword or "").strip().lower()
    if wanted_status:
        items = [item for item in items if item["status"] == wanted_status]
    if q:
        items = [
            item
            for item in items
            if q in item["standard_number"].lower()
            or q in item["standard_name"].lower()
            or q in item["task_id"].lower()
        ]
    page = max(1, int(page))
    page_size = max(1, min(int(page_size), 200))
    offset = (page - 1) * page_size
    return {"items": items[offset : offset + page_size], "total": len(items), "page": page, "page_size": page_size}
