# 容器/API/维护—`fetch_failures.created_at` 历史修复（GOV-12 / DEP-02，从 maintenance.py 拆出）
"""DEP-02 专用 admin API：显式 `v73_offset` + dry-run 令牌 + 整库备份 + manifest 精确回滚。

为什么不注册为通用 `MaintenanceOp`：通用 DB op 的 dry-run 不接受参数、apply 无法取回参数，
也没有 manifest 回滚端点；本动作需要操作者显式确认 v73 偏移（不猜测），并保留逐行 manifest
回滚。专用路由复用 `maintenance_ops` 的 plan_token / 单飞锁原语，但不改通用框架契约。

端点（全部 admin + 全局 CSRF；POST 写方法）：
- `POST /api/maintenance/fetch-failure-timestamps/dry-run`：只读盘点/计划 + 一次性令牌；
- `POST /api/maintenance/fetch-failure-timestamps/apply`：confirm + token；apply 前整库备份、
  写 manifest、单事务 UPDATE + 域审计；
- `POST /api/maintenance/fetch-failure-timestamps/rollback/dry-run`：校验 manifest 当前值 + 令牌；
- `POST /api/maintenance/fetch-failure-timestamps/rollback/apply`：confirm + token；恢复前安全备份，
  单事务恢复 + 域审计。

边界：只改 `fetch_failures.created_at`；令牌/单飞仅进程内（单 uvicorn 进程）；不接收任意 DB 路径；
错误响应不含凭据/全路径；`v73_offset` 只接受 `±HH:MM`。
"""

from __future__ import annotations

import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.core.task_status import observe_task_run
from pilotstd.monitor import data_repair, maintenance_ops
from pilotstd.monitor import fetch_failure_timestamps as core

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["maintenance"])

OP_ID = "fetch_failure_timestamps"  # 令牌/单飞锁的 sentinel（不注册进 MaintenanceOp 列表）
RES_DRY = "POST /api/maintenance/fetch-failure-timestamps/dry-run"
RES_APPLY = "POST /api/maintenance/fetch-failure-timestamps/apply"
RES_RB_DRY = "POST /api/maintenance/fetch-failure-timestamps/rollback/dry-run"
RES_RB_APPLY = "POST /api/maintenance/fetch-failure-timestamps/rollback/apply"
AUDIT_APPLY_FAILED = "FETCH_FAILURE_TIMESTAMPS_REPAIR_FAILED"
AUDIT_ROLLBACK_FAILED = "FETCH_FAILURE_TIMESTAMPS_ROLLBACK_FAILED"

# 复用框架令牌/单飞原语所需的 op sentinel；不 register_op（不进入通用 ops 列表/卡片）。
_TOKEN_OP = maintenance_ops.MaintenanceOp(
    op_id=OP_ID,
    risk_level=maintenance_ops.RISK_MEDIUM,
    mutates_db=True,
    backup_required=True,
    dry_run_supported=True,
    timeout_seconds=core.DEFAULT_TIMEOUT_SECONDS,
)

_KNOWN_ERROR_KEYS = {
    "op_locked",
    "plan_token_invalid",
    "plan_token_expired",
    "plan_token_mismatch",
    "plan_stale",
    "confirmation_required",
    "backup_failed",
    "backup_unavailable",
    "apply_timeout",
    "apply_failed",
    "dry_run_failed",
    "database_unavailable",
    "plan_conflict",
}


# ── 请求/响应模型 ───────────────────────────────────────────
class FetchFailureDryRunRequest(BaseModel):
    """dry-run 请求：`v73_offset` 可省略；只接受 ±HH:MM（不猜偏移）。"""

    model_config = ConfigDict(extra="forbid")
    v73_offset: str | None = None


class FetchFailureDryRunResponse(BaseModel):
    """dry-run 响应：计划哈希 + 令牌 + 计数/直方图/待核对项（明细截断）。"""

    op_id: str = OP_ID
    mode: str = "repair"
    dry_run: bool = True
    plan_hash: str
    plan_token: str
    expires_in_seconds: int
    v73_offset: str | None = None
    counts: dict[str, Any] = Field(default_factory=dict)
    offset_histogram: dict[str, int] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)
    items_truncated: bool = False
    needs_review: list[dict[str, Any]] = Field(default_factory=list)
    needs_review_truncated: bool = False
    duration_ms: int = 0


