# 模块：项目/核心/db—一致性收口意图表迁移
# v91：root_consistency_intents（replace / rename 数据 op）
"""v91：新增 `root_consistency_intents`（P2-19 replace / P2-20 rename）。

replace/rename 与 root_relocation 语义不同，单独建表，避免 463 条归位历史被误回滚。
"""

from typing import Any

from ._constants import migration


@migration(91)
def _migrate_v91_root_consistency_intents(db: Any) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS root_consistency_intents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_hash TEXT NOT NULL DEFAULT '',
            mode TEXT NOT NULL DEFAULT '',
            source TEXT NOT NULL DEFAULT '',
            target TEXT NOT NULL DEFAULT '',
            old_path TEXT NOT NULL DEFAULT '',
            quarantine TEXT NOT NULL DEFAULT '',
            ledger_kind TEXT NOT NULL DEFAULT '',
            row_id INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            state TEXT NOT NULL DEFAULT 'pending',
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_root_consistency_plan ON root_consistency_intents(plan_hash)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_root_consistency_state ON root_consistency_intents(state)")
