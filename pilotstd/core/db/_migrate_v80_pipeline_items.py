# 模块：项目/核心/db—逐条状态与收藏阶段迁移
"""v80：管道逐条状态子表 `pipeline_items` + 收藏下载链阶段字段。

版本号说明（2026-12-01 整合）：本迁移在 `feat/pipeline-item-status` 上原编为 v79；
主线 0.242.0 的 N-01 通知级别落库已占用 v79，故 rebase 后顺延为 **v80**
（`CURRENT_SCHEMA_VERSION 79→80`），内容不变、幂等不变。

背景（2026-11-30 颗粒度审计 批次3）：

- **D-01/D-04/D-06**：归档/规范化的失败与逐条结果此前只有聚合计数，批次内"哪条失败、
  为什么失败"只存于通知文本；管道运行 `pipeline_runs.step_results` 只有各阶段计数。
  新增 `pipeline_items`（一次 run 每条标准一行）承载逐条状态 + 失败分类 + 阶段历史。
- **D-02**：`favorite_downloads`（v44）只有 `status`，`downloading/archiving` 无子阶段、
  无每阶段时间，失败无法判断卡在哪一步。补 `stage` / `stage_started_at` /
  `stage_finished_at` 三列（幂等补列，存量行 stage 留空、读侧回退 status 展示）。

**为什么复用 pipeline_runs 而不新体系**：运行级事实（run_id/步骤/状态）已在 v26，
再做一套会让"同一批次"在两个地方各说各话；子表只补"逐条"这一维，外键关系由
应用层维护（历史 SQLite 表未启用 FOREIGN KEY，保持一致不引入迁移期校验失败）。

**为什么 stage 字段不单独建迁移**：D-02 与 D-01/D-04/D-06 属同一批次、同一次 schema
变更，拆两个版本号只会让迁移链更长；本迁移整体幂等（表/列存在即跳过）。
"""

from __future__ import annotations

from typing import Any

from ._constants import migration

_ITEMS_TABLE = "pipeline_items"
_FAVORITE_TABLE = "favorite_downloads"

# 表名必须写成**字面量**：`scripts/check_docs_drift.py` 按 `CREATE TABLE <name>` 正则
# 抽取表事实，f-string 会导致新表不被识别（文档写 `pipeline_items` 会被误判为死表名）。
_ITEMS_CREATE_SQL = """
    CREATE TABLE IF NOT EXISTS pipeline_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        standard_number TEXT NOT NULL,
        standard_name TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        stage TEXT NOT NULL DEFAULT '',
        reason_code TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        duration_ms INTEGER NOT NULL DEFAULT 0,
        stage_history TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (run_id, standard_number)
    )
"""

_ITEMS_INDEXES = (
    f"CREATE INDEX IF NOT EXISTS idx_pipeline_items_run_status ON {_ITEMS_TABLE} (run_id, status)",
    f"CREATE INDEX IF NOT EXISTS idx_pipeline_items_run_updated ON {_ITEMS_TABLE} (run_id, updated_at)",
)

# 收藏下载链阶段列：幂等补列（SQLite 只支持 ADD COLUMN，不能改默认约束）
_FAVORITE_STAGE_COLUMNS = (
    ("stage", "TEXT NOT NULL DEFAULT ''"),
    ("stage_started_at", "TEXT"),
    ("stage_finished_at", "TEXT"),
)


def _table_exists(db: Any, name: str) -> bool:
    """目标表是否存在（跳跃升级/最小测试库兜底判定）。"""
    row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return row is not None


def _columns(db: Any, table: str) -> set[str]:
    """读取表列名。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


@migration(80)
def _migrate_v80_pipeline_items(db: Any) -> None:
    """幂等迁移：建 `pipeline_items` 子表 + 给 `favorite_downloads` 补阶段列。"""
    db.execute(_ITEMS_CREATE_SQL)
    for statement in _ITEMS_INDEXES:
        db.execute(statement)

    # 收藏下载链表：老库/最小库缺失时先建最小结构（正常库 v44 已建，本段为 no-op）
    if not _table_exists(db, _FAVORITE_TABLE):
        return
    existing = _columns(db, _FAVORITE_TABLE)
    for name, ddl in _FAVORITE_STAGE_COLUMNS:
        if name in existing:
            continue
        db.execute(f"ALTER TABLE {_FAVORITE_TABLE} ADD COLUMN {name} {ddl}")

    # 存量行回填：状态能唯一映射阶段的直接回填，其余（pending/failed/abandoned）留空由读侧回退
    db.execute(
        f"UPDATE {_FAVORITE_TABLE} SET stage = 'archive' WHERE stage = '' AND status = 'archiving'"
    )
    db.execute(
        f"UPDATE {_FAVORITE_TABLE} SET stage = 'download' WHERE stage = '' AND status = 'downloading'"
    )
    db.execute(
        f"UPDATE {_FAVORITE_TABLE} SET stage = 'done', stage_finished_at = COALESCE(stage_finished_at, updated_at)"
        " WHERE stage = '' AND status = 'done'"
    )
