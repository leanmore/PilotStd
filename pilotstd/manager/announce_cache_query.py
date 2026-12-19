"""公告缓存命中结果构造（QuerySubsystem 与 ScheduledService 共用口径）。"""

from __future__ import annotations

from typing import Any

from ..query.models import QueryResult


def standard_number_from_item(item: tuple[Any, ...]) -> str:
    """从查询引擎七元组还原标准号（code/number/year + part）。"""
    code = item[0] if len(item) > 0 else ""
    number = item[1] if len(item) > 1 else ""
    year = item[2] if len(item) > 2 else ""
    part = item[4] if len(item) > 4 else None
    part_str = f".{part}" if part else ""
    return f"{code} {number}{part_str}-{year}"


def build_cached_result(
    standard_number: str,
    cache_data: dict[str, Any],
    *,
    source_site: str = "web_announcement_match",
    source_label: str = "web端公告缓存",  # i18n-allow: 查询结果来源标签（默认 Web）
) -> QueryResult:
    """从公告缓存行构造 QueryResult；字段缺失时保持空值，不伪造有效性。"""
    data = cache_data or {}
    # 缓存来源是显式契约，供前端识别“来自本地公告缓存”而非实时站点。
    return QueryResult(
        standard_number=standard_number,
        standard_name=data.get("standard_name", data.get("std_name", "")),
        status=data.get("status", data.get("effect_status", "")),
        replaces=data.get("replaces", data.get("replaces_code", "")),
        implementation_date=data.get("implementation_date", ""),
        responsible_dept=data.get("responsible_dept", ""),
        is_adopted=data.get("is_adopted", False),
        match_status=data.get("match_status", "exact"),
        source_site=source_site,
        source=source_label,  # i18n-allow: 查询结果来源标签
        publish_date=data.get("publish_date", ""),
        abolition_date=data.get("abolition_date", ""),
        hcno=data.get("hcno", ""),
        is_downloadable=data.get("is_downloadable", True),
    )
