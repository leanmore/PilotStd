# 容器//查询脚本—标准有效性查询接口
import json
import os
from dataclasses import asdict
from typing import Any

from fastapi import Body, Depends, HTTPException
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.status import status_key
from pilotstd.query.result_meta import apply_guidance

from ..manager import get_manager_dep
from ._pipeline import safe_mark_items, safe_update_step

router = APIRouter(tags=["query"])

# 查询结果持久化文件路径
QUERY_RESULTS_FILE = os.path.join(
    os.environ.get("DATA_DIR", os.path.join(os.path.dirname(__file__), "..", "..", "data")),
    "query_results.json",
)


# ── 响应模型（成功分支契约）──


class QueryStatsResponse(BaseModel):
    """批量查询统计：四分类口径（0.240.0 起）。

    `total = found + not_found + unrecognized + failed`；
    `errors` 字段未暴露（内部兼容字段，与 `failed` 同口径）。
    """

    total: int
    found: int
    downloadable: int
    not_found: int
    unrecognized: int = 0
    failed: int = 0


class QueryResultItem(BaseModel):
    """单条查询结果：标准号、名称、有效性状态、来源与可下载标记。

    0.240.0 增补（向后兼容，缺省空串=旧客户端不受影响）：
    `result_kind`（matched/not_found/unrecognized/site_failed）、
    `input_kind`（number/mixed_with_name/name_only/unrecognized）、`raw_input`（用户原文）。
    """

    standard_number: str
    standard_name: str = ""
    status: str = ""
    replaces: str = ""
    implementation_date: str = ""
    responsible_dept: str = ""
    is_adopted: bool = False
    match_status: str = ""
    source_site: str = ""
    source: str = ""
    publish_date: str = ""
    abolition_date: str = ""
    hcno: str = ""
    split_into: str = ""
    is_downloadable: bool = True
    error_message: str = ""
    result_kind: str = ""
    input_kind: str = ""
    raw_input: str = ""
    # 0.246.0（Q-07）：未识别输入的名称搜索引导——可读文案 + 聚合页深链
    # `/aggregate?q=<原文 URL 编码>`；仅 `result_kind=unrecognized` 行有值。
    guidance: str = ""
    guidance_url: str = ""


class QueryResponse(BaseModel):
    """批量查询响应：统计与逐条查询结果。"""

    stats: QueryStatsResponse
    results: list[QueryResultItem]


class SaveQueryResponse(BaseModel):
    """查询结果保存响应：是否成功与保存条数。"""

    ok: bool
    count: int


class QueryResultsResponse(BaseModel):
    """已保存查询结果响应：磁盘文件中的结果条目列表。"""

    results: list[dict[str, Any]]


class QueryBatchStateResponse(BaseModel):
    """批量查询状态审计行（B1）：运行级终态 + 计数 + 稳定原因码。"""

    batch_id: str
    status: str
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    reason_code: str = ""
    created_at: str | None = None
    updated_at: str | None = None


@router.post("/api/query", response_model=QueryResponse)
def query_standards(
    numbers: list[str] = Body(embed=True),
    force_refresh: bool = False,
    run_id: str = Body(..., embed=True),
    mgr=Depends(get_manager_dep),
):
    """批量查询标准有效性状态。返回完整 17 字段，前端按需取用。"""
    # 更新管道：进入查询阶段（失败只记日志，不阻断）
    safe_update_step(
        mgr.pipeline_store, run_id, "query", "running", 20, step_results={"count": len(numbers)}
    )
    # 颗粒度审计 D-01~D-06：先把本次输入全部置 querying（长查询期间逐条可见）
    safe_mark_items(mgr, run_id, [{"standard_number": n, "status": "querying"} for n in numbers if n])

    try:
        results, stats = mgr.query_by_numbers(numbers, force_refresh=force_refresh)
        # 0.240.0 契约：`results[].result_kind` 必须**有值**（旧构造点未显式标注的按
        # `resolved_kind()` 推断后回填，避免 API 透出空串让前端无法分支）
        for result in results:
            result.result_kind = result.resolved_kind()
        # 0.246.0（Q-07）：未识别行的名称搜索引导在 **API 边界**兜底填充——服务层已填，
        # 这里保证替身/旧实现同样满足契约（幂等，不覆盖已有文案）。
        apply_guidance(results)
        # 颗粒度审计 D-01~D-06：查询结果 → 逐条状态（found/not_found/skipped/failed）
        items = _query_item_states(numbers, results)
        written = safe_mark_items(mgr, run_id, items)
        mgr.pipeline_store.update_step(
            run_id,
            "query",
            "completed",
            40,
            step_results={
                "found": stats.found,
                "downloadable": stats.downloadable,
                "total": stats.total,
                "not_found": stats.not_found,
                "unrecognized": stats.unrecognized,
                "failed": stats.failed,
                "results": [asdict(r) for r in results],
                "items_written": written,
            },
        )
    except Exception as exc:
        mgr.pipeline_store.update_step(
            run_id,
            "query",
            "failed",
            20,
            error=str(exc),
        )
        raise

    return {
        "stats": {
            "total": stats.total,
            "found": stats.found,
            "downloadable": stats.downloadable,
            "not_found": stats.not_found,
            "unrecognized": stats.unrecognized,
            "failed": stats.failed,
        },
        "results": results,
    }


