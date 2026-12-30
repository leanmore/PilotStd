"""归档 PDF 本地正文检索（只读；供现有聚合搜索入口合并展示）。

按“全部分词 LIKE 命中 + 当前身份 + 本机文件存在”检索全量候选（不做去重前的预取窗口截断），
返回页级片段；不做 FTS 专用索引/中文分词，不返回绝对路径或 PDF 字节。排序先看词频与
标准号/名称匹配，再按标准号/页码稳定排序；相同页在多个 index_version 时，先按
``indexed_at DESC, id DESC`` 取当前 sha 下的最新一行，再对该行做全分词匹配与评分，
旧版本行即使命中关键词也不返回（同一页的词分属不同版本时不命中）。
"""

from __future__ import annotations

import bisect
import logging
import os
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterator

from pilotstd.archive_pdf.b_search_metrics import record_search_metric
from pilotstd.core.db import DatabaseError
from pilotstd.core.std_utils import build_standard_number
from pilotstd.core.time_utils import iso_now

logger = logging.getLogger(__name__)

# 查询最多 8 个词，避免 SQL 条件与扫描无限膨胀；超出截断以保稳定。
MAX_QUERY_TERMS = 8
# 流式读取批大小（内部常量，非配置键）：逐批评分，避免把全库命中的正文一次性装入内存。
_STREAM_BATCH_ROWS = 512
# SQLite 进度回调检查间隔（VM 指令数）：取消/超时检查足够细，又不至于每步回调。
# SQLite 进度回调检查间隔（VM 指令数）：确保取消/超时足够细，又避免每步回调过密。
_SQLITE_PROGRESS_STEPS = 1000
# 最新版本取行规则（P2-10）：同一 lineage/current_sha/page 下 indexed_at 更晚者胜，
# indexed_at 相同取 id 更大者。先选出每页最新行，再对它做 LIKE 过滤/评分；旧版本行不参与匹配。
_LATEST_PAGE_SQL = (
    " AND NOT EXISTS (SELECT 1 FROM archive_pdf_text_index ti2 "
    "WHERE ti2.lineage_id = ti.lineage_id AND ti2.current_sha256 = ti.current_sha256 "
    "AND ti2.page_no = ti.page_no AND (ti2.indexed_at > ti.indexed_at "
    "OR (ti2.indexed_at = ti.indexed_at AND ti2.id > ti.id)))"
)


class SearchCancelledError(RuntimeError):
    """本地检索被调用方取消（协作式停止；不视为失败）。"""


class SearchTimeoutError(RuntimeError):
    """本地检索超过调用方给定的时限（SQLite 进度处理器中止查询）。"""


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


@dataclass(frozen=True)
class _DocInfo:
    """一次检索内按 lineage 复用的文档级信息（文件存在性/标准号/名称/加权）。"""

    file_name: str
    standard_number: str
    standard_name: str
    status: str
    bonus: int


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
    # 空片段直接返回，避免为无正文页面拼出无意义省略号。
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


def _doc_info(row: Any, query_lower: str) -> _DocInfo | None:
    """解析文档级信息；本机文件不存在返回 None（缺失文件无法打开，不进入结果）。"""
    current_path = str(row["current_path"] or "")
    # 当前文件不存在则不返回命中，避免打开失效文件或泄露已移走路径。
    if not current_path or not os.path.isfile(current_path):
        return None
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
    bonus = 0
    # 标准号/名称命中加权，但仅在全文已满足全分词的前提下；不改变“都命中才返回”的集合。
    if query_lower:
        if query_lower in std_number.lower():
            bonus += 5
        if query_lower in std_name.lower():
            bonus += 2
    return _DocInfo(
        file_name=Path(current_path).name,
        standard_number=std_number,
        standard_name=std_name,
        status=str(meta.get("status") or ""),
        bonus=bonus,
    )


def _score_text(text: str, terms: list[str], bonus: int) -> int:
    """词频分（各词大小写不敏感出现次数之和）+ 文档级标准号/名称加权。"""
    lowered = text.lower()
    return sum(lowered.count(term.lower()) for term in terms) + bonus


