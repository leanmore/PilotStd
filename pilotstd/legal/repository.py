"""法规域 SQLite 持久化（唯一写入口，供采集器调用）。"""

# 持久化约定：
# 一、只读写本批新增的 legal_* 表，不触碰标准链任何既有表。
# 二、文档按来源站点与来源文档编号幂等写入；更新元数据不清空已存正文哈希。
# 三、正文状态单独更新：失败/空正文保留原始文件哈希，已存成功哈希不因失败被清空。
# 四、版本与条款替换只在采集流程内调用；条款文本哈希为整篇去重依据。
# 五、每次收到响应的留痕只存响应哈希与参数摘要，不存正文与签名查询串。
# 六、日配额统计按本地 ISO 时间的日期前缀计数，覆盖成功与失败响应。
# 七、所有 SQL 使用参数化，不拼接用户输入。

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .flk_client import ResponseEvent
from .models import LegalDocumentRecord, LegalVersionRecord, ParsedClause

_DOC_COLS = (
    "source_site, source_doc_id, title, doc_no, doc_type, issuing_authority, "
    "publish_date, effective_date, validity_status, raw_status_code, source_url, "
    "flfg_code_id, jurisdiction, applicability_tags_json, content_hash, raw_file_sha256, "
    "content_status, evidence_level, meta_json, ingested_at, updated_at"
)
_DOC_PLACEHOLDERS = ", ".join(["?"] * 21)
_DOC_UPDATE = (
    "title=excluded.title, doc_no=excluded.doc_no, doc_type=excluded.doc_type, "
    "issuing_authority=excluded.issuing_authority, publish_date=excluded.publish_date, "
    "effective_date=excluded.effective_date, validity_status=excluded.validity_status, "
    "raw_status_code=excluded.raw_status_code, source_url=excluded.source_url, "
    "flfg_code_id=excluded.flfg_code_id, jurisdiction=excluded.jurisdiction, "
    "applicability_tags_json=excluded.applicability_tags_json, "
    "evidence_level=excluded.evidence_level, meta_json=excluded.meta_json, "
    "updated_at=excluded.updated_at"
)


