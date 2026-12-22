"""v6.4 §5.7 喂养目标与活性模型（纯函数，供 property test 与抓取层自检）。"""

# 约定：
# 一、expected_type 只用于抓取层喂养义务，不用于使用层放行；放行只看 usable_until/generation。
# 二、healthy 常规→list；healthy 且 sxx=null→detail；degraded→detail；pending_healthy 按 flip。
# 三、paused_daily_cap/skipped 只是延后，不算喂养失效；circuit_break/disabled 才断供。
# 四、property test 必须能枚举这套映射；缺任一 expected_type 的喂养路径即测试失败。

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

from .freshness import DEGRADED, HEALTHY, PENDING_HEALTHY, SourceState

_logger = logging.getLogger(__name__)

LIST = "list"
DETAIL = "detail"
DELAY_ONLY_TASKS = ("paused_daily_cap", "skipped")
HARD_BLOCK_TASKS = ("paused_circuit_break", "disabled")


@dataclass(frozen=True, slots=True)
class FeedPlan:
    """某文档在当前来源态下的喂养目标与活性判断。"""

    expected_type: str
    feed_task: str
    active: bool
    reason: str


def _dt(value: str) -> datetime | None:
    """解析 ISO 时间；空值/坏值返回 None，由 flip 判定按无见证处理。"""
    # 空时间直接视为无见证，避免拿空值判 flip 或喂养活性。
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        # 坏时间戳按无见证告警，不能拿坏值判 flip 或喂养目标。
        _logger.warning("invalid feed timestamp: %r", value)
        return None


def _flip(list_at: str, detail_at: str) -> bool:
    """唯一 flip 定义：list_at > detail_at；相等归 detail。"""
    list_dt, detail_dt = _dt(list_at), _dt(detail_at)
    return bool(list_dt is not None and detail_dt is not None and list_dt > detail_dt)


def expected_type(state: SourceState, *, sxx_null: bool, list_at: str = "", detail_at: str = "") -> str:
    """按 §5.7 计算喂养目标类型；不读 status 是否现行，不做放行判断。"""
    if state.drift_mode == HEALTHY:
        return DETAIL if sxx_null else LIST
    if state.drift_mode == DEGRADED:
        return DETAIL
    if state.drift_mode == PENDING_HEALTHY:
        return LIST if _flip(list_at, detail_at) else DETAIL
    raise ValueError(f"unknown drift_mode: {state.drift_mode}")


def feed_task_for(target: str) -> str:
    """喂养目标对应的调度任务名（抓取层内部自检用）。"""
    if target == LIST:
        return "reconcile_list_compare"
    if target == DETAIL:
        return "detail_recheck_queue"
    raise ValueError(f"unknown feed target: {target}")


def feed_plan(state: SourceState, *, sxx_null: bool, list_at: str = "", detail_at: str = "") -> FeedPlan:
    """返回该文档的喂养目标与活性；circuit_break/disabled 对两路都判断供。"""
    target = expected_type(state, sxx_null=sxx_null, list_at=list_at, detail_at=detail_at)
    task = feed_task_for(target)
    if state.task_state in HARD_BLOCK_TASKS:
        return FeedPlan(target, task, False, "circuit_break/disabled 断供")  # i18n-allow: 内部断供原因，不是 UI 文案
    # paused_daily_cap / skipped 只延后，任务仍活着；scheduled 正常。
    return FeedPlan(target, task, True, "active")


def feed_liveness_ok(state: SourceState, *, sxx_null: bool, list_at: str = "", detail_at: str = "") -> bool:
    """指定状态必须存在活性喂养路径；否则抓取层自检 fail。"""
    return feed_plan(state, sxx_null=sxx_null, list_at=list_at, detail_at=detail_at).active
