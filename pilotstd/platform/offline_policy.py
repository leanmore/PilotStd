# 模块：项目/平台/离线策略
"""离线行为决策（B0.6 网络底座，Desktop 层纯函数）。

把「当前网络三态 + 动作类型 + 是否有本地缓存」映射为**唯一决策**，供 UI handler 执行，
避免查询/下载/公告/OCR 各自写一套"离线时怎么办"。

行为矩阵（设计见 `docs/plans/2026-12-01-win-network-foundation-design.md` §四）：

| 场景 | 查询 | 下载 | 公告抓取 | OCR 模型下载 | UI |
|---|---|---|---|---|---|
| online | 正常 | 正常 | 正常 | 正常 | 无横幅 |
| degraded | 继续（结果标注失败站点） | 正常（单站失败走失败队列） | 正常 | 正常 | 黄色横幅 |
| offline | 只读：缓存 + 文件索引 | 任务排队不发起 | 延后 | 排队 | 红色横幅 |

**便携版边界**：离线为**只读降级**，不发起任何网络写入；本地排队持久化在 data 目录。
本模块零 IO、零 Qt：只做决策，副作用由调用方（UI handler）承担。
"""

from __future__ import annotations

from enum import Enum
from typing import Any

# 决策原因码（稳定机器键，UI 翻译用；空串=无特殊说明）
REASON_ALLOWED = ""
REASON_DEGRADED_CACHE_FIRST = "degraded_cache_first"
REASON_OFFLINE_CACHE_ONLY = "offline_cache_only"
REASON_OFFLINE_NO_CACHE = "offline_no_cache"
REASON_OFFLINE_QUEUED = "offline_queued"


class Action(str, Enum):
    """可被离线策略约束的动作类型。"""

    QUERY = "query"
    DOWNLOAD = "download"
    ANNOUNCE = "announce"
    OCR_DOWNLOAD = "ocr_download"


class Decision(str, Enum):
    """策略决策（`str` 子类便于日志/序列化）。"""

    ALLOW = "allow"
    QUEUE = "queue"
    READ_CACHE_ONLY = "read_cache_only"
    REJECT = "reject"


# 离线时需要延后（而非直接失败）的动作：写入型/拉取型网络动作
_QUEUE_ACTIONS: frozenset[Action] = frozenset({Action.DOWNLOAD, Action.ANNOUNCE, Action.OCR_DOWNLOAD})


def _state_value(snapshot: Any) -> str:
    """从快照/枚举/字符串中提取状态值（容忍 fake 快照，不制造第二套状态定义）。"""
    state = getattr(snapshot, "state", snapshot)
    value = getattr(state, "value", state)
    return str(value or "")


def has_usable_cache(has_cache: bool = False, use_cache: bool = True) -> bool:
    """本地缓存是否可作为离线只读数据源（缓存开关关闭时即便有行也不读）。"""
    return bool(has_cache and use_cache)


def decide(
    action: Action | str,
    snapshot: Any,
    has_cache: bool = False,
    use_cache: bool = True,
) -> tuple[Decision, str]:
    """返回 `(决策, 原因码)`；未知动作按最保守的 `REJECT` 处理（不猜）。

    Args:
        action: 动作类型（`Action` 或其值字符串）。
        snapshot: `NetworkSnapshot`（或任何带 `state` 的替身）；缺省按在线处理。
        has_cache: 本地是否已有可用缓存（离线查询的只读数据源）。
        use_cache: 缓存功能是否开启（关闭时离线查询无数据源，直接拒绝）。
    """
    try:
        act = action if isinstance(action, Action) else Action(str(action))
    except ValueError:
        return Decision.REJECT, REASON_OFFLINE_NO_CACHE
    state = _state_value(snapshot) or "online"
    if state == "online":
        return Decision.ALLOW, REASON_ALLOWED
    if state == "degraded":
        # 降级不阻断业务：查询优先走缓存但允许继续尝试可用站点
        if act is Action.QUERY:
            return Decision.ALLOW, REASON_DEGRADED_CACHE_FIRST
        return Decision.ALLOW, REASON_ALLOWED
    # offline（含未知状态：按离线最保守处理，绝不静默联网）
    if act is Action.QUERY:
        if has_usable_cache(has_cache, use_cache):
            return Decision.READ_CACHE_ONLY, REASON_OFFLINE_CACHE_ONLY
        return Decision.REJECT, REASON_OFFLINE_NO_CACHE
    if act in _QUEUE_ACTIONS:
        return Decision.QUEUE, REASON_OFFLINE_QUEUED
    return Decision.REJECT, REASON_OFFLINE_NO_CACHE


def should_attempt_network(action: Action | str, snapshot: Any) -> bool:
    """该动作此刻是否允许发起网络请求（UI 在启动 Worker 前的前置判断）。"""
    decision, _reason = decide(action, snapshot)
    return decision is Decision.ALLOW
