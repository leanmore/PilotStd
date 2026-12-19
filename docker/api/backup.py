# 容器//脚本—备份管理接口
import logging
import os
import threading
from datetime import datetime

from fastapi import Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.manager import backup_restore

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["backup"])


# 单个备份文件：名称、大小、创建时间
class BackupItem(BaseModel):
    """单个备份文件信息：文件名、字节大小与创建时间。"""

    id: str
    name: str
    size: int
    size_mb: float
    created_at: str


class BackupListResponse(BaseModel):
    """备份文件列表响应。"""

    items: list[BackupItem]
    count: int


# 手动备份创建结果
class BackupCreateResponse(BaseModel):
    """手动备份创建成功响应。"""

    ok: bool
    message: str


class BackupRestoreCheck(BaseModel):
    """恢复预检的一项检查结果。"""

    name: str
    ok: bool
    detail: str = ""


class BackupRestorePreflightResponse(BaseModel):
    """恢复预检响应（dry-run 在此之上附 plan_token）。"""

    ok: bool
    reason: str = ""
    db_path: str = ""
    backup_name: str = ""
    plan_hash: str = ""
    checks: list[BackupRestoreCheck] = Field(default_factory=list)
    backup: dict = Field(default_factory=dict)
    current: dict = Field(default_factory=dict)
    plan_token: str = ""
    expires_in_seconds: int = 0


class BackupRestoreDryRunRequest(BaseModel):
    """恢复预检请求：只读，选定一个 `backups/` 内的备份文件名。"""

    name: str


class BackupRestoreApplyRequest(BaseModel):
    """恢复执行请求：必须带 dry-run 令牌并显式确认。"""

    name: str
    plan_token: str = Field(min_length=1)
    confirm: bool = False


class BackupRestoreApplyResponse(BaseModel):
    """恢复执行结果（成功时返回安全备份与审计 id）。"""

    ok: bool
    backup_name: str
    safety_backup: str
    schema_version: int
    audit_id: int
    duration_ms: int


def _get_backup_dir(mgr) -> str:
    """返回备份目录：与数据库文件同级，便于整目录搬迁与容量核查。

    不新建独立配置项——备份目录始终随数据库位置派生，避免二者分离导致
    "备份到了另一块盘而运维不知情"。
    """
    db_path = mgr.db.path
    return os.path.join(os.path.dirname(db_path), "backups")


_MANUAL_BACKUP_LOCK = threading.Lock()


def _next_manual_backup_path(backup_dir: str) -> str:
    """Return a unique manual-backup path; append -N on same-second collisions."""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    for index in range(1000):
        suffix = stamp if index == 0 else f"{stamp}-{index}"
        target = os.path.join(backup_dir, f"pilotstd_manual_{suffix}.bak")
        if not os.path.exists(target):
            return target
    raise OSError("cannot find free manual backup name")


# 说明：本模块的写操作端点（create_backup）在 L-01 接线时补入审计。
# 读操作端点（list_backups）不写审计——只读不改变状态，无留痕价值。


