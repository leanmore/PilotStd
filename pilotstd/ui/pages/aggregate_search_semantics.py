# 模块：项目/界面/页面/聚合搜索语义
"""聚合搜索结果的展示语义（Win B2，0.253.0；零 Qt，可独立单测）。

## 为什么单独一层

聚合窗口的「机器键 → 三语文案」全是纯规则：输入形态、置信度、状态键、
``rank_reason`` 语法、失败分类、能力类型、空结果三态。抽成纯 Python 后：
- 单测不需要 Qt/窗口，也不用构造 QThread；
- 与 Web 的 ``AggregateRankReason.vue`` / ``AggregateEmptyState.vue`` 口径一致；
- 机器键**只翻译、不改写**：未知键原样回显，后端新增因子时 Win 不会白屏或误译。

数据来源一律是 Core 的 ``AggregateResult``（``pilotstd.query.aggregation_models``），
本模块不做分类/排序判定（单一事实源）。
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from pilotstd.core.status import STATUS_EN_KEYS, normalize_status
from pilotstd.i18n import _ as tr
from pilotstd.query.aggregation_input import (
    QUERY_KIND_KEYWORD,
    QUERY_KIND_MIXED,
    QUERY_KIND_NUMBER,
    REASON_ALL_FAILED,
    REASON_PARTIAL,
    site_detail,
)

# 状态键闭集（与 Web `AggregateRankReason.vue` 的 STATUS_KEYS 对齐；未知键原样回显）
_STATUS_KEYS = frozenset(
    {"active", "upcoming", "withdrawn", "superseded", "voided", "expired", "pending", "unknown"}
)
# 输入形态 → i18n 键（闭集来自共享 `aggregation_input`）
_QUERY_KIND_KEYS = {
    QUERY_KIND_NUMBER: "aggregate_search.query_kind.number",
    QUERY_KIND_KEYWORD: "aggregate_search.query_kind.keyword",
    QUERY_KIND_MIXED: "aggregate_search.query_kind.mixed",
}
# 下载能力类型 → i18n 键（``download_type`` 机器键来自 capability_service）
_CAPABILITY_KEYS = {
    "full_text": "aggregate_search.capability.full_text",
    "requires_login": "aggregate_search.capability.requires_login",
    "metadata_only": "aggregate_search.capability.metadata_only",
    "unsupported": "aggregate_search.capability.unsupported",
}
# `rank_reason` 语法：`<status_key>[/<N>sites][/downloadable]`（见 query.md）
_SITES_TOKEN_RE = re.compile(r"^(\d+)sites$")


def status_text(item: Any) -> str:
    """条目状态文案：status_key 走三语；未知键回退后端原始状态值/「未知」。"""
    key = str(getattr(item, "status_key", "") or "")
    if key in _STATUS_KEYS:
        return tr(f"aggregate_search.status.{key}")
    raw = str(getattr(item, "status", "") or "")
    return raw or tr("aggregate_search.status.unknown")


def raw_status_text(value: Any) -> str:
    """本地命中原始状态（file_index 中文值/英文键）→ 三语；未知值原样回显。

    本地命中来自 file_index.status，数据库历史值为中文（现行/废止/即将实施等）；
    用 core.status 的权威映射转成 aggregate_search.status.*，避免英文/繁体界面
    混排简体原文，同时保留未知值不猜测。
    """
    raw = str(value or "").strip()
    # 空状态回退 unknown，避免把缺失/脏值猜测为现行或废止。
    if not raw:
        return tr("aggregate_search.status.unknown")
    normalized = normalize_status(raw)
    key = STATUS_EN_KEYS.get(normalized) or STATUS_EN_KEYS.get(raw) or _STATUS_KEYS_LOOKUP.get(raw.lower())
    if key:
        return tr(f"aggregate_search.status.{key}")
    return raw


_STATUS_KEYS_LOOKUP = {key: key for key in _STATUS_KEYS}


def confidence_text(item: Any) -> str:
    """置信度文案：精确/关键词；后端新增值原样回显（不误译）。"""
    confidence = str(getattr(item, "confidence", "") or "")
    if confidence in ("exact", "keyword"):
        return tr(f"aggregate_search.confidence.{confidence}")
    return confidence


def query_kind_text(kind: str) -> str:
    """输入形态文案：number/keyword/mixed；未知形态原样回显。"""
    key = _QUERY_KIND_KEYS.get(str(kind or ""))
    return tr(key) if key else str(kind or "")


def rank_reason_text(reason: str, score: float = 0.0) -> str:
    """把 ``rank_reason`` 机器键翻成三语文案（`/` 分段；未知段原样回显）。

    Args:
        reason: 后端 ``rank_reason``（如 ``active/3sites/downloadable``）。
        score: 排序总分（非 0 时附加「排序分」提示，供排查"为什么这条在前"）。
    """
    text = " ".join(str(reason or "").split())
    if not text:
        return ""
    parts = [token_text(token) for token in text.split("/") if token]
    label = " / ".join(part for part in parts if part)
    if label and score:
        label = f"{label}（{tr('aggregate_search.rank_reason.score').format(score=f'{score:.2f}')}）"
    return label


def token_text(token: str) -> str:
    """单个排序因子机器键 → 本地化文案；不认识的键原样回显（前向兼容）。"""
    sites = _SITES_TOKEN_RE.match(token)
    if sites:
        return tr("aggregate_search.rank_reason.sites").format(n=int(sites.group(1)))
    if token == "downloadable":
        return tr("aggregate_search.rank_reason.downloadable")
    if token in _STATUS_KEYS:
        return tr(f"aggregate_search.status.{token}")
    return token


def error_kind_text(kind: str) -> str:
    """失败分类文案：timeout/adapter_unavailable/exception；未知分类显示「未知错误」。"""
    value = str(kind or "")
    if value in ("timeout", "adapter_unavailable", "exception"):
        return tr(f"aggregate_search.error_kind.{value}")
    return tr("aggregate_search.error_kind.unknown")


def capability_text(capability: Any) -> str:
    """下载能力文案：``可下载/需登录/仅元数据/不支持``（+ 需 hcno 标记）。

    ``capability`` 为 ``None``（能力服务降级）时显示占位符，不谎报「不支持」。
    """
    if capability is None:
        return "-"
    download_type = str(
        getattr(capability, "download_type", "") or getattr(capability, "type", "") or ""
    )
    key = _CAPABILITY_KEYS.get(download_type)
    label = tr(key) if key else tr("aggregate_search.capability.unsupported")
    if bool(getattr(capability, "requires_hcno", False)):
        label = f"{label}（{tr('aggregate_search.capability.requires_hcno')}）"
    return label


def summary_text(result: Any) -> str:
    """结果摘要行：命中数 + 成功站点/候选站点 + 总耗时（毫秒）。"""
    stats = getattr(result, "stats", {}) or {}
    items = stats.get("items", len(getattr(result, "items", []) or []))
    return tr("aggregate_search.summary").format(
        items=items,
        ok=stats.get("sites_ok", 0),
        total=stats.get("sites_total", 0),
        ms=getattr(result, "elapsed_ms", 0),
    )


def input_shape_text(result: Any) -> str:
    """输入形态 + 规范化查询的回显文案（编号形态为规范化编号，其余保留原文）。"""
    normalized = str(getattr(result, "normalized_query", "") or "") or str(
        getattr(result, "query", "") or ""
    )
    return tr("aggregate_search.input_shape").format(
        kind=query_kind_text(getattr(result, "query_kind", "")),
        query=normalized,
    )


def site_detail_rows(result: Any) -> list[dict[str, Any]]:
    """站点明细行：优先 ``stats.sites_detail``（含失败分类），旧结果回退 ``sites[]``。"""
    stats = getattr(result, "stats", {}) or {}
    details = stats.get("sites_detail")
    if details:
        return [dict(row) for row in details]
    return [site_detail(site) for site in getattr(result, "sites", []) or []]


def failure_lines(rows: Sequence[dict[str, Any]]) -> list[str]:
    """失败站点明细行（空结果全失败态展示）：``站点 · 失败分类 · 脱敏错误``。"""
    lines: list[str] = []
    for row in rows:
        if row.get("ok"):
            continue
        line = f"{row.get('site', '')} · {error_kind_text(str(row.get('error_kind', '')))}"
        detail = str(row.get("error", "") or "")
        if detail:
            line = f"{line} · {detail}"
        lines.append(line)
    return lines


def empty_state(
    reason: str, rows: Sequence[dict[str, Any]], sites_total: int
) -> tuple[str, str, list[str]]:
    """空结果三态差异化文案（返回 标题/提示/失败明细）。

    - ``all_sites_failed``：全站失败（不是「未收录」，而是站点异常）；
    - 候选站点为 0：没有可检索站点（配置/适配器问题，与未收录区分）；
    - 其余（``not_found_any``/空归因）：站点正常但确实没有匹配。
    """
    if not sites_total and not rows:
        return (
            tr("aggregate_search.empty_no_sites"),
            tr("aggregate_search.empty_no_sites_hint"),
            [],
        )
    if reason == REASON_ALL_FAILED:
        return (
            tr("aggregate_search.empty_all_failed"),
            tr("aggregate_search.empty_all_failed_hint"),
            failure_lines(rows),
        )
    return (tr("aggregate_search.empty"), tr("aggregate_search.empty_hint"), [])


def is_partial(reason: str) -> bool:
    """是否「有命中但部分站点失败」（结果可能不完整，需要提示）。"""
    return reason == REASON_PARTIAL


def is_enabled(service: Any) -> bool:
    """服务是否启用（替身缺 ``enabled`` 时按启用处理，不阻断真实服务）。"""
    return bool(getattr(service, "enabled", True))
