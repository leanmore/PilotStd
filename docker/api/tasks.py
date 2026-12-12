# 容器//脚本—任务队列接口
# 权限：任务管理接口需 admin 角色（@require_role）
import json
import logging

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.time_utils import iso_now

from ..auth import require_role
from ..manager import get_manager_dep


class TaskItem(BaseModel):
    """任务队列单行（列表/详情共用字段）。

    `result`（D-04，2026-11-30 颗粒度审计）：`result_json` 解析后的结构化对象，
    下载任务含 `standard_number/standard_name/reason_code/error_message/retry_count/
    next_retry_at/saved_path`。前端据此展示"哪条失败、为什么、重试几次"，
    无需自己再解析 JSON 字符串（解析失败/非对象一律 None，向后兼容旧行）。
    """

    task_id: str
    task_type: str
    status: str
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    retry_count: int = 0
    max_retries: int = 3
    queue_name: str = "default"
    error_log: str = ""
    result_json: str = ""
    result: dict | None = None
    created_at: str
    started_at: str = ""
    finished_at: str = ""


class TaskListResponse(BaseModel):
    """任务列表分页响应。"""

    total: int
    page: int
    page_size: int
    items: list[TaskItem]


class TaskCreateResponse(BaseModel):
    """任务创建成功响应。"""

    ok: bool
    task_id: str
    status: str


class OkResponse(BaseModel):
    """仅返回 ok 的通用响应。"""

    ok: bool


class PipelineRunItem(BaseModel):
    """管道运行历史单行。"""

    run_id: str
    current_step: str
    status: str
    progress: int
    error_message: str | None = None
    created_at: str
    updated_at: str


class PipelineRunListResponse(BaseModel):
    """管道运行历史分页响应。"""

    total: int
    page: int
    page_size: int
    items: list[PipelineRunItem]


class PipelineRunDetailResponse(PipelineRunItem):
    """管道运行详情（含解析后的 step_results）。"""

    step_results: dict


class PipelineItemModel(BaseModel):
    """管道逐条状态单行（D-01~D-06，`pipeline_items` 表）。

    `stage_history` 是逐阶段历史 `[{stage,status,at,duration_ms}]`（阶段时间）；
    `reason_code` 是稳定机器键（下载/归档失败分类），`reason` 是可读原因原文。
    """

    standard_number: str
    standard_name: str = ""
    status: str
    stage: str = ""
    reason_code: str = ""
    reason: str = ""
    duration_ms: int = 0
    stage_history: list[dict] = []
    created_at: str = ""
    updated_at: str = ""


class PipelineItemsResponse(BaseModel):
    """管道逐条状态分页响应：`by_status` 固定含全部状态键（无则 0）。"""

    run_id: str
    total: int
    run_total: int
    limit: int
    offset: int
    by_status: dict[str, int]
    items: list[PipelineItemModel]


def _result_of(raw: str) -> dict | None:
    """`result_json` → dict；空串/损坏/非对象一律 None（旧行/非下载任务兼容）。"""
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        # 历史/半截 result_json 不值得让列表接口 500：降级为 None 并 warning 留痕
        logger.warning("task result_json parse failed, fallback to null result")
        return None
    return data if isinstance(data, dict) else None


def _task_dict(row: dict) -> dict:
    """任务队列行 → 响应条目（列表/详情共用，避免两处字段漂移）。"""
    # result_json 保持原样返回（向后兼容老客户端），同时给出解析后的 result（新前端消费）
    raw_result = row.get("result_json", "") or ""
    return {
        "task_id": row["task_id"],
        "task_type": row["task_type"],
        "status": row["status"],
        "total_items": row.get("total_items", 0),
        "completed_items": row.get("completed_items", 0),
        "failed_items": row.get("failed_items", 0),
        "retry_count": row.get("retry_count", 0),
        "max_retries": row.get("max_retries", 3),
        "queue_name": row.get("queue_name", "default"),
        "error_log": row.get("error_log", ""),
        "result_json": raw_result,
        "result": _result_of(raw_result),
        "created_at": row["created_at"],
        "started_at": row.get("started_at") or "",
        "finished_at": row.get("finished_at") or "",
    }



