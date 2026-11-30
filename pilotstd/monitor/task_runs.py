# 模块：项目/监控—任务执行历史 API 视图（单一事实源）
"""任务执行历史的对外视图映射（颗粒度审计批次4 T-05 口径统一）。

`/api/monitor/task-runs` 与 `/api/scheduler/history` 是同一张表 `task_execution_history`
的两个入口：旧实现一个返回归一 `result`、另一个返回 DB 原始行，同一 run 在两页可能显示
不同状态名（`error` vs `failed`）。本模块把「行 → API item」收敛成唯一映射：

- 原始 `status` 保留（历史值 `error` 兼容老调用方）；
- 归一 `result`（`success/partial/failed/skipped/unknown`）是展示与统计的唯一口径；
- `reason_code`/`reason_key`/`summary` 与脱敏后的 `error_summary` 同源；
- 排序/过滤由 `task_history` 的查询函数统一（`finished_at DESC, id DESC`），本模块不碰 SQL。

**脱敏口径**：`error_message` 落库存真，对外仅出 `error_summary`（脱敏）；
旧入口若需保留 `error_message` 字段，也必须是脱敏后的值。
"""

from __future__ import annotations

from typing import Any, Optional

from ..core.task_reason import classify_failure, reason_message_key, redact_error
from .task_health import normalize_result


def counts_of(row: dict[str, Any]) -> Optional[dict[str, int]]:
    """读取行内四个计数列；全部为 NULL（历史行）时返回 None（不可统计）。"""
    columns = (
        ("processed", "processed_count"),
        ("succeeded", "succeeded_count"),
        ("failed", "failed_count"),
        ("skipped", "skipped_count"),
    )
    values: dict[str, Optional[int]] = {}
    for alias, column in columns:
        raw = row.get(column)
        try:
            values[alias] = None if raw is None else max(0, int(raw))
        except (TypeError, ValueError):
            values[alias] = None
    if all(value is None for value in values.values()):
        return None
    return {key: int(value or 0) for key, value in values.items()}


def to_task_run_item(row: dict[str, Any]) -> dict[str, Any]:
    """执行历史行 → 两个历史入口共用的 API item（向后兼容键全部保留）。"""
    status = str(row.get("status") or "")
    result = normalize_result(status)
    error_summary = redact_error(row.get("error_message")) or None
    raw_code = str(row.get("reason_code") or "").strip() or classify_failure(row.get("error_message"), status)
    reason_code: Optional[str] = raw_code or None
    task_id = str(row.get("task_name") or "")
    return {
        "id": row.get("id", 0),
        "task_id": task_id,
        # 旧 `/api/scheduler/history` 的字段名，保留避免破坏既有消费方
        "task_name": task_id,
        "trigger": row.get("trigger") or "cron",
        "started_at": row.get("started_at"),
        "finished_at": row.get("finished_at", ""),
        "duration_ms": row.get("duration_ms"),
        "status": status,
        "result": result,
        "error_summary": error_summary,
        # 旧入口字段名兼容：值已是脱敏文本（落库存真、展示脱敏）
        "error_message": error_summary,
        "reason_code": reason_code,
        "reason_key": reason_message_key(reason_code) if reason_code else None,
        "summary": row.get("summary"),
        "counts": counts_of(row),
    }
