# 模块：容器/接口—备份可恢复性演练 + 受控维护操作（管理员）
"""维护类管理接口（**仅管理员**）。

备份可恢复性演练：

- `GET  /api/maintenance/backup-drill/report`：读取最近一次演练报告（只读，无副作用）；
- `POST /api/maintenance/backup-drill/run`：手动触发一次演练（写操作，G-051 admin + 审计）。

受控维护操作（v0.236.0，框架见 `pilotstd/monitor/maintenance_ops.py`）：

- `GET  /api/maintenance/ops`：列出注册的操作契约（op_id / 风险 / 是否写库 / 是否需备份）；
- `POST /api/maintenance/ops/{op_id}/dry-run`：生成计划并签发 `plan_token`（只读，不写库）；
- `POST /api/maintenance/ops/{op_id}/apply`：携带 `plan_token` + `confirm=true` 执行
  （写操作：admin + CSRF + 干跑令牌 + 单飞锁 + apply 前自动备份 + 审计 + 任务执行历史）。

演练本身只在临时目录恢复备份并校验，**不打开、不修改生产数据库**；详见
`pilotstd/manager/backup_drill.py` 的模块说明。维护操作的安全包络与错误码语义见
`docs/architecture/modules/maintenance.md`。
"""

import logging
import os
from datetime import datetime
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field, ValidationError

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.core.task_status import mark_task_failed, try_observe_task_run
from pilotstd.manager.backup_drill import default_report_path, read_last_report, run_backup_drill
from pilotstd.monitor import maintenance_ops

from ..auth import require_role
from ..manager import get_manager_dep
from ._maintenance_fetch_failure import router as fetch_failure_router
from ._maintenance_fetch_failure_rollback import router as fetch_failure_rollback_router
from ._maintenance_rollback import router as rollback_router
from .archive_pdf_backfill import router as archive_pdf_backfill_router

logger = logging.getLogger(__name__)
router = APIRouter(tags=["maintenance"])
router.include_router(fetch_failure_router)
router.include_router(fetch_failure_rollback_router)
router.include_router(rollback_router)
router.include_router(archive_pdf_backfill_router)


def resolve_notification_mgr(mgr: Any) -> Any:
    """解析管理器门面上真实的通知管理器（手动维护操作唯一取用入口）。

    生产门面 `StandardManager` 通过 `BaseFacade._CORE_PROXY_WHITELIST` 暴露
    `notification_mgr`，而该代理依赖门面的 `__getattr__` 白名单：一旦门面重构，
    或调用方拿到的是只暴露 `_core` 的适配层/测试替身，`getattr(mgr, "notification_mgr",
    None)` 会**静默**得到 None，`run_backup_drill` 的 `_send_notification` 随即直接
    return ⇒ 手动演练结果不落任何通知行、级别无法验收（"校验未通过应为 error"失去证据）。

    取用顺序固定为：公开属性 → `_core.notification_mgr` → None。收敛到本函数，
    避免每个手动端点各写一份（`pilotstd/manager/organize/persist_ops.py` 已有同款
    `core` 兜底先例）。
    """
    if mgr is None:
        return None
    notification_mgr = getattr(mgr, "notification_mgr", None)
    if notification_mgr is not None:
        return notification_mgr
    core = getattr(mgr, "_core", None)
    return getattr(core, "notification_mgr", None) if core is not None else None


# 响应模型：单条校验项 / 关键表抽样 / 完整报告 / 读取包装


class BackupDrillCheck(BaseModel):
    """单条校验项结果（名称 / 是否通过 / 失败细节）。"""

    name: str
    ok: bool
    detail: str = ""


class BackupDrillSample(BaseModel):
    """关键表抽样结果：抽样行数与关键字段为空的行数。"""

    table: str
    sampled: int = 0
    invalid: int = 0


class BackupDrillReport(BaseModel):
    """一次备份可恢复性演练的完整报告。"""

    schema_version: int = 1
    ok: bool
    reason: str
    reason_detail: str = ""
    trigger: str = ""
    started_at: str = ""
    finished_at: str = ""
    elapsed_ms: int = 0
    backup_file: str = ""
    backup_size_bytes: int = 0
    backup_created_at: str = ""
    integrity_check: str = ""
    table_count: int = 0
    key_row_counts: dict[str, int] = Field(default_factory=dict)
    samples: list[BackupDrillSample] = Field(default_factory=list)
    checks: list[BackupDrillCheck] = Field(default_factory=list)