logger = logging.getLogger(__name__)
router = APIRouter(tags=["tasks"])


@router.get("/api/tasks", response_model=TaskListResponse)
@require_role("admin")
def list_tasks(
    request: Request,
    status: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    mgr=Depends(get_manager_dep),
):
    """获取任务列表（分页 + 状态筛选）。"""
    q = mgr.task_queue
    tasks = q.get_all(status_filter=status, limit=1000)
    # 简单客户端分页
    filtered = [t for t in tasks if not status or t.get("status") == status]
    total = len(filtered)
    offset = (page - 1) * page_size
    # 构建分页响应，每个任务返回完整字段集合
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_task_dict(r) for r in filtered[offset : offset + page_size]],
    }


@router.get("/api/tasks/runs", response_model=PipelineRunListResponse)
@require_role("admin")
def list_pipeline_runs(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    mgr=Depends(get_manager_dep),
):
    """查询管道运行历史列表（分页）。"""
    db = mgr.db
    total_row = db.fetchone("SELECT COUNT(*) as cnt FROM pipeline_runs")
    total = total_row["cnt"] if total_row else 0
    offset = (page - 1) * page_size
    rows = db.fetchall(
        "SELECT run_id, current_step, status, progress, error_message, created_at, updated_at "
        "FROM pipeline_runs ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (page_size, offset),
    )
    return {"total": total, "page": page, "page_size": page_size, "items": rows}


@router.get("/api/tasks/{task_id}", response_model=TaskItem)
@require_role("admin")
def get_task(request: Request, task_id: str, mgr=Depends(get_manager_dep)):
    """获取单个任务的详细信息，包括类型、状态、进度、错误日志和结果。"""
    task = mgr.task_queue.get(task_id)
    if task is None:
        return JSONResponse({"error": "任务不存在"}, 404)
    return _task_dict(
        {
            "task_id": task.task_id,
            "task_type": task.task_type.value if hasattr(task.task_type, "value") else str(task.task_type),
            "status": task.status.value if hasattr(task.status, "value") else str(task.status),
            "total_items": task.total_items,
            "completed_items": task.completed_items,
            "failed_items": task.failed_items,
            "error_log": task.error_log,
            "result_json": task.result_json,
            "created_at": task.created_at,
            "updated_at": task.updated_at,
        }
    )


@router.post("/api/tasks", response_model=TaskCreateResponse)
@require_role("admin")
def create_task(request: Request, body: dict, mgr=Depends(get_manager_dep)):
    """创建任务并入队。Body: {task_type, total_items?, max_retries?, queue_name?}"""
    from pilotstd.task.models import TaskType

    # 校验任务类型枚举
    task_type_str = body.get("task_type", "")
    try:
        task_type = TaskType(task_type_str)
    except ValueError:
        return JSONResponse({"error": f"未知任务类型: {task_type_str}"}, 400)

    task = mgr.task_queue.enqueue(task_type, total_items=body.get("total_items", 0))
    return {
        "ok": True,
        "task_id": task.task_id,
        "status": task.status.value,
    }


@router.post("/api/tasks/{task_id}/retry", response_model=OkResponse)
@require_role("admin")
def retry_task(request: Request, task_id: str, mgr=Depends(get_manager_dep)):
    """重试失败任务。"""
    task = mgr.task_queue.get(task_id)
    if task is None:
        return JSONResponse({"error": "任务不存在"}, 404)
    # 仅允许重试已失败的任务，运行中/已完成的任务不支持重试
    if task.status.value != "failed":
        return JSONResponse({"error": "只能重试已失败的任务"}, 400)

    from pilotstd.task.models import TaskStatus

    task.status = TaskStatus.PENDING
    task.updated_at = iso_now()
    mgr.task_queue.persist(task)
    return {"ok": True}


