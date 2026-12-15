"""聚合搜索结果数据类（`aggregation.py` 的返回结构，独立成模块以控制单文件规模）。

拆分原因（G-010）：`aggregation.py` 已在 400 行警告档，数据类只是结构声明，
与编排流程同文件会让文件继续膨胀；纯结构独立后编排器只保留「选站 → 检索 → 合并 → 排序」。

兼容性约定：`SiteOutcome.to_dict()` 的字段集合**不得变化**（`sites[]` 是既有 API 契约，
前端/脚本已按 `site/ok/elapsed_ms/count/error` 消费）；新增的 `error_kind`/`detail`
只进入 `stats.sites_detail[]`（见 `aggregation_input.site_detail`）。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SiteOutcome:
    """单站检索结果摘要（用于可观测性与 UI 的失败可见）。

    `error` 保持旧契约：超时标记 `timeout` 或异常类型名；
    `error_kind`/`detail` 是站点级明细的补充字段（`detail` 含异常消息，输出前脱敏）。
    """

    site: str
    ok: bool
    elapsed_ms: int
    count: int = 0
    error: str = ""
    # 失败原因机器键：timeout / adapter_unavailable / exception / unknown（空串=成功）
    error_kind: str = ""
    # 原始错误摘要（可能含异常消息/URL，`aggregation_input.sanitize_error` 负责脱敏截断）
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """转可 JSON 序列化字典（**保持旧字段集合**，新字段只走 sites_detail）。"""
        return {
            "site": self.site,
            "ok": self.ok,
            "elapsed_ms": self.elapsed_ms,
            "count": self.count,
            "error": self.error,
        }


@dataclass
class AggregateItem:
    """聚合后的单条标准（同号合并多站来源）。"""

    standard_number: str
    standard_name: str = ""
    status: str = ""
    status_key: str = ""
    confidence: str = "keyword"
    sources: list[str] = field(default_factory=list)
    # 排序可解释性（R7）：rank_score 为加权总分，rank_reason 为机器键（前端三语本地化）
    rank_score: float = 0.0
    rank_reason: str = ""
    # 本地公告缓存命中时补充的公告字段（外部站点结果保持空）
    announcement_no: str = ""
    publish_date: str = ""
    abolition_date: str = ""
    announcement_title: str = ""
    announcement_record_id: int | None = None
    record_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """转可 JSON 序列化字典。"""
        return {
            "standard_number": self.standard_number,
            "standard_name": self.standard_name,
            "status": self.status,
            "status_key": self.status_key,
            "confidence": self.confidence,
            "sources": list(self.sources),
            "rank_score": self.rank_score,
            "rank_reason": self.rank_reason,
            "announcement_no": self.announcement_no,
            "publish_date": self.publish_date,
            "abolition_date": self.abolition_date,
            "announcement_title": self.announcement_title,
            "announcement_record_id": self.announcement_record_id,
            "record_id": self.record_id,
        }


@dataclass
class AggregateResult:
    """聚合查询结果：是否启用 + 合并条目 + 逐站摘要 + 总耗时 + 输入形态/归因。"""

    query: str
    enabled: bool
    items: list[AggregateItem] = field(default_factory=list)
    sites: list[SiteOutcome] = field(default_factory=list)
    elapsed_ms: int = 0
    stats: dict[str, Any] = field(default_factory=dict)
    # 输入形态（number/keyword/mixed）与规范化查询（编号形态用于精确匹配，其余保留原文）
    query_kind: str = "keyword"
    normalized_query: str = ""
    # 空结果/部分失败归因："" / not_found_any / all_sites_failed / partial_sites_failed
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        """转可 JSON 序列化字典（API 响应直接复用）。"""
        return {
            "query": self.query,
            "query_kind": self.query_kind,
            "normalized_query": self.normalized_query,
            "reason": self.reason,
            "enabled": self.enabled,
            "elapsed_ms": self.elapsed_ms,
            "items": [item.to_dict() for item in self.items],
            "sites": [site.to_dict() for site in self.sites],
            "stats": dict(self.stats),
        }