class BackupDrillReportResponse(BaseModel):
    """最近一次演练报告的读取响应（未跑过时 `found=false`）。"""

    found: bool
    report_path: str
    report: BackupDrillReport | None = None


# 落盘 JSON → 响应模型；历史或损坏报告按"未找到"处理，不让读取端点 500


def _parse_report(report: dict | None) -> BackupDrillReport | None:
    """把落盘 JSON 校验为响应模型；历史/损坏报告返回 None 并留 warning。"""
    if not report:
        return None
    try:
        parsed: BackupDrillReport = BackupDrillReport.model_validate(report)
    except ValidationError as e:
        logger.warning("backup drill report schema mismatch: %s", e)
        return None
    return parsed


# 读端点：仅管理员，只读不写审计（与 /api/backup/list 同口径）
@router.get("/api/maintenance/backup-drill/report", response_model=BackupDrillReportResponse)
@require_role("admin")
def get_backup_drill_report(request: Request, mgr=Depends(get_manager_dep)):
    """读取最近一次备份可恢复性演练报告（**仅管理员**，只读无副作用）。

    没有演练过时返回 `found=false` 与报告路径，便于前端提示"尚未执行"。
    """
    report_path = default_report_path(mgr.db.path)
    report = _parse_report(read_last_report(report_path))
    return {"found": report is not None, "report_path": report_path, "report": report}


# 写端点：必须显式 admin（G-051）+ 审计留痕（G-043）
@router.post("/api/maintenance/backup-drill/run", response_model=BackupDrillReport)
@require_role("admin")
def run_backup_drill_now(request: Request, mgr=Depends(get_manager_dep)):
    """手动触发一次备份可恢复性演练（**仅管理员**，写操作 → 审计留痕）。

    演练是只读生产数据的重活（恢复 + `PRAGMA integrity_check`），由线程池执行，
    结果同时落盘到 `default_report_path()` 并写入审计 `BACKUP_DRILL_RUN`。

    通知管理器经 `resolve_notification_mgr()` 解析（公开属性 → `_core`）：手动触发与
    定时触发必须走同一条通知链（`auto_backup` 事件的 `mode=drill` 分支），
    否则"演练失败应产 error 行"无法验收。其余手动维护端点的通知语义见
    `docs/architecture/modules/maintenance.md`「手动维护操作通知链路」。
    """
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    db_path = mgr.db.path
    notification_mgr = resolve_notification_mgr(mgr)

    def _run_drill() -> dict[str, Any]:
        """演练本体：结果落盘 + 失败标记（任务历史由 try_observe_task_run 统一包裹）。"""
        report = run_backup_drill(
            db_path,
            notification_mgr=notification_mgr,
            report_path=default_report_path(db_path),
            trigger="manual",
        )
        if not report.get("ok"):
            # 演练返回失败（未抛异常）时落库 `error`，而不是伪装成成功
            mark_task_failed(str(report.get("reason") or "backup drill failed"))
        return report

    report: dict[str, Any] = {}
    try:
        # 手动触发同样进入任务执行历史（`trigger=manual`），失败也要留痕；
        # 2026-12-06：与 cron 的 `backup_drill` 共用进程级单飞锁，cron 正在跑时本轮跳过落
        # skipped=locked 历史（不并发恢复备份），端点返回 409。
        ran, report = try_observe_task_run("backup_drill", _run_drill, trigger="manual")
    except Exception as e:
        logger.exception("备份演练手动触发失败")  # i18n-allow: 内部运维日志
        write_audit(
            action="BACKUP_DRILL_RUN_FAILED",
            resource="POST /api/maintenance/backup-drill/run",
            detail={"from_ip": from_ip, "reason": str(e)},
            user_id=actor_id,
        )
        raise HTTPException(500, "备份演练执行失败") from e  # i18n-allow: 内部错误详情
    if not ran:
        raise HTTPException(409, "备份演练已在进行中，本次跳过")  # i18n-allow: 内部错误详情
    # 成功也留痕：手动重活需可追溯谁在何时触发、结论如何
    write_audit(
        action="BACKUP_DRILL_RUN",
        resource="POST /api/maintenance/backup-drill/run",
        detail={"from_ip": from_ip, "ok": bool(report.get("ok")), "reason": report.get("reason", "")},
        user_id=actor_id,
    )
    return BackupDrillReport.model_validate(report)


