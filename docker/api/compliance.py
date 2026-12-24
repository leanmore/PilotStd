"""P4 合规审查最小后端 API：admin-only；不接 P5 UI/Win；所有写端点审计。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from docker.auth import get_current_user_id, require_role
from docker.manager import get_manager_dep
from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.service import ComplianceService
from pilotstd.core.audit import write_audit

logger = logging.getLogger(__name__)
router = APIRouter(tags=["compliance"])
# 约定：所有 P4 路由 admin-only，写操作逐一审计；不接 P5 UI/不注册调度。
# 领域错误只回短码，避免把制度原文/路径/堆栈泄给调用方。


class ReviewCreateRequest(BaseModel):
    """创建并同步运行一次合规审查。"""

    policy_document_id: int
    scope: dict[str, Any] = {}
    trigger_type: str = "manual"
    supersedes_review_id: int | None = None
    run: bool = True


class FindingReviewRequest(BaseModel):
    """人工复核 finding：只允许 pending→confirmed/rejected/fixed。"""

    action: str
    note: str = ""


class AnnualReviewRequest(BaseModel):
    """为年度到期制度创建 pending 新 review；默认不自动运行/不注册调度。"""

    run: bool = False


def _http_error(exc: ComplianceError) -> HTTPException:
    """领域错误映射：只返回短码，不带堆栈/原文/路径。"""
    return HTTPException(status_code=exc.status_code, detail={"code": exc.code})


def _service(request: Request, mgr: Any = None) -> ComplianceService:
    """取注入服务（TestClient/测试）或按当前应用配置惰性构造；不在请求里联网。"""
    service: ComplianceService | None = getattr(request.app.state, "compliance_service", None)
    # 测试/嵌入方显式注入服务时优先，保证不触碰生产库/真实 Provider。
    if service is not None:
        return service
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    db_file = Path(get_db_path())
    db = Database(str(db_file))
    service = ComplianceService(
        db,
        storage_root=db_file.parent / "compliance",
        llm_config=getattr(mgr, "cfg", {}) if mgr is not None else {},
        ocr_config=getattr(mgr, "cfg", {}) if mgr is not None else None,
        ocr_data_dir=str(db_file.parent),
    )
    request.app.state.compliance_service = service
    return service


@router.post("/api/compliance/policies", response_model=dict[str, Any])
@require_role("admin")
async def upload_policy(
    request: Request, file: UploadFile = File(...), title: str = Form(""), mgr=Depends(get_manager_dep)
):
    """上传制度并解析条款树；解析失败/扫描件只返回状态，不造条款。"""
    # 读取上限+1 字节即可判超限，避免无限读入内存。
    content = await file.read(20 * 1024 * 1024 + 1)
    svc = _service(request, mgr)
    try:
        result = await run_in_threadpool(svc.upload_policy, file.filename or "", content, title=title)
    except ComplianceError as exc:
        raise _http_error(exc) from exc
    # 审计只记 ID/hash/状态，不能记制度原文/文件名内容。
    write_audit(
        "COMPLIANCE_POLICY_UPLOAD",
        resource="compliance_policy",
        detail={
            "policy_document_id": result.get("policy_document_id"),
            "sha256": result.get("file_sha256"),
            "parse_status": result.get("parse_status"),
            "clause_count": result.get("clause_count"),
        },
        user_id=get_current_user_id(request),
    )
    return result


@router.post("/api/compliance/reviews", response_model=dict[str, Any])
@require_role("admin")
async def create_review(request: Request, body: ReviewCreateRequest, mgr=Depends(get_manager_dep)):
    """创建 review（默认同步跑完）；未解析/0 条款/未配置 LLM 有显式状态，不假完成。"""
    svc = _service(request, mgr)
    try:
        review_id = await run_in_threadpool(
            svc.start_review,
            body.policy_document_id,
            body.scope,
            trigger_type=body.trigger_type,
            supersedes_review_id=body.supersedes_review_id,
            run=body.run,
        )
        report = await run_in_threadpool(svc.get_report, review_id)
    except ComplianceError as exc:
        raise _http_error(exc) from exc
    # 审查启动审计只记 ID/状态，避免泄露报告正文。
    write_audit(
        "COMPLIANCE_REVIEW_START",
        resource="compliance_review",
        detail={
            "review_id": review_id,
            "policy_document_id": body.policy_document_id,
            "status": report.get("review", {}).get("status"),
        },
        user_id=get_current_user_id(request),
    )
    return report


@router.get("/api/compliance/reviews/{review_id}", response_model=dict[str, Any])
@require_role("admin")
def get_review(request: Request, review_id: int, mgr=Depends(get_manager_dep)):
    """读取可复现报告；无金集时质量字段为 unverified。"""
    svc = _service(request, mgr)
    try:
        return svc.get_report(review_id)
    except ComplianceError as exc:
        raise _http_error(exc) from exc


@router.get("/api/compliance/reviews", response_model=dict[str, Any])
@require_role("admin")
def list_reviews(request: Request, limit: int = 50, mgr=Depends(get_manager_dep)):
    """P5 历史审查列表（只读安全摘要）；无正文/密钥/路径，不改 P4 语义。"""
    svc = _service(request, mgr)
    return {"reviews": svc.list_reviews(limit=limit)}


@router.get("/api/compliance/admin/annual-due", response_model=dict[str, Any])
@require_role("admin")
def annual_due(request: Request, mgr=Depends(get_manager_dep)):
    """P5 年度到期清单（只读）；附最近 review scope 建议，无历史则 has_scope=false。"""
    svc = _service(request, mgr)
    return {"due": svc.annual_due_entries()}


@router.get("/api/compliance/admin/status", response_model=dict[str, Any])
@require_role("admin")
def compliance_status(request: Request, mgr=Depends(get_manager_dep)):
    """P5 只读就绪/健康：schema、LLM 开关/公开 provider、存储，无密钥/路径。"""
    svc = _service(request, mgr)
    return svc.status()


@router.post("/api/compliance/reviews/{review_id}/retry", response_model=dict[str, Any])
@require_role("admin")
async def retry_review(request: Request, review_id: int, mgr=Depends(get_manager_dep)):
    """只重跑非终态 item；旧 review 已 basis_outdated 时 409，不改写历史。"""
    svc = _service(request, mgr)
    try:
        report = await run_in_threadpool(svc.retry_review, review_id)
    except ComplianceError as exc:
        raise _http_error(exc) from exc
    # 重试审计只记 ID/状态，避免记录原文/响应体。
    write_audit(
        "COMPLIANCE_REVIEW_RETRY",
        resource="compliance_review",
        detail={"review_id": review_id, "status": report.get("review", {}).get("status")},
        user_id=get_current_user_id(request),
    )
    return report


@router.patch("/api/compliance/findings/{finding_id}/review", response_model=dict[str, Any])
@require_role("admin")
def review_finding(request: Request, finding_id: int, body: FindingReviewRequest, mgr=Depends(get_manager_dep)):
    """人工复核 finding（pending→confirmed/rejected/fixed）；审计只记 ID/动作。"""
    svc = _service(request, mgr)
    reviewer = str(get_current_user_id(request))
    try:
        report = svc.review_finding(finding_id, body.action, reviewer, note=body.note)
    except ComplianceError as exc:
        raise _http_error(exc) from exc
    # 人工复核审计只记 finding/动作，不能记复核 note 全文。
    write_audit(
        "COMPLIANCE_FINDING_REVIEW",
        resource="compliance_finding",
        detail={"finding_id": finding_id, "action": body.action, "review_id": report.get("review", {}).get("id")},
        user_id=get_current_user_id(request),
    )
    return report


@router.post("/api/compliance/admin/reconcile-basis", response_model=dict[str, Any])
@require_role("admin")
def reconcile_basis(request: Request, mgr=Depends(get_manager_dep)):
    """按当前权威事实反查快照并标 basis_outdated；不注册调度、不改快照/抓取表。"""
    svc = _service(request, mgr)
    result = svc.reconcile_basis_outdated()
    # 事件审计只记命中数量，不记快照正文。
    write_audit(
        "COMPLIANCE_BASIS_RECONCILE",
        resource="compliance_review",
        detail={"marked_count": result.get("marked_count")},
        user_id=get_current_user_id(request),
    )
    return result


@router.post("/api/compliance/admin/annual-review", response_model=dict[str, Any])
@require_role("admin")
def annual_review(request: Request, body: AnnualReviewRequest, mgr=Depends(get_manager_dep)):
    """年度到期清单建 pending 新 review；默认不运行 LLM；不注册调度。"""
    svc = _service(request, mgr)
    result = svc.create_annual_reviews(run=body.run)
    # 年度审计只记数量，不记制度内容。
    write_audit(
        "COMPLIANCE_ANNUAL_REVIEW",
        resource="compliance_review",
        detail={"due_count": result.get("due_count"), "created_count": len(result.get("created", []))},
        user_id=get_current_user_id(request),
    )
    return result
