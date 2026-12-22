"""广域来源注册表：source_site → 描述与适配器构造；不注册标准查询 ALL_ADAPTERS。"""

# 约定：
# 一、flk 仍是独立 LegalSyncService；这里登记部委来源 descriptor 与统一构造入口。
# 二、所有部委来源默认由 legal.ministry.* 开关控制；CLI 显式 --source 可直接使用。
# 三、新来源只在完成 Task0 取证后登记，不写“猜站点”通用爬虫。

from __future__ import annotations

from typing import Any

from .base import SourceAdapter
from .http import SourceHttp
from .samr import SAMR_COLUMNS, SamrAdapter

SOURCE_REGISTRY: dict[str, dict[str, str]] = {}
for _site, _cfg in SAMR_COLUMNS.items():
    SOURCE_REGISTRY[_site] = {
        "source_site": _site,
        "label": f"国家市场监督管理总局·{_cfg['label']}",  # i18n-allow: 来源展示标签
        "kind": _cfg["kind"],
        "adapter": "samr",
    }


def available_sources() -> list[str]:
    """CLI --source 可用值：flk + 已取证登记的部委栏目。"""
    return ["flk", *SOURCE_REGISTRY.keys()]


def get_source_descriptor(source_site: str) -> dict[str, str] | None:
    """取来源描述；不存在返回 None，由调用方转参数错误。"""
    return SOURCE_REGISTRY.get(source_site)


def build_adapter(
    db: Any,
    source_site: str,
    *,
    http: Any | None = None,
    qps: float = 1.0,
    daily_cap: int = 5000,
    today_provider: Any = None,
    now_provider: Any = None,
    sleep: Any = None,
    max_retries: int = 3,
    backoff_base: float = 5.0,
) -> SourceAdapter:
    """构造一个 SAMR 栏目 adapter 及其隔离 SourceHttp。"""
    descriptor = get_source_descriptor(source_site)
    if descriptor is None:
        raise ValueError(f"unknown source: {source_site}")
    # 只构造已登记 adapter 类型，避免把未知站点误走 SAMR 解析器。
    if descriptor["adapter"] != "samr":
        raise ValueError(f"unsupported adapter: {descriptor['adapter']}")
    kwargs: dict[str, Any] = {
        "http": http,
        "qps": qps,
        "daily_cap": daily_cap,
        "max_retries": max_retries,
        "backoff_base": backoff_base,
    }
    if today_provider is not None:
        kwargs["today_provider"] = today_provider
    if now_provider is not None:
        kwargs["now_provider"] = now_provider
    if sleep is not None:
        kwargs["sleep"] = sleep
    return SamrAdapter(source_site, SourceHttp(db, source_site, **kwargs))
