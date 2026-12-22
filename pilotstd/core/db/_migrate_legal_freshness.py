# 模块：项目/核心/db—法规双见证新鲜度与来源运行态迁移（v6.4 P1 修正）
"""法规 v6.4 P1 修正：双见证时间列、来源状态与结论表（只追加，不改旧迁移）。"""

from typing import Any

from ._constants import migration


def _add_column_if_missing(db: Any, table: str, column: str, ddl: str) -> None:
    """幂等补列：重复执行/半途恢复时不因列已存在失败。"""
    cols = {str(r["name"]) for r in db.fetchall(f"PRAGMA table_info({table})")}
    if column not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


@migration(97)
def _migrate_legal_freshness(db: Any) -> None:
    """补 list_at/detail_at/last_sampled_at、来源态与每见证结论表；旧表数据保留。"""
    # 双见证时间列：默认空串，旧文档升级后未核验时保持未知，不伪造新鲜度。
    for column in ("list_at", "detail_at", "last_sampled_at"):
        _add_column_if_missing(db, "legal_validity", column, "TEXT NOT NULL DEFAULT ''")
    # 列表比对产生的覆盖标注（null-sxx 待核等）；detail 复检成功时必须清空。
    _add_column_if_missing(db, "legal_validity", "coverage_annotation", "TEXT NOT NULL DEFAULT ''")
    # 暂停原因独立列，让 circuit_break 可被识别并禁止自动续跑。
    _add_column_if_missing(db, "legal_sync_run", "pause_reason", "TEXT NOT NULL DEFAULT ''")
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_source_state (
            source_site TEXT PRIMARY KEY,
            drift_mode TEXT NOT NULL DEFAULT 'healthy',
            task_state TEXT NOT NULL DEFAULT 'scheduled',
            state_generation INTEGER NOT NULL DEFAULT 0,
            degraded_at TEXT NOT NULL DEFAULT '',
            reconcile_period_days INTEGER NOT NULL DEFAULT 7,
            detail_rotation_days INTEGER NOT NULL DEFAULT 30,
            last_reconcile_at TEXT NOT NULL DEFAULT '',
            last_successful_reconcile_at TEXT NOT NULL DEFAULT '',
            last_detail_recheck_at TEXT NOT NULL DEFAULT '',
            sample_state_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    # 每文档每见证一行：usable_until 与 based_on_generation 同记录原子读取，
    # 使用层只信这一行折算结果，不再从多列现拼阈值。
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_witness_conclusion (
            legal_document_id INTEGER NOT NULL REFERENCES legal_document(id) ON DELETE CASCADE,
            witness_type TEXT NOT NULL,
            usable_until TEXT,
            at TEXT NOT NULL DEFAULT '',
            coverage_annotation TEXT,
            based_on_generation INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (legal_document_id, witness_type)
        )
        """
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_legal_witness_conclusion_generation "
        "ON legal_witness_conclusion(based_on_generation)"
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_legal_validity_next_check ON legal_validity(next_check_at)")
