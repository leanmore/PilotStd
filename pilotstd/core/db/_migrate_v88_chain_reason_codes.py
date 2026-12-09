# 模块：项目/核心/db—收藏/任务队列原因码迁移
# v88：favorite_downloads / task_queue 追加 reason_code（半套机制 B3）
"""v88：收藏下载与 Win 任务队列补稳定失败原因码。

**为什么需要**：B3 盘点（`docs/ops/2026-12-09-half-mechanism-inventory.md`）实测
`favorite_downloads` 只有 `error_message`、`task_queue` 只有 `error_log`：
收藏链的放弃分类只能在通知构建时按文案猜，Win 任务中心无法按 network/timeout 聚合。
两列都存稳定机器键（`network|auth|timeout|data_missing|permission|unknown` +
`adopted|no_adapter|...` 业务码）；可读文案仍由 `error_message/error_log` 承载。

**幂等**：先 `PRAGMA table_info` 探测；缺表/已有列均跳过。历史行保持空串
（“历史不可归类”），读取端按文案回退，不伪造。

P-106：新增版本号，不改任何历史迁移源码。
"""

from typing import Any

from ._constants import migration


def _columns(db: Any, table: str) -> set[str]:
    """读取表列名（表不存在时 PRAGMA 返回空集，不抛）。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


@migration(88)
def _migrate_v88_chain_reason_codes(db: Any) -> None:
    """`favorite_downloads` / `task_queue` 补 `reason_code` 列（幂等）。"""
    tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    if "favorite_downloads" in tables and "reason_code" not in _columns(db, "favorite_downloads"):
        db.execute("ALTER TABLE favorite_downloads ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
    if "task_queue" in tables and "reason_code" not in _columns(db, "task_queue"):
        db.execute("ALTER TABLE task_queue ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
