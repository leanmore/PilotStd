# 模块：项目/监控/库根标准导入—两本账写入与审计（root_standard_import_ledger）
"""`root_standard_import` 的 DB 写入层：file_index upsert、standards 新建/原位更新、审计。

从 apply 模块拆出（守 G-010），语义不变：
- file_index 的列/冲突更新与 `FileIndexRepository.upsert` 保持同口径（status=现行、
  file_status=active、missing_at=NULL、raw_number 缺省为 number）；
- new_import 的 standards 直接登记为 `scan_status='indexed'` + `local_path=target`
  （与归档后 scan_and_index 收敛后的终态一致），四要素唯一键冲突视为计划过期；
- replace_stale 只原位更新 sha256/size/local_path/scan_status，id/code/name 不变，
  WHERE 带上旧 hash/旧路径，旧记录被并发改过就回滚；
- 审计 detail 只放 plan_hash/计数/动作/文件名/行号，不放正文与完整路径清单。
"""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

from pilotstd.core.status import Status

from . import root_standard_import as plan_mod

logger = logging.getLogger("pilotstd.monitor.root_standard_import_ledger")
# 本层只做 SQL 与审计；能不能写由 apply 的计划校验/事务校验决定，守“先判后写”。


def _stale_error(detail: str) -> Exception:
    """把事务内发现的数据漂移映射为框架的 409 `plan_stale`（延迟导入避免环）。"""
    from .maintenance_ops import PlanStaleError

    return PlanStaleError(detail)


def insert_audit(
    conn: sqlite3.Connection,
    action: str,
    detail: dict[str, Any],
    resource: str,
    user_id: int | None,
    *,
    commit: bool = True,
) -> int:
    """写一条域审计；默认立即提交（恢复审计），导入事务内传 commit=False 与账本同事务。"""
    # 恢复/回滚审计发生在导入事务之外，需立即提交；导入汇总审计由调用方 COMMIT 一并落盘
    cur = conn.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (user_id, action, resource or plan_mod.AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid or 0)


def _insert_file_index(conn: sqlite3.Connection, item: dict[str, Any], stamp: str) -> int:
    """按 FileIndexRepository.upsert 同字段/同冲突语义写 file_index，返回行 id。"""
    # 计划阶段已拒绝目标已有行；ON CONFLICT 仅是兜底，保证与归档写入同一字段口径
    try:
        conn.execute(
            "INSERT INTO file_index"
            " (file_path, logical_code, number, year, part, std_name, file_hash, status, scanned_at,"
            " raw_number, file_status)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')"
            " ON CONFLICT(file_path) DO UPDATE SET"
            " logical_code=excluded.logical_code, number=excluded.number, year=excluded.year,"
            " part=excluded.part, std_name=excluded.std_name, file_hash=excluded.file_hash,"
            " status=excluded.status, scanned_at=excluded.scanned_at, raw_number=excluded.raw_number,"
            " file_status='active', missing_at=NULL",
            (
                item["target"],
                item["logical_code"],
                int(item["number"]),
                int(item["year"]),
                int(item["part"]),
                item["std_name"],
                item["sha256"],
                Status.ACTIVE.value,
                stamp,
                item["raw_number"] or str(item["number"]),
            ),
        )
    except sqlite3.IntegrityError as exc:
        raise _stale_error("file_index changed during apply; rolled back") from exc
    row = conn.execute("SELECT id FROM file_index WHERE file_path=?", (item["target"],)).fetchone()
    if row is None:
        raise RuntimeError(f"file_index row missing after upsert: {item['filename']}")
    return int(row["id"])


def write_ledger(conn: sqlite3.Connection, item: dict[str, Any], stamp: str) -> dict[str, int]:
    """同事务写 file_index + standards：new 插新行，replace 原位更新并校验旧值未变。"""
    # 两本账必须同事务：任一失败整体 ROLLBACK，避免出现“索引有行、标准无记录”的半账
    fi_id = _insert_file_index(conn, item, stamp)
    if item["action"] == plan_mod.ACTION_REPLACE:
        cur = conn.execute(
            "UPDATE standards SET sha256=?, size=?, local_path=?, scan_status='indexed',"
            " updated_at=CURRENT_TIMESTAMP"
            " WHERE id=? AND sha256=? AND COALESCE(local_path,'')=?",
            (
                item["sha256"],
                int(item["size"]),
                item["target"],
                int(item["standard_id"]),
                item["old_sha256"],
                item["old_local_path"],
            ),
        )
        # 旧记录被并发改过时拒绝覆盖：避免把新 hash 写进已变化的旧行，回滚交人工重新盘点
        if cur.rowcount != 1:
            raise _stale_error("standards row changed during apply; rolled back")
        std_id = int(item["standard_id"])
    else:
        try:
            cur = conn.execute(
                "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
                " VALUES (?, ?, ?, ?, 'indexed', ?)",
                (item["sha256"], item["logical_code"], item["std_name"], int(item["size"]), item["target"]),
            )
        except sqlite3.IntegrityError as exc:
            raise _stale_error("standards row with same four elements appeared; rolled back") from exc
        std_id = int(cur.lastrowid or 0)
        if std_id <= 0:
            raise RuntimeError(f"failed to insert standards row: {item['filename']}")
    return {"file_index_id": fi_id, "standard_id": std_id}


def insert_summary(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    plan_hash: str,
    applied: dict[str, int],
    recovered: int,
    rows: list[dict[str, Any]],
    resource: str,
    user_id: int | None,
) -> int:
    """写 ROOT_STANDARD_IMPORT 汇总审计：只含 plan_hash/计数/动作/文件名/行号。"""
    # commit=False：审计行与账本同事务提交，保证“审计存在 <=> 导入已提交”
    detail = {
        "plan_hash": plan_hash,
        "counts": dict(plan.get("counts", {})),
        "applied": applied,
        "recovered": recovered,
        "rows": rows,
        "rollback": "db_transaction; verified_file_restore; file_journal",
    }
    return insert_audit(conn, plan_mod.AUDIT_ACTION, detail, resource, user_id, commit=False)


__all__ = ["insert_audit", "insert_summary", "write_ledger"]