# ══════════════════════════════════════════════════════════════
# 受控维护操作（契约注册表 + 干跑计划令牌 + apply 自动备份/审计）
# ══════════════════════════════════════════════════════════════


class MaintenanceOpItem(BaseModel):
    """一个维护操作契约的公开字段（OP 列表项）。"""

    op_id: str
    risk_level: str
    mutates_db: bool
    backup_required: bool
    dry_run_supported: bool
    timeout_seconds: int
    categories: list[str] = Field(default_factory=list)


class MaintenanceOpsResponse(BaseModel):
    """`GET /api/maintenance/ops` 的响应。"""

    ops: list[MaintenanceOpItem] = Field(default_factory=list)


class MaintenancePlanUpdate(BaseModel):
    """计划中的一条 UPDATE（before/after 值可作回滚依据）。"""

    table: str
    row_id: int
    column: str
    old: Any = None
    new: Any = None


class MaintenancePlanItem(BaseModel):
    """一条修复计划项（类别 + 原因 + 该行的 UPDATE 列表）。"""

    category: str = ""
    reason: str = ""
    updates: list[MaintenancePlanUpdate] = Field(default_factory=list)


class MaintenanceDryRunResponse(BaseModel):
    """`POST /api/maintenance/ops/{op_id}/dry-run` 的响应（含一次性 plan_token）。

    文件型 op（`mutates_db=false`，如能力书回写）额外返回站点级 diff；DB op 这些字段保持默认。
    """

    op_id: str
    dry_run: bool = True
    plan_hash: str
    plan_token: str
    expires_in_seconds: int
    counts: dict[str, Any] = Field(default_factory=dict)
    items: list[MaintenancePlanItem] = Field(default_factory=list)
    items_truncated: bool = False
    unresolved: list[dict[str, Any]] = Field(default_factory=list)
    unresolved_truncated: bool = False
    observed: dict[str, Any] = Field(default_factory=dict)
    duration_ms: int = 0
    # 文件型 op 专用（能力书回写）：站点/字段 before-after、不稳定站点、缺失站点明细
    sites_changed: int = 0
    sites_unchanged: int = 0
    unstable: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)
    rounds: list[str] = Field(default_factory=list)
    diff: list[dict[str, Any]] = Field(default_factory=list)
    diff_truncated: bool = False


class MaintenanceDryRunRequest(BaseModel):
    """dry-run 可选请求体：文件型 op 用它传 `rounds`（DB op 忽略；缺省保持旧行为）。"""

    rounds: list[str] = Field(default_factory=list)


class MaintenanceApplyRequest(BaseModel):
    """apply 请求体：必须带 dry-run 返回的令牌，且显式确认。"""

    plan_token: str = Field(min_length=1)
    confirm: bool = False


class MaintenanceApplyResponse(BaseModel):
    """`POST /api/maintenance/ops/{op_id}/apply` 的响应（before/after 计数）。

    文件型 op 额外返回 `applied`/`backup_path`/`audit_id`/`reloaded`（框架 DB op 保持默认）。
    """

    op_id: str
    plan_hash: str
    before: dict[str, Any] = Field(default_factory=dict)
    after: dict[str, Any] = Field(default_factory=dict)
    applied_rows: int = 0
    already_clean: bool = False
    audit_log_id: int = 0
    # 一个维护操作可能写多条域审计（repair_233 的 pending/favorite 两组）；单数字段保留兼容
    audit_ids: list[int] = Field(default_factory=list)
    backup_file: str = ""
    duration_ms: int = 0
    # 文件型 op 专用（能力书回写）：是否落盘 / 文件备份路径 / op 域审计 id / 热加载结果
    applied: bool = False
    backup_path: str = ""
    audit_id: int = 0
    reloaded: bool = False


def _http_error(exc: maintenance_ops.MaintenanceError) -> HTTPException:
    """把框架受控错误映射为 HTTP（detail 带 code/message_key 供前端分支与三语提示）。"""
    return HTTPException(
        status_code=exc.status_code,
        detail={
            "code": exc.code,
            "message_key": f"maintenance.error.{exc.code}",
            "detail": exc.detail,
        },
    )