class FetchFailureApplyRequest(BaseModel):
    """apply 请求：一次性令牌 + 显式确认。"""

    model_config = ConfigDict(extra="forbid")
    plan_token: str = Field(min_length=1)
    confirm: bool = False


class FetchFailureApplyResponse(BaseModel):
    """apply 响应：before/after 计数、备份与 manifest 文件名、域审计 id。"""

    op_id: str = OP_ID
    mode: str = "repair"
    plan_hash: str
    v73_offset: str | None = None
    before: dict[str, Any] = Field(default_factory=dict)
    after: dict[str, Any] = Field(default_factory=dict)
    applied_rows: int = 0
    already_clean: bool = False
    backup_file: str = ""
    manifest_file: str = ""
    audit_log_id: int = 0
    duration_ms: int = 0


class RollbackDryRunRequest(BaseModel):
    """回滚 dry-run 请求：仅 DB 同目录的 manifest basename。"""

    model_config = ConfigDict(extra="forbid")
    manifest: str = Field(min_length=1)


class RollbackDryRunResponse(BaseModel):
    """回滚 dry-run 响应：校验当前值后的回滚计划/令牌。"""

    op_id: str = OP_ID
    mode: str = "rollback"
    dry_run: bool = True
    plan_hash: str
    plan_token: str
    expires_in_seconds: int
    manifest: str
    counts: dict[str, Any] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)
    items_truncated: bool = False
    duration_ms: int = 0


class RollbackApplyResponse(BaseModel):
    """回滚 apply 响应：恢复行数、安全备份与审计 id。"""

    op_id: str = OP_ID
    mode: str = "rollback"
    plan_hash: str
    manifest: str
    restored_rows: int = 0
    backup_file: str = ""
    audit_log_id: int = 0
    duration_ms: int = 0


# ── 错误/审计/备份辅助 ──────────────────────────────────────
def _err(status_code: int, code: str, detail: str = "") -> HTTPException:
    """统一错误体；仅已知 maintenance.error 键才带 message_key。"""
    payload: dict[str, Any] = {"code": code, "detail": detail or code}
    if code in _KNOWN_ERROR_KEYS:
        payload["message_key"] = f"maintenance.error.{code}"
    return HTTPException(status_code=status_code, detail=payload)


def _http_error(exc: maintenance_ops.MaintenanceError) -> HTTPException:
    return _err(exc.status_code, exc.code, exc.detail)


def _failure_audit(action: str, resource: str, detail: dict[str, Any], user_id: int | None) -> None:
    """失败审计只放元信息；审计写失败不掩盖原始错误。"""
    try:
        write_audit(action=action, resource=resource, detail=detail, user_id=user_id)
    except Exception:  # noqa: BLE001 - 审计失败降级为日志，不覆盖主错误
        logger.exception("fetch_failure_timestamps failure audit write failed")


