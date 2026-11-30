# 模块：项目/核心/db—任务链路指标迁移（v81：执行历史维度 + 管道阶段指标）
"""v81：任务链路可观测性补齐两处 schema（颗粒度审计批次4 T-01/T-02）。

背景（2026-12-01，颗粒度验收矩阵批次4）：生产 30 天 `task_execution_history` 全部
`success`（0 error/skipped），同期却有投递失败/扫描不可识别/查询失败——任务层看不到
「部分成功」，形成"全绿假象"；`pipeline_runs` 30 天仅 3 行且无阶段耗时/计数。

本迁移只做**加列 + 放宽枚举**，不新建表、不删数据、不伪造历史统计：

1. `task_execution_history`：`status` 允许 `partial` / `failed`（`error` 保留为历史值），
   补 `reason_code`（稳定机器键）、`summary`（可读摘要）与四个计数列；
2. `pipeline_runs`：补 `stage_metrics`（每阶段 started/finished/duration/counts 的 JSON）、
   `outcome`（run 终态）、`finished_at`、`trigger`（web/auto/manual）。

**历史行保守回填（重要）**：v81 之前的历史记录没有计数与原因，新列一律保持 `NULL` /
空串——不把"历史 success"猜测成"全部处理成功"，也不按当前规则反推历史原因。
历史数据只用于展示任务是否跑过/耗时，**不可用于成功率/原因分布统计**（文档同步说明）。

`task_execution_history` 的 CHECK 约束只能靠「建新表 → 拷数据 → 换名」重建；
崩溃窗口兜底与 v78 同款：暂存表已建好但没来得及改名时，下次执行先改名回来。
"""

from __future__ import annotations

from typing import Any

from ._constants import migration

_TASK_TABLE = "task_execution_history"
_TASK_STAGING = "task_execution_history__v81_rebuild"

# 新结构：status 增 partial/failed；新增四列计数 + 原因码 + 摘要（历史行保持 NULL）
_TASK_CREATE_SQL = """
    CREATE TABLE {table} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_name TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('success', 'partial', 'failed', 'error', 'skipped')),
        error_message TEXT,
        started_at TEXT,
        finished_at TEXT NOT NULL,
        duration_ms INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        trigger TEXT NOT NULL DEFAULT '',
        reason_code TEXT,
        summary TEXT,
        processed_count INTEGER,
        succeeded_count INTEGER,
        failed_count INTEGER,
        skipped_count INTEGER
    )
"""

_TASK_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_task_hist_name_time ON task_execution_history (task_name, finished_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_task_hist_cleanup ON task_execution_history (task_name, finished_at)",
)

_PIPELINE_TABLE = "pipeline_runs"

# v26 的结构 + v81 四个新列（跳跃升级库兜底建表时用同一份定义）
_PIPELINE_CREATE_SQL = """
    CREATE TABLE {table} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL UNIQUE,
        current_step TEXT NOT NULL DEFAULT 'scan',
        status TEXT NOT NULL DEFAULT 'running',
        progress INTEGER DEFAULT 0,
        step_results TEXT DEFAULT '{{}}',
        error_message TEXT DEFAULT '',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        stage_metrics TEXT NOT NULL DEFAULT '{{}}',
        outcome TEXT NOT NULL DEFAULT '',
        finished_at TEXT,
        trigger TEXT NOT NULL DEFAULT ''
    )
"""

# (列名, 列定义)：老库按需 ALTER 补齐；历史行的默认值即"未知"，不伪造
_PIPELINE_COLUMNS = (
    ("stage_metrics", "TEXT NOT NULL DEFAULT '{}'"),
    ("outcome", "TEXT NOT NULL DEFAULT ''"),
    ("finished_at", "TEXT"),
    ("trigger", "TEXT NOT NULL DEFAULT ''"),
)


def _table_exists(db: Any, name: str) -> bool:
    """目标表是否存在。"""
    row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return row is not None


def _schema_sql(db: Any, name: str) -> str:
    """读取建表 SQL（用于判断 CHECK 约束是否已包含 partial）。"""
    row = db.fetchone("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return str(row["sql"] or "") if row else ""


def _columns(db: Any, table: str) -> set[str]:
    """读取目标表列名。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


def _rebuild_task_table(db: Any) -> None:
    """重建执行历史表以放宽 status 约束；历史行新列保持 NULL（不伪造统计）。"""
    # 崩溃窗口兜底：上次已 DROP 老表但没来得及 RENAME 时，先把暂存表改名回来
    if not _table_exists(db, _TASK_TABLE) and _table_exists(db, _TASK_STAGING):
        db.execute(f"ALTER TABLE {_TASK_STAGING} RENAME TO {_TASK_TABLE}")
    if not _table_exists(db, _TASK_TABLE) or "partial" in _schema_sql(db, _TASK_TABLE):
        return

    db.execute(f"DROP TABLE IF EXISTS {_TASK_STAGING}")
    db.execute(_TASK_CREATE_SQL.format(table=_TASK_STAGING))
    db.execute(
        f"INSERT INTO {_TASK_STAGING}"
        " (id, task_name, status, error_message, started_at, finished_at, duration_ms, created_at, trigger)"
        f" SELECT id, task_name, status, error_message, started_at, finished_at, duration_ms, created_at, trigger"
        f" FROM {_TASK_TABLE}"
    )
    db.execute(f"DROP TABLE {_TASK_TABLE}")
    db.execute(f"ALTER TABLE {_TASK_STAGING} RENAME TO {_TASK_TABLE}")


def _ensure_task_table(db: Any) -> None:
    """跳跃升级库兜底建表：版本标记已到 78 但 v47 表实际不存在的残缺库。"""
    if _table_exists(db, _TASK_TABLE):
        return
    db.execute(_TASK_CREATE_SQL.format(table=_TASK_TABLE))


def _ensure_pipeline_table(db: Any) -> None:
    """跳跃升级库兜底建表：v26 应已建 `pipeline_runs`，缺失时按新结构补建。"""
    if _table_exists(db, _PIPELINE_TABLE):
        return
    db.execute(_PIPELINE_CREATE_SQL.format(table=_PIPELINE_TABLE))


def _ensure_pipeline_columns(db: Any) -> None:
    """老库按需补齐 `pipeline_runs` 新列（幂等）。"""
    existing = _columns(db, _PIPELINE_TABLE)
    for name, ddl in _PIPELINE_COLUMNS:
        if name in existing:
            continue
        db.execute(f"ALTER TABLE {_PIPELINE_TABLE} ADD COLUMN {name} {ddl}")


@migration(81)
def _migrate_v81_task_chain_metrics(db: Any) -> None:
    """幂等迁移：执行历史维度列 + 管道阶段指标列；历史行保持"未知"不伪造。"""
    _rebuild_task_table(db)
    _ensure_task_table(db)
    for statement in _TASK_INDEXES:
        db.execute(statement)
    _ensure_pipeline_table(db)
    _ensure_pipeline_columns(db)
    # 历史管道行没有阶段指标：显式空 JSON，读取端据此判定「历史不可统计」
    db.execute(
        "UPDATE pipeline_runs SET stage_metrics = '{}' WHERE stage_metrics IS NULL OR stage_metrics = ''"
    )
