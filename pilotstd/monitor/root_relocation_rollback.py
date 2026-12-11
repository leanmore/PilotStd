# 模块：项目/监控/库根归位回滚（root_relocation_rollback）
"""库根归位回滚：单条 / 整批 / dry-run 三粒度（0.274.11）。

**为什么单列**：归位 apply 是生产写；出事后必须能按 `intent_id` 回滚 1 条，或按
`plan_hash` 倒序回滚整批。回滚动作必须同时复原文件 + 两本账 + 审计，且可重复执行。

**幂等**：同一 intent 第二次回滚返回 `already_rolled_back`，不重复移动/改账。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from typing import Any

from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.time_utils import iso_now

from . import data_repair, maintenance_ops

logger = logging.getLogger("pilotstd.monitor.root_relocation_rollback")

OP_ID = "root_relocation_rollback"
AUDIT_ACTION = "ROOT_RELOCATION_ROLLBACK"
DEFAULT_TIMEOUT_SECONDS = 1800
MAX_PUBLIC_ITEMS = 500

# 仅用于复用框架的 plan_token/单飞锁；不进入 /api/maintenance/ops 列表（专用路由）
ROLLBACK_OP = maintenance_ops.MaintenanceOp(
    op_id=OP_ID,
    risk_level=maintenance_ops.RISK_HIGH,
    mutates_db=True,
    backup_required=True,
    dry_run_supported=True,
    timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
)


def _intent_rows(conn: Any, *, intent_id: int = 0, plan_hash: str = "") -> list[dict[str, Any]]:
    """取待回滚的 done 意图；单条优先，整批按 id 倒序。"""
    sql = "SELECT * FROM root_relocation_intents WHERE state='done'"
    params: list[Any] = []
    if intent_id:
        sql += " AND id=?"
        params.append(intent_id)
        sql += " ORDER BY id DESC LIMIT 1"
    elif plan_hash:
        sql += " AND plan_hash=?"
        params.append(plan_hash)
        sql += " ORDER BY id DESC"
    else:
        return []
    return [dict(row) for row in conn.execute(sql, tuple(params)).fetchall()]


def _already_rows(conn: Any, *, intent_id: int = 0, plan_hash: str = "") -> int:
    # 幂等展示：已回滚条数不进入 to_rollback，单独计数
    sql = "SELECT COUNT(*) AS c FROM root_relocation_intents WHERE state='rolled_back'"
    params: list[Any] = []
    if intent_id:
        sql += " AND id=?"
        params.append(intent_id)
    elif plan_hash:
        sql += " AND plan_hash=?"
        params.append(plan_hash)
    row = conn.execute(sql, tuple(params)).fetchone()
    return int(row["c"] if row else 0)


def build_plan(conn: Any, *, intent_id: int = 0, plan_hash: str = "") -> dict[str, Any]:
    """只读生成回滚计划；列出“回滚哪些、文件从哪到哪、账怎么改”。"""
    rows = _intent_rows(conn, intent_id=intent_id, plan_hash=plan_hash)
    items = [
        {
            "intent_id": int(row["id"]),
            "source": str(row["source_path"]),
            "target": str(row["target_path"]),
            "ledger": str(row["ledger_kind"]),
            "row_id": int(row["row_id"]),
            "standard_id": int(row.get("standard_id") or 0),
            "sha256": str(row.get("sha256") or ""),
            "file_action": {"from": str(row["target_path"]), "to": str(row["source_path"])},
            "ledger_action": {
                "table": str(row["ledger_kind"]),
                "row_id": int(row["row_id"]),
                "set_path": str(row["source_path"]),
            },
        }
        for row in rows
    ]
    return {
        "mode": "single" if intent_id else "batch",
        "intent_id": int(intent_id),
        "plan_hash_source": str(plan_hash),
        "items": items,
        "counts": {
            "to_rollback": len(items),
            "already_rolled_back": _already_rows(conn, intent_id=intent_id, plan_hash=plan_hash),
        },
    }


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    # 只绑定可执行字段；展示字段变化不让令牌失效
    payload = [
        {k: item.get(k) for k in ("intent_id", "source", "target", "sha256")}
        for item in plan.get("items", [])
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    # 截断只影响展示；完整清单由令牌绑定，apply 仍按全量计划
    items = plan.get("items", [])
    return {
        "mode": plan.get("mode", ""),
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
    }


def _update_ledger(conn: Any, intent: dict[str, Any], path: str) -> None:
    # 与归位 apply 完全对称：标准行同时改 file_index + standards.local_path
    if intent["ledger_kind"] == "file_index":
        conn.execute(
            "UPDATE file_index SET file_path=?, file_status='active', missing_at=NULL WHERE id=?",
            (path, int(intent["row_id"])),
        )
        if int(intent.get("standard_id") or 0):
            conn.execute(
                "UPDATE standards SET local_path=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (path, int(intent["standard_id"])),
            )
    else:
        conn.execute(
            "UPDATE doc_index SET path=?, status='active', missing_at=NULL WHERE id=?",
            (path, int(intent["row_id"])),
        )


def _set_state(conn: Any, intent_id: int, state: str, error: str = "") -> None:
    conn.execute(
        "UPDATE root_relocation_intents SET state=?, error=?, updated_at=? WHERE id=?",
        (state, error[:1000], iso_now(), intent_id),
    )


def _rollback_one(conn: Any, intent: dict[str, Any]) -> str:
    """回滚单条；返回 done / already_rolled_back。"""
    iid = int(intent.get("intent_id") or intent.get("id") or 0)
    current = conn.execute(
        "SELECT * FROM root_relocation_intents WHERE id=?", (iid,)
    ).fetchone()
    if current is None:
        raise RuntimeError(f"intent not found: {iid}")
    current = dict(current)
    if current["state"] == "rolled_back":
        return "already_rolled_back"
    if current["state"] != "done":
        raise RuntimeError(f"intent {iid} state={current['state']} not rollbackable")
    source, target = str(current["source_path"]), str(current["target_path"])
    expected = str(current.get("sha256") or "")
    # 目标文件必须还在，且哈希与 apply 时一致；防止回滚错文件
    if not os.path.isfile(target):
        if os.path.isfile(source) and (not expected or hash_file_content(source) == expected):
            _update_ledger(conn, current, source)
            _set_state(conn, int(current["id"]), "rolled_back", "already_at_source")
            conn.commit()
            return "already_rolled_back"
        raise RuntimeError(f"target missing: {target}")
    if expected and hash_file_content(target) != expected:
        raise RuntimeError(f"target hash mismatch: {target}")
    if os.path.exists(source):
        if os.path.isfile(source) and (not expected or hash_file_content(source) == expected):
            _update_ledger(conn, current, source)
            _set_state(conn, int(current["id"]), "rolled_back", "source_already_exists")
            conn.commit()
            return "already_rolled_back"
        raise FileExistsError(source)
    shutil.move(target, source)
    if expected and hash_file_content(source) != expected:
        raise RuntimeError(f"source hash mismatch after rollback: {source}")
    conn.execute("BEGIN IMMEDIATE")
    try:
        _update_ledger(conn, current, source)
        _set_state(conn, int(current["id"]), "rolled_back", "rollback")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return "done"


def build_plan_from_db(
    db_path: str,
    *,
    intent_id: int = 0,
    plan_hash: str = "",
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    # dry-run 用只读连接；deadline 防止大库扫描挂死
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn, intent_id=intent_id, plan_hash=plan_hash)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def apply_plan(
    conn: Any,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = f"POST /api/maintenance/{OP_ID}/apply",
) -> dict[str, Any]:
    """按计划逐条回滚；单条/整批共用，失败即停并保留已回滚状态。"""
    applied = 0
    already = int(plan.get("counts", {}).get("already_rolled_back", 0) or 0)
    for item in plan.get("items", []):
        result = _rollback_one(conn, item)
        if result == "done":
            applied += 1
        else:
            already += 1
    detail = {
        "mode": plan.get("mode", ""),
        "plan_hash": canonical_plan_hash(plan),
        "applied": applied,
        "already_rolled_back": already,
    }
    # 审计必须写本次连接的目标库（不能用全局 get_db_path，避免写错库）
    cur = conn.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (user_id, AUDIT_ACTION, resource, json.dumps(detail, ensure_ascii=False)),
    )
    conn.commit()
    return {
        "applied": applied,
        "already_rolled_back": already,
        "plan_hash": detail["plan_hash"],
        "audit_log_id": int(cur.lastrowid or 0),
    }


def apply_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
) -> dict[str, Any]:
    # apply 用可写连接；每条回滚自带事务，失败即抛给 API
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


__all__ = [
    "OP_ID",
    "ROLLBACK_OP",
    "apply_from_db",
    "apply_plan",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
