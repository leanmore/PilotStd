# 模块：项目/核心/db—标准名称缺口迁移（v82：standard_validity.std_name + 四源回填）
"""v82：`standard_validity` 增 `std_name` 列并从本地四个来源保守回填。

背景（2026-12-02，生产取证）
--------------------------
有效性报告出现 `GB 50517-2010 — 未知 → 现行` 这类**只有编号、没有名称**的条目：
`standard_validity` 表**根本没有名称列**（有效性域只存状态）；`_validity_pipeline._std_name()`
又只查 `announcement_record.std_name`，而 `file_index` 有 829/830 行带名称、`download_queue`
与 `standards` 也有可用名称，却从未被使用。1196 行 `standard_validity` 中 146 行在四个来源
都查不到名称（只能展示"（名称未获取）"）。

本迁移只做两件事（不新建表、不删数据、不覆盖已有非空名称）：
1. 幂等补列 `std_name TEXT NOT NULL DEFAULT ''`；
2. 对空名行按 `announcement_record` → `file_index` → `download_queue` → `standards`
   顺序回填第一个非空名称（与运行期 `_std_name()` 的回退链同口径）。

安全边界
--------
- **不覆盖已有非空值**：旧名称可能是人工修正过的，迁移只补空白；
- 所有来源查询单独 try，任一表缺失/异常只降级为"该来源无数据"，迁移不中断；
- 幂等：重复执行只处理仍为空的行，第二次 `backfilled=0`。
"""

from __future__ import annotations

import logging
from typing import Any

from ..std_utils import parse_std_number
from ._constants import migration

_log = logging.getLogger("pilotstd.db.migrate.v82")

_TABLE = "standard_validity"
_COLUMN = "std_name"


def _table_exists(db: Any, table: str) -> bool:
    """表是否存在；查询失败按"不存在"处理（迁移不因自省失败而崩）。"""
    try:
        row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    except Exception as exc:  # noqa: BLE001 — 自省失败只跳过本迁移
        _log.warning("v82: sqlite_master lookup failed, skip migration: %s", exc)
        return False
    return row is not None


def _ensure_column(db: Any) -> None:
    """幂等补 `std_name` 列（duplicate column 由 Database 迁移期幂等处理）。"""
    columns = {str(row.get("name") or "") for row in db.fetchall(f"PRAGMA table_info({_TABLE})")}
    if _COLUMN not in columns:
        db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN {_COLUMN} TEXT NOT NULL DEFAULT ''")
        _log.info("v82: added column %s.%s", _TABLE, _COLUMN)


def _fetch_name(db: Any, sql: str, params: tuple[Any, ...], standard_number: str) -> str:
    """执行单源名称查询；缺失/异常返回空串（任何一步失败都继续下一来源）。"""
    try:
        row = db.fetchone(sql, params)
    except Exception as exc:  # noqa: BLE001 — 单源查询失败降级为空
        _log.info("v82: name lookup failed for %s: %s", standard_number, exc)
        return ""
    if not row:
        return ""
    value = row.get("name") if hasattr(row, "get") else ""
    return str(value).strip() if isinstance(value, str) else ""


def _lookup_name(db: Any, standard_number: str) -> str:
    """按运行期同款回退链解析名称：公告 → file_index → 下载队列 → standards。"""
    name = _fetch_name(
        db,
        "SELECT std_name AS name FROM announcement_record"
        " WHERE standard_number=? AND COALESCE(std_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
    )
    if name:
        return name
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_std_number(standard_number)
    except Exception as exc:  # noqa: BLE001 — 解析失败只影响按编号匹配的来源
        _log.info("v82: parse failed for %s: %s", standard_number, exc)
    if parsed:
        sql = (
            "SELECT std_name AS name FROM file_index"
            " WHERE logical_code=? AND number=? AND year=? AND COALESCE(std_name,'')<>''"
        )
        params: list[Any] = [parsed["code"], parsed["number"], parsed.get("year", 0)]
        part = parsed.get("part")
        if isinstance(part, int) and part >= 0:
            sql += " AND part=?"
            params.append(part)
        name = _fetch_name(db, sql + " ORDER BY id LIMIT 1", tuple(params), standard_number)
        if name:
            return name
    name = _fetch_name(
        db,
        "SELECT standard_name AS name FROM download_queue"
        " WHERE standard_number=? AND COALESCE(standard_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
    )
    if name:
        return name
    if parsed:
        return _fetch_name(
            db,
            "SELECT name FROM standards WHERE code=? AND COALESCE(name,'')<>'' ORDER BY id LIMIT 1",
            (parsed["code"],),
            standard_number,
        )
    return ""


def _backfill(db: Any) -> int:
    """为空名行回填名称；返回实际更新行数（幂等重跑为 0）。"""
    try:
        rows = db.fetchall(f"SELECT standard_number FROM {_TABLE} WHERE COALESCE({_COLUMN},'')=''")
    except Exception as exc:  # noqa: BLE001 — 回填是增强项，失败不阻断建列
        _log.warning("v82: backfill query failed: %s", exc)
        return 0
    updated = 0
    for row in rows:
        standard_number = str(row.get("standard_number") or "")
        if not standard_number:
            continue
        name = _lookup_name(db, standard_number)
        if not name:
            continue
        try:
            db.execute(
                f"UPDATE {_TABLE} SET {_COLUMN}=? WHERE standard_number=?"
                f" AND COALESCE({_COLUMN},'')=''",
                (name, standard_number),
            )
        except Exception as exc:  # noqa: BLE001 — 单行回填失败不影响其余行
            _log.warning("v82: backfill update failed for %s: %s", standard_number, exc)
            continue
        updated += 1
    return updated


@migration(82)
def _migrate_v82_validity_std_name(db: Any) -> None:
    """v82 入口：幂等补列 + 空名回填（不改状态判定、不覆盖已有非空名称）。"""
    if not _table_exists(db, _TABLE):
        _log.warning("v82: table %s missing, skip std_name migration", _TABLE)
        return
    _ensure_column(db)
    updated = _backfill(db)
    _log.info("v82: standard_validity std_name backfilled %d row(s)", updated)
