# 模块：项目/核心/db—库根归位意图表迁移
# v90：root_relocation_intents（D 批事务边界）
"""v90：新增 `root_relocation_intents`（库根归位逐文件意图/回滚日志）。

**为什么需要**：文件移动不在 SQLite 事务内。归位必须“先写意图 → 移动 → 改账 →
标记完成”，任一步失败按意图回退；崩后靠本表恢复，避免“文件移了账没改/账改了文件没动”。

**只追加/状态机**：pending → moved → ledger_updated → done；失败 rolled_back/failed。
旧库不存在的表由迁移创建；不碰历史迁移。
"""

from typing import Any

from ._constants import migration


@migration(90)
def _migrate_v90_root_relocation_intents(db: Any) -> None:
    """建归位意图表与 plan/state 索引（幂等）。"""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS root_relocation_intents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            plan_hash TEXT NOT NULL DEFAULT '',
            source_path TEXT NOT NULL,
            target_path TEXT NOT NULL,
            ledger_kind TEXT NOT NULL DEFAULT '',
            row_id INTEGER NOT NULL DEFAULT 0,
            standard_id INTEGER NOT NULL DEFAULT 0,
            sha256 TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL DEFAULT 0,
            state TEXT NOT NULL DEFAULT 'pending',
            error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_root_reloc_plan ON root_relocation_intents(plan_hash)"
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_root_reloc_state ON root_relocation_intents(state)"
    )
