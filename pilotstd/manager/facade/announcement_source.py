"""WIN-ANN 使用层选源纯策略：两个功能开关独立，一次查询整批只认一个公告来源。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

SOURCE_NONE = "none"
# 三个来源互斥仅指本批使用层；两个功能开关可同时为真，本机采集仍独立后台运行。
SOURCE_LOCAL = "local"
SOURCE_WEB = "web"


@dataclass
class WebBatch:
    """Web 批量查询内存结果：hits 仅在整批无 UNAVAILABLE 时可用；misses 走实时站点。"""

    hits: dict[int, dict[str, Any]] = field(default_factory=dict)
    misses: list[int] = field(default_factory=list)
    unavailable_index: int | None = None


def web_is_configured(config: Any) -> bool:
    """B 的 Web 通道需同时有非空地址和密钥；缺任一明确视为未配置，不拿上次结果。"""
    url = str(config.get("query.announcement_url", "") or "").strip()
    key = str(config.get("query.announcement_api_key", "") or "").strip()
    return bool(url and key)


def choose_announcement_source(
    *, local_enabled: bool, local_available: bool, web_enabled: bool, web_configured: bool
) -> str:
    """批次源选择：Web 优先；未配置/不可用再看本机；空本机不等于可用，最终实时站点。"""
    # B 已配且开启时 Web 整批优先；仅缺配置/不可用才降级，避免误把 A 当功能互斥。
    if web_enabled and web_configured:
        return SOURCE_WEB
    if local_enabled and local_available:
        return SOURCE_LOCAL
    return SOURCE_NONE


def collect_web_matches(numbers: list[str], lookup: Callable[[str], tuple[str, Any]]) -> WebBatch:
    """逐条取 Web typed 结果；一遇 UNAVAILABLE 立即中止并丢弃已收集 hits，绝不当 MISS。"""
    batch = WebBatch()
    for index, number in enumerate(numbers):
        state, payload = lookup(number)
        if state == "hit":
            batch.hits[index] = payload
        elif state == "miss":
            batch.misses.append(index)
        else:
            # 中途不可用立即中止；清空已命中/未命中，整批交回编排层决定降级或失败。
            batch.unavailable_index = index
            batch.hits.clear()
            batch.misses.clear()
            break
    return batch
