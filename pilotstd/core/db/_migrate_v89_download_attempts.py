# 模块：项目/核心/db—下载尝试历史迁移
# v89：download_attempts 表（半套机制 B5：下载重试历史）
"""v89：新增 `download_attempts`（下载任务每次终态尝试一行）。

**为什么需要**：B5 盘点实测 `task_queue` 对同一 `task_id` 做 upsert，只保留最新状态；
下载失败/重试/成功的历史被覆盖，无法回答“重试了几次、每次为什么失败”。
本表只追加、不更新；`task_queue` 仍是当前状态权威，本表是尝试台账。

**幂等**：`CREATE TABLE IF NOT EXISTS` + 索引；历史数据不回填（旧尝试已丢失，不伪造）。

P-106：新增版本号，不改任何历史迁移源码。
"""

from typing import Any

from ._constants import migration


@migration(89)
def _migrate_v89_download_attempts(db: Any) -> None:
    """建 `download_attempts` 表与 `task_id` 索引（幂等）。"""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS download_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id TEXT NOT NULL,
            standard_number TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT '',
            reason_code TEXT NOT NULL DEFAULT '',
            error_message TEXT NOT NULL DEFAULT '',
            attempted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    db.execute(
        "CREATE INDEX IF NOT EXISTS idx_download_attempts_task ON download_attempts(task_id)"
    )
