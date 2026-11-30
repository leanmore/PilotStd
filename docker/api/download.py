# 容器//下载脚本—标准文件下载接口
import time
from typing import Optional

from fastapi import Body, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.audit import write_audit
from pilotstd.core.notification.batch import batch_scope

from ..auth import require_role
from ..manager import get_manager_dep
from ._pipeline import safe_mark_items, safe_update_step

router = APIRouter(tags=["download"])


# ── 响应模型（成功分支契约；错误分支仍走 HTTPException）──


class DownloadResultItem(BaseModel):
    """单条下载任务结果：标准号、标准名、状态、保存路径与错误信息。

    `logical_code` / `number` / `year` / `num_prefix` 是**后端解析结果**（2026-11-24 新增）：
    前端归档（`buildArchiveItems`）此前用它自己的正则解析下载件标准号，对 API/ASME 等
    编号 38/40 全盲 → 解析失败即**静默跳过归档**，文件滞留 `/standards` 根目录。
    现由后端用唯一口径 `parse_std_number` 给出字段，前端优先消费、只在缺失时回落自身解析，
    避免前端成为「第二套口径」。解析不出时这四个字段保持默认空值。

    `reason_code` / `retryable`（推荐#6，2026-11-29）：失败原因稳定机器键（取值见
    `pilotstd/download/failures.py`）与是否可重试；非失败任务保持默认空/False，向后兼容。
    """

    standard_number: str
    standard_name: str
    status: str
    saved_path: str
    error: str | None = None
    logical_code: str = ""
    number: int = 0
    year: int = 0
    num_prefix: str = ""
    reason_code: str = ""
    retryable: bool = False


def _parsed_fields(standard_number: str) -> dict[str, object]:
    """把标准号解析成归档所需字段；解析不出返回空 dict（前端据此回落自身解析）。"""
    from pilotstd.core.std_utils import parse_std_number

    parsed = parse_std_number(standard_number or "")
    if not parsed:
        return {}
    return {
        "logical_code": str(parsed.get("raw_code") or ""),
        "number": int(parsed.get("number") or 0),
        "year": int(parsed.get("year") or 0),
        "num_prefix": str(parsed.get("num_prefix") or ""),
    }


def _result_item(task) -> dict[str, object]:
    """下载任务 → 响应条目（两个下载端点共用，保证契约字段一处维护）。

    `reason_code`/`retryable` 做类型收窄：测试替身（MagicMock）没有这两个属性，
    `getattr` 会返回任意对象，直接透传会触发 FastAPI 响应校验 500（实测回归）。
    """
    reason_code = getattr(task, "reason_code", "")
    return {
        "standard_number": task.standard_number,
        "standard_name": getattr(task.query_result, "standard_name", "") if task.query_result else "",
        "status": task.status.value,
        "saved_path": task.saved_path,
        "error": task.error_message,
        "reason_code": reason_code if isinstance(reason_code, str) else "",
        "retryable": getattr(task, "retryable", False) is True,
        **_parsed_fields(task.standard_number),
    }


class DownloadStatsResponse(BaseModel):
    """批量下载统计：总数与成功/失败/跳过计数。"""

    total: int
    success: int
    failed: int
    skipped: int
    skipped_exists: int


class DownloadBatchResponse(BaseModel):
    """批量下载响应：统计与逐条任务结果。"""

    stats: DownloadStatsResponse
    results: list[DownloadResultItem]


class DownloadImportResponse(BaseModel):
    """下载列表导入响应：解析结果、统计与逐条任务结果。"""

    valid: list[str]
    invalid: list[str]
    duplicates: list[str]
    total: int
    success: int
    failed: int
    skipped: int
    results: list[DownloadResultItem]


class DownloadCapabilityItem(BaseModel):
    """单条标准的下载能力：能否下载、下载类型、适配器与判定原因。

    `requires_hcno` 是 GB 全文下载的已知边界（openstd 必须先从搜索页取 hcno）；
    `reason` 是稳定机器键（前端按 `type` 走 i18n，不翻译 reason）。
    """

    downloadable: bool
    type: str
    adapter: str = ""
    reason: str = ""
    requires_hcno: bool = False


class DownloadCapabilitiesResponse(BaseModel):
    """批量能力标注响应：标准号 → 能力（键即请求里的标准号，原样回显）。"""

    capabilities: dict[str, DownloadCapabilityItem]


# 批量标注上限：聚合/收藏页一次最多几百条；超限显式 400 而不是静默截断
_CAPABILITIES_MAX_NUMBERS = 200


