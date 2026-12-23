"""P4 数据访问：政策/条款/审查/item/快照/finding 的事务写入与查询。"""

# 约定：所有写入走白名单列/参数绑定，禁止调用方拼 SQL；历史证据表只增不改。
# 约定：review/item 的关联 id 必须先建；snapshot/finding 用外键限制删除，保留审计链。
# 约定：返回 Any 的 DB 行由 _one/_many 收窄，门禁 mypy 不靠忽略。
# 约定：P5 只读列表/年度辅助只读计数与摘要，不把制度原文/依据/prompt/密钥带出到列表。
# 约定：snapshot/finding 的写入只接收已校验/冻结字段；P5 不修改既有写入语义。

from __future__ import annotations

import json
import sqlite3
from typing import Any

from .errors import ComplianceError


def _connect(db: Any) -> sqlite3.Connection:
    """每次写事务用独立连接（外键 ON）；关闭由调用方 finally 保证。"""
    conn: sqlite3.Connection = db.connect()
    return conn


def _one(db: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    """typed 单行查询包装：DB 层返回 Any，显式收窄避免 no-any-return。"""
    row: dict[str, Any] | None = db.fetchone(sql, params)
    return row


def _many(db: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """typed 多行查询包装：DB 层返回 Any，显式收窄避免 no-any-return。"""
    rows: list[dict[str, Any]] = db.fetchall(sql, params)
    return rows


def create_policy(
    db: Any,
    *,
    title: str,
    original_filename: str,
    ext: str,
    sha256: str,
    size_bytes: int,
    stored_path: str,
    parse_status: str,
    parse_error: str,
    clauses: list[dict[str, Any]],
    now: str,
    meta: dict[str, Any] | None = None,
) -> int:
    """单事务落 policy_document + policy_clause 树；失败不留下半套条款。"""
    conn = _connect(db)
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO policy_document (title,original_filename,file_ext,file_sha256,size_bytes,stored_path,"
                "parse_status,parse_error,clause_count,meta_json,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    title,
                    original_filename,
                    ext,
                    sha256,
                    size_bytes,
                    stored_path,
                    parse_status,
                    parse_error,
                    len(clauses),
                    json.dumps(meta or {}, ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                ),
            )
            doc_id = int(cur.lastrowid or 0)
            ordinal_to_id: dict[int, int] = {}
            for clause in clauses:
                parent_raw = clause.get("parent_ordinal")
                parent_key = int(parent_raw) if isinstance(parent_raw, (int, str)) else None
                parent_id = ordinal_to_id.get(parent_key) if parent_key is not None else None
                cur = conn.execute(
                    "INSERT INTO policy_clause (policy_document_id,parent_id,clause_no,level,path,text,text_hash,"
                    "page_no,ordinal,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (
                        doc_id,
                        parent_id,
                        clause["clause_no"],
                        int(clause.get("level", 0)),
                        clause.get("path", clause["clause_no"]),
                        clause["text"],
                        clause["text_hash"],
                        clause.get("page_no"),
                        int(clause["ordinal"]),
                        now,
                    ),
                )
                ordinal_to_id[int(clause["ordinal"])] = int(cur.lastrowid or 0)
        return doc_id
    finally:
        conn.close()


def get_policy(db: Any, policy_id: int) -> dict[str, Any] | None:
    """按 ID 取制度文件；报告使用白名单字段，不直接返回内部路径。"""
    return _one(db, "SELECT * FROM policy_document WHERE id=?", (policy_id,))


def get_policy_by_sha(db: Any, sha256: str) -> dict[str, Any] | None:
    """同内容去重查询；避免重复上传生成两套审查对象。"""
    return _one(db, "SELECT * FROM policy_document WHERE file_sha256=?", (sha256,))


def list_policy_clauses(db: Any, policy_document_id: int) -> list[dict[str, Any]]:
    """按 ordinal 取全部条款；ordinal 唯一保证顺序稳定。"""
    return _many(db, "SELECT * FROM policy_clause WHERE policy_document_id=? ORDER BY ordinal", (policy_document_id,))


def create_review(
    db: Any,
    *,
    policy_document_id: int,
    scope: dict[str, Any],
    scope_hash: str,
    prompt_set_version: str,
    model_config: dict[str, Any],
    trigger_type: str,
    supersedes_review_id: int | None,
    clause_ids: list[int],
    now: str,
) -> int:
    """单事务建 review + 每条款恰好一条 pending item（100% 覆盖起点）。"""
    conn = _connect(db)
    try:
        with conn:
            cur = conn.execute(
                "INSERT INTO compliance_review (policy_document_id,status,trigger_type,supersedes_review_id,"
                "scope_json,scope_hash,prompt_set_version,model_config_json,total_items,created_at,updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    policy_document_id,
                    "pending",
                    trigger_type,
                    supersedes_review_id,
                    json.dumps(scope, ensure_ascii=False, sort_keys=True),
                    scope_hash,
                    prompt_set_version,
                    json.dumps(model_config, ensure_ascii=False, sort_keys=True),
                    len(clause_ids),
                    now,
                    now,
                ),
            )
            review_id = int(cur.lastrowid or 0)
            conn.executemany(
                "INSERT INTO compliance_review_item (review_id,policy_clause_id,state,created_at,updated_at) "
                "VALUES (?,?,?,?,?)",
                [(review_id, clause_id, "pending", now, now) for clause_id in clause_ids],
            )
        return review_id
    finally:
        conn.close()


