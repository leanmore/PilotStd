# 模块：项目/监控/hash_trust—hash 抽检与按磁盘重算（P3）
"""P2-23：file_index.file_hash 与磁盘不一致的检测/重算。

- dry-run：抽样或全量比对 file_index.file_hash 与磁盘实际 sha256，列出不一致清单；
- apply：按磁盘重算并回写 file_hash；
- 只增检测/重算，不改下载/查询/归档既有行为。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.time_utils import iso_now

from . import data_repair

OP_ID = "hash_trust"
AUDIT_ACTION = "HASH_TRUST_RECOMPUTE"
DEFAULT_TIMEOUT_SECONDS = 1800
DEFAULT_SAMPLE = 200


def _root() -> Path:
    return Path(get_library_root(ConfigManager()))


def scan_mismatches(conn: Any, *, root: str | None = None, limit: int = DEFAULT_SAMPLE) -> dict[str, Any]:
    """比对 active 行；返回 checked/mismatches/missing。"""
    base = Path(root or _root())
    rows = conn.execute(
        "SELECT id, file_path, file_hash FROM file_index WHERE file_status='active' ORDER BY id LIMIT ?",
        (int(limit),),
    ).fetchall()
    items: list[dict[str, Any]] = []
    missing = 0
    for row in rows:
        path = Path(str(row["file_path"]))
        if not path.is_file():
            missing += 1
            continue
        actual = hash_file_content(str(path))
        if actual != str(row["file_hash"] or ""):
            items.append(
                {
                    "row_id": int(row["id"]),
                    "path": str(path),
                    "old_hash": str(row["file_hash"] or ""),
                    "new_hash": actual,
                    "size": path.stat().st_size,
                }
            )
    return {
        "root": str(base),
        "items": items,
        "counts": {"checked": len(rows), "mismatches": len(items), "missing": missing, "planned_updates": len(items)},
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    # 只读连接 + deadline；默认抽样 200，避免生产全库一次读爆
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return scan_mismatches(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    # 绑定行号/路径/新 hash；计划变化则令牌失效
    payload = [{k: item.get(k) for k in ("row_id", "path", "new_hash")} for item in plan.get("items", [])]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    # 展示最多 200 条；apply 仍用全量
    items = plan.get("items", [])
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "items": items[:200],
        "items_truncated": len(items) > 200,
    }


def apply_plan(conn: Any, plan: dict[str, Any], *, user_id: int | None = None, resource: str = "") -> dict[str, Any]:
    # 只回写 file_hash；不改路径/状态
    applied = 0
    for item in plan.get("items", []):
        applied += conn.execute(
            "UPDATE file_index SET file_hash=?, scanned_at=?, data_state='fresh' WHERE id=?",
            (item["new_hash"], iso_now(), int(item["row_id"])),
        ).rowcount
    detail = {"plan_hash": canonical_plan_hash(plan), "applied": applied}
    cur = conn.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (
            user_id,
            AUDIT_ACTION,
            resource or f"POST /api/maintenance/ops/{OP_ID}/apply",
            json.dumps(detail, ensure_ascii=False),
        ),
    )
    conn.commit()
    return {"applied_rows": applied, "audit_log_id": int(cur.lastrowid or 0)}


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = "",
) -> dict[str, Any]:
    # apply 用可写连接；审计写目标库
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id, resource=audit_resource)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def build_op(op_cls: type, risk_level: str) -> Any:
    # 注册到通用 maintenance 框架
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("hash",),
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "OP_ID",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
    "scan_mismatches",
]