def _maintenance_backup_path(db_path: str, op_id: str) -> str:
    """apply 前自动备份的目标路径：与应用备份同目录（`<data>/backups`），文件名带 op。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(os.path.dirname(db_path), "backups", f"pilotstd_maintenance_{op_id}_{stamp}.bak")


# 读端点：仅管理员，只读不写审计（与 backup-drill/report 同口径）
@router.get("/api/maintenance/ops", response_model=MaintenanceOpsResponse)
@require_role("admin")
def list_maintenance_ops(request: Request):
    """列出全部维护操作契约（**仅管理员**，只读无副作用）。"""
    return MaintenanceOpsResponse(ops=[MaintenanceOpItem(**item) for item in maintenance_ops.list_op_views()])


# dry-run：只读计划 + 签发令牌；不写库，故不写审计（任务执行历史由框架记录）
@router.post("/api/maintenance/ops/{op_id}/dry-run", response_model=MaintenanceDryRunResponse)
@require_role("admin")
def dry_run_maintenance_op(
    op_id: str,
    request: Request,
    body: MaintenanceDryRunRequest | None = None,
    mgr=Depends(get_manager_dep),
):
    """生成维护操作计划并签发一次性 `plan_token`（**仅管理员**，只读）。

    文件型 op（`mutates_db=false`）走 op 自己的只读 dry-run：必须带 `{"rounds":[id1,id2]}`，
    返回站点/字段 diff；DB op 保持既有框架路径（忽略可选请求体）。
    """
    try:
        op = maintenance_ops.get_op(op_id)
        if op.mutates_db:
            payload = maintenance_ops.dry_run(op_id, mgr.db.path)
        else:
            from pilotstd.monitor import capability_book_apply

            if op_id != capability_book_apply.OP_ID:
                raise maintenance_ops.MaintenanceError(
                    "dry_run_unsupported", 422, f"file op dry-run not wired: {op_id}"
                )
            payload = capability_book_apply.dry_run_op(list(body.rounds) if body else [])
    except maintenance_ops.MaintenanceError as exc:
        raise _http_error(exc) from exc
    return MaintenanceDryRunResponse.model_validate(payload)


# apply：写端点 → admin（G-051）+ CSRF（中间件）+ 令牌 + 单飞锁 + 自动备份 + 审计（G-043）
@router.post("/api/maintenance/ops/{op_id}/apply", response_model=MaintenanceApplyResponse)
@require_role("admin")
def apply_maintenance_op(
    op_id: str,
    body: MaintenanceApplyRequest,
    request: Request,
    mgr=Depends(get_manager_dep),
):
    """执行维护操作（**仅管理员**，写操作 → 审计 + 任务执行历史留痕）。

    必须携带 `dry-run` 返回的 `plan_token`；`confirm` 不为 true 时 422 拒绝。
    令牌过期/已用/计划漂移/单飞锁冲突 → 409；未知 op → 404。
    文件型 op（`mutates_db=false`）走 op 内 apply：文件备份 + 原子写 + 热加载 + 失败回滚。
    """
    if not body.confirm:
        raise HTTPException(
            status_code=422,
            detail={
                "code": "confirmation_required",
                "message_key": "maintenance.error.confirmation_required",
                "detail": "confirm=true is required",
            },
        )
    actor_id = audit_actor_id()
    db_path = mgr.db.path
    try:
        op = maintenance_ops.get_op(op_id)
        if op.mutates_db:
            payload = maintenance_ops.apply(
                op_id,
                body.plan_token,
                db_path,
                backup_fn=lambda: mgr.db.backup(_maintenance_backup_path(db_path, op_id)),
                user_id=actor_id,
                audit_resource=f"POST /api/maintenance/ops/{op_id}/apply",
                audit_extra={"from_ip": client_ip(request)},
            )
        else:
            from pilotstd.monitor import capability_book_apply

            if op_id != capability_book_apply.OP_ID:
                raise maintenance_ops.MaintenanceError("apply_not_supported", 422, f"file op apply not wired: {op_id}")
            payload = capability_book_apply.apply_op(
                body.plan_token,
                user_id=actor_id,
                from_ip=client_ip(request),
            )
    except maintenance_ops.MaintenanceError as exc:
        raise _http_error(exc) from exc
    return MaintenanceApplyResponse.model_validate(payload)
