# 容器/API/维护—库根归位回滚（从 maintenance.py 拆出，守 G-010）
"""`root_relocation_rollback` 的 admin 路由：dry-run / apply。

只复用 `maintenance_ops` 的 plan_token/单飞锁原语；不改通用 maintenance op 合同。
"""

from __future__ import annotations

from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.monitor import maintenance_ops
from pilotstd.monitor import root_relocation_rollback as root_rollback

from ..auth import require_role
from ..manager import get_manager_dep

router = APIRouter(tags=["maintenance"])


class RootRollbackDryRunRequest(BaseModel):
    """单条（intent_id）或整批（plan_hash）二选一。"""

    intent_id: int = 0
    plan_hash: str = ""


class RootRollbackDryRunResponse(BaseModel):
    """回滚 dry-run 响应：模式/令牌/计数/逐条动作。"""

    mode: str
    plan_hash: str
    plan_token: str
    expires_in_seconds: int
    counts: dict[str, Any] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)
    items_truncated: bool = False


class RootRollbackApplyRequest(BaseModel):
    plan_token: str = Field(min_length=1)
    confirm: bool = False


class RootRollbackApplyResponse(BaseModel):
    """回滚 apply 响应：实际回滚 / 已回滚（幂等）。"""

    plan_hash: str
    applied: int = 0
    already_rolled_back: int = 0


def _http_error(exc: maintenance_ops.MaintenanceError) -> HTTPException:
    # 与 maintenance.py 同形：code/message_key 供前端分支
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message_key": f"maintenance.error.{exc.code}", "detail": exc.detail},
    )


@router.post(
    "/api/maintenance/root-relocation/rollback/dry-run",
    response_model=RootRollbackDryRunResponse,
)
@require_role("admin")
def root_relocation_rollback_dry_run(
    body: RootRollbackDryRunRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """只读列出“将回滚哪些、文件从哪到哪、账怎么改”，签发一次性令牌。"""
    # 单条/整批二选一，避免误回滚整批
    if bool(body.intent_id) == bool(body.plan_hash):
        raise HTTPException(
            status_code=422,
            detail={
                "code": "rollback_target_required",
                "message_key": "maintenance.error.rollback_target_required",
                "detail": "exactly one of intent_id / plan_hash is required",
            },
        )
    plan = root_rollback.build_plan_from_db(
        mgr.db.path, intent_id=int(body.intent_id), plan_hash=body.plan_hash
    )
    view = root_rollback.public_plan_view(plan)
    # 计划没有待回滚项但已回滚过（already_rolled_back 非 0）时不算不存在：仍签发令牌让后续 apply 幂等重放，
    # 只有从未有可回滚项才 404 rollback_none。
    # 这样重复提交/重放已完成的回滚不会误报成找不到计划。
    if not view["items"] and not view["counts"].get("already_rolled_back"):
        raise HTTPException(
            status_code=404,
            detail={"code": "rollback_none", "message_key": "maintenance.error.rollback_none"},
        )
    token = maintenance_ops._issue_token(  # noqa: SLF001 - 复用框架令牌/单飞原语
        root_rollback.ROLLBACK_OP,
        view["plan_hash"],
        {"intent_id": int(body.intent_id), "plan_hash": body.plan_hash},
    )
    return RootRollbackDryRunResponse(
        mode=view["mode"],
        plan_hash=view["plan_hash"],
        plan_token=token,
        expires_in_seconds=maintenance_ops.PLAN_TOKEN_TTL_SECONDS,
        counts=view["counts"],
        items=view["items"],
        items_truncated=view["items_truncated"],
    )


@router.post(
    "/api/maintenance/root-relocation/rollback/apply",
    response_model=RootRollbackApplyResponse,
)
@require_role("admin")
def root_relocation_rollback_apply(
    body: RootRollbackApplyRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """执行单条/整批回滚：文件移回 + 两本账复原 + ROOT_RELOCATION_ROLLBACK 审计。"""
    # confirm 必须显式为 true；令牌/单飞锁防止重复触发
    if not body.confirm:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "confirmation_required",
                "message_key": "maintenance.error.confirmation_required",
                "detail": "confirm=true is required",
            },
        )
    try:
        record = maintenance_ops._peek_token(body.plan_token, root_rollback.OP_ID)  # noqa: SLF001
        lock = maintenance_ops._acquire_op_lock(root_rollback.OP_ID)  # noqa: SLF001
    except maintenance_ops.MaintenanceError as exc:
        raise _http_error(exc) from exc
    try:
        try:
            record = maintenance_ops._pop_token(record)  # noqa: SLF001
        except maintenance_ops.MaintenanceError as exc:
            raise _http_error(exc) from exc
        target = record.counts or {}
        # apply 前重算并比对哈希，数据变了拒绝执行
        plan = root_rollback.build_plan_from_db(
            mgr.db.path,
            intent_id=int(target.get("intent_id", 0) or 0),
            plan_hash=str(target.get("plan_hash", "") or ""),
        )
        # 令牌记录的是用户预览时的 plan_hash；执行前按当前库重建计划并重算哈希，不一致即 PlanStaleError 拒绝，
        # 防止预览后数据漂移仍按旧计划移文件/改账本。
        # 令牌在这里已被弹出（一次性），被拒后需要重新 dry-run 取新令牌。
        if root_rollback.canonical_plan_hash(plan) != record.plan_hash:
            raise _http_error(maintenance_ops.PlanStaleError("rollback plan changed"))
        result = root_rollback.apply_from_db(mgr.db.path, plan, user_id=audit_actor_id())
        return RootRollbackApplyResponse.model_validate(result)
    finally:
        lock.release()
