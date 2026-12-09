# 模块：Docker API—归档管道 v2 单次触发入口（admin）
"""每日五数 / 外部写入送回 / 缺件软删的单次触发；默认 dry-run，显式 apply 才写。

只做动作编排，判定复用 `data_reconcile_ops`；不新增“忽略告警”开关。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.audit import write_audit
from pilotstd.monitor.data_reconcile import load_config
from pilotstd.monitor.data_reconcile_ops import (
    collect_missing_registrations,
    mark_confirmed_missing,
    run_daily_report,
    send_external_orphans,
)
from pilotstd.monitor.reconcile_checks import collect_orphans

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["monitor-reconcile"])


# 动作请求体：默认 dry-run，避免误触发写动作。
class ReconcileActionRequest(BaseModel):
    """单次动作请求：默认 dry-run；apply=true 才写。"""

    apply: bool = False


# 每日五数（report 可 dry-run；apply 才执行送回/软删/清理）。
@router.post("/api/monitor/reconcile/daily/run", response_model=dict[str, Any])
@require_role("admin")
def post_reconcile_daily(request: Request, body: ReconcileActionRequest | None = None, mgr=Depends(get_manager_dep)):
    """五数报告（可选执行外部送回/缺件软删/清理）。"""
    apply = bool(body.apply) if body else False
    report = run_daily_report(db=mgr.db, cfg=mgr.cfg, apply=apply)
    if apply:
        write_audit(
            action="RECONCILE_DAILY_RUN",
            resource="POST /api/monitor/reconcile/daily/run",
            detail={"counts": report.get("counts", {}), "external": report.get("external", {})},
        )
    return report


# 外部写入送回：先列库根候选，显式 apply 才移动。
@router.post("/api/monitor/reconcile/external/run", response_model=dict[str, Any])
@require_role("admin")
def post_reconcile_external(request: Request, body: ReconcileActionRequest | None = None, mgr=Depends(get_manager_dep)):
    """外部写入送回：dry-run 只列候选，apply 才移入 `inbox/_external`。"""
    settings = load_config(mgr.cfg)
    orphans = collect_orphans(mgr.db, settings)[1]
    candidates = [item for item in orphans if item.get("at_root")]
    apply = bool(body.apply) if body else False
    if not apply:
        return {"apply": False, "candidates": candidates, "count": len(candidates)}
    inbox = str(settings.get("inbox_root") or "")
    result = send_external_orphans(mgr.db, candidates, inbox)
    write_audit(
        action="RECONCILE_EXTERNAL_RUN",
        resource="POST /api/monitor/reconcile/external/run",
        detail={"count": len(candidates), **result},
    )
    return {"apply": True, "candidates": candidates, "result": result}


# 缺件软删：先列缺件登记，显式 apply 才标 missing。
@router.post("/api/monitor/reconcile/missing/run", response_model=dict[str, Any])
@require_role("admin")
def post_reconcile_missing(request: Request, body: ReconcileActionRequest | None = None, mgr=Depends(get_manager_dep)):
    """缺件软删：dry-run 只列候选，apply 才标 missing（不删行/不删文件）。"""
    entries = collect_missing_registrations(mgr.db)
    apply = bool(body.apply) if body else False
    if not apply:
        return {"apply": False, "candidates": entries, "count": len(entries)}
    result = mark_confirmed_missing(mgr.db, entries)
    write_audit(
        action="RECONCILE_MISSING_RUN",
        resource="POST /api/monitor/reconcile/missing/run",
        detail={"count": len(entries), **result},
    )
    return {"apply": True, "candidates": entries, "result": result}
