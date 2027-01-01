# 容器//API—归档 PDF 历史回填 Web 控制（GOV-06，仅管理员）
"""归档 PDF 历史回填的 Web 控制/监控端点（全部 admin，POST 走全局 CSRF）。

- `GET  /api/maintenance/archive-pdf-backfill/status`：只读监控（覆盖率 + 当前运行 + state/report 摘要）；
- `POST /api/maintenance/archive-pdf-backfill/dry-run`：只读候选检查（`ReadOnlyDatabase`，不写 DB/state）；
- `POST /api/maintenance/archive-pdf-backfill/start`：`{"confirm": true}` 后启动后台回填（默认续跑、单飞）；
- `POST /api/maintenance/archive-pdf-backfill/stop`：请求在当前文件完成后停止并保留断点。

安全边界：
- DB 路径只取服务端 `mgr.db.path`，B 配置/库根只取 `mgr.cfg` 与既有配置口径；API 不接受任何
  DB/库根/脚本/state/report 路径参数；`start` 请求模型 `extra=forbid`，客户端塞路径字段直接 422。
- `start`/`stop` 及拒绝/失败尝试写 `write_audit`；`status`/`dry-run` 只读不写审计。
- 后台单飞是进程级互斥（当前部署为单 uvicorn 进程）；多 worker/CLI 并发边界见
  `pilotstd/archive_pdf/b_web_backfill.py` 与 `docs/architecture/modules/monitor.md`。
- 响应只含计数/状态/时间/安全错误码，不含路径、items、PDF 正文/片段/凭据；原始报告文件不原样返回。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from pilotstd.archive_pdf import b_web_backfill
from pilotstd.archive_pdf.b_coverage import local_pdf_coverage
from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["maintenance"])

_RESOURCE_START = "POST /api/maintenance/archive-pdf-backfill/start"
_RESOURCE_STOP = "POST /api/maintenance/archive-pdf-backfill/stop"
# 业务错误码 → HTTP 状态；未登记失败走 500，避免把内部异常伪装成客户端错误。
_ERROR_STATUS = {
    "already_running": 409,
    "confirmation_required": 422,
    "db_not_found": 409,
    "library_root_missing": 409,
    "config_invalid": 409,
    "start_failed": 500,
    "dry_run_failed": 500,
    "stop_failed": 500,
    "status_failed": 500,
}


class ArchivePdfBackfillCoverage(BaseModel):
    """本地正文索引覆盖率（与 `/api/query/aggregate` 的 local_pdf_coverage 同口径）。"""

    total_active_pdfs: int = 0
    indexed_active_pdfs: int = 0
    unindexed_active_pdfs: int = 0
    indexed_pages: int = 0
    indexed_chars: int = 0
    jobs: dict[str, int] = Field(default_factory=dict)


class ArchivePdfBackfillRatio(BaseModel):
    """候选/索引覆盖比。"""

    count: int = 0
    known: int = 0
    label: str = ""
    ratio: float = 0.0


class ArchivePdfBackfillOverall(BaseModel):
    """回填累计覆盖/页计数（去掉 failed_pages 明细与 items）。"""

    known_candidates: int = 0
    attempted: int = 0
    indexed_candidates: int = 0
    completed: int = 0
    partial: int = 0
    skipped: int = 0
    failed: int = 0
    in_progress: int = 0
    candidate_coverage: ArchivePdfBackfillRatio = Field(default_factory=ArchivePdfBackfillRatio)
    indexed_coverage: ArchivePdfBackfillRatio = Field(default_factory=ArchivePdfBackfillRatio)
    pages_total: int = 0
    pages_indexed: int = 0
    pages_ocr: int = 0
    pages_exempt: int = 0
    pages_failed: int = 0
    text_rows: int = 0
    index_chars: int = 0
    failed_pages_count: int = 0
    first_started_at: str = ""
    last_finished_at: str = ""


class ArchivePdfBackfillSelection(BaseModel):
    """dry-run/报告候选计数（不含 candidate_ids/selected_ids）。"""

    file_index_rows: int = 0
    active_pdf_rows: int = 0
    candidates: int = 0
    selected: int = 0
    resumed: int = 0
    excluded: dict[str, int] = Field(default_factory=dict)


class ArchivePdfBackfillRunSummary(BaseModel):
    """一次运行的处理计数与时间（不含 processed_ids）。"""

    processed: int = 0
    completed: int = 0
    partial: int = 0
    skipped: int = 0
    failed: int = 0
    interrupted: bool = False
    started_at: str = ""
    finished_at: str = ""
    elapsed_s: float = 0.0


class ArchivePdfBackfillState(BaseModel):
    """state 文件摘要（未找到时 found=false）。"""

    found: bool = False
    run_id: str = ""
    started_at: str = ""
    updated_at: str = ""
    overall: ArchivePdfBackfillOverall | None = None


class ArchivePdfBackfillReport(BaseModel):
    """最近脱敏报告摘要（未找到时 found=false；不返回 items/路径）。"""

    found: bool = False
    generated_at: str = ""
    dry_run: bool = False
    run_id: str = ""
    selection: ArchivePdfBackfillSelection | None = None
    run: ArchivePdfBackfillRunSummary | None = None
    overall: ArchivePdfBackfillOverall | None = None
    db_counts: dict[str, int] = Field(default_factory=dict)


class ArchivePdfBackfillRunInfo(BaseModel):
    """当前/最近运行信息；status 为 idle/running/completed/failed/stopped/interrupted。"""

    status: str = "idle"
    running: bool = False
    run_id: str = ""
    started_at: str = ""
    finished_at: str = ""
    updated_at: str = ""
    stop_requested: bool = False
    error_code: str = ""


class ArchivePdfBackfillStatusResponse(BaseModel):
    """`GET .../status` 响应：运行 + 覆盖率 + state/report 摘要。"""

    running: bool
    run: ArchivePdfBackfillRunInfo
    coverage: ArchivePdfBackfillCoverage | None = None
    state: ArchivePdfBackfillState
    report: ArchivePdfBackfillReport


class ArchivePdfBackfillDryRunResponse(BaseModel):
    """`POST .../dry-run` 响应：只读候选摘要 + 覆盖率（可 null）。"""

    dry_run: bool = True
    generated_at: str = ""
    selection: ArchivePdfBackfillSelection
    coverage: ArchivePdfBackfillCoverage | None = None


class ArchivePdfBackfillStartRequest(BaseModel):
    """启动请求：必须显式 confirm；extra=forbid 拒绝客户端塞入路径等任意字段。"""

    model_config = ConfigDict(extra="forbid")
    confirm: bool = False


class ArchivePdfBackfillStartResponse(BaseModel):
    """启动结果（成功时 started=true；冲突/前置失败走 HTTP 错误体）。"""

    started: bool
    reason: str = ""


class ArchivePdfBackfillStopResponse(BaseModel):
    """停止请求结果；未运行时返回 stop_requested=false/running=false（幂等）。"""

    stop_requested: bool
    running: bool


def _http_error(code: str, detail: str = "") -> HTTPException:
    """把安全机器码映射为 HTTP 错误；message_key 供前端三语翻译。"""
    status_code = _ERROR_STATUS.get(code, 500)
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message_key": f"monitor_tasks.backfill.error.{code}", "detail": detail or code},
    )


def _server_db_path(mgr: Any) -> str:
    """只取服务端 manager 的 DB 路径；空值拒绝，不接受任何客户端路径。"""
    db = getattr(mgr, "db", None)
    path = str(getattr(db, "path", "") or "").strip()
    # manager 未提供 DB 时直接按资源不可用处理，避免用 CWD/空库兜底。
    if not path:
        raise b_web_backfill.BackfillControlError("db_not_found")
    return path


def _coverage_for(mgr: Any) -> dict[str, Any] | None:
    """读取覆盖率；失败降级 null（覆盖率辅助信息，不阻断运行状态读取）。"""
    db = getattr(mgr, "db", None)
    # 没有 DB 时覆盖率不可用，但状态/报告摘要仍可返回（若服务器已有文件）。
    if db is None:
        return None
    try:
        return local_pdf_coverage(db).to_dict()
    # 覆盖率 SQL 异常只影响该字段，status 仍返回运行/state/report 摘要，前端显示“暂不可用”。
    except Exception:
        logger.warning("读取归档 PDF 覆盖率失败", exc_info=True)  # i18n-allow: 内部日志
        return None


@router.get("/api/maintenance/archive-pdf-backfill/status", response_model=ArchivePdfBackfillStatusResponse)
@require_role("admin")
def get_archive_pdf_backfill_status(request: Request, mgr=Depends(get_manager_dep)):
    """读取回填监控状态（仅管理员、只读、不写审计）。"""
    try:
        db_path = _server_db_path(mgr)
        payload = b_web_backfill.status(db_path, coverage=_coverage_for(mgr))
    except b_web_backfill.BackfillControlError as exc:
        raise _http_error(exc.code, exc.detail) from exc
    # 状态构造的未预期异常转安全错误码，完整栈只写服务器日志。
    except Exception as exc:
        logger.exception("读取归档 PDF 回填状态失败")  # i18n-allow: 内部日志
        raise _http_error("status_failed") from exc
    return ArchivePdfBackfillStatusResponse.model_validate(payload)


@router.post("/api/maintenance/archive-pdf-backfill/dry-run", response_model=ArchivePdfBackfillDryRunResponse)
@require_role("admin")
def dry_run_archive_pdf_backfill(request: Request, mgr=Depends(get_manager_dep)):
    """只读候选检查（仅管理员；不写 DB/state/report/status，不写审计）。"""
    try:
        db_path = _server_db_path(mgr)
        payload = b_web_backfill.dry_run(db_path, getattr(mgr, "cfg", None))
    except b_web_backfill.BackfillControlError as exc:
        raise _http_error(exc.code, exc.detail) from exc
    # 只读计划失败可能来自 SQLite/文件系统；对客户端只给安全机器码，完整栈写日志。
    except Exception as exc:
        logger.exception("归档 PDF 回填 dry-run 失败")  # i18n-allow: 内部日志
        raise _http_error("dry_run_failed") from exc
    return ArchivePdfBackfillDryRunResponse.model_validate(payload)


@router.post("/api/maintenance/archive-pdf-backfill/start", response_model=ArchivePdfBackfillStartResponse)
@require_role("admin")
def start_archive_pdf_backfill(
    request: Request, body: ArchivePdfBackfillStartRequest, mgr=Depends(get_manager_dep),
):
    """启动后台回填（仅管理员；写操作 → 明确审计；必须显式 confirm）。"""
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    # 二次确认是后端硬约束：未 confirm 直接 422，不因为前端按钮已确认而放行裸请求。
    if not body.confirm:
        raise _http_error("confirmation_required")
    try:
        db_path = _server_db_path(mgr)
        payload = b_web_backfill.start(db_path, getattr(mgr, "cfg", None))
    except b_web_backfill.BackfillControlError as exc:
        write_audit(
            action="ARCHIVE_PDF_BACKFILL_START_REJECTED", resource=_RESOURCE_START,
            detail={"from_ip": from_ip, "reason": exc.code}, user_id=actor_id,
        )
        raise _http_error(exc.code, exc.detail) from exc
    # 未预期启动异常同样留审计并只返回安全码；不把路径/异常文本透给客户端。
    except Exception as exc:
        logger.exception("启动归档 PDF 回填失败")  # i18n-allow: 内部日志
        write_audit(
            action="ARCHIVE_PDF_BACKFILL_START_REJECTED", resource=_RESOURCE_START,
            detail={"from_ip": from_ip, "reason": "start_failed"}, user_id=actor_id,
        )
        raise _http_error("start_failed") from exc
    write_audit(
        action="ARCHIVE_PDF_BACKFILL_START", resource=_RESOURCE_START,
        detail={"from_ip": from_ip, "started": bool(payload.get("started")), "resume": True}, user_id=actor_id,
    )
    return ArchivePdfBackfillStartResponse(
        started=bool(payload.get("started")), reason=str(payload.get("reason") or ""),
    )


@router.post("/api/maintenance/archive-pdf-backfill/stop", response_model=ArchivePdfBackfillStopResponse)
@require_role("admin")
def stop_archive_pdf_backfill(request: Request):
    """请求停止后台回填（仅管理员；写操作 → 明确审计；仅置停止事件，不阻塞请求）。"""
    actor_id = audit_actor_id()
    from_ip = client_ip(request)
    try:
        payload = b_web_backfill.stop()
    except Exception as exc:
        logger.exception("请求停止归档 PDF 回填失败")  # i18n-allow: 内部日志
        write_audit(
            action="ARCHIVE_PDF_BACKFILL_STOP_FAILED", resource=_RESOURCE_STOP,
            detail={"from_ip": from_ip}, user_id=actor_id,
        )
        raise _http_error("stop_failed") from exc
    write_audit(
        action="ARCHIVE_PDF_BACKFILL_STOP", resource=_RESOURCE_STOP,
        detail={
            "from_ip": from_ip,
            "stop_requested": bool(payload.get("stop_requested")),
            "running": bool(payload.get("running")),
        },
        user_id=actor_id,
    )
    return ArchivePdfBackfillStopResponse(
        stop_requested=bool(payload.get("stop_requested")), running=bool(payload.get("running")),
    )
