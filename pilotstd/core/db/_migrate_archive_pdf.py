# 模块：项目/核心/db—归档 PDF 双层化与检索数据模型（schema v101）
"""归档 PDF 数据模型骨架：lineage / job / attempt / page_result / text_index 五表。

只新增本域表与索引，不改标准库/归档旧表、不改旧迁移。
回滚：从迁移前备份恢复（v100）；不自动删证据表。
契约：`docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md` v0.2。
"""

from typing import Any

from ._constants import migration

# 表内时间统一由应用写 ISO 字符串；可选字段用 NULL，不用空串哨兵。
# 路径只作当前离线 locator；血缘/身份不使用路径。旧混合指纹是 64 位 hex，但不是标准 SHA-256。
_TABLES = (
    """
    CREATE TABLE IF NOT EXISTS archive_pdf_lineage (
        lineage_id TEXT PRIMARY KEY CHECK(length(lineage_id) = 26),
        original_sha256 TEXT NOT NULL CHECK(length(original_sha256) = 64),
        original_size INTEGER NOT NULL CHECK(original_size > 0),
        original_legacy_file_hash TEXT NOT NULL CHECK(length(original_legacy_file_hash) = 64),
        current_sha256 TEXT NOT NULL CHECK(length(current_sha256) = 64),
        current_size INTEGER NOT NULL CHECK(current_size > 0),
        current_legacy_file_hash TEXT NOT NULL CHECK(length(current_legacy_file_hash) = 64),
        current_path TEXT NOT NULL CHECK(length(trim(current_path)) > 0),
        original_path_at_ingest TEXT,
        file_status TEXT NOT NULL DEFAULT 'ACTIVE'
            CHECK(file_status IN ('ACTIVE', 'MISSING')),
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE(current_path)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive_pdf_job (
        job_id TEXT PRIMARY KEY CHECK(length(job_id) = 26),
        lineage_id TEXT NOT NULL REFERENCES archive_pdf_lineage(lineage_id) ON DELETE RESTRICT,
        job_key TEXT NOT NULL CHECK(length(job_key) > 0),
        pipeline_version TEXT NOT NULL CHECK(length(trim(pipeline_version)) > 0),
        config_snapshot_hash TEXT NOT NULL CHECK(length(config_snapshot_hash) = 64),
        config_snapshot TEXT NOT NULL CHECK(length(trim(config_snapshot)) > 0),
        status TEXT NOT NULL DEFAULT 'PENDING'
            CHECK(status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'PARTIAL', 'SKIPPED', 'FAILED')),
        result_type TEXT CHECK(result_type IS NULL OR result_type IN ('NOOP', 'A', 'B', 'NA')),
        index_state TEXT NOT NULL DEFAULT 'NOT_INDEXED'
            CHECK(index_state IN ('NOT_INDEXED', 'PARTIALLY_INDEXED', 'INDEXED', 'FAILED', 'NOT_NEEDED')),
        skip_reason TEXT,
        failure_code TEXT,
        failure_kind TEXT CHECK(failure_kind IS NULL OR failure_kind IN ('RETRYABLE', 'PERMANENT')),
        attempt_count INTEGER NOT NULL DEFAULT 0 CHECK(attempt_count >= 0),
        last_attempt_id TEXT,
        expected_before_sha256 TEXT,
        expected_before_size INTEGER,
        target_sha256 TEXT,
        target_size INTEGER,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        finished_at TEXT,
        CHECK(
            (expected_before_sha256 IS NULL AND expected_before_size IS NULL)
            OR (length(expected_before_sha256) = 64 AND expected_before_size > 0)
        ),
        CHECK(
            (target_sha256 IS NULL AND target_size IS NULL)
            OR (length(target_sha256) = 64 AND target_size > 0)
        ),
        CHECK(
            (status IN ('PENDING', 'PROCESSING')
                AND result_type IS NULL
                AND index_state = 'NOT_INDEXED'
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NULL)
            OR (status = 'COMPLETED'
                AND result_type IN ('NOOP', 'A', 'B')
                AND index_state = 'INDEXED'
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'PARTIAL'
                AND result_type IN ('NOOP', 'A', 'B')
                AND ((result_type = 'NOOP' AND index_state IN ('PARTIALLY_INDEXED', 'FAILED'))
                     OR (result_type IN ('A', 'B')
                         AND index_state IN ('NOT_INDEXED', 'PARTIALLY_INDEXED', 'FAILED')))
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'SKIPPED'
                AND result_type = 'NA'
                AND index_state = 'NOT_NEEDED'
                AND skip_reason IS NOT NULL
                AND length(trim(skip_reason)) > 0
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'FAILED'
                AND result_type = 'NA'
                AND index_state IN ('NOT_INDEXED', 'FAILED')
                AND skip_reason IS NULL
                AND failure_code IS NOT NULL
                AND length(trim(failure_code)) > 0
                AND failure_kind IS NOT NULL
                AND finished_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive_pdf_attempt (
        attempt_id TEXT PRIMARY KEY CHECK(length(attempt_id) = 26),
        job_id TEXT NOT NULL REFERENCES archive_pdf_job(job_id) ON DELETE RESTRICT,
        attempt_no INTEGER NOT NULL CHECK(attempt_no >= 1),
        batch_id TEXT NOT NULL CHECK(length(trim(batch_id)) > 0),
        status TEXT NOT NULL CHECK(status IN ('PROCESSING', 'COMPLETED', 'PARTIAL', 'SKIPPED', 'FAILED')),
        result_type TEXT CHECK(result_type IS NULL OR result_type IN ('NOOP', 'A', 'B', 'NA')),
        index_state TEXT NOT NULL DEFAULT 'NOT_INDEXED'
            CHECK(index_state IN ('NOT_INDEXED', 'PARTIALLY_INDEXED', 'INDEXED', 'FAILED', 'NOT_NEEDED')),
        skip_reason TEXT,
        failure_code TEXT,
        failure_kind TEXT CHECK(failure_kind IS NULL OR failure_kind IN ('RETRYABLE', 'PERMANENT')),
        error_detail TEXT,
        lease_owner TEXT,
        lease_expires_at TEXT,
        before_sha256 TEXT,
        before_size INTEGER,
        target_sha256 TEXT,
        target_size INTEGER,
        started_at TEXT NOT NULL,
        finished_at TEXT,
        UNIQUE(job_id, attempt_no),
        CHECK(
            (before_sha256 IS NULL AND before_size IS NULL)
            OR (length(before_sha256) = 64 AND before_size > 0)
        ),
        CHECK(
            (target_sha256 IS NULL AND target_size IS NULL)
            OR (length(target_sha256) = 64 AND target_size > 0)
        ),
        CHECK(
            (status = 'PROCESSING'
                AND result_type IS NULL
                AND index_state = 'NOT_INDEXED'
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NULL)
            OR (status = 'COMPLETED'
                AND result_type IN ('NOOP', 'A', 'B')
                AND index_state = 'INDEXED'
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'PARTIAL'
                AND result_type IN ('NOOP', 'A', 'B')
                AND ((result_type = 'NOOP' AND index_state IN ('PARTIALLY_INDEXED', 'FAILED'))
                     OR (result_type IN ('A', 'B')
                         AND index_state IN ('NOT_INDEXED', 'PARTIALLY_INDEXED', 'FAILED')))
                AND skip_reason IS NULL
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'SKIPPED'
                AND result_type = 'NA'
                AND index_state = 'NOT_NEEDED'
                AND skip_reason IS NOT NULL
                AND length(trim(skip_reason)) > 0
                AND failure_code IS NULL
                AND failure_kind IS NULL
                AND finished_at IS NOT NULL)
            OR (status = 'FAILED'
                AND result_type = 'NA'
                AND index_state IN ('NOT_INDEXED', 'FAILED')
                AND skip_reason IS NULL
                AND failure_code IS NOT NULL
                AND length(trim(failure_code)) > 0
                AND failure_kind IS NOT NULL
                AND finished_at IS NOT NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive_pdf_page_result (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        attempt_id TEXT NOT NULL REFERENCES archive_pdf_attempt(attempt_id) ON DELETE RESTRICT,
        page_no INTEGER NOT NULL CHECK(page_no >= 1),
        page_kind TEXT NOT NULL
            CHECK(page_kind IN ('TEXT', 'SCAN', 'MIXED', 'COVER', 'DRAWING', 'TABLE', 'FORM', 'OTHER')),
        effective_chars INTEGER NOT NULL CHECK(effective_chars >= 0),
        coverage_ratio REAL NOT NULL CHECK(coverage_ratio >= 0 AND coverage_ratio <= 1),
        decision TEXT NOT NULL CHECK(decision IN ('HAS_TEXT', 'OCR_REQUIRED', 'EXEMPT')),
        exempt_reason TEXT,
        ocr_attempted INTEGER NOT NULL DEFAULT 0 CHECK(ocr_attempted IN (0, 1)),
        ocr_status TEXT NOT NULL DEFAULT 'NOT_ATTEMPTED'
            CHECK(ocr_status IN ('NOT_ATTEMPTED', 'OK', 'FAILED', 'NOT_NEEDED')),
        indexed INTEGER NOT NULL DEFAULT 0 CHECK(indexed IN (0, 1)),
        error_code TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(attempt_id, page_no),
        CHECK(
            (decision = 'EXEMPT' AND exempt_reason IS NOT NULL AND length(trim(exempt_reason)) > 0)
            OR (decision != 'EXEMPT' AND exempt_reason IS NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS archive_pdf_text_index (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lineage_id TEXT NOT NULL REFERENCES archive_pdf_lineage(lineage_id) ON DELETE RESTRICT,
        current_sha256 TEXT NOT NULL CHECK(length(current_sha256) = 64),
        page_no INTEGER NOT NULL CHECK(page_no >= 1),
        text TEXT NOT NULL,
        index_version TEXT NOT NULL CHECK(length(trim(index_version)) > 0),
        config_snapshot_hash TEXT NOT NULL CHECK(length(config_snapshot_hash) = 64),
        indexed_at TEXT NOT NULL,
        UNIQUE(lineage_id, current_sha256, index_version, page_no)
    )
    """,
)

_INDEXES = (
    # 原始身份不是唯一键（同内容可在多处出现）；只建查询索引，不以路径做身份。
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_lineage_original "
    "ON archive_pdf_lineage(original_sha256, original_size)",
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_lineage_current "
    "ON archive_pdf_lineage(current_sha256, current_size)",
    # job_key 的 DB 唯一索引是防重复 job 的最后防线（应用层重复插入要捕获并复用）。
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_archive_pdf_job_job_key "
    "ON archive_pdf_job(job_key)",
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_job_lineage_status "
    "ON archive_pdf_job(lineage_id, status)",
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_attempt_job "
    "ON archive_pdf_attempt(job_id)",
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_page_result_attempt "
    "ON archive_pdf_page_result(attempt_id)",
    "CREATE INDEX IF NOT EXISTS idx_archive_pdf_text_index_lineage "
    "ON archive_pdf_text_index(lineage_id, current_sha256)",
)


@migration(101)
def _migrate_archive_pdf(db: Any) -> None:
    """幂等创建归档 PDF 五表与索引；不触碰旧表/旧迁移。"""
    for sql in _TABLES:
        db.execute(sql)
    for sql in _INDEXES:
        db.execute(sql)