@router.get("/api/backup/list", response_model=BackupListResponse)
@require_role("admin")
def list_backups(request: Request, mgr=Depends(get_manager_dep)):
    """获取所有备份列表（**仅管理员**）。

    **授权（收尾 B）**：原实现无 `@require_role`——与 `POST /api/backup/create` 同类越权。
    列表虽不含备份**内容**，但**备份文件的存在性本身是信息**：文件名带时间戳，可据此推断
    系统状态与备份频率（如是否存在攻击前后的快照、运维活跃度）。普通用户无需知道。

    **`request` 参数不可省**：`require_role` 从**函数参数**中查找 `Request`
    （`docker/auth.py` 的 wrapper 遍历 `args`/`kwargs`）以读取 Cookie 中的 JWT。
    若签名中无 `request`，wrapper 取不到请求对象 → `current_role` 回落默认 `"user"`
    → **连 admin 也被拒**（实测：加 `@require_role` 但无 `request` 时 admin 得 403）。
    这与 `create_backup` 当初补 `request` 参数是同一原因。

    本文件两个端点现均为 admin-only（`list` 读 + `create` 写）。
    """
    backup_dir = _get_backup_dir(mgr)
    backups = []
    if os.path.exists(backup_dir):
        for f in sorted(os.listdir(backup_dir), reverse=True):
            if f.endswith(".bak") or f.endswith(".db"):
                path = os.path.join(backup_dir, f)
                stat = os.stat(path)
                backups.append(
                    {
                        "id": f,
                        "name": f,
                        "size": stat.st_size,
                        "size_mb": round(stat.st_size / (1024 * 1024), 2),
                        "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                    }
                )
    return {"items": backups, "count": len(backups)}


@router.post("/api/backup/create", response_model=BackupCreateResponse)
@require_role("admin")
def create_backup(request: Request, mgr=Depends(get_manager_dep)):
    """手动创建数据库备份（**仅管理员**）。

    **授权（本批修复）**：原实现无 `@require_role`——全局 `AuthMiddleware`
    （docker/app.py:288）只保证"已认证"，不保证角色；故**任意登录用户**都能触发出
    含全量数据库内容（用户表/密码哈希/审计日志/通知凭证）的备份文件。属越权。

    全部出口（1 成功 + 2 失败）均写审计——手动备份与定时路径口径不同，
    且失败原因（备份 API 返回假/异常）是运维排查的关键信号。
    """
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    try:
        # Lock spans path choice + write so concurrent same-second calls cannot share a filename.
        with _MANUAL_BACKUP_LOCK:
            result = mgr.db.backup(_next_manual_backup_path(_get_backup_dir(mgr)))
        if result:
            write_audit(
                action="BACKUP_CREATE",
                resource="POST /api/backup/create",
                detail={"from_ip": from_ip, "result": "ok"},
                user_id=actor_id,
            )
            return {"ok": True, "message": "备份创建成功"}
        write_audit(
            action="BACKUP_CREATE_FAILED",
            resource="POST /api/backup/create",
            detail={"from_ip": from_ip, "reason": "backup_api_returned_false"},
            user_id=actor_id,
        )
        return JSONResponse({"ok": False, "message": "备份创建失败"}, status_code=500)
    except Exception as e:
        logger.exception("手动备份失败")
        write_audit(
            action="BACKUP_CREATE_FAILED",
            resource="POST /api/backup/create",
            detail={"from_ip": from_ip, "reason": str(e)},
            user_id=actor_id,
        )
        return JSONResponse({"ok": False, "error": str(e)}, status_code=500)

@router.get("/api/backup/download/{name}")
@require_role("admin")
def download_backup(request: Request, name: str, mgr=Depends(get_manager_dep)):
    """下载备份文件（**仅管理员**）。

    安全边界：`name` 必须是单层文件名（禁止 `..`、`/`、`\\`），且 realpath 必须落在
    `backups/` 目录内，防止路径穿透读取任意文件（2026-11-05 C-4）。
    """
    backup_dir = os.path.realpath(_get_backup_dir(mgr))
    if (
        not name
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or os.path.basename(name) != name
        or not name.lower().endswith((".bak", ".db"))
    ):
        # i18n-allow: 内部日志/参数
        raise HTTPException(400, "非法备份文件名")
    target = os.path.realpath(os.path.join(backup_dir, name))
    if not target.startswith(backup_dir + os.sep) or not os.path.isfile(target):
        # i18n-allow: 内部日志/参数
        raise HTTPException(404, "备份文件不存在")
    return FileResponse(target, filename=name, media_type="application/octet-stream")


# ── P2-24：生产备份恢复（预检 → 备份当前库 → 恢复 → 校验 → 审计；失败回滚旧库）──


@router.post("/api/backup/restore/dry-run", response_model=BackupRestorePreflightResponse)
@require_role("admin")
def restore_dry_run(request: Request, body: BackupRestoreDryRunRequest, mgr=Depends(get_manager_dep)):
    """只读预检并签发一次性恢复令牌（仅管理员，不写库、不移动文件）。"""
    report = backup_restore.preflight(mgr.db.path, body.name)
    token = ""
    if report.get("ok"):
        token = backup_restore.issue_restore_token(report)
    return {
        **report,
        "plan_token": token,
        "expires_in_seconds": backup_restore.PLAN_TOKEN_TTL_SECONDS if token else 0,
    }


@router.post("/api/backup/restore/apply", response_model=BackupRestoreApplyResponse)
@require_role("admin")
def restore_apply(request: Request, body: BackupRestoreApplyRequest, mgr=Depends(get_manager_dep)):
    """执行恢复：令牌校验 → 重跑预检 → 安全备份 → 恢复 → 校验 → 审计 → 失败回滚。

    恢复会覆盖当前库（含审计表）；因此成功审计写在恢复后的库里。预检/令牌类失败
    由本端点写 `BACKUP_RESTORE_FAILED`；恢复/校验/审计失败由 `backup_restore` 模块
    在回滚后写失败与回滚审计（避免重复）。
    """
    if not body.confirm:
        raise HTTPException(422, "confirm must be true")
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    audited_by_module = {
        "backup_failed",
        "restore_temp_failed",
        "restored_invalid",
        "restore_failed",
        "verify_failed",
        "audit_failed",
    }
    try:
        record = backup_restore.consume_restore_token(body.plan_token, body.name)
        report = backup_restore.preflight(mgr.db.path, body.name)
        # plan_token 绑定预检时的备份内容与当前库状态的 plan_hash；执行前重跑预检并比对，不一致（plan_stale）
        # 或预检失败就写审计并 409 拒绝。
        # 令牌已被一次性消费，被拒后需要重新 dry-run 取新令牌，避免按已漂移的计划覆盖当前库。
        if not report.get("ok") or report.get("plan_hash") != record["plan_hash"]:
            code = "preflight_failed" if not report.get("ok") else "plan_stale"
            write_audit(
                action=backup_restore.AUDIT_FAILED,
                resource=backup_restore.AUDIT_RESOURCE,
                detail={
                    "from_ip": from_ip,
                    "backup_file": body.name,
                    "reason": code,
                    "preflight_reason": report.get("reason", ""),
                },
                user_id=actor_id,
            )
            raise HTTPException(
                409,
                {
                    "code": code,
                    "reason": report.get("reason", ""),
                    "checks": report.get("checks", []),
                },
            )
        return backup_restore.restore_backup(
            mgr.db.path,
            body.name,
            audit_db=mgr.db,
            user_id=actor_id,
            preflight_report=report,
            extra_detail={"from_ip": from_ip},
        )
    except backup_restore.RestoreError as exc:
        if exc.code not in audited_by_module:
            write_audit(
                action=backup_restore.AUDIT_FAILED,
                resource=backup_restore.AUDIT_RESOURCE,
                detail={"from_ip": from_ip, "backup_file": body.name, "reason": exc.code, "error": exc.detail},
                user_id=actor_id,
            )
        status = {
            "invalid_backup_name": 400,
            "backup_not_found": 404,
            "plan_token_invalid": 409,
            "plan_token_expired": 409,
            "plan_token_mismatch": 409,
            "preflight_failed": 409,
            "restore_in_progress": 409,
        }.get(exc.code, 500)
        raise HTTPException(status, {"code": exc.code, "detail": exc.detail}) from exc