@router.get("/api/download/capabilities", response_model=DownloadCapabilitiesResponse)
def get_download_capabilities(
    numbers: str = Query(..., min_length=1, max_length=8000, description="comma separated standard numbers (max 200)"),
    source_sites: str = Query(
        "", max_length=8000, description="comma separated source sites, aligned with numbers by index"
    ),
    mgr=Depends(get_manager_dep),
):
    """批量标注标准号的可下载性（**纯读**：不写库、不下载、不发起任何网络请求）。"""
    from pilotstd.download.capability_service import batch_resolve

    parsed_numbers = [n.strip() for n in numbers.split(",") if n.strip()]
    if not parsed_numbers:
        # i18n-allow: API error 字段的中文契约文案（与既有下载端点同口径）
        raise HTTPException(422, "numbers 不能为空")
    if len(parsed_numbers) > _CAPABILITIES_MAX_NUMBERS:
        # i18n-allow: API error 字段的中文契约文案
        raise HTTPException(400, f"numbers 最多 {_CAPABILITIES_MAX_NUMBERS} 个")
    parsed_sites = [s.strip() for s in source_sites.split(",")] if source_sites else []
    # 能力表缺失/未命中由 capability_service 内部回退到代码规则，不改变下载链行为
    capabilities = batch_resolve(parsed_numbers, parsed_sites, db=getattr(mgr, "db", None))
    return {"capabilities": {number: cap.to_api() for number, cap in capabilities.items()}}


def _download_item_states(tasks) -> list[dict[str, object]]:
    """下载任务 → 逐条状态（D-01/D-04 的写入侧：单条失败原因落到对应标准）。

    状态口径：`success→downloaded`、采标跳过→`skipped/adopted`、其它跳过→`skipped`、
    失败/重试中→`failed + reason_code`。`reason` 保留引擎原文（可读中文），
    机器键 `reason_code` 供统计/筛选（取值见 `pilotstd/download/failures.py`）。
    """
    from pilotstd.download.failures import classify_task
    from pilotstd.download.models import ADOPTED_SKIP_MESSAGE, DownloadStatus

    states: list[dict[str, object]] = []
    for task in tasks:
        number = str(getattr(task, "standard_number", "") or "")
        if not number:
            continue
        status_value = getattr(task, "status", None)
        reason_code = ""
        if status_value == DownloadStatus.SUCCESS:
            item_status = "downloaded"
        elif status_value == DownloadStatus.SKIPPED:
            message = str(getattr(task, "error_message", "") or "")
            item_status = "skipped"
            reason_code = "adopted" if message == ADOPTED_SKIP_MESSAGE else ""
        elif status_value in (DownloadStatus.FAILED, DownloadStatus.RETRYING):
            item_status = "failed"
            reason_code = classify_task(task) or "other"
        else:
            item_status = "pending"
        states.append(
            {
                "standard_number": number,
                "standard_name": str(getattr(getattr(task, "query_result", None), "standard_name", "") or ""),
                "status": item_status,
                "reason_code": reason_code,
                "reason": str(getattr(task, "error_message", "") or "") if item_status == "failed" else "",
            }
        )
    return states


@router.post("/api/download", response_model=DownloadBatchResponse)
@require_role("admin")
def download_standards(
    request: Request,
    numbers: list[str] = Body(embed=True),
    run_id: str = Body(..., embed=True),
    mgr=Depends(get_manager_dep),
):
    """批量下载标准文件。"""
    # 更新管道：进入下载阶段（失败只记日志，不阻断）
    safe_update_step(mgr.pipeline_store, run_id, "download", "running", 40, step_results={"count": len(numbers)})
    # 逐条状态：下载期间整批置 downloading（长任务可见），结束后按单条结果收敛
    safe_mark_items(mgr, run_id, [{"standard_number": n, "status": "downloading"} for n in numbers if n])
    started = time.monotonic()

    try:
        tasks, stats = mgr.download_by_numbers(numbers)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        results = [_result_item(t) for t in tasks]
        written = safe_mark_items(mgr, run_id, _download_item_states(tasks))
        mgr.pipeline_store.update_step(
            run_id,
            "download",
            "completed",
            60,
            step_results={
                "success": stats.success,
                "failed": stats.failed,
                "skipped": stats.skipped_adopted,
                "elapsed_ms": elapsed_ms,
                "items_written": written,
                "results": results,
            },
        )
    except Exception as exc:
        mgr.pipeline_store.update_step(
            run_id,
            "download",
            "failed",
            40,
            error=str(exc),
        )
        raise

    return {
        "stats": {
            "total": stats.total,
            "success": stats.success,
            "failed": stats.failed,
            "skipped": stats.skipped_adopted,
            "skipped_exists": getattr(stats, "skipped_exists", 0),
        },
        "results": results,
    }