def get_review(db: Any, review_id: int) -> dict[str, Any] | None:
    """取 review 行；不存在由上层映射 404。"""
    return _one(db, "SELECT * FROM compliance_review WHERE id=?", (review_id,))


def get_item(db: Any, item_id: int) -> dict[str, Any] | None:
    """按 ID 取 review item。"""
    return _one(db, "SELECT * FROM compliance_review_item WHERE id=?", (item_id,))


def list_items(db: Any, review_id: int) -> list[dict[str, Any]]:
    """按条款 ordinal 取 item + 条款原文/树字段，报告顺序稳定。"""
    return _many(
        db,
        "SELECT i.*, c.clause_no,c.path,c.level,c.text AS clause_text,c.ordinal AS clause_ordinal "
        "FROM compliance_review_item i JOIN policy_clause c ON c.id=i.policy_clause_id "
        "WHERE i.review_id=? ORDER BY c.ordinal",
        (review_id,),
    )


def update_review(db: Any, review_id: int, **fields: Any) -> None:
    """白名单更新 review；禁止调用方拼 SQL 列名。"""
    allowed = {
        "status",
        "basis_snapshot_hash",
        "coverage_json",
        "started_at",
        "completed_at",
        "updated_at",
        "basis_outdated_at",
        "basis_outdated_reason",
        "needs_rereview",
    }
    payload = {key: value for key, value in fields.items() if key in allowed}
    # 无字段可更新时直接返回，避免生成空 SET SQL。
    if not payload:
        return
    assignments = ", ".join(f"{key}=?" for key in payload)
    db.execute(f"UPDATE compliance_review SET {assignments} WHERE id=?", [*payload.values(), review_id])


def update_item(db: Any, item_id: int, **fields: Any) -> None:
    """白名单更新 item 状态/verdict/短码/attempt/terminal_at/updated_at。"""
    allowed = {"state", "verdict", "error_code", "attempt_count", "terminal_at", "updated_at"}
    payload = {key: value for key, value in fields.items() if key in allowed}
    # 无字段可更新时直接返回，避免生成空 SET SQL。
    if not payload:
        return
    assignments = ", ".join(f"{key}=?" for key in payload)
    db.execute(f"UPDATE compliance_review_item SET {assignments} WHERE id=?", [*payload.values(), item_id])


