# 模块：项目/监控/root_consistency_repair—一次性账本修复（0.274.14）
"""P2-22 热修：只修 2026-12-12 replace 留下的 3 条 file_index + 5 条 standards。

幂等：已删除/已退役/已指向目标的行不再出现在 dry-run，apply 可重复执行。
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

OP_ID = "root_consistency_repair"
AUDIT_ACTION = "ROOT_CONSISTENCY_REPAIR"
DEFAULT_TIMEOUT_SECONDS = 1800
MAX_PUBLIC_ITEMS = 100
GB_TARGET = "GB 国家标准/GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"  # i18n-allow: 目标路径
GBT_TARGET = "GB 国家标准/GBT 29463-2023 管壳式热交换器用垫片.pdf"  # i18n-allow: 目标路径
AQ_TARGET = "AQ 安全生产/AQ 6111-2023 个体防护装备安全管理规范.pdf"  # i18n-allow: 目标路径
FI_DELETE = {
    4127: "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf",  # i18n-allow: 文件名
    4189: "GBT 29463-2023 管壳式热交换器用垫片.pdf",  # i18n-allow: 文件名
    4093: "AQ 6111-2023 个体防护装备安全管理规范.pdf",  # i18n-allow: 文件名
}
STD_REPOINT = {227: GB_TARGET, 465: GBT_TARGET}
STD_RETIRE = (1100, 1034)
STD_REHASH = 840


def _root() -> Path:
    return Path(get_library_root(ConfigManager()))


def build_plan(conn: Any, *, root: str | None = None) -> dict[str, Any]:
    # 白名单 6 类行；只列仍处于错误状态的行
    base = Path(root or _root())
    items: list[dict[str, Any]] = []
    for fid, name in FI_DELETE.items():
        row = conn.execute("SELECT id, file_path FROM file_index WHERE id=?", (fid,)).fetchone()
        if row is not None and str(row["file_path"]) == str(base / name):
            items.append({"kind": "file_index_delete", "row_id": fid, "path": str(row["file_path"])})
    for sid, rel in STD_REPOINT.items():
        row = conn.execute("SELECT id, local_path, sha256 FROM standards WHERE id=?", (sid,)).fetchone()
        target = str(base / rel)
        if row is not None and str(row["local_path"] or "") != target:
            items.append(
                {"kind": "standards_repoint", "row_id": sid, "path": target, "sha256": str(row["sha256"] or "")}
            )
    for sid in STD_RETIRE:
        row = conn.execute("SELECT id, local_path FROM standards WHERE id=?", (sid,)).fetchone()
        if row is not None and row["local_path"]:
            items.append({"kind": "standards_retire", "row_id": sid, "path": str(row["local_path"])})
    aq = base / AQ_TARGET
    if aq.is_file():
        digest, size = hash_file_content(str(aq)), aq.stat().st_size
        row = conn.execute("SELECT id, sha256, size, local_path FROM standards WHERE id=?", (STD_REHASH,)).fetchone()
        if row is not None and (
            str(row["sha256"] or "") != digest
            or int(row["size"] or 0) != size
            or str(row["local_path"] or "") != str(aq)
        ):
            items.append(
                {"kind": "standards_rehash", "row_id": STD_REHASH, "path": str(aq), "sha256": digest, "size": size}
            )
    return {
        "items": items,
        "counts": {
            "file_index": sum(1 for i in items if i["kind"] == "file_index_delete"),
            "standards": sum(1 for i in items if i["kind"].startswith("standards_")),
            "planned_updates": len(items),
        },
        "root": str(base),
    }


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    # 绑定动作类型/行号/路径/hash；行内容变化则令牌失效
    payload = [{k: item.get(k) for k in ("kind", "row_id", "path", "sha256", "size")} for item in plan.get("items", [])]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    # 展示截断；apply 仍用全量计划
    items = plan.get("items", [])
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    # dry-run 只读连接；只列仍待修的行
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def apply_plan(conn: Any, plan: dict[str, Any], *, user_id: int | None = None, resource: str = "") -> dict[str, Any]:
    # 只做白名单动作；重复 apply 时行数已变化，rowcount 为 0
    applied = 0
    for item in plan.get("items", []):
        kind, rid = item["kind"], int(item["row_id"])
        if kind == "file_index_delete":
            applied += conn.execute("DELETE FROM file_index WHERE id=? AND file_path=?", (rid, item["path"])).rowcount
        elif kind == "standards_repoint":
            applied += conn.execute(
                "UPDATE standards SET local_path=?, scan_status='indexed', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (item["path"], rid),
            ).rowcount
        elif kind == "standards_retire":
            applied += conn.execute(
                "UPDATE standards SET local_path=NULL, scan_status='pending', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (rid,),
            ).rowcount
        elif kind == "standards_rehash":
            applied += conn.execute(
                "UPDATE standards SET sha256=?, size=?, local_path=?,"
                " scan_status='indexed', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (item["sha256"], item["size"], item["path"], rid),
            ).rowcount
    detail = {"plan_hash": canonical_plan_hash(plan), "applied": applied, "at": iso_now()}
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
    # 注册为通用 maintenance op，复用 dry-run/apply 路由
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("repair",),
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "OP_ID",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
