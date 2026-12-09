# 模块：项目/核心/db—通知投递态与原因码迁移
# v87：notification_log 追加 reason_code + 补投递态终态（半套机制 B2）
"""v87：通知日志补稳定失败原因码。

**为什么需要**：B2 盘点（`docs/ops/2026-12-09-half-mechanism-inventory.md`）实测
`notification_log` 只有 `error_msg` 原文，日报/页面无法按 network/auth/timeout 聚合；
同时 `delivery_status` 入库即 `pending`、全库没有任何 UPDATE 点，读者会把全部历史
当成“未投递”。本迁移只加 `reason_code` 列；投递态由发送出口回填 `sent/failed`
（无需改表结构，`delivery_status` 列 v62 已存在）。

**幂等**：先 `PRAGMA table_info` 探测；缺表/已有列均跳过。历史行保持空串
（“历史不可归类”），由读取端回退按 `error_msg` 分类，不伪造。

P-106：新增版本号，不改任何历史迁移源码。
"""

from typing import Any

from ._constants import migration


def _columns(db: Any, table: str) -> set[str]:
    """读取表列名（表不存在时 PRAGMA 返回空集，不抛）。"""
    return {row["name"] for row in db.fetchall(f"PRAGMA table_info({table})")}


@migration(87)
def _migrate_v87_notification_delivery_reason(db: Any) -> None:
    """`notification_log` 补 `reason_code` 列（幂等）。"""
    tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    if "notification_log" in tables and "reason_code" not in _columns(db, "notification_log"):
        db.execute("ALTER TABLE notification_log ADD COLUMN reason_code TEXT NOT NULL DEFAULT ''")