def insert_basis_text(db: Any, *, text_hash: str, text: str, now: str) -> None:
    """内容寻址只增不改；同 hash 必须同文本，否则拒绝且不覆盖旧文本。"""
    existing = db.fetchone("SELECT text FROM compliance_basis_text WHERE text_hash=?", (text_hash,))
    # 同 hash 已有内容直接复用；内容不同说明哈希冲突/损坏，不能静默覆盖证据。
    if existing is not None:
        # 同 hash 不同文本必须报错，避免覆盖不可变证据。
        if str(existing["text"]) != text:
            raise ComplianceError("basis_text_hash_conflict", status_code=500)
        return
    db.execute(
        "INSERT INTO compliance_basis_text (text_hash,text,char_count,created_at) VALUES (?,?,?,?)",
        (text_hash, text, len(text), now),
    )


def insert_snapshot(
    db: Any,
    *,
    review_id: int,
    review_item_id: int,
    policy_clause_id: int,
    candidate: Any,
    text_hash: str,
    metadata: dict[str, Any],
    now: str,
) -> int:
    """冻结一条 basis 快照；重试时按 item/kind/source/text 复用已有快照。"""
    existing = db.fetchone(
        "SELECT id FROM compliance_basis_snapshot WHERE review_item_id=? AND basis_kind=? AND source_site=? "
        "AND source_id=? AND text_hash=? ORDER BY id LIMIT 1",
        (review_item_id, candidate.basis_kind, candidate.source_site, candidate.source_id, text_hash),
    )
    # 已冻结的同一依据直接复用，重试不产生重复快照/文本。
    if existing is not None:
        return int(existing["id"])
    cur = db.execute(
        "INSERT INTO compliance_basis_snapshot (review_id,review_item_id,policy_clause_id,basis_kind,source_site,"
        "source_id,legal_document_id,legal_clause_id,clause_no,standard_number,text_hash,source_url,status_at_review,"
        "evidence_level,adopted_witness,usable_until_at_review,based_on_generation_at_review,coverage_annotation,"
        "partial_coverage,live_checked_at,status_checked_at,text_obtained_at,response_sha256,metadata_json,frozen_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            review_id,
            review_item_id,
            policy_clause_id,
            candidate.basis_kind,
            candidate.source_site,
            candidate.source_id,
            candidate.legal_document_id,
            candidate.legal_clause_id,
            candidate.clause_no,
            candidate.standard_number,
            text_hash,
            candidate.source_url,
            candidate.status_at_review,
            candidate.evidence_level,
            candidate.adopted_witness,
            candidate.usable_until_at_review,
            candidate.based_on_generation_at_review,
            candidate.coverage_annotation,
            1 if candidate.partial_coverage else 0,
            candidate.live_checked_at,
            candidate.status_checked_at,
            candidate.text_obtained_at,
            candidate.response_sha256,
            json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            now,
        ),
    )
    return int(cur.lastrowid or 0)


def list_item_snapshots(db: Any, item_id: int) -> list[dict[str, Any]]:
    """取 item 冻结快照 + 内容寻址正文（只读本次 item）。"""
    return _many(
        db,
        "SELECT s.*, t.text AS basis_text FROM compliance_basis_snapshot s "
        "JOIN compliance_basis_text t ON t.text_hash=s.text_hash WHERE s.review_item_id=? ORDER BY s.id",
        (item_id,),
    )


def insert_finding(db: Any, finding: dict[str, Any]) -> int:
    """插入 pending finding；唯一键冲突视为已存在（重试幂等）。"""
    existing = db.fetchone(
        "SELECT id FROM compliance_finding WHERE review_item_id=? AND basis_snapshot_id=? AND issue_type=? "
        "AND quote_policy=? AND quote_legal=?",
        (
            finding["review_item_id"],
            finding["basis_snapshot_id"],
            finding["issue_type"],
            finding["quote_policy"],
            finding["quote_legal"],
        ),
    )
    # 同一 finding 不重复落库；不覆盖已有复核状态。
    # 已存在 finding 直接复用，避免重试重复落库。
    if existing is not None:
        return int(existing["id"])
    cur = db.execute(
        "INSERT INTO compliance_finding (review_id,review_item_id,policy_clause_id,legal_clause_id,basis_snapshot_id,"
        "issue_type,severity,quote_policy,quote_legal,source_url,reason,suggestion,confidence_raw,confidence_penalty,"
        "confidence_effective,partial_coverage,review_status,llm_call_log_id,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            finding["review_id"],
            finding["review_item_id"],
            finding["policy_clause_id"],
            finding["legal_clause_id"],
            finding["basis_snapshot_id"],
            finding["issue_type"],
            finding["severity"],
            finding["quote_policy"],
            finding["quote_legal"],
            finding["source_url"],
            finding["reason"],
            finding["suggestion"],
            finding["confidence_raw"],
            finding["confidence_penalty"],
            finding["confidence_effective"],
            1 if finding["partial_coverage"] else 0,
            "pending",
            finding.get("llm_call_log_id"),
            finding["created_at"],
            finding["updated_at"],
        ),
    )
    return int(cur.lastrowid or 0)


