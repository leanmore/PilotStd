# 模块：项目/核心/db—归档管道 v2：doc_index + 缺件软删字段迁移（v85）
"""v85：新增 `doc_index`（资料/跳过/legacy 登记，与标准索引分离）与缺件软删字段。

约定：
- `doc_index` 只登记**非标准**文件（skip/exclude/扩展名不支持/legacy），不参与标准命中；
- 标准索引仍为 `file_index`（本路径）+ `standards`（元数据）；
- D1：`doc_index.status` / `file_index.file_status` 支持 active/missing，`missing_at` 记录软删时间；
- 迁移本身幂等；down 入口 `downgrade_v85` 供回滚脚本使用（SQLite DROP COLUMN 需 3.35+）。
"""

from __future__ import annotations

import logging
from typing import Any

from ._constants import migration

logger = logging.getLogger(__name__)

_TABLE = "doc_index"
_DOC_COLUMNS = (
    ("path", "TEXT NOT NULL UNIQUE"),
    ("sha256", "TEXT NOT NULL DEFAULT ''"),
    ("size", "INTEGER NOT NULL DEFAULT 0"),
    ("source", "TEXT NOT NULL DEFAULT ''"),
    ("reason", "TEXT NOT NULL DEFAULT ''"),
    ("status", "TEXT NOT NULL DEFAULT 'active'"),
    ("created_at", "TEXT NOT NULL DEFAULT ''"),
    ("updated_at", "TEXT NOT NULL DEFAULT ''"),
    ("missing_at", "TEXT"),
)
_DOC_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_doc_index_sha ON doc_index(sha256)",
    "CREATE INDEX IF NOT EXISTS idx_doc_index_status ON doc_index(status)",
)


def _create_doc_index(db: Any) -> None:
    db.execute(
        """CREATE TABLE IF NOT EXISTS doc_index (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            path TEXT NOT NULL UNIQUE,
            sha256 TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL DEFAULT 0,
            source TEXT NOT NULL DEFAULT '',
            reason TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            missing_at TEXT
        )"""
    )
    for sql in _DOC_INDEXES:
        db.execute(sql)


def _add_column_if_missing(db: Any, table: str, column: str, ddl: str) -> None:
    try:
        cols = {str(r.get("name") or "") for r in db.fetchall(f"PRAGMA table_info({table})")}
    except Exception as exc:  # noqa: BLE001 - 迁移期表不存在/不可读时跳过该列
        logger.warning("v85: PRAGMA table_info(%s) failed: %s", table, exc)
        return
    if column in cols:
        return
    if not cols:
        # 跳跃升级/稀疏库：表本身不存在（例如 v47 表头缺失），不要 ALTER 不存在的表
        logger.warning("v85: table %s missing, skip column %s", table, column)
        return
    db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    logger.info("v85: added column %s.%s", table, column)


@migration(85)
def _migrate_v85_archive_pipeline_v2(db: Any) -> None:
    """v85 入口：建 doc_index + 标准/资料缺件软删字段（幂等）。"""
    _create_doc_index(db)
    _add_column_if_missing(db, "file_index", "file_status", "TEXT NOT NULL DEFAULT 'active'")
    _add_column_if_missing(db, "file_index", "missing_at", "TEXT")
    logger.info("v85: doc_index + file_index missing lifecycle ready")


def downgrade_v85(db: Any) -> None:
    """回滚 v85：删 doc_index、删 file_index 新列（不自动调用；供受控回滚脚本）。"""
    db.execute("DROP TABLE IF EXISTS doc_index")
    for column in ("missing_at", "file_status"):
        cols = {str(r.get("name") or "") for r in db.fetchall("PRAGMA table_info(file_index)")}
        if column in cols:
            try:
                db.execute(f"ALTER TABLE file_index DROP COLUMN {column}")
            except Exception as exc:  # noqa: BLE001 - 旧 SQLite 不支持 DROP COLUMN 时由回滚脚本处理
                logger.error("v85 down: cannot drop file_index.%s: %s", column, exc)
                raise
    logger.info("v85: downgraded")
