"""公告解析修复后的受控重解析 op（2026-12-15，走既有 reparse）。

候选：`announcement_record.std_name` 含废止/作废或日期尾巴的公告（解析器修复后受影响）；
dry-run 只读列出公告数/行数与计划哈希，apply 先逐公告导出旧行并审计，再调用
`reparse_from_source`（其自带 ANNOUNCEMENT_REPARSE 审计/导出契约）。
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from pilotstd.announce._replace_export import (
    EXPORT_ACTION_REPARSE,
    export_records_before_delete,
)

from . import data_repair

logger = logging.getLogger("pilotstd.monitor.announcement_reparse_op")

OP_ID = "announcement_reparse"
AUDIT_ACTION = "ANNOUNCEMENT_REPARSE_OP"
DEFAULT_TIMEOUT_SECONDS = 1800
MAX_PUBLIC_ITEMS = 200

# 候选仅覆盖本批解析修复会改写的名称（废止/作废词或完整日期尾巴），不做全表重解析。
_DIRTY_WHERE = (
    "({alias}.std_name LIKE '%废止%' OR {alias}.std_name LIKE '%作废%' "  # i18n-allow: SQL 内部匹配字面量
    "OR {alias}.std_name GLOB '*[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*')"  # i18n-allow: SQL 内部匹配字面量
)


def _dirty_where(alias: str = "r") -> str:
    """dirty 判据只覆盖本批解析器会改写的行：空缺 expiry 或日期/废止尾巴在名称里。"""
    return _DIRTY_WHERE.format(alias=alias)


def _plan_query(conn: Any) -> list[dict[str, Any]]:
    """只读计划：按公告聚合受影响的记录行。"""
    where = _dirty_where()
    # 先扫 announcement_record 产出小结果集，再 join announcements；避免按公告反扫大表。
    rows = conn.execute(
        "WITH dirty AS ("
        "SELECT r.source_site AS source_site, TRIM(r.announce_no) AS announce_no, COUNT(*) AS affected_rows "
        f"FROM announcement_record r WHERE {where} "
        "GROUP BY r.source_site, TRIM(r.announce_no)"
        ") "
        "SELECT a.id, a.announce_no, a.source_site, a.attachment_url, a.title, "
        "a.parse_status, d.affected_rows "
        "FROM announcements a JOIN dirty d "
        "ON d.source_site=a.source_site AND d.announce_no=TRIM(a.announce_no) "
        "ORDER BY a.id"
    ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "announce_no": str(row["announce_no"] or ""),
            "source_site": str(row["source_site"] or ""),
            "attachment_url": str(row["attachment_url"] or ""),
            "title": str(row["title"] or ""),
            "parse_status": str(row["parse_status"] or ""),
            "rows": int(row["affected_rows"] or 0),
        }
        for row in rows
    ]


def _db_plan(db_path: str, timeout_seconds: int) -> dict[str, Any]:
    """dry-run 计划：只读查询，不发网络请求、不修改数据库。"""
    # 只读连接 + deadline 看门狗；dry-run 不触发任何 reparse/导出。
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        items = _plan_query(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()
    return {"items": items}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希绑定公告与受影响行数；任何候选变化都会让 apply 令牌 stale。"""
    payload = [
        {k: item.get(k) for k in ("id", "announce_no", "source_site", "rows")}
        for item in plan.get("items", [])
    ]
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """API 公开视图：公告/受影响行数 + 截断明细。"""
    items = list(plan.get("items", []))
    counts = {
        "announcements": len(items),
        "rows": sum(int(item.get("rows") or 0) for item in items),
        "planned_updates": len(items),
    }
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": counts,
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
    }


def _build_manager(db_path: str) -> Any:
    """为 op 构造绑定目标库的 manager（生产 db_path 即本地配置库路径）。"""
    # 不使用全局 manager 单例，避免测试/多库调用时写错库；配置仍按应用默认目录加载。
    from pilotstd.core.config import ConfigManager
    from pilotstd.core.db import Database
    from pilotstd.manager import StandardManager

    return StandardManager(config=ConfigManager(), db=Database(db_path))


def _apply(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    user_id: int | None = None,
    audit_resource: str = "",
) -> dict[str, Any]:
    """逐公告导出旧行/审计后调用 reparse；任一导出失败即中止该条前的写动作。"""
    # 逐公告串行处理：先导出审计，再 reparse；不在线程池里并行，便于失败定位与审计对齐。
    del timeout_seconds, audit_resource
    items = list(plan.get("items", []))
    manager = _build_manager(db_path)
    crawler = manager._announce_svc.crawler
    written = 0
    applied = 0
    try:
        for item in items:
            announce_no = str(item.get("announce_no") or "")
            source_site = str(item.get("source_site") or "")
            # 即使 reparse 是原地 upsert，也在替换前保存旧行快照；导出失败则不重解析该公告
            export_records_before_delete(
                manager.db,
                where_sql="source_site=? AND TRIM(announce_no)=?",
                params=(source_site, announce_no),
                action=EXPORT_ACTION_REPARSE,
                announce_no=announce_no,
                source_site=source_site,
                reason="announcement_reparse_impact",
                extra={"op_id": OP_ID, "user_id": user_id},
            )
            result = crawler.reparse_from_source(announce_no, source_site)
            applied += 1
            written += int(result.get("records") or 0)
    finally:
        close = getattr(manager.db, "close_all", None)
        if callable(close):
            close()
    return {"applied_rows": written, "applied_announcements": applied, "audit_log_id": 0}


def build_op(op_cls: type, risk_level: str) -> Any:
    """构造维护 op（中风险：网络重解析 + 原地更新；写前自动备份）。"""
    # mutates_db=True 走框架备份/单飞/包络审计；reparse 域审计由 crawler 内既有契约产生。
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("announcements", "rows", "planned_updates"),
        plan_fn=_db_plan,
        render_fn=public_plan_view,
        apply_fn=_apply,
    )


__all__ = [
    "AUDIT_ACTION",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_PUBLIC_ITEMS",
    "OP_ID",
    "build_op",
    "canonical_plan_hash",
    "public_plan_view",
]


# 自注册：由 maintenance_ops 在契约定义完成后导入本模块（避免循环导入）
from .maintenance_ops import RISK_MEDIUM, MaintenanceOp, register_op  # noqa: E402

register_op(build_op(MaintenanceOp, RISK_MEDIUM))