@router.post("/api/download/import", response_model=DownloadImportResponse)
@require_role("admin")
async def import_downloads(
    request: Request,
    text: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    mgr=Depends(get_manager_dep),
):
    """Q24: 手动导入下载列表。text 与 file 互斥，仅支持一个输入源。"""
    from pilotstd.core.download_utils import parse_download_sources

    if not text and not file:
        raise HTTPException(400, "必须提供 text 或 file 之一")
    if text and file:
        raise HTTPException(400, "text 与 file 不可同时提供")

    # 文件上传：读取内容后转为文本
    if file:
        content = await file.read()
        text = content.decode("utf-8")

    parsed = parse_download_sources(text=text)

    # 无效标准号直接返回，不提交下载
    if parsed["invalid"] and not parsed["valid"]:
        return {
            "valid": parsed["valid"],
            "invalid": parsed["invalid"],
            "duplicates": parsed["duplicates"],
            "total": 0,
            "success": 0,
            "failed": 0,
            "skipped": 0,
            "results": [],
        }

    # 提交有效标准号到下载引擎
    # 通知聚合 B1 · E1：**一次导入 = 一个批次**——用 batch_scope 包住"查询 + 下载"阶段，
    # 使两阶段通知共用同一批次键 ⇒ 聚合器收敛成一条（需求①"一次导入汇总成 1 条"）。
    with batch_scope("imp"):
        tasks, stats = mgr.download_by_numbers(parsed["valid"])
    return {
        "valid": parsed["valid"],
        "invalid": parsed["invalid"],
        "duplicates": parsed["duplicates"],
        "total": stats.total,
        "success": stats.success,
        "failed": stats.failed,
        "skipped": getattr(stats, "skipped_adopted", 0) + getattr(stats, "skipped_exists", 0),
        "results": [_result_item(t) for t in tasks],
    }


# ── 失败分类 / 重试队列（推荐#6，2026-11-29）──

# 只读失败列表的分页上限（超过显式 422，不静默截断）
_FAILURES_MAX_LIMIT = 200


class DownloadFailureItem(BaseModel):
    """单条失败明细：机器键 reason + 可读文案 + 可重试判定 + 队列状态。

    `reason` 取值见 `pilotstd/download/failures.py`（no_adapter / requires_hcno / adopted /
    network / auth / not_found / other）；`reason_text` 是当前语言的展示文案。
    `attempts` 是**队列级**重试次数（与引擎内 retry_count 独立），`next_retry_at` 为空表示已终态。
    """

    task_id: str
    standard_number: str
    standard_name: str
    reason: str
    reason_text: str
    retryable: bool
    attempts: int
    next_retry_at: str
    error: str
    updated_at: str


class DownloadFailuresResponse(BaseModel):
    """失败汇总：`counts` 固定含全部枚举键（无失败的 reason 为 0），`recent` 为最近明细。"""

    total: int
    counts: dict[str, int]
    recent: list[DownloadFailureItem]


class DownloadRetryRequest(BaseModel):
    """手动重试请求：`task_ids` 取自失败列表的 `task_id`（1~50 条）。"""

    task_ids: list[str]


class DownloadRetryResponse(BaseModel):
    """手动重试结果：实际重试条数与逐条任务结果（字段同下载端点 `results`）。"""

    retried: int
    results: list[DownloadResultItem]


@router.get("/api/download/failures", response_model=DownloadFailuresResponse)
@require_role("admin")
def get_download_failures(
    request: Request,
    # i18n-allow: OpenAPI 参数说明（中文契约文案）
    limit: int = Query(20, ge=1, le=_FAILURES_MAX_LIMIT, description="recent 明细条数"),
    # i18n-allow: OpenAPI 参数说明（中文契约文案）
    reason: str = Query("", max_length=40, description="按 reason_code 过滤 recent；counts 始终全局"),
    mgr=Depends(get_manager_dep),
):
    """下载失败分类统计（**纯读**：不写库、不重试、不发起网络请求）。"""
    from pilotstd.download.failure_queue import list_failures
    from pilotstd.download.failures import ALL_REASONS

    if reason and reason not in ALL_REASONS:
        # i18n-allow: API error 字段的中文契约文案（与既有下载端点同口径）
        raise HTTPException(422, f"reason 必须是 {', '.join(ALL_REASONS)} 之一")
    return list_failures(getattr(mgr, "db", None), limit=limit, reason=reason)


@router.post("/api/download/failures/retry", response_model=DownloadRetryResponse)
@require_role("admin")
def retry_download_failures(
    request: Request,
    payload: DownloadRetryRequest,
    mgr=Depends(get_manager_dep),
):
    """手动重试失败任务（写端点：admin + 审计；同步执行并返回逐条结果）。"""
    from pilotstd.download.failure_queue import MANUAL_RETRY_MAX, retry_failures_now

    task_ids = [str(i).strip() for i in payload.task_ids if str(i).strip()]
    if not task_ids:
        # i18n-allow: API error 字段的中文契约文案
        raise HTTPException(422, "task_ids 不能为空")
    if len(task_ids) > MANUAL_RETRY_MAX:
        # i18n-allow: API error 字段的中文契约文案
        raise HTTPException(400, f"task_ids 最多 {MANUAL_RETRY_MAX} 个")
    engine = getattr(mgr, "download_engine", None)
    if engine is None:
        # i18n-allow: API error 字段的中文契约文案
        raise HTTPException(503, "下载引擎不可用")
    completed = retry_failures_now(engine, getattr(mgr, "db", None), task_ids)
    # 写端点审计：记录请求/实际重试条数；detail 只留前 20 个 id，避免审计表膨胀
    write_audit(
        action="DOWNLOAD_RETRY_FAILURES",
        resource="/api/download/failures/retry",
        detail={"requested": len(task_ids), "retried": len(completed), "task_ids": task_ids[:20]},
    )
    return {"retried": len(completed), "results": [_result_item(t) for t in completed]}
