"""查询缓存来源作用域：WIN-ANN 降级到实时站点时禁止读取任何公告来源行。"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterator

_ALLOW_ANNOUNCEMENT: ContextVar[bool] = ContextVar("allow_announcement_cache", default=True)
# 默认保持旧调用路径行为；只有 Win 整批选源的实时降级作用域显式置 False。


@contextmanager
def no_announcement_cache() -> Iterator[None]:
    """作用域内 CacheRepository/stale 回退不得读 announcement_match 或公告来源 standard 缓存。"""
    token = _ALLOW_ANNOUNCEMENT.set(False)
    try:
        yield
    finally:
        _ALLOW_ANNOUNCEMENT.reset(token)


def announcement_cache_allowed() -> bool:
    """当前查询上下文是否允许使用公告来源缓存（默认 legacy 允许，只有显式作用域禁止）。"""
    return bool(_ALLOW_ANNOUNCEMENT.get())


def is_announcement_source_row(row: Any) -> bool:
    """只按写入方显式标记判定公告来源；未知旧行不猜 result_json/文本。"""
    # 非映射行无法可靠判定来源，只返回 False 保留保守旧行为，避免模糊过滤普通网络缓存。
    if not hasattr(row, "get"):
        return False
    # 只认写入方显式 source/source_site 标记；不根据标题、结果文本猜旧行来源。
    source = str(row.get("source") or "").strip().lower()
    source_site = str(row.get("source_site") or "").strip().lower()
    return source in ("announcement", "web_announcement_match") or source_site in (
        "announcement",
        "web_announcement_match",
        "local_announcement_match",
    )