def _backup_path(db_path: str, label: str) -> str:
    """apply/rollback 的自动备份路径（与应用备份同目录，前缀纳入保留策略）。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    directory = os.path.join(os.path.dirname(db_path), "backups")
    os.makedirs(directory, exist_ok=True)
    return os.path.join(directory, f"pilotstd_maintenance_{label}_{stamp}.bak")


def _run_backup(mgr: Any, db_path: str, label: str) -> str:
    """强制整库备份；失败/空路径一律中止（不降级）。"""
    path = _backup_path(db_path, label)
    try:
        result = mgr.db.backup(path)
    except Exception as exc:  # noqa: BLE001 - 统一映射 backup_failed
        raise maintenance_ops.MaintenanceError("backup_failed", 500, f"{type(exc).__name__}: {exc}") from exc
    # 备份返回空视为失败并中止，避免在无备份时继续写入。
    if not result:
        raise maintenance_ops.MaintenanceError("backup_failed", 500, "database backup failed; apply aborted")
    return str(result)


def _validated_offset(value: str | None) -> str | None:
    try:
        return core.normalize_v73_offset(value)
    except ValueError as exc:
        raise _err(422, "invalid_v73_offset", "v73_offset must be ±HH:MM") from exc


def _manifest_error(exc: Exception) -> HTTPException:
    """把 manifest 读取/校验异常映射为受控错误（不泄露服务器路径）。"""
    if isinstance(exc, FileNotFoundError):
        return _err(404, "manifest_not_found", "manifest not found in database directory")
    text = str(exc)
    if text.startswith("rollback conflict"):
        return _err(409, "rollback_conflict", text[:500])
    return _err(422, "manifest_invalid", text[:500])


# ── dry-run ──────────────────────────────────────────────────
@router.post("/api/maintenance/fetch-failure-timestamps/dry-run", response_model=FetchFailureDryRunResponse)
@require_role("admin")
def dry_run_fetch_failure_timestamps(
    request: Request,
    body: FetchFailureDryRunRequest | None = None,
    mgr=Depends(get_manager_dep),
):
    """只读盘点/计划 + 签发一次性令牌；不写库/备份/manifest/审计。"""
    offset = _validated_offset(body.v73_offset if body else None)
    began = time.monotonic()
    try:
        with observe_task_run(maintenance_ops.TASK_DRY_RUN, trigger="manual", single_flight=False):
            plan = core.build_plan_from_db(mgr.db.path, core.DEFAULT_TIMEOUT_SECONDS, v73_offset=offset)
    except maintenance_ops.MaintenanceError as exc:
        raise _http_error(exc) from exc
    except data_repair.PlanTimeoutError as exc:
        raise _err(500, "dry_run_failed", str(exc)[:300]) from exc
    except Exception as exc:  # noqa: BLE001 - 路由边界统一受控错误
        logger.exception("fetch_failure_timestamps dry-run failed")
        raise _err(500, "dry_run_failed", f"{type(exc).__name__}: {exc}"[:300]) from exc
    view = core.public_plan_view(plan)
    token_counts = {**view["counts"], "mode": "repair", "v73_offset": offset}
    token = maintenance_ops._issue_token(_TOKEN_OP, view["plan_hash"], token_counts)  # noqa: SLF001
    return FetchFailureDryRunResponse(
        plan_hash=view["plan_hash"],
        plan_token=token,
        expires_in_seconds=maintenance_ops.PLAN_TOKEN_TTL_SECONDS,
        v73_offset=offset,
        counts=view["counts"],
        offset_histogram=view["offset_histogram"],
        items=view["items"],
        items_truncated=view["items_truncated"],
        needs_review=view["needs_review"],
        needs_review_truncated=view["needs_review_truncated"],
        duration_ms=int((time.monotonic() - began) * 1000),
    )
# ── apply ────────────────────────────────────────────────────
# 路由只负责校验/取锁；事务内的重算、备份、manifest、apply 与错误审计拆到 helper，避免函数超 G-010。
def _execute_repair_apply(
    mgr: Any,
    record: Any,
    actor: int | None,
    from_ip: str,
    began: float,
) -> FetchFailureApplyResponse:
    """消费令牌并在任务历史内执行修复；失败按受控错误映射并写失败审计。"""
    plan_hash = record.plan_hash
    try:
        record = maintenance_ops._pop_token(record)  # noqa: SLF001 - 令牌一次性消费
        plan_hash = record.plan_hash
        offset = (record.counts or {}).get("v73_offset") or None
        with observe_task_run(maintenance_ops.TASK_APPLY, trigger="manual", single_flight=False):
            plan = core.build_plan_from_db(mgr.db.path, core.DEFAULT_TIMEOUT_SECONDS, v73_offset=offset)
            # apply 前重算：计划哈希必须与 dry-run 令牌一致，否则说明计划漂移（409 plan_stale）。
            view = core.public_plan_view(plan)
            # 哈希不一致必须拒绝，避免按已漂移的计划执行。
            if view["plan_hash"] != record.plan_hash:
                raise maintenance_ops.PlanStaleError("plan changed after dry-run; re-run dry-run before apply")
            if int(view["counts"].get("planned_updates") or 0) == 0:
                return FetchFailureApplyResponse(
                    plan_hash=plan_hash,
                    v73_offset=offset,
                    before=view["counts"],
                    after=view["counts"],
                    applied_rows=0,
                    already_clean=True,
                    duration_ms=int((time.monotonic() - began) * 1000),
                )
            backup_file = _run_backup(mgr, mgr.db.path, "fetch_failure_timestamps")
            manifest_path = core.next_manifest_path(mgr.db.path)
            result = core.apply_plan_from_db(
                mgr.db.path,
                plan,
                core.DEFAULT_TIMEOUT_SECONDS,
                user_id=actor,
                audit_action=core.AUDIT_REPAIR,
                audit_resource=RES_APPLY,
                manifest_path=manifest_path,
            )
            # 应用后重新计划，证明幂等收敛（after.planned_updates 应为 0）。
            after = core.public_plan_view(
                core.build_plan_from_db(mgr.db.path, core.DEFAULT_TIMEOUT_SECONDS, v73_offset=offset)
            )
            return FetchFailureApplyResponse(
                plan_hash=plan_hash,
                v73_offset=offset,
                before=view["counts"],
                after=after["counts"],
                applied_rows=int(result.get("applied_rows") or 0),
                already_clean=False,
                backup_file=backup_file,
                manifest_file=str(result.get("manifest_file") or Path(manifest_path).name),
                audit_log_id=int(result.get("audit_log_id") or 0),
                duration_ms=int((time.monotonic() - began) * 1000),
            )
    except maintenance_ops.MaintenanceError as exc:
        _failure_audit(
            AUDIT_APPLY_FAILED,
            RES_APPLY,
            {"error_code": exc.code, "plan_hash": plan_hash, "from_ip": from_ip},
            actor,
        )
        raise _http_error(exc) from exc
    except Exception as exc:  # noqa: BLE001 - 路由边界统一受控失败并留痕
        logger.exception("fetch_failure_timestamps apply failed")
        code = "apply_failed"
        status = 500
        if isinstance(exc, data_repair.PlanTimeoutError):
            code, status = "apply_timeout", 500
        elif isinstance(exc, data_repair.PlanConflictError):
            code, status = "plan_conflict", 409
        _failure_audit(
            AUDIT_APPLY_FAILED,
            RES_APPLY,
            {"error_code": code, "plan_hash": plan_hash, "from_ip": from_ip},
            actor,
        )
        raise _err(status, code, f"{type(exc).__name__}: {exc}"[:300]) from exc


@router.post("/api/maintenance/fetch-failure-timestamps/apply", response_model=FetchFailureApplyResponse)
@require_role("admin")
def apply_fetch_failure_timestamps(
    body: FetchFailureApplyRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """执行修复：confirm + token；校验模式并持有单飞锁，其余流程交给 helper。"""
    # 必须显式确认；未确认直接拒绝，避免误触发写操作。
    if not body.confirm:
        raise _err(422, "confirmation_required", "confirm=true is required")
    actor = audit_actor_id()
    from_ip = client_ip(request)
    try:
        # 先 peek 校验令牌归属/模式，再取锁；repair 与 rollback 共用同一 OP_ID 锁，避免并发写同一列。
        record = maintenance_ops._peek_token(body.plan_token, OP_ID)  # noqa: SLF001
        # 仅接受 repair 模式令牌，避免把回滚令牌用于修复。
        if (record.counts or {}).get("mode") != "repair":
            raise maintenance_ops.MaintenanceError("plan_token_mismatch", 409, "plan_token belongs to another mode")
        lock = maintenance_ops._acquire_op_lock(OP_ID)  # noqa: SLF001
    except maintenance_ops.MaintenanceError as exc:
        _failure_audit(AUDIT_APPLY_FAILED, RES_APPLY, {"error_code": exc.code, "from_ip": from_ip}, actor)
        raise _http_error(exc) from exc
    try:
        return _execute_repair_apply(mgr, record, actor, from_ip, time.monotonic())
    finally:
        lock.release()  # 无论成功/失败都释放 OP_ID 单飞锁
