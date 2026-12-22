"""法规广域来源适配层（部委等）；不注册标准查询 ALL_ADAPTERS。"""

from .registry import SOURCE_REGISTRY, available_sources, get_source_descriptor

__all__ = ["SOURCE_REGISTRY", "available_sources", "get_source_descriptor"]