def _query_item_states(numbers: list[str], results: list[Any]) -> list[dict[str, Any]]:
    """查询结果 → 逐条状态（`found`/`not_found`/`skipped`/`failed`）。

    对齐口径：`query_by_numbers` 按解析成功项返回结果，长度可能小于输入（Q-01/Q-02 侧
    修完后恒等）；长度相同时按索引对齐，否则按结果自带标准号落库，避免错位串号。
    采标标准（`is_adopted`）在下载阶段必然跳过，这里直接落 `skipped + adopted`：
    否则它会永远停在 `found`，把批级汇总的"成功"数抬高。

    失败口径（0.240.0 主线四分类，整合时对齐）：`result_kind` 为 matched → found
    （采标 → skipped）；not_found / unrecognized → not_found（业务终态，非失败）；
    **site_failed → failed**——站点/网络/鉴权/配额异常是唯一失败类别，与
    `_query_subsystem` 只对 site_failed 发 `query_failed` 的语义一致。逐条状态因此
    不会把站点故障伪装成"未收录"。
    """
    from pilotstd.query.models import RESULT_KIND_MATCHED, RESULT_KIND_SITE_FAILED
    from pilotstd.task.item_status import (
        REASON_ADOPTED,
        STATUS_FAILED,
        STATUS_FOUND,
        STATUS_NOT_FOUND,
        STATUS_SKIPPED,
    )

    aligned = len(results) == len(numbers)
    states: list[dict[str, Any]] = []
    for index, result in enumerate(results):
        number = str(numbers[index]) if aligned else str(getattr(result, "standard_number", "") or "")
        if not number:
            continue
        kind = str(getattr(result, "resolved_kind", lambda: "matched")())
        if kind == RESULT_KIND_MATCHED and getattr(result, "is_adopted", False):
            status, reason_code = STATUS_SKIPPED, REASON_ADOPTED
        elif kind == RESULT_KIND_MATCHED:
            status, reason_code = STATUS_FOUND, ""
        elif kind == RESULT_KIND_SITE_FAILED:
            # B1：站点失败必须有稳定原因码，否则界面只能看到「查询失败」分不清
            # 网络/鉴权/超时；分类器与任务历史共用同一套关键词口径。
            from pilotstd.core.task_reason import classify_error

            error_message = str(getattr(result, "error_message", "") or "")
            status, reason_code = STATUS_FAILED, classify_error(error_message)
        else:
            status, reason_code = STATUS_NOT_FOUND, ""
        states.append(
            {
                "standard_number": number,
                "standard_name": str(getattr(result, "standard_name", "") or ""),
                "status": status,
                "reason_code": reason_code,
                "reason": str(getattr(result, "error_message", "") or ""),
            }
        )
    # 无结果回落的输入：视为未命中（否则会永远停在 querying，污染批级汇总）
    covered = {state["standard_number"] for state in states}
    for number in numbers:
        if number and number not in covered and not aligned:
            states.append({"standard_number": number, "status": STATUS_NOT_FOUND})
    return states


@router.get("/api/query/batches/{batch_id}", response_model=QueryBatchStateResponse)
def get_query_batch(batch_id: str, mgr=Depends(get_manager_dep)):
    """读取一次批量查询的终态审计行（B1 补读侧；running/failed/completed + reason_code）。"""
    from pilotstd.query.engine._batch_state import get_batch_state

    row = get_batch_state(batch_id, mgr.db)
    if row is None:
        # i18n-allow: 内部只读诊断端点的 404 契约文案（非 UI 文案）
        raise HTTPException(404, "批次不存在")
    return row


@router.post("/api/query/save", response_model=SaveQueryResponse)
def save_query_results(results: list[dict] = Body()):
    """保存查询结果到持久化文件，供下载/规范化/待确认页面导入。"""
    os.makedirs(os.path.dirname(QUERY_RESULTS_FILE), exist_ok=True)
    with open(QUERY_RESULTS_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    return {"ok": True, "count": len(results)}


@router.get("/api/query/results", response_model=QueryResultsResponse)
def get_query_results():
    """读取已保存的查询结果。

    **响应契约**：每条结果在原有 `status`（数据值，中文）之外补 `status_key`
    （稳定英文键）；`status` 字段与磁盘上的结果文件**均不改动**（向后兼容）。
    """
    if not os.path.exists(QUERY_RESULTS_FILE):
        return {"results": []}
    with open(QUERY_RESULTS_FILE, "r", encoding="utf-8") as f:
        results = json.load(f)
    if isinstance(results, list):
        results = [dict(r, status_key=status_key(r.get("status"))) if isinstance(r, dict) else r for r in results]
    return {"results": results}