def _search_sql(terms: list[str]) -> tuple[str, list[Any]]:
    """构造全量候选 SQL：当前身份 + ACTIVE + 全分词 LIKE + 每页最新行；不设 LIMIT。"""
    where = " AND ".join("ti.text LIKE ? ESCAPE '\\'" for _ in terms)
    sql = (
        "SELECT ti.lineage_id, ti.page_no, ti.text, l.current_path, "
        "fi.logical_code, fi.number, fi.year, fi.part, fi.std_name, fi.status "
        "FROM archive_pdf_text_index ti "
        "JOIN archive_pdf_lineage l ON l.lineage_id = ti.lineage_id "
        "AND l.current_sha256 = ti.current_sha256 "
        "LEFT JOIN file_index fi ON fi.file_path = l.current_path "
        f"WHERE l.file_status = 'ACTIVE' AND {where}{_LATEST_PAGE_SQL}"
    )
    return sql, [f"%{_escape_like(term)}%" for term in terms]


def _iter_search_rows(
    db: Any,
    sql: str,
    params: list[Any],
    *,
    cancel_event: Any | None = None,
    timeout_seconds: float | None = None,
) -> Iterator[Any]:
    """流式读取候选行：独立连接分批 fetchmany；仅实现 fetchall 的替身/内存库回退一次性读取。"""
    connect = getattr(db, "connect", None)
    if connect is None or getattr(db, "path", None) == ":memory:":
        # 内存回退前检查取消，用户取消后不再继续扫描。
        if cancel_event is not None and cancel_event.is_set():
            raise SearchCancelledError("cancelled")
        try:
            yield from db.fetchall(sql, params)
        except Exception as exc:  # noqa: BLE001 - 查询失败统一记日志并转 DatabaseError，不静默吞错
            # 查询前检查取消，避免已取消的请求占用数据库。
            if cancel_event is not None and cancel_event.is_set():
                raise SearchCancelledError("cancelled") from exc
            logger.exception("local pdf search query failed")
            # i18n-allow: 内部异常
            raise DatabaseError("数据库查询失败") from exc
        # 流式结果返回后再检查取消，确保取消能尽快生效。
        if cancel_event is not None and cancel_event.is_set():
            raise SearchCancelledError("cancelled")
        return
    conn = None
    cur = None
    started = time.monotonic()

    def _progress() -> int:
        """SQLite 进度回调：取消事件或超时返回非 0，让 SQLite 中止当前查询。"""
        # 进度回调中检查取消，避免长查询在取消后继续运行。
        if cancel_event is not None and cancel_event.is_set():
            return 1
        # 进度回调中检查超时，避免超预算查询长时间占用数据库。
        if timeout_seconds is not None and time.monotonic() - started >= timeout_seconds:
            return 1
        return 0

    try:
        conn = connect()
        set_progress = getattr(conn, "set_progress_handler", None)
        if callable(set_progress) and (cancel_event is not None or timeout_seconds is not None):
            set_progress(_progress, _SQLITE_PROGRESS_STEPS)
        cur = conn.execute(sql, params)
        while True:
            rows = cur.fetchmany(_STREAM_BATCH_ROWS)
            if not rows:
                break
            yield from rows
    except Exception as exc:  # noqa: BLE001 - 查询失败统一记日志并转 DatabaseError，不静默吞错
        # 异常收尾时若已取消则归类取消，避免误报为普通查询失败。
        if cancel_event is not None and cancel_event.is_set():
            logger.info("local pdf search cancelled: %s", type(exc).__name__)
            raise SearchCancelledError("cancelled") from exc
        # 异常收尾时若已超时则归类超时，便于界面显示可重试提示。
        if timeout_seconds is not None and time.monotonic() - started >= timeout_seconds:
            logger.warning("local pdf search timed out after %.1fs", timeout_seconds)
            raise SearchTimeoutError("timeout") from exc
        logger.exception("local pdf search query failed")
        # i18n-allow: 内部异常
        raise DatabaseError("数据库查询失败") from exc
    finally:
        if conn is not None and callable(getattr(conn, "set_progress_handler", None)):
            try:
                conn.set_progress_handler(None, 0)
            # 连接清理失败只告警，避免覆盖原始结果/异常导致误判。
            except Exception:  # noqa: BLE001 - 连接清理失败不掩盖原始结果/异常
                logger.info("clear sqlite progress handler failed", exc_info=True)
        if cur is not None:
            cur.close()
        if conn is not None:
            conn.close()