def get_finding(db: Any, finding_id: int) -> dict[str, Any] | None:
    """按 ID 取 finding，人工复核前查当前状态。"""
    return _one(db, "SELECT * FROM compliance_finding WHERE id=?", (finding_id,))


def list_findings(db: Any, review_id: int) -> list[dict[str, Any]]:
    """取 review 全部 finding；排序稳定便于报告复现。"""
    return _many(db, "SELECT * FROM compliance_finding WHERE review_id=? ORDER BY id", (review_id,))


def update_finding_review(db: Any, finding_id: int, *, action: str, reviewer: str, note: str, now: str) -> None:
    """人工复核原子更新；只改复核列，不改 LLM 引文/快照/原 verdict。"""
    db.execute(
        "UPDATE compliance_finding SET review_status=?, reviewer=?, review_note=?, reviewed_at=?, updated_at=? "
        "WHERE id=? AND review_status='pending'",
        (action, reviewer, note, now, now, finding_id),
    )


def list_llm_calls(db: Any, review_id: int) -> list[dict[str, Any]]:
    """按 review 取 P3 日志短元数据（不含原文/密钥），供报告关联。"""
    rows: list[dict[str, Any]] = db.fetchall(
        "SELECT id,review_id,review_item_id,attempt,provider,model,status,error_code,input_tokens,output_tokens,"
        "usage_source,cached,latency_ms,created_at FROM llm_call_log WHERE review_id=? ORDER BY id",
        (review_id,),
    )
    return rows


def last_ok_log_id(db: Any, review_id: int, item_id: int) -> int | None:
    """取该 item 最近一次 ok/cache_hit 日志 ID；供 finding 关联 P3 留痕。"""
    row = db.fetchone(
        "SELECT id FROM llm_call_log WHERE review_id=? AND review_item_id=? AND status IN ('ok','cache_hit') "
        "ORDER BY id DESC LIMIT 1",
        (review_id, item_id),
    )
    return int(row["id"]) if row is not None else None


def list_review_summaries(db: Any, limit: int = 50) -> list[dict[str, Any]]:
    """P5 只读历史列表：仅安全摘要/计数，不含制度原文、依据、prompt、密钥或路径。"""
    rows = _many(
        db,
        "SELECT r.id,r.policy_document_id,r.status,r.trigger_type,r.supersedes_review_id,"
        "r.basis_outdated_at,r.needs_rereview,r.total_items,r.created_at,r.completed_at,"
        "p.title AS policy_title,p.original_filename,"
        "(SELECT COUNT(*) FROM compliance_finding f WHERE f.review_id=r.id) AS findings_count,"
        "(SELECT COUNT(*) FROM compliance_finding f WHERE f.review_id=r.id AND f.review_status='pending') "
        "AS pending_findings "
        "FROM compliance_review r JOIN policy_document p ON p.id=r.policy_document_id "
        "ORDER BY r.id DESC LIMIT ?",
        (max(1, min(int(limit), 200)),),
    )
    return rows


def latest_review_for_policy(db: Any, policy_document_id: int) -> dict[str, Any] | None:
    """取某制度最近一次 review（任意状态）；用于 P5 年度清单建议 scope 只读展示。"""
    row = _one(
        db,
        "SELECT id,scope_json,status,completed_at FROM compliance_review WHERE policy_document_id=? "
        "ORDER BY id DESC LIMIT 1",
        (int(policy_document_id),),
    )
    return row
