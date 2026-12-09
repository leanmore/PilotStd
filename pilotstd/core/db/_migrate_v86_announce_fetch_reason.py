# 模块：项目/核心/db—公告抓取失败/任务原因码迁移
# v86：fetch_failures 与 fetch_task 追加 `reason_code`（半套机制 B1）
"""v86：公告抓取失败与异步任务补稳定原因码。

**为什么需要**：B1 盘点（`docs/ops/2026-12-09-half-mechanism-inventory.md`）实测
`fetch_failures` 只有 `error_message` 原文、`fetch_task` 只有 `error_msg` 原文：
手动抓取失败连表都不写（只写 `data/announce_failures.json`），页面无法按
network/auth/timeout 分组，任务超时也无终态原因。两列都存稳定机器键
（`network|auth|timeout|data_missing|permission|unknown` + 任务态 `interrupted`），
可读文案仍由 `error_message`/`error_msg` 承载。

**幂等**：先 `PRAGMA table_info` 探测；缺表/已有列均跳过。历史行保持空串
（「历史不可归类」），由读取端回退按文案分类，不伪造。

P-106：新增版本号，不改任何历史迁移源码。
"""

from typing import Any

from ._constants import migration


def _columns(db: Any, table: str) -> set[str]:
    """读取表列名（表不存在时 PRAGMA 返回空集，不抛）。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


@migration(86)
def _migrate_v86_announce_fetch_reason(db: Any) -> None:
    """fetch_failures / fetch_task / batch_state 补 `reason_code` 列（幂等）。"""
    tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    if "fetch_failures" in tables and "reason_code" not in _columns(db, "fetch_failures"):
        db.execute("ALTER TABLE fetch_failures ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
    if "fetch_task" in tables and "reason_code" not in _columns(db, "fetch_task"):
        db.execute("ALTER TABLE fetch_task ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
    if "batch_state" in tables and "reason_code" not in _columns(db, "batch_state"):
        db.execute("ALTER TABLE batch_state ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
