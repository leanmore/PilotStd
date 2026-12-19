# 模块：项目/查询/引擎/旧缓存回退
"""查询 stale 缓存回退的只读取数（B0.6 网络底座，Core 纯逻辑）。

网络查询失败后回退"请求前的旧缓存"是第二层兜底：**只读、不修改缓存命中语义**
（`query/cache.py` 的 `data_state='stale'` 仍不命中，正常链路不受影响），因此这里直读
缓存表行并绕过 TTL/失效标记，再把结果标注 `cache_state=stale` + `cached_at` 交给调用方。

边界：只碰 SQLite 只读查询；坏行/缺表/读失败一律返回 None（回退失败不能拖垮查询链路）。
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional, cast

from ...core.file_index import ANNOUNCEMENT_CACHE_TABLE  # noqa: F401  (导出给调用方复用)
from ..cache import CACHE_TABLE
from ..cache_policy import announcement_cache_allowed, is_announcement_source_row
from ..models import CACHE_STATE_STALE, QueryResult

logger = logging.getLogger(__name__)

# `result_json` 反序列化时允许的字段（不同版本缓存行可能多/少字段）
_VALID_RESULT_FIELDS = frozenset(QueryResult.__dataclass_fields__.keys())


def _fetch_row(cache: Any, target: str, source_site: str, table: str) -> Optional[dict[str, Any]]:
    """按标准号（可选站点）直读缓存表最新一行；读失败返回 None。"""
    db = getattr(cache, "_db", None)
    if db is None or not target:
        return None
    try:
        if source_site:
            return cast(
                "Optional[dict[str, Any]]",
                db.fetchone(
                    f"SELECT * FROM {table} WHERE standard_number=? AND source_site=? ORDER BY cached_at DESC LIMIT 1",
                    (target, source_site),
                ),
            )
        return cast(
            "Optional[dict[str, Any]]",
            db.fetchone(f"SELECT * FROM {table} WHERE standard_number=? ORDER BY cached_at DESC LIMIT 1", (target,)),
        )
    except Exception:  # noqa: BLE001 - 缓存读失败只影响兜底，不得让查询链路崩溃
        logger.warning("stale cache: read failed for %s", target)
        return None


def fetch_stale_result(
    cache: Any, target: str, source_site: str = "", table: str = CACHE_TABLE
) -> Optional[QueryResult]:
    """读旧缓存并转成 `cache_state=stale` 的结果；无行/坏行返回 None。"""
    row = _fetch_row(cache, target, source_site, table)
    if not row:
        return None
    # 禁用公告作用域内仅公告表/显式公告来源行被拒绝，普通网络 stale 缓存仍可回退。
    if not announcement_cache_allowed():
        if table == ANNOUNCEMENT_CACHE_TABLE or is_announcement_source_row(row):
            return None
    payload = row.get("result_json")
    if not isinstance(payload, str):
        return None
    try:
        data = json.loads(payload)
    except (TypeError, ValueError) as exc:
        logger.warning("stale cache: result_json parse failed (%s)", exc)
        return None
    if not isinstance(data, dict):
        return None
    filtered = {key: value for key, value in data.items() if key in _VALID_RESULT_FIELDS}
    filtered.setdefault("standard_number", target)
    try:
        result = QueryResult(**filtered)
    except (TypeError, ValueError) as exc:
        logger.warning("stale cache: rebuild QueryResult failed (%s)", exc)
        return None
    # 回退结果必须显式标注来源与缓存时间，UI 才能提示"可能过期"
    result.cache_state = CACHE_STATE_STALE
    result.cached_at = str(row.get("cached_at", "") or "")
    if not result.source_site:
        result.source_site = source_site
    return result
