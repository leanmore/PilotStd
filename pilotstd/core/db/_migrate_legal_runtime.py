# 模块：项目/核心/db—法规运行期预算/告警/追平态迁移（v6.4 P1 修正）
"""v6.4 P1 运行期追加：来源追平态、告警台账、日请求预算台账（只追加）。"""

from typing import Any

from ._constants import migration


def _add_column_if_missing(db: Any, table: str, column: str, ddl: str) -> None:
    """幂等补列：迁移重跑或恢复后不因列已存在失败。"""
    cols = {str(r["name"]) for r in db.fetchall(f"PRAGMA table_info({table})")}
    if column not in cols:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


@migration(98)
def _migrate_legal_runtime(db: Any) -> None:
    """补追平态列、来源告警与日预算台账；旧表语义与旧迁移不动。"""
    # catchup_state 单独记录一次性峰值阶段；它不是新鲜度输入，所以不参与 generation。
    _add_column_if_missing(db, "legal_source_state", "catchup_state", "TEXT NOT NULL DEFAULT ''")
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_source_alert (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_site TEXT NOT NULL,
            kind TEXT NOT NULL,
            message TEXT NOT NULL,
            payload_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            resolved_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_legal_source_alert_source_created "
        "ON legal_source_alert(source_site, created_at)"
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS legal_daily_budget (
            day TEXT NOT NULL,
            scope TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (day, scope)
        )
        """
    )
