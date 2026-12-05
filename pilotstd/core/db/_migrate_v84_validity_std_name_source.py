# 模块：项目/核心/db—std_name 来源标记迁移（v84：standard_validity.std_name_source）
"""v84：`standard_validity` 增 `std_name_source` 列（名称来源可追溯/可回滚，v0.267.0）。

背景（2026-12-05，名称回填运维收口）
------------------------------------
用户拍板：**不得**把分部（如 `GB/T 713.1-2023`）的「第1部分…」名称直接写到基号行
（`GB/T 713-2023`）上——那会把错误语义传进聚合/通知/导出。分部回退改为只写**族名**
（去掉尾部 `第N部分…` 后缀），同时必须在行上留**来源标记**，以便追溯与一键回滚：

- `std_name_source='sub_part_inferred'`：名称由 `.1` 分部候选命中后推导出的族名；
- `NULL` / 空串：历史回填（v82 四源 / v0.262 L2 直查），语义不变。

本迁移只做一件事：幂等补一列可空 `std_name_source TEXT`（无默认值、不回填历史行）。
回滚（只回滚本机制写入的族名，不动人工/其它来源）：

    UPDATE standard_validity
       SET std_name='', std_name_source=''
     WHERE std_name_source='sub_part_inferred';

安全边界
--------
- 只加可空列，不改数据、不回填（历史行 NULL = 来源未知，展示语义与改造前一致）；
- 幂等：列已存在时只记 INFO 跳过，重复执行不报错、不清值；
- 表缺失（极端残缺库）时记 WARNING 跳过，不阻断迁移链其余版本。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from ._constants import migration

_log = logging.getLogger("pilotstd.db.migrate.v84")

_TABLE = "standard_validity"
_COLUMN = "std_name_source"


def _table_exists(db: Any) -> bool:
    """表是否存在；自省失败按「不存在」处理（迁移不因自省异常而崩）。"""
    try:
        row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (_TABLE,))
    except Exception as exc:  # noqa: BLE001 — 自省失败只跳过本迁移
        _log.warning("v84: sqlite_master lookup failed, skip migration: %s", exc)
        return False
    return row is not None


def _column_names(db: Any) -> Optional[set[str]]:
    """读取当前列集合；PRAGMA 失败返回 None（迁移跳过，不误判为缺列）。"""
    try:
        rows = db.fetchall(f"PRAGMA table_info({_TABLE})")
    except Exception as exc:  # noqa: BLE001 — 自省失败只跳过本迁移
        _log.warning("v84: PRAGMA table_info(%s) failed, skip migration: %s", _TABLE, exc)
        return None
    return {str(row.get("name") or "") for row in rows}


@migration(84)
def _migrate_v84_validity_std_name_source(db: Any) -> None:
    """v84 入口：幂等补 `std_name_source`（可空，不设默认值、不回填历史行）。"""
    if not _table_exists(db):
        _log.warning("v84: table %s missing, skip std_name_source migration", _TABLE)
        return
    columns = _column_names(db)
    if columns is None:
        return
    if _COLUMN in columns:
        _log.info("v84: column %s.%s already exists, skip", _TABLE, _COLUMN)
        return
    db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} TEXT")
    _log.info("v84: added column %s.%s TEXT (nullable, source marker)", _TABLE, _COLUMN)
