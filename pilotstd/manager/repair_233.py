# 模块：项目/管理器/233 漂移修复
"""0.274.17 PR6：233 漂移定点修复（默认干跑；只改软状态 + 严格审计，不删行、不移动文件）。

漂移口径与周巡检 `pilotstd/monitor/reconcile_checks.py` **同一实现**，不另造一套：

- `pending_missing_unmarked`：`pending_lookup.status='pending'`、`file_path` 非空、
  文件不存在且 `reason` 不是 `file_missing` 的行（2026-12-09 部署对账 232 行）；
- `favorite_stale_non_terminal`：`favorite_downloads.status IN ('pending','failed')`
  且 `updated_at` 超过 `stale_days` 天的行（本批只有 ``id`` 123）。

修复语义（**只改软状态**）：

1. 待确认组：`UPDATE pending_lookup SET reason='file_missing' WHERE id IN (...)`
   —— 不改 `status`、不改 `file_path`、不删行；`file_index` 与磁盘文件一律不动；
2. 收藏组：仅目标编号（默认 123）→ `status='abandoned'`、`reason_code='no_adapter_for_type'`、
   `updated_at=datetime('now')`；不新增枚举/界面/统计/通知，不批量改其它非终态行。

安全与幂等：

- 审计先行：每组先写 `audit_logs`（`PENDING_MISSING_CONFIRMED` / `FAVORITE_UNSUPPORTED`），
  写入失败抛 `AuditWriteError` 且**该组不执行任何 UPDATE**；随后一条 UPDATE 完成整组变更，
  实际行数与计划不符抛 `RepairConflictError`（不静默半修）；
- 第二次应用：两组计划数均为 0、不写审计，漂移保持 0；
- 干跑只读：只做 SELECT 与 `os.path.exists`，不写库。

为什么不用 `pilotstd.core.audit.write_audit`：该函数是**旁路**语义（写失败只告警、无 ``db``
与 ``strict`` 参数、审计与业务更新不同连接）。本修复要求「审计失败即不更新」，故在模块内
用同一个 ``db`` 写 `audit_logs` 并让异常向上抛。

运行口径：缺件判定用 `os.path.exists`，必须与周巡检**同容器、同挂载、同工作目录**执行，
否则同一批路径会得到不同的缺件结论。
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from pilotstd.monitor.reconcile_checks import (
    GROUP_FAVORITE_STALE,
    GROUP_PENDING_MISSING_UNMARKED,
    check_favorite_stale,
    check_pending_missing_unmarked,
)

logger = logging.getLogger("pilotstd.manager.repair_233")

# ── 修复目标与状态取值（沿用既有状态机字符串，不新增枚举）───────────────
DEFAULT_FAVORITE_ID = 123
# 只把 updated_at 超过 30 天仍未推进的 pending/failed 收藏行纳入放弃修复；取值依据待作者确认，
# 调小会把近期仍在重试的任务提前判废。
DEFAULT_STALE_DAYS = 30
PENDING_REASON = "file_missing"
FAVORITE_STATUS = "abandoned"
FAVORITE_REASON_CODE = "no_adapter_for_type"
# 只处理这两个非终态：`downloading`/`archiving` 属在途，可能仍有活进程在写，不碰
NON_TERMINAL_STATUSES = ("pending", "failed")
AUDIT_ACTION_PENDING = "PENDING_MISSING_CONFIRMED"
AUDIT_ACTION_FAVORITE = "FAVORITE_UNSUPPORTED"
AUDIT_RESOURCE = "scripts/ops/repair_233.py"
# 审计 `detail` 里的 `id` 列表上限（防超大库把单条审计文本撑爆）；超出时只留区间
MAX_AUDIT_IDS = 5000
# 单条 UPDATE 的绑定变量上限（远低于 SQLite 默认上限，232 行一次完成）
_ID_CHUNK = 400

# 本模块负责的两组漂移（键与周巡检报告同名，便于直接对照）
DRIFT_KEYS = (GROUP_PENDING_MISSING_UNMARKED, GROUP_FAVORITE_STALE)


class AuditWriteError(RuntimeError):
    """审计写入失败（严格语义：该组审计失败即不执行更新）。"""


class RepairConflictError(RuntimeError):
    """组内 UPDATE 行数与计划不符（并发变更），已停止后续更新。"""


# ── 数据库访问适配：同时支持 `Database` 与裸 `sqlite3.Connection` ──────
def _fetchall(db: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    """读查询并返回字典行（`Database.fetchall` 与裸连接都可用）。"""
    if hasattr(db, "fetchall"):
        return [dict(row) for row in db.fetchall(sql, params)]
    cursor = db.execute(sql, params)
    return [dict(row) for row in cursor.fetchall()]


def _execute(db: Any, sql: str, params: tuple[Any, ...] = ()) -> int:
    """执行写语句并返回受影响行数。"""
    cursor = db.execute(sql, params)
    return int(getattr(cursor, "rowcount", 0) or 0)


class _FetchView:
    """把 `Database` 或裸连接适配成周巡检检查组需要的 `fetchall/fetchone`。"""

    def __init__(self, db: Any) -> None:
        """保存底层连接对象（只读使用）。"""
        self._db = db

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """返回全部结果行（字典）。"""
        return _fetchall(self._db, sql, params)

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """返回首行（字典），无结果返回 None。"""
        rows = _fetchall(self._db, sql, params)
        return rows[0] if rows else None


# ── 审计：严格写入（失败向上抛，调用方不得继续更新）────────────────────
def _write_audit(db: Any, action: str, detail: dict[str, Any], user_id: int | None) -> int:
    """写一条域审计并返回 `audit_logs.id`；写入失败抛 `AuditWriteError`。"""
    try:
        cursor = db.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
            (user_id, action, AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败必须升级为阻断，不能按旁路审计吞掉
        raise AuditWriteError(f"audit write failed: action={action}") from exc
    return int(getattr(cursor, "lastrowid", 0) or 0)


# ── 计划：两组目标与漂移 ─────────────────────────────────────────────
def _pending_ids(db: Any) -> tuple[list[int], int]:
    """列出待标记的行编号与 pending 总行数（判据与周巡检组 2b 逐字一致）。"""
    rows = _fetchall(db, "SELECT id, file_path, reason FROM pending_lookup WHERE status='pending' ORDER BY id")
    ids: list[int] = []
    for row in rows:
        path = str(row.get("file_path") or "").strip()
        if not path or str(row.get("reason") or "") == PENDING_REASON:
            continue
        if not os.path.exists(path):
            ids.append(int(row["id"]))
    return ids, len(rows)


def _favorite_row(db: Any, favorite_id: int) -> dict[str, Any] | None:
    """读取目标收藏下载行；不存在返回 None。"""
    rows = _fetchall(
        db,
        "SELECT id, status, reason_code, updated_at FROM favorite_downloads WHERE id = ?",
        (int(favorite_id),),
    )
    return rows[0] if rows else None


def _favorite_eligible(row: dict[str, Any] | None) -> bool:
    """目标行是否处于可放弃的非终态（`pending`/`failed`）。"""
    return row is not None and str(row.get("status") or "").strip() in NON_TERMINAL_STATUSES


def _drift(db: Any, stale_days: int) -> dict[str, int]:
    """按周巡检同一实现计算两组漂移；样本上限传 0（本模块只要计数，不落路径）。"""
    view = _FetchView(db)
    pending = check_pending_missing_unmarked(view, 0)
    favorite = check_favorite_stale(view, 0, max(1, int(stale_days)))
    pending_drift = int(pending["drift"])
    favorite_drift = int(favorite["drift"])
    return {
        GROUP_PENDING_MISSING_UNMARKED: pending_drift,
        GROUP_FAVORITE_STALE: favorite_drift,
        "total": pending_drift + favorite_drift,
    }


def _predicted_drift(before: dict[str, int], pending_count: int, favorite_count: int) -> dict[str, int]:
    """干跑的预测漂移：两组各自减去本组计划数，不为负。"""
    pending_after = max(0, int(before[GROUP_PENDING_MISSING_UNMARKED]) - pending_count)
    favorite_after = max(0, int(before[GROUP_FAVORITE_STALE]) - favorite_count)
    return {
        GROUP_PENDING_MISSING_UNMARKED: pending_after,
        GROUP_FAVORITE_STALE: favorite_after,
        "total": pending_after + favorite_after,
    }


def preview_233(
    db: Any,
    *,
    favorite_id: int = DEFAULT_FAVORITE_ID,
    stale_days: int = DEFAULT_STALE_DAYS,
) -> dict[str, Any]:
    """干跑：返回两组计划数/目标编号、审计占位与修复前（实测）/修复后（预测）漂移；不写库。"""
    pending_ids, pending_checked = _pending_ids(db)
    favorite = _favorite_row(db, favorite_id)
    favorite_ok = _favorite_eligible(favorite)
    before = _drift(db, stale_days)
    after = _predicted_drift(before, len(pending_ids), 1 if favorite_ok else 0)
    return {
        "dry_run": True,
        "stale_days": max(1, int(stale_days)),
        "pending": {
            "would_update": len(pending_ids),
            "updated": 0,
            "checked": pending_checked,
            "reason": PENDING_REASON,
            "ids": pending_ids,
        },
        "favorite": {
            "id": int(favorite_id),
            "exists": favorite is not None,
            "would_update": 1 if favorite_ok else 0,
            "updated": 0,
            "previous_status": (favorite or {}).get("status"),
            "previous_reason_code": (favorite or {}).get("reason_code"),
            "status": FAVORITE_STATUS,
            "reason_code": FAVORITE_REASON_CODE,
        },
        "audit": {"ids": [], "actions": []},
        "drift_before": before,
        "drift_after": after,
    }


# ── 应用：每组「审计 → 单条 UPDATE」；审计失败不更新 ──────────────────
def _mark_pending(db: Any, ids: list[int]) -> int:
    """把目标行批量标 `file_missing`（只改 `reason`；分块绑定，返回实际行数）。"""
    updated = 0
    for start in range(0, len(ids), _ID_CHUNK):
        chunk = ids[start : start + _ID_CHUNK]
        marks = ",".join("?" for _ in chunk)
        sql = f"UPDATE pending_lookup SET reason = ? WHERE status = 'pending' AND reason <> ? AND id IN ({marks})"
        updated += _execute(db, sql, (PENDING_REASON, PENDING_REASON, *chunk))
    return updated


def _abandon_favorite(db: Any, favorite_id: int) -> int:
    """把目标行改为 `abandoned` + `no_adapter_for_type`（仅非终态；返回实际行数）。"""
    return _execute(
        db,
        "UPDATE favorite_downloads SET status = ?, reason_code = ?, updated_at = datetime('now') "
        "WHERE id = ? AND status IN (?, ?)",
        (FAVORITE_STATUS, FAVORITE_REASON_CODE, int(favorite_id), *NON_TERMINAL_STATUSES),
    )


def _apply_pending_group(db: Any, audit_db: Any, ids: list[int], user_id: int | None) -> tuple[int, int]:
    """待确认组：先写审计（失败即抛），再一条 UPDATE；返回（更新行数, 审计编号）。"""
    detail = {
        "group": GROUP_PENDING_MISSING_UNMARKED,
        "reason": PENDING_REASON,
        "count": len(ids),
        "ids": ids[:MAX_AUDIT_IDS],
        "ids_truncated": len(ids) > MAX_AUDIT_IDS,
        "id_range": [ids[0], ids[-1]],
    }
    audit_id = _write_audit(audit_db, AUDIT_ACTION_PENDING, detail, user_id)
    updated = _mark_pending(db, ids)
    if updated != len(ids):
        raise RepairConflictError(f"pending update mismatch: planned={len(ids)} updated={updated}")
    logger.info("pending missing confirmed: count=%d audit_id=%d", updated, audit_id)
    return updated, audit_id


def _apply_favorite_group(
    db: Any,
    audit_db: Any,
    favorite: dict[str, Any],
    user_id: int | None,
) -> tuple[int, int]:
    """收藏组：先写审计（失败即抛），再一条 UPDATE；返回（更新行数, 审计编号）。"""
    detail = {
        "favorite_download_id": int(favorite["id"]),
        "status": FAVORITE_STATUS,
        "reason_code": FAVORITE_REASON_CODE,
        "previous_status": favorite.get("previous_status"),
        "previous_reason_code": favorite.get("previous_reason_code"),
    }
    audit_id = _write_audit(audit_db, AUDIT_ACTION_FAVORITE, detail, user_id)
    updated = _abandon_favorite(db, int(favorite["id"]))
    if updated != 1:
        raise RepairConflictError(f"favorite update mismatch: id={favorite['id']} updated={updated}")
    logger.info("favorite unsupported abandoned: id=%s audit_id=%d", favorite["id"], audit_id)
    return updated, audit_id


def apply_233(
    db: Any,
    *,
    ledger: Any = None,
    favorite_id: int = DEFAULT_FAVORITE_ID,
    stale_days: int = DEFAULT_STALE_DAYS,
    user_id: int | None = None,
) -> dict[str, Any]:
    """应用修复：每组审计先行、失败即不更新；返回两组计数、审计编号与修复后实测漂移。

    ``ledger`` 可选审计落点（默认与业务库同一个 ``db``）：传入独立 ``Database`` 或裸连接时，
    审计写在那里；业务更新始终写在 ``db``。
    """
    audit_db = ledger if ledger is not None else db
    plan = preview_233(db, favorite_id=favorite_id, stale_days=stale_days)
    audit_ids: list[int] = []
    audit_actions: list[str] = []

    pending_updated = 0
    pending_ids = plan["pending"]["ids"]
    if pending_ids:
        pending_updated, audit_id = _apply_pending_group(db, audit_db, pending_ids, user_id)
        audit_ids.append(audit_id)
        audit_actions.append(AUDIT_ACTION_PENDING)

    favorite_updated = 0
    favorite = plan["favorite"]
    if favorite["would_update"]:
        favorite_updated, audit_id = _apply_favorite_group(db, audit_db, favorite, user_id)
        audit_ids.append(audit_id)
        audit_actions.append(AUDIT_ACTION_FAVORITE)

    plan["dry_run"] = False
    plan["pending"]["updated"] = pending_updated
    plan["favorite"]["updated"] = favorite_updated
    plan["audit"] = {"ids": audit_ids, "actions": audit_actions}
    # 应用后用同一实现复测（不是用预测值），确保返回的漂移是真实结果
    plan["drift_after"] = _drift(db, stale_days)
    return plan


__all__ = [
    "AUDIT_ACTION_FAVORITE",
    "AUDIT_ACTION_PENDING",
    "AUDIT_RESOURCE",
    "AuditWriteError",
    "DEFAULT_FAVORITE_ID",
    "DEFAULT_STALE_DAYS",
    "DRIFT_KEYS",
    "FAVORITE_REASON_CODE",
    "FAVORITE_STATUS",
    "MAX_AUDIT_IDS",
    "NON_TERMINAL_STATUSES",
    "PENDING_REASON",
    "RepairConflictError",
    "apply_233",
    "preview_233",
]