def _collect_top(
    db: Any,
    terms: list[str],
    query_lower: str,
    result_limit: int,
    *,
    cancel_event: Any | None = None,
    timeout_seconds: float | None = None,
    stats_out: dict[str, Any] | None = None,
) -> list[tuple[_DocInfo, int, str, str]]:
    """全量候选流式评分后只保留 Top-N；返回 (文档信息, 页码, lineage_id, 正文) 以便裁剪片段。"""
    sql, params = _search_sql(terms)
    top: list[tuple[tuple[int, str, int, str], int, tuple[_DocInfo, int, str, str]]] = []
    docs: dict[str, _DocInfo | None] = {}
    seen: set[tuple[str, int]] = set()
    seq = 0
    if stats_out is not None:
        stats_out["matched_pages"] = 0
    for row in _iter_search_rows(db, sql, params, cancel_event=cancel_event, timeout_seconds=timeout_seconds):
        # 逐行评分前检查取消，确保大结果集也能及时停止。
        if cancel_event is not None and cancel_event.is_set():
            raise SearchCancelledError("cancelled")
        lineage_id = str(row["lineage_id"])
        page_no = int(row["page_no"])
        key = (lineage_id, page_no)
        if key in seen:
            continue
        seen.add(key)
        if lineage_id not in docs:
            docs[lineage_id] = _doc_info(row, query_lower)
        doc = docs[lineage_id]
        if doc is None:
            continue
        if stats_out is not None:
            stats_out["matched_pages"] = int(stats_out.get("matched_pages") or 0) + 1
        text = str(row["text"] or "")
        score = _score_text(text, terms, doc.bonus)
        rank_key = (-score, doc.standard_number, page_no, lineage_id)
        # top 按“越好越靠前”升序排列：末位是最差候选；新候选不优于末位即丢弃，避免保留全量正文。
        if len(top) >= result_limit and rank_key >= top[-1][0]:
            continue
        seq += 1
        bisect.insort(top, (rank_key, seq, (doc, page_no, lineage_id, text)))
        if len(top) > result_limit:
            top.pop()
    return [payload for _key, _seq, payload in top]


def search_local_pdf_text(
    db: Any,
    query: str,
    *,
    limit: int = 20,
    snippet_chars: int = 120,
    cancel_event: Any | None = None,
    timeout_seconds: float | None = None,
    source: str | None = None,
) -> list[LocalPdfHit]:
    """检索当前身份下的本地文本索引，返回页级命中列表（最多 limit 条）。

    候选不设去重前预取窗口：流式评全部命中页后取 Top-N；同页多 index_version 只取最新行参与匹配。
    `source` 为 `win`/`web` 时追加脱敏运行期指标（不记录查询原文/片段）；缺省不记录，
    便于测试与基准在不污染真实指标的前提下复用同一检索实现。
    """
    terms = _query_terms(query)
    # 空查询或无库直接返回空，避免无意义扫描与指标记录。
    if not terms or db is None:
        return []
    result_limit = max(1, min(int(limit), 50))
    width = max(40, min(int(snippet_chars), 300))
    query_lower = str(query or "").strip().lower()
    started = time.perf_counter()
    started_at = iso_now()
    stats: dict[str, Any] = {}
    outcome = "error"
    matched_pages: int | None = None
    hits: list[LocalPdfHit] = []
    try:
        top = _collect_top(
            db,
            terms,
            query_lower,
            result_limit,
            cancel_event=cancel_event,
            timeout_seconds=timeout_seconds,
            stats_out=stats,
        )
        matched_pages = int(stats.get("matched_pages") or 0)
        for doc, page_no, lineage_id, text in top:
            hits.append(
                LocalPdfHit(
                    lineage_id=lineage_id,
                    standard_number=doc.standard_number,
                    standard_name=doc.standard_name,
                    status=doc.status,
                    page_no=page_no,
                    snippet=_snippet(text, terms, width),
                    file_name=doc.file_name,
                )
            )
        outcome = "ok"
        return hits
    except SearchTimeoutError:
        outcome = "timeout"
        raise
    except SearchCancelledError:
        outcome = "cancelled"
        raise
    except Exception:
        outcome = "error"
        raise
    finally:
        if source is not None:
            record_search_metric(
                source=source,
                query_chars=len(str(query or "").strip()),
                term_lengths=[len(term) for term in terms],
                duration_ms=(time.perf_counter() - started) * 1000.0,
                matched_pages=matched_pages if outcome == "ok" else None,
                returned_hits=len(hits) if outcome == "ok" else 0,
                limit=result_limit,
                outcome=outcome,
                ts=started_at,
            )
