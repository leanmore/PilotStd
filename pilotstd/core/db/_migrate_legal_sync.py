# 模块：项目/核心/db—法规同步台账迁移
# P1-B：同步运行与逐文档任务两张台账（只新增）
"""P1-B 法规同步台账迁移。

在整合基线分配到的下一个可用版本（当前分支 P1-A 后为 96；合入前按最新
`CURRENT_SCHEMA_VERSION`/`MIGRATIONS` 重分配）。新增 `legal_sync_run`
与 `legal_ingest_job` 两表及索引；不改 P1-A 已建 legal_* 五表，不改旧迁移。

幂等：`CREATE TABLE/INDEX IF NOT EXISTS`；回滚：靠迁移前备份恢复（不自动删表）。
"""

from typing import Any

from ._constants import migration


@migration(96)
def _migrate_legal_sync(db: Any) -> None:
    """建法规同步运行/任务台账与索引（幂等），供 P1-B 全量/续抓/增量使用。"""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_sync_run (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_site TEXT NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            started_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            finished_at TEXT NOT NULL DEFAULT '',
            window_start TEXT NOT NULL DEFAULT '',
            window_end TEXT NOT NULL DEFAULT '',
            total_at_start INTEGER NOT NULL DEFAULT 0,
            page_size INTEGER NOT NULL DEFAULT 50,
            next_page INTEGER NOT NULL DEFAULT 1,
            list_complete INTEGER NOT NULL DEFAULT 0,
            notes_json TEXT NOT NULL DEFAULT '{}',
            last_error TEXT NOT NULL DEFAULT ''
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_ingest_job (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL REFERENCES legal_sync_run(id) ON DELETE CASCADE,
            source_site TEXT NOT NULL,
            source_doc_id TEXT NOT NULL,
            row_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(run_id, source_doc_id)
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_legal_sync_run_source_status ON legal_sync_run(source_site, status)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_legal_ingest_job_run_status ON legal_ingest_job(run_id, status)")