@router.post("/api/tasks/{task_id}/cancel", response_model=OkResponse)
@require_role("admin")
def cancel_task(request: Request, task_id: str, mgr=Depends(get_manager_dep)):
    """取消运行中任务。"""
    ok = mgr.task_queue.cancel(task_id)
    return {"ok": ok}


@router.get("/api/tasks/runs/{run_id}", response_model=PipelineRunDetailResponse)
@require_role("admin")
def get_pipeline_run(request: Request, run_id: str, mgr=Depends(get_manager_dep)):
    """查询管道执行状态（扫描→查询→下载→规范化→归档）。"""
    run = mgr.pipeline_store.get(run_id)
    if run is None:
        return JSONResponse({"error": "管道运行记录不存在"}, 404)  # i18n-allow: 内部 API 错误
    # step_results 存的是 JSON 字符串，解析为对象返回，对齐前端类型
    try:
        step_results = json.loads(run.get("step_results") or "{}")
    except (json.JSONDecodeError, TypeError):
        step_results = {}
    return {
        "run_id": run["run_id"],
        "current_step": run["current_step"],
        "status": run["status"],
        "progress": run["progress"],
        "step_results": step_results,
        "error_message": run["error_message"],
        "created_at": run["created_at"],
        "updated_at": run["updated_at"],
    }


@router.get("/api/pipeline/{run_id}/items", response_model=PipelineItemsResponse)
@require_role("admin")
def list_pipeline_items(
    request: Request,
    run_id: str,
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    mgr=Depends(get_manager_dep),
):
    """管道逐条状态（**纯读**）：按状态筛选 + 分页，含整次运行的状态分布。

    D-01~D-06 的只读出口：页面/排障从这里回答"每条标准卡在哪一步、为什么失败、
    耗时多少"。`by_status`/`run_total` 始终是整次运行口径，不受 `status` 过滤影响。
    端点只读（G-051：无写权限、不触发下载/归档/通知）。
    """
    from pilotstd.task.item_status import ALL_ITEM_STATUSES

    # status 先校验：非法状态返回 422 而不是静默空页（调用方拼错枚举时立刻可见）
    if status and status not in ALL_ITEM_STATUSES:
        # i18n-allow: API error 字段的中文契约文案
        return JSONResponse({"error": f"未知状态: {status}"}, 422)
    run = mgr.pipeline_store.get(run_id)
    if run is None:
        return JSONResponse({"error": "管道运行记录不存在"}, 404)  # i18n-allow: 内部 API 错误
    store = getattr(mgr.pipeline_store, "items", None)
    if store is None:
        return {
            "run_id": run_id,
            "total": 0,
            "run_total": 0,
            "limit": limit,
            "offset": offset,
            "by_status": {item_status: 0 for item_status in ALL_ITEM_STATUSES},
            "items": [],
        }
    data = store.list_items(run_id, status=status, limit=limit, offset=offset)
    return {"run_id": run_id, **data}


@router.post("/api/tasks/runs/{run_id}/resume", response_model=OkResponse)
@require_role("admin")
def resume_pipeline_run(request: Request, run_id: str, mgr=Depends(get_manager_dep)):
    """Web B：把 interrupted 管道恢复为 running，前端从下一阶段继续。"""
    run = mgr.pipeline_store.get(run_id)
    if run is None:
        return JSONResponse({"error": "管道运行记录不存在"}, 404)  # i18n-allow: 内部 API 错误
    return {"ok": bool(mgr.pipeline_store.resume(run_id))}


@router.post("/api/tasks/runs/{run_id}/stop", response_model=OkResponse)
@require_role("admin")
def stop_pipeline_run(
    request: Request,
    run_id: str,
    final: bool = Query(False),
    mgr=Depends(get_manager_dep),
):
    """Web 管道协作式停止：final=false 请求停止，final=true 确认 stopped。"""
    run = mgr.pipeline_store.get(run_id)
    if run is None:
        return JSONResponse({"error": "管道运行记录不存在"}, 404)  # i18n-allow: 内部 API 错误
    ok = mgr.pipeline_store.finish_stop(run_id) if final else mgr.pipeline_store.request_stop(run_id)
    return {"ok": bool(ok)}
