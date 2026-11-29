# 模块：容器/接口—备份可恢复性演练（管理员只读报告 + 手动触发）
"""备份可恢复性演练的管理接口（**仅管理员**）。

- `GET  /api/maintenance/backup-drill/report`：读取最近一次演练报告（只读，无副作用）；
- `POST /api/maintenance/backup-drill/run`：手动触发一次演练（写操作，G-051 admin + 审计）。

演练本身只在临时目录恢复备份并校验，**不打开、不修改生产数据库**；详见
`pilotstd/manager/backup_drill.py` 的模块说明。
"""

import logging

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field, ValidationError

from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip
from pilotstd.core.task_status import mark_task_failed, observe_task_run
from pilotstd.manager.backup_drill import default_report_path, read_last_report, run_backup_drill

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["maintenance"])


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
    """
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    db_path = mgr.db.path
    try:
        # 手动触发同样进入任务执行历史（`trigger=manual`），失败也要留痕
        with observe_task_run("backup_drill", trigger="manual"):
            report = run_backup_drill(
                db_path,
                notification_mgr=getattr(mgr, "notification_mgr", None),
                report_path=default_report_path(db_path),
                trigger="manual",
            )
            if not report.get("ok"):
                # 演练返回失败（未抛异常）时落库 `error`，而不是伪装成成功
                mark_task_failed(str(report.get("reason") or "backup drill failed"))
    except Exception as e:
        logger.exception("备份演练手动触发失败")  # i18n-allow: 内部运维日志
        write_audit(
            action="BACKUP_DRILL_RUN_FAILED",
            resource="POST /api/maintenance/backup-drill/run",
            detail={"from_ip": from_ip, "reason": str(e)},
            user_id=actor_id,
        )
        raise HTTPException(500, "备份演练执行失败") from e  # i18n-allow: 内部错误详情
    # 成功也留痕：手动重活需可追溯谁在何时触发、结论如何
    write_audit(
        action="BACKUP_DRILL_RUN",
        resource="POST /api/maintenance/backup-drill/run",
        detail={"from_ip": from_ip, "ok": bool(report.get("ok")), "reason": report.get("reason", "")},
        user_id=actor_id,
    )
    return BackupDrillReport.model_validate(report)
