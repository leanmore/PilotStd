"""WG-07/09 共享的标准状态四桶展示映射；服务侧纯函数，避免仪表盘与状态Dialog口径漂移。"""

from __future__ import annotations

from typing import Any

from pilotstd.core.status import Status


# 四桶映射移服务侧供状态页与首页共用，未知桶先减去即将实施才是展示互斥值。
def four_status_counts(stats: dict[str, Any]) -> dict[str, int]:
    """把StandardService.get_stats结果映射为与Web四卡互斥口径；未知=未知桶-upcoming。"""
    by_status = stats.get("by_status", {})
    upcoming = int(stats.get("upcoming", 0) or 0)
    unknown_bucket = int(by_status.get(Status.UNKNOWN.value, 0) or 0)
    return {
        "active": int(by_status.get(Status.ACTIVE.value, 0) or 0),
        "inactive": int(by_status.get(Status.WITHDRAWN_NORMALIZED.value, 0) or 0),
        "upcoming": upcoming,
        "unknown": max(unknown_bucket - upcoming, 0),
    }
