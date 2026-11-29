# 模块：项目/核心/db—任务执行可观测性迁移（补列 + 结果枚举扩展）
"""v78：`task_execution_history` 补齐任务可观测性字段。

背景（2026-11-29，任务可观测性）：v47 只记录任务名、结果、结束时间与耗时，
「什么时候开始」「谁触发（定时 / 手动）」「是否被主动跳过」都无法回答，
停滞检测也只能靠结束时间倒推。这里做最小增量：

1. 补 `trigger` 列（`started_at` 在 v47 建表时已存在，老库缺列时一并补齐）；
2. 放宽 `status` 的 CHECK 约束，允许 `skipped`（原约束只允许 success/error）。

SQLite 不支持修改 CHECK 约束，只能「建新表 → 拷数据 → 换名」重建。
幂等：已是新结构（schema 含 skipped）即跳过重建；崩溃窗口兜底见迁移体注释。
不新建第二张历史表——v47 表已是唯一执行历史，双表会让写入端双写、查询端对不上账。
"""

from __future__ import annotations

from typing import Any

from ._constants import migration

_TABLE = "task_execution_history"
_STAGING = "task_execution_history__v78_rebuild"

# 新结构：status 允许 skipped；trigger 统一 NOT NULL DEFAULT ''（写入端会归一）
_CREATE_SQL = """
    CREATE TABLE {table} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_name TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('success', 'error', 'skipped')),
        error_message TEXT,
        started_at TEXT,
        finished_at TEXT NOT NULL,
        duration_ms INTEGER,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        trigger TEXT NOT NULL DEFAULT ''
    )
"""

_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_task_hist_name_time ON task_execution_history (task_name, finished_at DESC)",
    "CREATE INDEX IF NOT EXISTS idx_task_hist_cleanup ON task_execution_history (task_name, finished_at)",
)


def _table_exists(db: Any, name: str) -> bool:
    """目标表是否存在。"""
    row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return row is not None


def _schema_sql(db: Any, name: str) -> str:
    """读取建表 SQL（用于判断 CHECK 约束是否已包含 skipped）。"""
    row = db.fetchone("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,))
    return str(row["sql"] or "") if row else ""


def _columns(db: Any) -> set[str]:
    """读取目标表列名。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({_TABLE})")}


def _rebuild_table(db: Any) -> None:
    """重建表以放宽 status 约束，并把历史行触发方式回填为 cron。"""
    # 崩溃窗口兜底：上次已完成 DROP 老表但没来得及 RENAME 时，先把暂存表改名回来
    if not _table_exists(db, _TABLE) and _table_exists(db, _STAGING):
        db.execute(f"ALTER TABLE {_STAGING} RENAME TO {_TABLE}")
    if not _table_exists(db, _TABLE) or "skipped" in _schema_sql(db, _TABLE):
        return

    db.execute(f"DROP TABLE IF EXISTS {_STAGING}")
    db.execute(_CREATE_SQL.format(table=_STAGING))
    db.execute(
        f"INSERT INTO {_STAGING}"
        " (id, task_name, status, error_message, started_at, finished_at, duration_ms, created_at, trigger)"
        f" SELECT id, task_name, status, error_message, started_at, finished_at, duration_ms, created_at, 'cron'"
        f" FROM {_TABLE}"
    )
    db.execute(f"DROP TABLE {_TABLE}")
    db.execute(f"ALTER TABLE {_STAGING} RENAME TO {_TABLE}")


def _ensure_trigger_column(db: Any) -> None:
    """老库兜底补 `trigger` 列（重建路径已包含；此路径服务「新结构但缺列」的异常库）。"""
    if "trigger" in _columns(db):
        return
    db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN trigger TEXT NOT NULL DEFAULT ''")


def _ensure_table(db: Any) -> None:
    """跳跃升级库兜底建表：`_schema_version` 标记 v47 已执行、但表实际不存在的残缺库。

    这类库（如测试构造的最小库、手工恢复的半截库）里 ALTER/UPDATE 都会因表缺失失败，
    故按 v78 新结构直接建表；正常库走 `_rebuild_table`，本函数为 no-op。
    """
    if _table_exists(db, _TABLE):
        return
    db.execute(_CREATE_SQL.format(table=_TABLE))


@migration(78)
def _migrate_v78_task_run_observability(db: Any) -> None:
    """幂等迁移：放宽 status 约束、补 trigger 列、回填历史触发方式。"""
    _rebuild_table(db)
    _ensure_table(db)
    _ensure_trigger_column(db)
    # 历史记录（v78 之前）全部由 APScheduler 定时任务产生
    db.execute(f"UPDATE {_TABLE} SET trigger = 'cron' WHERE trigger = ''")
    for statement in _INDEXES:
        db.execute(statement)
