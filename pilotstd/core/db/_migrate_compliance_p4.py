# 模块：项目/核心/db—合规审查 MVP（P4）九表迁移
"""法规合规 P4 合规审查 MVP 数据模型（schema v100 动态分配）。

只新增 P4 表，不改 llm_* / legal_* / standard* / 旧迁移。
回滚：停 P4 写入后从迁移前备份恢复（v99）；不提供自动删表迁移。
"""

from typing import Any

from ._constants import migration

# 约定：表内时间统一由 P4 服务写 ISO 字符串；空串表示未发生，不拿默认时间当证据。
# 约定：历史快照/文本/finding 只增不改；review 过期用标记，不抹历史报告。
# 约定：legal_clause_id/source_id 不做 FK，来源表演进不能带走冻结快照。
_TABLES = (
    """
    CREATE TABLE IF NOT EXISTS policy_document (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL DEFAULT '',
        original_filename TEXT NOT NULL,
        file_ext TEXT NOT NULL CHECK(file_ext IN ('docx','pdf','txt')),
        file_sha256 TEXT NOT NULL UNIQUE,
        size_bytes INTEGER NOT NULL DEFAULT 0,
        stored_path TEXT NOT NULL DEFAULT '',
        parse_status TEXT NOT NULL DEFAULT 'pending'
            CHECK(parse_status IN ('pending','parsed','failed','unverifiable')),
        parse_error TEXT NOT NULL DEFAULT '',
        clause_count INTEGER NOT NULL DEFAULT 0,
        doc_no TEXT NOT NULL DEFAULT '',
        issuer TEXT NOT NULL DEFAULT '',
        effective_date TEXT NOT NULL DEFAULT '',
        meta_json TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS policy_clause (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        policy_document_id INTEGER NOT NULL REFERENCES policy_document(id) ON DELETE CASCADE,
        parent_id INTEGER REFERENCES policy_clause(id) ON DELETE SET NULL,
        clause_no TEXT NOT NULL DEFAULT '',
        level INTEGER NOT NULL DEFAULT 0,
        path TEXT NOT NULL DEFAULT '',
        text TEXT NOT NULL DEFAULT '',
        text_hash TEXT NOT NULL DEFAULT '',
        page_no INTEGER,
        ordinal INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT '',
        UNIQUE(policy_document_id, ordinal)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_basis_text (
        text_hash TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        char_count INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_review (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        policy_document_id INTEGER NOT NULL REFERENCES policy_document(id) ON DELETE RESTRICT,
        status TEXT NOT NULL DEFAULT 'pending'
            CHECK(status IN ('pending','running','incomplete','completed','failed')),
        trigger_type TEXT NOT NULL DEFAULT 'manual'
            CHECK(trigger_type IN ('manual','basis_outdated','annual')),
        supersedes_review_id INTEGER REFERENCES compliance_review(id) ON DELETE SET NULL,
        scope_json TEXT NOT NULL DEFAULT '{}',
        scope_hash TEXT NOT NULL DEFAULT '',
        prompt_set_version TEXT NOT NULL DEFAULT '',
        model_config_json TEXT NOT NULL DEFAULT '{}',
        basis_snapshot_hash TEXT NOT NULL DEFAULT '',
        coverage_json TEXT NOT NULL DEFAULT '{}',
        total_items INTEGER NOT NULL DEFAULT 0,
        basis_outdated_at TEXT NOT NULL DEFAULT '',
        basis_outdated_reason TEXT NOT NULL DEFAULT '',
        needs_rereview INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT '',
        started_at TEXT NOT NULL DEFAULT '',
        completed_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_review_item (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        review_id INTEGER NOT NULL REFERENCES compliance_review(id) ON DELETE RESTRICT,
        policy_clause_id INTEGER NOT NULL REFERENCES policy_clause(id) ON DELETE RESTRICT,
        state TEXT NOT NULL DEFAULT 'pending'
            CHECK(state IN ('pending','reviewed_ok','finding','unverifiable','invalid_output','failed')),
        verdict TEXT NOT NULL DEFAULT '',
        error_code TEXT NOT NULL DEFAULT '',
        attempt_count INTEGER NOT NULL DEFAULT 0,
        terminal_at TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT '',
        UNIQUE(review_id, policy_clause_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_basis_snapshot (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        review_id INTEGER NOT NULL REFERENCES compliance_review(id) ON DELETE RESTRICT,
        review_item_id INTEGER NOT NULL REFERENCES compliance_review_item(id) ON DELETE RESTRICT,
        policy_clause_id INTEGER NOT NULL REFERENCES policy_clause(id) ON DELETE RESTRICT,
        basis_kind TEXT NOT NULL DEFAULT 'legal' CHECK(basis_kind IN ('legal','standard','online')),
        source_site TEXT NOT NULL DEFAULT '',
        source_id TEXT NOT NULL DEFAULT '',
        legal_document_id INTEGER,
        legal_clause_id INTEGER,
        clause_no TEXT NOT NULL DEFAULT '',
        standard_number TEXT NOT NULL DEFAULT '',
        text_hash TEXT NOT NULL REFERENCES compliance_basis_text(text_hash) ON DELETE RESTRICT,
        source_url TEXT NOT NULL DEFAULT '',
        status_at_review TEXT NOT NULL DEFAULT '',
        evidence_level TEXT NOT NULL DEFAULT '',
        adopted_witness TEXT NOT NULL DEFAULT '',
        usable_until_at_review TEXT NOT NULL DEFAULT '',
        based_on_generation_at_review INTEGER NOT NULL DEFAULT 0,
        coverage_annotation TEXT,
        partial_coverage INTEGER NOT NULL DEFAULT 0,
        live_checked_at TEXT NOT NULL DEFAULT '',
        status_checked_at TEXT NOT NULL DEFAULT '',
        text_obtained_at TEXT NOT NULL DEFAULT '',
        response_sha256 TEXT NOT NULL DEFAULT '',
        metadata_json TEXT NOT NULL DEFAULT '{}',
        frozen_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_finding (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        review_id INTEGER NOT NULL REFERENCES compliance_review(id) ON DELETE RESTRICT,
        review_item_id INTEGER NOT NULL REFERENCES compliance_review_item(id) ON DELETE RESTRICT,
        policy_clause_id INTEGER NOT NULL REFERENCES policy_clause(id) ON DELETE RESTRICT,
        legal_clause_id INTEGER,
        basis_snapshot_id INTEGER NOT NULL REFERENCES compliance_basis_snapshot(id) ON DELETE RESTRICT,
        issue_type TEXT NOT NULL,
        severity TEXT NOT NULL CHECK(severity IN ('low','medium','high')),
        quote_policy TEXT NOT NULL DEFAULT '',
        quote_legal TEXT NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        suggestion TEXT NOT NULL DEFAULT '',
        confidence_raw REAL NOT NULL DEFAULT 0,
        confidence_penalty INTEGER NOT NULL DEFAULT 0,
        confidence_effective REAL NOT NULL DEFAULT 0,
        partial_coverage INTEGER NOT NULL DEFAULT 0,
        review_status TEXT NOT NULL DEFAULT 'pending'
            CHECK(review_status IN ('pending','confirmed','rejected','fixed')),
        reviewer TEXT NOT NULL DEFAULT '',
        review_note TEXT NOT NULL DEFAULT '',
        reviewed_at TEXT NOT NULL DEFAULT '',
        llm_call_log_id INTEGER,
        created_at TEXT NOT NULL DEFAULT '',
        updated_at TEXT NOT NULL DEFAULT '',
        UNIQUE(review_item_id, basis_snapshot_id, issue_type, quote_policy, quote_legal)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS legal_obligation (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        review_id INTEGER NOT NULL REFERENCES compliance_review(id) ON DELETE RESTRICT,
        basis_snapshot_id INTEGER NOT NULL REFERENCES compliance_basis_snapshot(id) ON DELETE RESTRICT,
        source_clause_id INTEGER,
        obligation_key TEXT NOT NULL,
        obligation_text TEXT NOT NULL DEFAULT '',
        modality TEXT NOT NULL DEFAULT '',
        extraction_version TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT '',
        UNIQUE(review_id, basis_snapshot_id, obligation_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS compliance_obligation_check (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        review_id INTEGER NOT NULL REFERENCES compliance_review(id) ON DELETE RESTRICT,
        obligation_id INTEGER NOT NULL REFERENCES legal_obligation(id) ON DELETE RESTRICT,
        policy_clause_id INTEGER REFERENCES policy_clause(id) ON DELETE SET NULL,
        coverage_result TEXT NOT NULL DEFAULT 'unclear'
            CHECK(coverage_result IN ('covered','missing','unclear')),
        matched_policy_clause_ids_json TEXT NOT NULL DEFAULT '[]',
        finding_id INTEGER REFERENCES compliance_finding(id) ON DELETE SET NULL,
        check_version TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL DEFAULT ''
    )
    """,
)

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_policy_clause_doc ON policy_clause(policy_document_id, parent_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_review_policy ON compliance_review(policy_document_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_review_item_state ON compliance_review_item(review_id, state)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_basis_snapshot_legal ON compliance_basis_snapshot(legal_clause_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_basis_snapshot_source "
    "ON compliance_basis_snapshot(source_site, source_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_basis_snapshot_item "
    "ON compliance_basis_snapshot(review_id, review_item_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_finding_review ON compliance_finding(review_id, review_status)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_finding_item ON compliance_finding(review_item_id)",
    "CREATE INDEX IF NOT EXISTS idx_legal_obligation_review ON legal_obligation(review_id)",
    "CREATE INDEX IF NOT EXISTS idx_compliance_obligation_check_review ON compliance_obligation_check(review_id)",
)


@migration(100)
def _migrate_compliance_p4(db: Any) -> None:
    """幂等创建 P4 九表与索引；不改已有表结构/数据。"""
    for sql in _TABLES:
        db.execute(sql)
    for sql in _INDEXES:
        db.execute(sql)
