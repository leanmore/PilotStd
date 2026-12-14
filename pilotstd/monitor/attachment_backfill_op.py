# 模块：监控/公告附件—attachment_url 回填维护 op（0.274.21，P2-29 数据动作）
"""把历史附件文件名回填到 announcements.attachment_url 的维护 op。

dry-run 只扫描附件与公告（只读），返回 matched/unmatched/ambiguous 分布与计划哈希；
apply 先导出逐行 old/new/basis JSON，再按 id + 空 attachment_url 条件 UPDATE（幂等并发安全），
最后写 ATTACHMENT_URL_BACKFILL 审计（与离线脚本同源）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from typing import Any

from pilotstd.announcement.attachment_backfill import apply_plan, build_plan

from . import data_repair

logger = logging.getLogger("pilotstd.monitor.attachment_backfill_op")

OP_ID = "attachment_url_backfill"
AUDIT_ACTION = "ATTACHMENT_URL_BACKFILL"
DEFAULT_TIMEOUT_SECONDS = 600
MAX_PUBLIC_ITEMS = 200


def _root() -> str:
    """公告附件根目录：配置 raw_dir 优先，否则 <data>/announcements。"""
    from pilotstd.core.config import ConfigManager, get_data_dir

    raw = str(ConfigManager().get("announcement.raw_dir", "") or "")
    return raw or os.path.join(get_data_dir(), "announcements")


def _db_plan(db_path: str, timeout_seconds: int) -> dict[str, Any]:
    """只读计划：扫描附件并匹配尚未回填的公告行。"""
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn, _root())
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希绑定根目录与逐行 (id/old/new)；匹配项变化即 stale。"""
    # 只绑定会写库的匹配项；unmatched/ambiguous 变化不改变 apply 语义
    payload = {
        "root": plan.get("root", ""),
        "items": [
            {k: item.get(k) for k in ("id", "announce_no", "old", "new", "basis")}
            for item in plan.get("items", [])
        ],
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """API 公开视图：匹配/未匹配/歧义分布 + 截断明细。"""
    # 截断展示不截断令牌：完整 items 由 plan_hash 绑定
    items = list(plan.get("items", []))
    unmatched = list(plan.get("unmatched", []))
    ambiguous = list(plan.get("ambiguous", []))
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "root": plan.get("root", ""),
        "counts": dict(plan.get("counts", {})),
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
        "unmatched": unmatched[:MAX_PUBLIC_ITEMS],
        "unmatched_truncated": len(unmatched) > MAX_PUBLIC_ITEMS,
        "ambiguous": ambiguous[:MAX_PUBLIC_ITEMS],
        "ambiguous_truncated": len(ambiguous) > MAX_PUBLIC_ITEMS,
    }


def _apply(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    user_id: int | None = None,
    audit_resource: str = "",
) -> dict[str, Any]:
    """可写入口：调用与离线脚本同源的 apply_plan。"""
    # 审计由 apply_plan 内写；这里只复用其导出的行级证据与幂等 UPDATE
    del timeout_seconds, audit_resource
    conn = data_repair.open_connection(db_path, write=True)
    try:
        result = apply_plan(conn, plan, user_id=user_id)
        # apply_plan 内部已写 ATTACHMENT_URL_BACKFILL 审计；resource 沿用其固定值
        return {
            "applied_rows": int(result.get("updated") or 0),
            "audit_log_id": int(result.get("audit_log_id") or 0),
        }
    finally:
        conn.close()


def build_op(op_cls: type, risk_level: str) -> Any:
    """构造维护 op 契约（中风险：只 UPDATE attachment_url，写前自动备份）。"""
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("planned_updates", "matched", "unmatched", "ambiguous"),
        plan_fn=_db_plan,
        render_fn=public_plan_view,
        apply_fn=_apply,
    )


__all__ = [
    "AUDIT_ACTION",
    "OP_ID",
    "build_op",
    "canonical_plan_hash",
    "public_plan_view",
]


# 自注册：由 maintenance_ops 在契约定义完成后导入本模块（避免循环导入）
from .maintenance_ops import RISK_MEDIUM, MaintenanceOp, register_op  # noqa: E402

register_op(build_op(MaintenanceOp, RISK_MEDIUM))
