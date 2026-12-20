"""v94：Win 本机查询历史（WG-06）。只记用户主动查询，无 user_id；保留最近200批。"""

from typing import Any

from ._constants import migration


@migration(94)
def _migrate_v94_win_query_history(db: Any) -> None:
    """新增查询历史头表：输入/逐条结果JSON快照，供离线回看；不写Web查询/账号表。"""
    db.execute(
        "CREATE TABLE IF NOT EXISTS win_query_history ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT,"
        "queried_at TEXT NOT NULL,"
        "source TEXT NOT NULL DEFAULT 'manual',"
        "site TEXT NOT NULL DEFAULT '',"
        "force_refresh INTEGER NOT NULL DEFAULT 0,"
        "input_count INTEGER NOT NULL DEFAULT 0,"
        "result_count INTEGER NOT NULL DEFAULT 0,"
        "inputs_json TEXT NOT NULL DEFAULT '[]',"
        "results_json TEXT NOT NULL DEFAULT '[]')"
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_win_query_history_time ON win_query_history(queried_at DESC,id DESC)")


def downgrade_v94(db: Any) -> None:
    """受控回滚：仅删除本机查询历史新表/索引，不触碰Web历史或查询结果文件。"""
    db.execute("DROP INDEX IF EXISTS idx_win_query_history_time")
    db.execute("DROP TABLE IF EXISTS win_query_history")
