"""聚合搜索输入形态识别与结果归因（纯函数，可独立单测）。

拆分原因（G-010）：`aggregation.py` 已在 400 行警告档，而「输入形态 / 规范化 / 空结果归因 /
站点明细 / 错误脱敏」都是可独立验证的规则，抽到本模块后编排器只保留流程。

术语（API 契约，见 `docs/architecture/modules/query.md`）：
- `number`：整段输入可解析为标准号；`normalized_query` 为规范化编号，用作精确匹配键；
- `keyword`：解析不出标准号；`normalized_query` 保留用户原文；
- `mixed`：同时含名称/关键词与标准号；`normalized_query` 保留原文（编号部分仍走解析）。

空结果归因矩阵（`reason`，正常有结果且无失败时为 `""`）：
- 有命中 + 有站点失败 → `partial_sites_failed`；
- 0 命中 + 全部站点失败 → `all_sites_failed`；
- 0 命中 + 至少一个站点正常（或无失败站点）→ `not_found_any`。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from pilotstd.core.std_utils import parse_std_number

# 输入形态（响应 `query_kind`）
QUERY_KIND_NUMBER = "number"
QUERY_KIND_KEYWORD = "keyword"
QUERY_KIND_MIXED = "mixed"

# 空结果/部分失败归因（响应 `reason`）
REASON_NOT_FOUND = "not_found_any"
REASON_ALL_FAILED = "all_sites_failed"
REASON_PARTIAL = "partial_sites_failed"

# 标准号里的 ASCII 词元（编号、前缀、年份部分）；中文/空格把词元切开
_QUERY_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9/.:\-]*")
# 词元之间可拼成同一编号的分隔（纯空白或分隔符；跨中文不可拼）
_GAP_JOIN_RE = re.compile(r"^[\s\-:.·]*$")
# 「有意义残留」：字母/数字/中文（下划线不算，避免 `____` 被判为名称）
_HAS_WORD_RE = re.compile(r"[^\W_]", re.UNICODE)
# 单个标准号最多跨越的词元数（GB/T 1.1-2020 = 2、MSS SP 55-2006 = 3，留余量到 6）
_MAX_SPAN_TOKENS = 6
# 错误摘要最大长度（站点级明细的 `error` 契约）
_ERROR_MAX_LEN = 160


@dataclass(frozen=True)
class QueryInput:
    """一次聚合查询的输入形态与规范化结果（`search()` 内构造，随响应返回）。"""

    raw: str
    kind: str
    normalized_query: str
    parsed: dict[str, Any] | None = None


def _normalize_number(span: str, parsed: dict[str, Any]) -> str:
    """把编号片段规范化为 `<CODE> <body>`：压缩空白、分隔符两侧不留空格、代码大写。

    不按解析字段重组（`parse_std_number` 对无年份写法可能不拆分部号，重组会丢信息），
    而是保留用户编号本体的写法，只做形态归一，保证 `gb/t1.1-2020` 与结果编号可精确比较。
    """
    code = str(parsed.get("raw_code") or "").strip()
    body = span.strip()
    if code and body.lower().startswith(code.lower()):
        body = body[len(code) :]
    body = " ".join(body.split())
    body = re.sub(r"\s*([-:./])\s*", r"\1", body).strip()
    return f"{code} {body}".strip() if code else body


def _find_number_span(text: str) -> tuple[dict[str, Any], int, int] | None:
    """在文本中寻找可解析的标准号片段，返回 (解析结果, 起始下标, 结束下标)。

    标准号可能出现在开头（`GB/T 1.1-2020 名称`）或名称之后（`名称 GB/T 1.1-2020`），
    因此按「连续 ASCII 词元」滑窗尝试 `parse_std_number`；跨中文的片段不拼接
    （中文是名称/关键词的一部分，不参与编号解析）。

    同一位置可能有多个可解析片段：`DB50/T` 会被 DB 解析器误判成 `DB 50`，`GB/T 1.1-2020
    design` 会把尾随英文当合法后缀。判定取「覆盖数字词元最多、且跨度最短」的片段——
    既覆盖完整编号（`DB50/T 950-2026` 两段都取），又不把尾随名称吞进编号。
    """
    tokens = list(_QUERY_TOKEN_RE.finditer(text))
    for i, first in enumerate(tokens):
        best: tuple[tuple[int, int], dict[str, Any], int, int] | None = None
        for j in range(i, min(i + _MAX_SPAN_TOKENS, len(tokens))):
            gap = text[tokens[j - 1].end() : tokens[j].start()] if j > i else ""
            if gap and not _GAP_JOIN_RE.match(gap):
                break
            parsed = parse_std_number(text[first.start() : tokens[j].end()])
            if not (parsed and parsed.get("code") and parsed.get("number") is not None):
                continue
            covered = sum(1 for k in range(i, j + 1) if any(ch.isdigit() for ch in tokens[k].group()))
            rank = (covered, -(j - i))
            if best is None or rank > best[0]:
                best = (rank, parsed, first.start(), tokens[j].end())
        if best is not None:
            return best[1], best[2], best[3]
    return None


def detect_query_input(query: str) -> QueryInput:
    """识别输入形态：`number` 规范化编号，`keyword`/`mixed` 保留原文。"""
    raw = str(query or "").strip()
    if not raw:
        return QueryInput(raw=raw, kind=QUERY_KIND_KEYWORD, normalized_query=raw)
    found = _find_number_span(raw)
    if found is None:
        return QueryInput(raw=raw, kind=QUERY_KIND_KEYWORD, normalized_query=raw)
    parsed, start, end = found
    residual = f"{raw[:start]}{raw[end:]}".strip()
    if _HAS_WORD_RE.search(residual):
        # 名称/关键词 + 编号：保留原文（编号部分仍由 parse_std_number 做精确匹配）
        return QueryInput(raw=raw, kind=QUERY_KIND_MIXED, normalized_query=raw, parsed=parsed)
    normalized = _normalize_number(raw[start:end], parsed) or raw
    return QueryInput(raw=raw, kind=QUERY_KIND_NUMBER, normalized_query=normalized, parsed=parsed)


def empty_reason(sites_total: int, sites_failed: int, item_count: int) -> str:
    """按「失败站点数 / 命中数」给出归因；正常有结果且无失败时返回空串。"""
    if item_count:
        return REASON_PARTIAL if sites_failed else ""
    if sites_total and sites_failed >= sites_total:
        return REASON_ALL_FAILED
    return REASON_NOT_FOUND


def _error_kind(outcome: Any) -> str:
    """失败原因机器键：优先站点结果上的显式分类，其次按错误文本兜底，成功站点为空串。"""
    if getattr(outcome, "ok", False):
        return ""
    explicit = str(getattr(outcome, "error_kind", "") or "")
    if explicit:
        return explicit
    text = str(getattr(outcome, "error", "") or "").lower()
    if "timeout" in text:
        return "timeout"
    if "unavailable" in text:
        return "adapter_unavailable"
    return "exception"


def sanitize_error(message: str, max_len: int = _ERROR_MAX_LEN) -> str:
    """压缩并脱敏错误文本：URL 用户信息/常见凭证参数打码，超长截断（不抛错）。"""
    text = " ".join(str(message or "").split())
    text = re.sub(r"(?i)\b(https?://)[^/\s:@]+:[^/\s@]+@", r"\1***@", text)
    text = re.sub(r"(?i)\b(token|key|secret|password|passwd|pwd)=([^\s&;]+)", r"\1=***", text)
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."


def site_detail(outcome: Any) -> dict[str, Any]:
    """单站明细（`stats.sites_detail[]` 契约）：`site/ok/count/elapsed_ms/error_kind/error`。"""
    detail = str(getattr(outcome, "detail", "") or getattr(outcome, "error", "") or "")
    return {
        "site": str(getattr(outcome, "site", "") or ""),
        "ok": bool(getattr(outcome, "ok", False)),
        "count": int(getattr(outcome, "count", 0) or 0),
        "elapsed_ms": int(getattr(outcome, "elapsed_ms", 0) or 0),
        "error_kind": _error_kind(outcome),
        "error": sanitize_error(detail),
    }


def build_stats(
    outcomes: list[Any], item_count: int, before_order: list[str], after_order: list[str]
) -> dict[str, Any]:
    """汇总聚合级指标：旧键全部保留，新增 `sites_detail`（纯增量，向后兼容）。"""
    failed = sum(1 for outcome in outcomes if not getattr(outcome, "ok", False))
    return {
        "sites_total": len(outcomes),
        "sites_ok": len(outcomes) - failed,
        "sites_failed": failed,
        "items": item_count,
        "sites_detail": [site_detail(outcome) for outcome in outcomes],
        "rank_moved": sum(1 for old, new in zip(before_order, after_order) if old != new),
        "rank_top_changed": int(bool(before_order) and before_order[0] != after_order[0]),
    }