def now_iso() -> str:
    """本地时区 ISO 时间（秒精度；快照按日期前缀统计）。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass(frozen=True, slots=True)
class DocumentUpsert:
    """文档 upsert 的结果：编号、是否新建、原状态与原正文哈希。"""

    document_id: int
    created: bool
    previous_status: str
    previous_content_hash: str


def upsert_document(db: Any, rec: LegalDocumentRecord, *, now: str | None = None) -> DocumentUpsert:
    """按 (source_site, source_doc_id) 幂等写入；更新不清空已存正文/哈希。"""
    existing = db.fetchone(
        "SELECT id, validity_status, content_hash FROM legal_document WHERE source_site=? AND source_doc_id=?",
        (rec.source_site, rec.source_doc_id),
    )
    stamp = now or now_iso()
    db.execute(
        f"INSERT INTO legal_document ({_DOC_COLS}) VALUES ({_DOC_PLACEHOLDERS}) "
        f"ON CONFLICT(source_site, source_doc_id) DO UPDATE SET {_DOC_UPDATE}",
        (
            rec.source_site,
            rec.source_doc_id,
            rec.title,
            rec.doc_no,
            rec.doc_type,
            rec.issuing_authority,
            rec.publish_date,
            rec.effective_date,
            rec.validity_status,
            rec.raw_status_code,
            rec.source_url,
            rec.flfg_code_id,
            rec.jurisdiction,
            rec.applicability_tags_json,
            rec.content_hash,
            rec.raw_file_sha256,
            rec.content_status,
            rec.evidence_level,
            rec.meta_json,
            stamp,
            stamp,
        ),
    )
    row = db.fetchone(
        "SELECT id FROM legal_document WHERE source_site=? AND source_doc_id=?",
        (rec.source_site, rec.source_doc_id),
    )
    if existing is None:
        return DocumentUpsert(int(row["id"]), True, "", "")
    return DocumentUpsert(
        int(row["id"]), False, str(existing["validity_status"] or ""), str(existing["content_hash"] or "")
    )


def update_document_content(
    db: Any,
    document_id: int,
    *,
    content_status: str,
    content_hash: str | None = None,
    raw_file_sha256: str | None = None,
    now: str | None = None,
) -> None:
    """写正文状态；为空参数走 COALESCE 保留旧值，解析失败不清空已存成功正文哈希。"""
    db.execute(
        "UPDATE legal_document SET content_status=?, content_hash=COALESCE(?, content_hash), "
        "raw_file_sha256=COALESCE(?, raw_file_sha256), updated_at=? WHERE id=?",
        (content_status, content_hash, raw_file_sha256, now or now_iso(), document_id),
    )


def upsert_validity(
    db: Any,
    document_id: int,
    status: str,
    *,
    evidence: str = "",
    evidence_level: str = "L2",
    checked_at: str | None = None,
    next_check_at: str = "",
    detail_at: str | None = None,
) -> bool:
    """写 `legal_validity`；detail_at 仅由完整 detail 成功路径写入，list 观察不冒充实证。"""
    existing = db.fetchone("SELECT status FROM legal_validity WHERE legal_document_id=?", (document_id,))
    stamp = checked_at or now_iso()
    if existing is None:
        db.execute(
            "INSERT INTO legal_validity (legal_document_id, status, last_status, evidence, "
            "evidence_level, last_checked_at, next_check_at, check_count, manual_confirmed_at, detail_at) "
            "VALUES (?, ?, '', ?, ?, ?, ?, 1, '', ?)",
            (document_id, status, evidence, evidence_level, stamp, next_check_at, detail_at or ""),
        )
        return False
    old = str(existing["status"] or "")
    db.execute(
        "UPDATE legal_validity SET status=?, last_status=?, evidence=?, evidence_level=?, "
        "last_checked_at=?, next_check_at=?, check_count=check_count+1, "
        "detail_at=CASE WHEN ?<>'' THEN ? ELSE detail_at END "
        "WHERE legal_document_id=?",
        (status, old, evidence, evidence_level, stamp, next_check_at, detail_at or "", detail_at or "", document_id),
    )
    return old != status


def mark_detail_at(db: Any, document_id: int, at: str) -> None:
    """完整 detail+官方正文成功时写 detail_at；失败路径不得调用，避免伪造 L2 新鲜度。"""
    db.execute(
        "UPDATE legal_validity SET detail_at=?, last_checked_at=?, coverage_annotation='' WHERE legal_document_id=?",
        (at, at, document_id),
    )


def replace_versions(db: Any, document_id: int, versions: list[LegalVersionRecord]) -> int:
    """整体替换某法规的历史版本清单，返回写入条数。"""
    db.execute("DELETE FROM legal_version WHERE legal_document_id=?", (document_id,))
    # 空版本清单时只清空不插入并返回 0，避免把不存在的版本伪造成当前版。
    if not versions:
        return 0
    rows = [
        (
            document_id,
            v.version_key,
            v.title,
            v.publish_date,
            v.status,
            1 if v.is_current else 0,
            v.source_doc_id,
        )
        for v in versions
    ]
    db.executemany(
        "INSERT INTO legal_version (legal_document_id, version_key, title, publish_date, "
        "status, is_current, source_doc_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)


def replace_clauses(db: Any, document_id: int, clauses: list[ParsedClause], source_url: str) -> int:
    """整体替换某法规的正文条款；仅由采集器在内容哈希变化时调用。"""
    db.execute("DELETE FROM legal_clause WHERE legal_document_id=?", (document_id,))
    # 空条款列表不插入任何行，避免把空正文当成功条款入库。
    if not clauses:
        return 0
    rows = [(document_id, c.clause_no, None, c.text, c.text_hash(), source_url, c.ordinal) for c in clauses]
    db.executemany(
        "INSERT INTO legal_clause (legal_document_id, clause_no, parent_id, text, text_hash, "
        "source_url, ordinal) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    return len(rows)


def record_snapshot(db: Any, event: ResponseEvent, *, fetched_at: str | None = None) -> None:
    """逐请求写 `legal_source_snapshot`（只存响应哈希，不存正文）。"""
    db.execute(
        "INSERT INTO legal_source_snapshot (source_site, request_url, method, "
        "request_params_json, response_sha256, http_status, fetched_at, fetch_mode) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            event.source_site,
            event.request_url,
            event.method,
            event.request_params_json,
            event.response_sha256,
            event.http_status,
            fetched_at or now_iso(),
            event.fetch_mode,
        ),
    )


def count_snapshots_for_day(db: Any, source_site: str, day: str) -> int:
    """统计某来源某个本地日期（YYYY-MM-DD）已发请求数（含失败响应）。"""
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM legal_source_snapshot WHERE source_site=? AND substr(fetched_at, 1, 10)=?",
        (source_site, day),
    )
    return int(row["n"]) if row else 0
