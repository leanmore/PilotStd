"""归档 PDF 本地正文检索（只读；供现有聚合搜索入口合并展示）。

第一版按“全部分词 LIKE 命中 + 当前身份 + 本机文件存在”检索文本索引，返回页级
片段；不做 FTS 专用索引/中文分词，不返回绝对路径或 PDF 字节。排序先看词频与
标准号/名称匹配，再按标准号/页码稳定排序；相同页在多个 index_version 时取最新
indexed_at 的一行（最新配置口径）。
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from pilotstd.core.std_utils import build_standard_number

logger = logging.getLogger(__name__)

MAX_QUERY_TERMS = 8
MAX_FETCH_ROWS = 200
# 第一版不建 FTS 虚表/中文分词：LIKE 全分词命中 + 本机文件存在 + 当前身份，先保证检索闭环可用；
# 长文本/大库性能在后续 FTS 专项里评估，避免在没有真实使用数据前固化分词与索引结构。


@dataclass(frozen=True)
class LocalPdfHit:
    """本地正文命中（页级）；不含绝对路径/PDF 字节。"""

    lineage_id: str
    standard_number: str
    standard_name: str
    status: str
    page_no: int
    snippet: str
    file_name: str

    def to_dict(self) -> dict[str, Any]:
        """转成 API 响应字典（纯标量，可直接 JSON 序列化）。"""
        return asdict(self)


def _query_terms(query: str) -> list[str]:
    """按空白拆词并去重保序；超过上限截断，避免 SQL 条件/扫描无限膨胀。"""
    terms: list[str] = []
    for raw in str(query or "").split():
        term = raw.strip()
        if term and term not in terms:
            terms.append(term)
        if len(terms) >= MAX_QUERY_TERMS:
            break
    return terms


def _escape_like(term: str) -> str:
    """转义 LIKE 通配符，查询词里的 %/_ 按字面量匹配。"""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _snippet(text: str, terms: list[str], width: int) -> str:
    """截取命中词附近的纯文本片段；折叠空白并加省略号，避免返回整页正文。"""
    compact = re.sub(r"\s+", " ", text or "").strip()
    if not compact:
        return ""
    lowered = compact.lower()
    positions = [lowered.find(term.lower()) for term in terms]
    positions = [pos for pos in positions if pos >= 0]
    hit = min(positions) if positions else 0
    # 命中词前留约 1/3、后留约 2/3 的窗口；片段只用于结果列表，不返回整页正文。
    start = max(0, hit - width // 3)
    end = min(len(compact), start + width)
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(compact) else ""
    return f"{prefix}{compact[start:end]}{suffix}"


def _standard_number(meta: dict[str, Any]) -> str:
    """由 file_index 四要素拼标准号；缺元数据时返回空串（UI 回退文件名）。"""
    try:
        part = meta.get("part")
        year = meta.get("year")
        number = build_standard_number(
            str(meta.get("logical_code") or ""),
            meta.get("number") or 0,
            int(part) if part not in (None, -1) else None,
            int(year) if year else None,
        )
    except Exception as exc:
        # 元数据脏值不应让整次检索失败；标准号留空由 file_name 兜底展示。
        logger.warning("local pdf standard number build failed: %s", exc)
        return ""
    return str(number or "")


def search_local_pdf_text(
    db: Any,
    query: str,
    *,
    limit: int = 20,
    snippet_chars: int = 120,
) -> list[LocalPdfHit]:
    """检索当前身份下的本地文本索引，返回页级命中列表（最多 limit 条）。"""
    terms = _query_terms(query)
    if not terms or db is None:
        return []
    result_limit = max(1, min(int(limit), 50))
    width = max(40, min(int(snippet_chars), 300))
    where = " AND ".join("ti.text LIKE ? ESCAPE '\\'" for _ in terms)
    # 只取当前身份的行：文本索引 current_sha256 必须等于 lineage 当前 sha；旧版本索引不混入结果。
    fetch_limit = min(MAX_FETCH_ROWS, max(result_limit * 8, result_limit))
    sql = (
        "SELECT ti.lineage_id, ti.page_no, ti.text, ti.indexed_at, "
        "l.current_path, fi.logical_code, fi.number, fi.year, fi.part, fi.std_name, fi.status "
        "FROM archive_pdf_text_index ti "
        "JOIN archive_pdf_lineage l ON l.lineage_id = ti.lineage_id "
        "AND l.current_sha256 = ti.current_sha256 "
        "LEFT JOIN file_index fi ON fi.file_path = l.current_path "
        f"WHERE l.file_status = 'ACTIVE' AND {where} "
        "ORDER BY ti.indexed_at DESC, ti.id DESC LIMIT ?"
    )
    params: list[Any] = [f"%{_escape_like(term)}%" for term in terms]
    params.append(fetch_limit)
    rows = db.fetchall(sql, tuple(params))
    query_lower = str(query or "").strip().lower()
    seen: set[tuple[str, int]] = set()
    scored: list[tuple[int, LocalPdfHit]] = []
    for row in rows:
        key = (str(row["lineage_id"]), int(row["page_no"]))
        if key in seen:
            continue
        # 同一页可能因配置变化有多个 index_version；SQL 已按 indexed_at 倒序，保留最新一行。
        seen.add(key)
        current_path = str(row["current_path"] or "")
        # 文件已缺失的结果无法打开，先过滤掉，避免片段命中却点开失败；权限/路径最终由打开路由再校验。
        if not current_path or not os.path.isfile(current_path):
            continue
        file_name = Path(current_path).name
        meta = {
            "logical_code": row["logical_code"],
            "number": row["number"],
            "year": row["year"],
            "part": row["part"],
            "std_name": row["std_name"],
            "status": row["status"],
        }
        std_number = _standard_number(meta)
        std_name = str(meta.get("std_name") or "")
        text = str(row["text"] or "")
        lowered = text.lower()
        score = sum(lowered.count(term.lower()) for term in terms)
        # 标准号/名称命中加权，但仅在全文已满足全分词的前提下；不改变“都命中才返回”的集合。
        if query_lower:
            if query_lower in std_number.lower():
                score += 5
            if query_lower in std_name.lower():
                score += 2
        hit = LocalPdfHit(
            lineage_id=str(row["lineage_id"]),
            standard_number=std_number,
            standard_name=std_name,
            status=str(meta.get("status") or ""),
            page_no=int(row["page_no"]),
            snippet=_snippet(text, terms, width),
            file_name=file_name,
        )
        scored.append((score, hit))
    scored.sort(key=lambda item: (-item[0], item[1].standard_number, item[1].page_no, item[1].lineage_id))
    return [hit for _score, hit in scored[:result_limit]]
