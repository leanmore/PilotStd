# 模块：通知日志的用户/系统可见性 SQL 片段（避免 _manager_ops 继续膨胀）
"""通知日志的用户作用域与系统通知可见性。"""

from __future__ import annotations

from typing import Any

_TABLE = "notification_log"

# ════════════════════════════════════════════════════════════════════ 分隔
# 列表筛选：统一在此拼装 WHERE（列名固定字面量、值走占位符），避免热点文件继续膨胀。
# ════════════════════════════════════════════════════════════════════ 分隔


def user_clause(user_id: int | None, include_system: bool) -> tuple[str, list[Any]]:
    """返回 user_id 过滤片段；管理员 include_system 时纳入 0/NULL 系统通知。"""
    if user_id is None:
        return "", []
    if include_system:
        return "(user_id = ? OR user_id = 0 OR user_id IS NULL)", [user_id]
    return "user_id = ?", [user_id]


def build_conditions(
    *,
    channel: str | None = None,
    status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    is_read: bool | None = None,
    level: str | None = None,
    user_id: int | None = None,
    include_system: bool = False,
) -> tuple[list[str], list[Any]]:
    """拼装通知日志列表的 WHERE 条件（唯一入口；`total` 与 `items` 共用同一份）。

    列名是固定字面量、值一律参数占位符（防注入）。`level`（C-01，0.245.0）按**落库列**
    精确匹配：v79 起新行是真实业务级别，v79 之前历史行是迁移保守回填值（多级别事件一律
    `info`），口径见 `docs/ops/2026-12-01-production-notification-30d-evidence.md` §11。
    """
    conditions: list[str] = []
    params: list[Any] = []
    if channel:
        conditions.append("channel = ?")
        params.append(channel)
    if status:
        conditions.append("status = ?")
        params.append(status)
    if level:
        conditions.append("level = ?")
        params.append(level)
    if start_date:
        # 允许调用方只传 YYYY-MM-DD（API 语义），补足时间边界；否则字符串比较会排除当天记录。
        conditions.append("sent_at >= ?")
        params.append(start_date if "T" in start_date else f"{start_date}T00:00:00")
    if end_date:
        conditions.append("sent_at <= ?")
        params.append(end_date if "T" in end_date else f"{end_date}T23:59:59")
    if user_id is not None:
        clause, scope_params = user_clause(user_id, include_system)
        conditions.append(clause)
        params.extend(scope_params)
    if is_read is not None:
        conditions.append("is_read = ?")
        params.append(1 if is_read else 0)
    return conditions, params


# ── 已读标记 / 未读计数（与列表筛选共用 user_clause 口径）──


def mark_one(db: Any, log_id: int, user_id: int | None, include_system: bool) -> int:
    """标记一条；返回真实受影响行数。"""
    if user_id is None:
        cur = db.execute(f"UPDATE {_TABLE} SET is_read = 1 WHERE id = ?", (log_id,))
    else:
        clause, params = user_clause(user_id, include_system)
        cur = db.execute(
            f"UPDATE {_TABLE} SET is_read = 1 WHERE id = ? AND {clause}",
            (log_id, *params),
        )
    return int(cur.rowcount or 0)


def mark_all(db: Any, user_id: int | None, include_system: bool) -> None:
    """标记全部未读；管理员 include_system 时同时清系统通知。"""
    if user_id is None:
        db.execute(f"UPDATE {_TABLE} SET is_read = 1")
        return
    clause, params = user_clause(user_id, include_system)
    db.execute(
        f"UPDATE {_TABLE} SET is_read = 1 WHERE is_read = 0 AND {clause}",
        tuple(params),
    )


def unread(db: Any, user_id: int | None, include_system: bool) -> int:
    """未读数；管理员 include_system 时包含系统通知。"""
    if user_id is None:
        row = db.fetchone(f"SELECT COUNT(*) AS cnt FROM {_TABLE} WHERE is_read = 0")
    else:
        clause, params = user_clause(user_id, include_system)
        row = db.fetchone(
            f"SELECT COUNT(*) AS cnt FROM {_TABLE} WHERE is_read = 0 AND {clause}",
            tuple(params),
        )
    return int(row["cnt"]) if row else 0
