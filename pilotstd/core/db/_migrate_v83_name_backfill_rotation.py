# 模块：项目/核心/db—名称回填轮转迁移（v83：standard_validity.name_backfill_attempted_at）
"""v83：`standard_validity` 增 `name_backfill_attempted_at` 列（修复名称回填「队头饥饿」）。

背景（2026-12-03 生产实测，v0.259.0）
------------------------------------
生产 `task_execution_history` 中 `validity_name_backfill` 连续三轮（00:47 / 02:21 / 05:29 UTC）
都是 `processed_count=50, succeeded_count=0, failed_count=0, skipped_count=50`，耗时约 7 分钟/轮。
根因：运行期选行 SQL 只按 `last_checked_at ASC NULLS FIRST, created_at ASC LIMIT 50`，而
**只有查到名称才会让行出队**；排在队头的 50 条旧行（多为 2026-07 创建、`last_checked_at=NULL`）
L2 查不到名称 → 每轮重复处理同一批，**队头永久饥饿**（364 条空名行永远轮不到）。

本迁移只做一件事：幂等补一列可空时间戳 `name_backfill_attempted_at TEXT`，由运行期在
**每次尝试后**写 `now`（无论 found / missing / failed / 不可解析），选行时优先 `NULLS FIRST`，
从而每轮推进到不同的下一批（一个完整循环后允许重试）。

安全边界
--------
- 只加可空列，**不改数据、不回填**（历史行保持 NULL，等价于「从未尝试」，首轮仍按旧次序处理）；
- 幂等：列已存在时只记 INFO 跳过，重复执行不报错；
- 表缺失（极端残缺库）时记 WARNING 跳过，不阻断迁移链其余版本。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from ._constants import migration

_log = logging.getLogger("pilotstd.db.migrate.v83")

_TABLE = "standard_validity"
_COLUMN = "name_backfill_attempted_at"


def _table_exists(db: Any) -> bool:
    """表是否存在；自省失败按「不存在」处理（迁移不因自省异常而崩）。"""
    try:
        row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,))
    except Exception as exc:  # noqa: BLE001 — 自省失败只跳过本迁移
        _log.warning("v83: sqlite_master lookup failed, skip migration: %s", exc)
        return False
    return row is not None


def _column_names(db: Any) -> Optional[set[str]]:
    """读取当前列集合；PRAGMA 失败返回 None（迁移跳过，不误判为缺列）。"""
    try:
        rows = db.fetchall(f"PRAGMA table_info({_TABLE})")
    except Exception as exc:  # noqa: BLE001 — 自省失败只跳过本迁移
        _log.warning("v83: PRAGMA table_info(%s) failed, skip migration: %s", _TABLE, exc)
        return None
    return {str(row.get("name") or "") for row in rows}


@migration(83)
def _migrate_v83_name_backfill_rotation(db: Any) -> None:
    """v83 入口：幂等补 `name_backfill_attempted_at`（可空，不设默认值、不回填）。"""
    if not _table_exists(db):
        _log.warning("v83: table %s missing, skip name backfill rotation migration", _TABLE)
        return
    columns = _column_names(db)
    if columns is None:
        return
    if _COLUMN in columns:
        _log.info("v83: column %s.%s already exists, skip", _TABLE, _COLUMN)
        return
    db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} TEXT")
    _log.info("v83: added column %s.%s TEXT (nullable, NULL=never attempted)", _TABLE, _COLUMN)
