# 容器//查询脚本—标准有效性查询接口
import json
import os
from dataclasses import asdict
from typing import Any

from fastapi import Body, Depends
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.status import status_key

from ..manager import get_manager_dep
from ._pipeline import safe_update_step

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

    try:
        results, stats = mgr.query_by_numbers(numbers, force_refresh=force_refresh)
        # 0.240.0 契约：`results[].result_kind` 必须**有值**（旧构造点未显式标注的按
        # `resolved_kind()` 推断后回填，避免 API 透出空串让前端无法分支）
        for result in results:
            result.result_kind = result.resolved_kind()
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
