# 模块：项目/核心—登记有效性三分判断（Q5）
"""登记被引用时的有效性核实（账本可信度 0.274.9）。

**为什么需要**：`file_index` / `doc_index` 是“文件在哪”的账本。历史读取点直接按
hash/路径命中就用，死账（路径不存在但未标 missing）会挡住新文件入库、把公告标成
“已有文件”、把收藏标成 `done`。本模块把“判活”收敛成唯一实现，禁止各调用点各写一份。

**三分语义**（用户 2026-12-10 裁定）：

1. 路径存在 + active → **duplicate**（重复，跳过）；
2. 路径存在 + missing → **revived**（改回 active，仍算重复）；
3. 路径不存在 → **dead**（标 missing，不算重复）。

第 2 类必须复活而不是再插一份：否则“新文件入库 + 旧账挂 missing”会出现两份。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Literal

from .time_utils import iso_now

logger = logging.getLogger(__name__)

TABLE_FILE_INDEX = "file_index"
TABLE_DOC_INDEX = "doc_index"

RegistrationState = Literal["duplicate", "revived", "dead", "absent"]


@dataclass(frozen=True)
class RegistrationDecision:
    """一次登记核实的结果；`row` 为原行（可能已被本函数改状态）。"""

    state: RegistrationState
    table: str
    row: dict[str, Any] | None

    @property
    def blocks(self) -> bool:
        """是否应视为“已有/重复”而阻止再次入库。"""
        return self.state in ("duplicate", "revived")


def _path_of(row: dict[str, Any], table: str) -> str:
    # 两本账的路径列名不同：标准侧 file_path，资料侧 path
    key = "file_path" if table == TABLE_FILE_INDEX else "path"
    return str(row.get(key) or "")


def _status_of(row: dict[str, Any], table: str) -> str:
    # 标准侧是 file_status，资料侧是 status；缺省都按 active 处理
    key = "file_status" if table == TABLE_FILE_INDEX else "status"
    return str(row.get(key) or "active")


def _mark_missing(db: Any, table: str, row: dict[str, Any]) -> None:
    """把登记标为 missing（复用 D1 软删字段；幂等）。"""
    now = iso_now()
    if table == TABLE_FILE_INDEX:
        db.execute(
            "UPDATE file_index SET file_status='missing', missing_at=? WHERE id=? AND file_status<>'missing'",
            (now, row.get("id")),
        )
    else:
        db.execute(
            "UPDATE doc_index SET status='missing', missing_at=? WHERE id=? AND status<>'missing'",
            (now, row.get("id")),
        )
    logger.warning(
        "死账标记 missing: %s id=%s path=%s",  # i18n-allow: 内部诊断日志
        table,
        row.get("id"),
        _path_of(row, table),
    )


def _revive(db: Any, table: str, row: dict[str, Any]) -> None:
    """路径重新出现 → 改回 active（幂等；仍算重复）。"""
    if table == TABLE_FILE_INDEX:
        db.execute(
            "UPDATE file_index SET file_status='active', missing_at=NULL WHERE id=?",
            (row.get("id"),),
        )
    else:
        db.execute(
            "UPDATE doc_index SET status='active', missing_at=NULL WHERE id=?",
            (row.get("id"),),
        )
    logger.info(
        "登记复活 active: %s id=%s path=%s",  # i18n-allow: 内部诊断日志
        table,
        row.get("id"),
        _path_of(row, table),
    )


def is_live_registration(row: dict[str, Any], table: str) -> bool:
    """纯判活（不写库）：路径存在且状态非 missing。

    用于只读展示/对账/修复计划：路径存在但挂 missing 视为“有效待复活”，仍算已有。
    """
    path = _path_of(row, table)
    return bool(path) and os.path.exists(path)


def classify_registration(db: Any, table: str, row: dict[str, Any]) -> RegistrationDecision:
    """按三分语义核实一条登记，并在需要时落 missing/复活。

    副作用仅限该行状态：路径不存在 → missing；missing 但路径存在 → active。
    """
    path = _path_of(row, table)
    status = _status_of(row, table)
    # 先看盘上有没有，再看账上状态；两者组合才是三分判据
    exists = bool(path) and os.path.exists(path)
    if not exists:
        if status != "missing":
            _mark_missing(db, table, row)
        return RegistrationDecision("dead", table, row)
    if status == "missing":
        # 文件回来了：复活旧账，仍视为重复，避免“新插一份 + 旧账 missing”双份
        _revive(db, table, row)
        return RegistrationDecision("revived", table, row)
    return RegistrationDecision("duplicate", table, row)


def find_live_by_hash(db: Any, file_hash: str) -> dict[str, Any] | None:
    """按 hash 找**仍有效**的 file_index 行；死账标 missing 后继续找。

    与 `find_by_hash` 的区别：本函数是“判重”入口，不返回死账；`find_by_hash`
    保留给“移动检测/修复”，因为移动场景旧路径本来就不存在。
    """
    if not file_hash:
        return None
    rows = db.fetchall(
        "SELECT * FROM file_index WHERE file_hash=? ORDER BY id",
        (file_hash,),
    )
    # 同 hash 可能有多行（历史重复）；死账逐行标 missing，直到找到有效行
    for row in rows:
        decision = classify_registration(db, TABLE_FILE_INDEX, dict(row))
        if decision.blocks:
            return dict(row)
    return None


def find_live_duplicate(db: Any, file_hash: str) -> dict[str, Any] | None:
    """跨 file_index/doc_index 找仍有效的同 hash 登记（先标准后资料）。"""
    standard = find_live_by_hash(db, file_hash)
    if standard is not None:
        return standard
    if not file_hash:
        return None
    rows = db.fetchall(
        "SELECT * FROM doc_index WHERE sha256=? ORDER BY id",
        (file_hash,),
    )
    for row in rows:
        decision = classify_registration(db, TABLE_DOC_INDEX, dict(row))
        if decision.blocks:
            return dict(row)
    return None


def filter_live_rows(db: Any, table: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """批量过滤登记：死账标 missing，复活 missing+存在的行；只返回有效行。"""
    live: list[dict[str, Any]] = []
    for row in rows:
        if classify_registration(db, table, dict(row)).blocks:
            live.append(dict(row))
    return live


def find_live_by_path(db: Any, table: str, path: str) -> dict[str, Any] | None:
    """按路径找有效登记；死账标 missing、复活等按三分语义处理。"""
    if not path:
        return None
    key = "file_path" if table == TABLE_FILE_INDEX else "path"
    rows = db.fetchall(f"SELECT * FROM {table} WHERE {key}=?", (path,))
    for row in rows:
        decision = classify_registration(db, table, dict(row))
        if decision.blocks:
            return dict(row)
    return None
