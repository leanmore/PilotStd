# 容器/API/维护—`fetch_failures.created_at` 修复的 manifest 回滚端点（DEP-02，从 _maintenance_fetch_failure.py 拆出）
"""回滚 dry-run/apply：复用修复路由的令牌/单飞/备份/审计辅助；manifest 只接受同目录 basename。"""

from __future__ import annotations

import logging
import time

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.core.task_status import observe_task_run
from pilotstd.monitor import fetch_failure_timestamps as core
from pilotstd.monitor import fetch_failure_timestamps_rollback as rb
from pilotstd.monitor import maintenance_ops

from ..auth import require_role
from ..manager import get_manager_dep
from ._maintenance_fetch_failure import (
    _TOKEN_OP,
    AUDIT_ROLLBACK_FAILED,
    OP_ID,
    RES_RB_APPLY,
    FetchFailureApplyRequest,
    RollbackApplyResponse,
    RollbackDryRunRequest,
    RollbackDryRunResponse,
    _err,
    _failure_audit,
    _http_error,
    _manifest_error,
    _run_backup,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["maintenance"])
# 回滚路由只做参数/令牌/单飞/审计；文件校验与事务在 fetch_failure_timestamps_rollback 核心，避免两套语义。


# ── rollback dry-run ─────────────────────────────────────────
@router.post(
    "/api/maintenance/fetch-failure-timestamps/rollback/dry-run",
    response_model=RollbackDryRunResponse,
)
@require_role("admin")
def rollback_dry_run_fetch_failure_timestamps(
    body: RollbackDryRunRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """只读校验 manifest 当前值并签发回滚令牌；当前值任一不符 → 409，不写库。"""
    began = time.monotonic()
    try:
        with observe_task_run(maintenance_ops.TASK_DRY_RUN, trigger="manual", single_flight=False):
            # 只读校验 manifest 当前值；冲突时核心抛 ValueError，由 _manifest_error 映射 409。
            plan = rb.rollback_plan_from_db(mgr.db.path, body.manifest, core.DEFAULT_TIMEOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - 按类型映射受控错误
        raise _manifest_error(exc) from exc
    # 空清单必须拒绝，避免签发无意义回滚令牌。
    if not plan.get("rows"):
        raise _err(422, "manifest_invalid", "manifest has no rows to restore")
    name = str(plan["manifest_file"])
    # 回滚计划内部把 old/new 交换用于 UPDATE；对外仍展示 manifest 的原始 old→new 方向。
    original = [{"id": r["id"], "old": r["new"], "new": r["old"]} for r in plan["rows"]]
    counts = {"rows_to_restore": len(plan["rows"]), "manifest": name, "planned_updates": len(plan["rows"])}
    token = maintenance_ops._issue_token(  # noqa: SLF001
        _TOKEN_OP,
        plan["plan_hash"],
        {"mode": "rollback", "manifest": name, "plan_hash": plan["plan_hash"]},
    )
    return RollbackDryRunResponse(
        plan_hash=plan["plan_hash"],
        plan_token=token,
        expires_in_seconds=maintenance_ops.PLAN_TOKEN_TTL_SECONDS,
        manifest=name,
        counts=counts,
        items=original[: core.MAX_PUBLIC_ITEMS],
        items_truncated=len(original) > core.MAX_PUBLIC_ITEMS,
        duration_ms=int((time.monotonic() - began) * 1000),
    )


# ── rollback apply ───────────────────────────────────────────
@router.post(
    "/api/maintenance/fetch-failure-timestamps/rollback/apply",
    response_model=RollbackApplyResponse,
)
@require_role("admin")
def rollback_apply_fetch_failure_timestamps(
    body: FetchFailureApplyRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """执行回滚：confirm + token；恢复前安全备份 → 校验当前值 → 单事务恢复 + 域审计。"""
    # 必须显式确认；未确认直接拒绝，避免误触发回滚。
    if not body.confirm:
        raise _err(422, "confirmation_required", "confirm=true is required")
    actor = audit_actor_id()
    from_ip = client_ip(request)
    try:
        record = maintenance_ops._peek_token(body.plan_token, OP_ID)  # noqa: SLF001
        # 仅接受 rollback 模式令牌，避免把修复令牌用于回滚。
        if (record.counts or {}).get("mode") != "rollback":
            raise maintenance_ops.MaintenanceError("plan_token_mismatch", 409, "plan_token belongs to another mode")
        lock = maintenance_ops._acquire_op_lock(OP_ID)  # noqa: SLF001
    except maintenance_ops.MaintenanceError as exc:
        _failure_audit(AUDIT_ROLLBACK_FAILED, RES_RB_APPLY, {"error_code": exc.code, "from_ip": from_ip}, actor)
        raise _http_error(exc) from exc
    began = time.monotonic()
    manifest = str((record.counts or {}).get("manifest") or "")
    plan_hash = record.plan_hash
    try:
        try:
            record = maintenance_ops._pop_token(record)  # noqa: SLF001
            manifest = str((record.counts or {}).get("manifest") or "")
            plan_hash = record.plan_hash
            with observe_task_run(maintenance_ops.TASK_APPLY, trigger="manual", single_flight=False):
                try:
                    # 事务外先按当前库重算回滚计划并比对令牌哈希；恢复前还会在事务内再校验一次旧值。
                    plan = rb.rollback_plan_from_db(mgr.db.path, manifest, core.DEFAULT_TIMEOUT_SECONDS)
                except Exception as exc:  # noqa: BLE001 - manifest/当前值冲突
                    raise _manifest_error(exc) from exc
                # 重算后的回滚计划哈希必须等于令牌；否则拒绝，避免 manifest 在预览后被改动。
                if plan["plan_hash"] != record.plan_hash:
                    raise maintenance_ops.PlanStaleError("rollback plan changed; re-run rollback dry-run")
                backup_file = _run_backup(mgr, mgr.db.path, "fetch_failure_timestamps_rollback")
                result = rb.apply_rollback_from_db(
                    mgr.db.path,
                    plan,
                    core.DEFAULT_TIMEOUT_SECONDS,
                    user_id=actor,
                    audit_resource=RES_RB_APPLY,
                )
                return RollbackApplyResponse(
                    plan_hash=plan_hash,
                    manifest=manifest,
                    restored_rows=int(result.get("restored_rows") or 0),
                    backup_file=backup_file,
                    audit_log_id=int(result.get("audit_log_id") or 0),
                    duration_ms=int((time.monotonic() - began) * 1000),
                )
        except HTTPException as exc:
            error_code = str((exc.detail or {}).get("code") if isinstance(exc.detail, dict) else exc.status_code)
            _failure_audit(
                AUDIT_ROLLBACK_FAILED,
                RES_RB_APPLY,
                {"error_code": error_code, "manifest": manifest, "from_ip": from_ip},
                actor,
            )
            raise
        except maintenance_ops.MaintenanceError as exc:
            _failure_audit(
                AUDIT_ROLLBACK_FAILED,
                RES_RB_APPLY,
                {"error_code": exc.code, "manifest": manifest, "from_ip": from_ip},
                actor,
            )
            raise _http_error(exc) from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("fetch_failure_timestamps rollback failed")
            _failure_audit(
                AUDIT_ROLLBACK_FAILED,
                RES_RB_APPLY,
                {"error_code": "apply_failed", "manifest": manifest, "from_ip": from_ip},
                actor,
            )
            raise _err(500, "apply_failed", f"{type(exc).__name__}: {exc}"[:300]) from exc
    finally:
        lock.release()
