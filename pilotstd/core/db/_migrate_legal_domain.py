# 模块：项目/核心/db—法规域基础表迁移
# 法规数据域五张基础表（只新增，不改标准链路既有表）
"""法规域基础表迁移。

在整合基线分配到的版本号（当前工作区为 v95；合入前若 main 已推进必须
按最新 `CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 重新分配，不修改旧迁移）。
新建 `legal_document` / `legal_version` / `legal_clause` / `legal_validity` /
`legal_source_snapshot`，法规身份为 `(source_site, source_doc_id)`，不写入
`standards`/`standard_number` 唯一键。

幂等：全部 `CREATE TABLE IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS`。
回滚：只能由迁移前自动备份恢复（不提供自动删表迁移）；删表会丢已采集法规数据。
"""

from typing import Any

from ._constants import migration

_TABLES = (
    # i18n-allow: 建表语句中的中文默认状态值，不是界面文案
    """
    CREATE TABLE IF NOT EXISTS legal_document (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_site TEXT NOT NULL,
        source_doc_id TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        doc_no TEXT NOT NULL DEFAULT '',
        doc_type TEXT NOT NULL DEFAULT '',
        issuing_authority TEXT NOT NULL DEFAULT '',
        publish_date TEXT NOT NULL DEFAULT '',
        effective_date TEXT NOT NULL DEFAULT '',
        validity_status TEXT NOT NULL DEFAULT '待确认',
        raw_status_code TEXT NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        flfg_code_id TEXT NOT NULL DEFAULT '',
        jurisdiction TEXT NOT NULL DEFAULT '',
        applicability_tags_json TEXT NOT NULL DEFAULT '[]',
        content_hash TEXT NOT NULL DEFAULT '',
        raw_file_sha256 TEXT NOT NULL DEFAULT '',
        content_status TEXT NOT NULL DEFAULT 'pending',
        evidence_level TEXT NOT NULL DEFAULT 'L2',
        meta_json TEXT NOT NULL DEFAULT '{}',
        ingested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(source_site, source_doc_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS legal_version (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        legal_document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
        version_key TEXT NOT NULL,
        title TEXT NOT NULL DEFAULT '',
        publish_date TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT '',
        is_current INTEGER NOT NULL DEFAULT 0,
        source_doc_id TEXT NOT NULL DEFAULT '',
        UNIQUE(legal_document_id, version_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS legal_clause (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        legal_document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
        clause_no TEXT NOT NULL DEFAULT '',
        parent_id INTEGER REFERENCES legal_clause(id) ON DELETE SET NULL,
        text TEXT NOT NULL DEFAULT '',
        text_hash TEXT NOT NULL DEFAULT '',
        source_url TEXT NOT NULL DEFAULT '',
        ordinal INTEGER NOT NULL DEFAULT 0,
        UNIQUE(legal_document_id, clause_no, text_hash)
    )
    """,
    # i18n-allow: 建表语句中的中文默认状态值，不是界面文案
    """
    CREATE TABLE IF NOT EXISTS legal_validity (
        legal_document_id INTEGER PRIMARY KEY REFERENCES legal_document(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT '待确认',
        last_status TEXT NOT NULL DEFAULT '',
        evidence TEXT NOT NULL DEFAULT '',
        evidence_level TEXT NOT NULL DEFAULT '',
        last_checked_at TEXT NOT NULL DEFAULT '',
        next_check_at TEXT NOT NULL DEFAULT '',
        check_count INTEGER NOT NULL DEFAULT 0,
        manual_confirmed_at TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS legal_source_snapshot (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source_site TEXT NOT NULL,
        request_url TEXT NOT NULL,
        method TEXT NOT NULL DEFAULT 'GET',
        request_params_json TEXT NOT NULL DEFAULT '{}',
        response_sha256 TEXT NOT NULL DEFAULT '',
        http_status INTEGER NOT NULL DEFAULT 0,
        fetched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        fetch_mode TEXT NOT NULL DEFAULT ''
    )
    """,
)

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_legal_document_status ON legal_document(validity_status)",
    "CREATE INDEX IF NOT EXISTS idx_legal_document_flfg ON legal_document(flfg_code_id)",
    "CREATE INDEX IF NOT EXISTS idx_legal_version_document ON legal_version(legal_document_id)",
    "CREATE INDEX IF NOT EXISTS idx_legal_clause_document ON legal_clause(legal_document_id, ordinal)",
    "CREATE INDEX IF NOT EXISTS idx_legal_snapshot_time ON legal_source_snapshot(source_site, fetched_at)",
)


@migration(95)
def _migrate_legal_domain(db: Any) -> None:
    """建法规域五表与查询索引（幂等）。"""
    for sql in _TABLES:
        db.execute(sql)
    for sql in _INDEXES:
        db.execute(sql)
