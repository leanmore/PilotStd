# 容器//脚本—文件规范化接口（通过统一入口）
import logging
import time

from fastapi import Body, Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.models import ParsedStdInfo

from ..auth import require_role
from ..manager import get_manager_dep
from ._pipeline import safe_item_summary, safe_mark_items, safe_update_step

logger = logging.getLogger(__name__)
router = APIRouter(tags=["normalize"])

# ════════════════════════════════════════════════════════════════ 分隔
# 响应模型：与路由成功返回的字典键一一对应
# ════════════════════════════════════════════════════════════════ 分隔


class NormalizeResultItem(BaseModel):
    """单条规范化结果：源文件路径与新文件名。"""

    source_path: str
    new_filename: str


class NormalizeResponse(BaseModel):
    """文件规范化响应：逐条源路径与新文件名的映射。"""

    results: list[NormalizeResultItem]


def _dict_to_parsed(item: dict) -> ParsedStdInfo:
    """JSON dict → ParsedStdInfo，供 normalize_files_stream 使用。"""
    logical_code = item.get("logical_code", "")
    number = item.get("number", 0)
    year = item.get("year", 0)

    # 前置校验：禁止占位符和非法零值静默入库，接口返回400
    if logical_code == "" or logical_code is None:
        logger.error(
            "规范化失败: source_path=%s, logical_code=%r, number=%s, year=%s",
            item.get("source_path"),
            logical_code,
            number,
            year,
        )
        raise HTTPException(status_code=400, detail="logical_code is required")
    if number == 0:
        logger.error(
            "规范化失败: source_path=%s, logical_code=%r, number=%s, year=%s",
            item.get("source_path"),
            logical_code,
            number,
            year,
        )
        raise HTTPException(status_code=400, detail="standard number cannot be zero")
    if year == 0:
        logger.error(
            "规范化失败: source_path=%s, logical_code=%r, number=%s, year=%s",
            item.get("source_path"),
            logical_code,
            number,
            year,
        )
        raise HTTPException(status_code=400, detail="standard year cannot be zero")

    return ParsedStdInfo(
        raw_filename=item.get("name", item.get("full_path", "")),
        logical_code=logical_code,
        number=number,
        year=year,
        std_name=item.get("standard_name", item.get("std_name", "")),
        part=item.get("part"),
        num_prefix=item.get("num_prefix", ""),
        num_suffix=item.get("num_suffix", ""),
        language=item.get("language", ""),
        ext=item.get("ext", ".pdf"),
        source_path=item.get("source_path", item.get("full_path", "")),
    )


def _item_number(item: dict) -> str:
    """规范化入参 → 逐条状态的键（与扫描/查询阶段同一口径：代号+编号+年）。"""
    code = str(item.get("logical_code") or "").strip()
    number = str(item.get("number") or "").strip()
    year = str(item.get("year") or "").strip()
    if code and number:
        return f"{code} {number}-{year}" if year else f"{code} {number}"
    return str(item.get("source_path") or item.get("name") or "")


@router.post("/api/normalize", response_model=NormalizeResponse)
@require_role("admin")
def normalize_files(
    request: Request,
    items: list[dict] = Body(..., embed=True),
    run_id: str = Body(..., embed=True),
    mgr=Depends(get_manager_dep),
):
    """计算规范文件名。通过 StandardManager 统一入口。"""
    # 更新管道：进入规范化阶段（失败只记日志，不阻断）
    safe_update_step(
        mgr.pipeline_store, run_id, "normalize", "running", 60, step_results={"count": len(items)}
    )
    # D-01：规范化失败此前只抛 400 整批失败、失败明细恒 unknown；先按条目建状态，
    # 单条校验失败落 `failed + parse_error`（保留 HTTP 400 的既有契约）。
    safe_mark_items(
        mgr,
        run_id,
        [
            {"standard_number": _item_number(it), "standard_name": it.get("standard_name", ""), "status": "normalizing"}
            for it in items
            if _item_number(it)
        ],
    )
    started = time.monotonic()

    try:
        parsed_list = []
        for item in items:
            try:
                parsed_list.append(_dict_to_parsed(item))
            except HTTPException:
                safe_mark_items(
                    mgr,
                    run_id,
                    [
                        {
                            "standard_number": _item_number(item),
                            "status": "failed",
                            "reason_code": "parse_error",
                            # i18n-allow: 逐条失败原因原文（进 API/DB reason 字段，契约中文）
                            "reason": "缺少可解析的标准号要素（代号/编号/年份）",
                        }
                    ],
                )
                raise
        norm_results = mgr.normalize_files_stream(parsed_list)
        elapsed_ms = int((time.monotonic() - started) * 1000)
        results = [{"source_path": r["source"], "new_filename": r["normalized"]} for r in norm_results]
        # 逐条置 normalized（名称取规范化后的新文件名；失败条目保持 failed 不被覆盖）
        safe_mark_items(
            mgr,
            run_id,
            [
                {
                    "standard_number": parsed.get_full_number(),
                    "standard_name": parsed.std_name or parsed.get_full_number(),
                    "status": "normalized",
                    "duration_ms": 0,
                }
                for parsed in parsed_list
                if parsed.get_full_number()
            ],
        )
        summary = safe_item_summary(mgr, run_id) or {}
        mgr.pipeline_store.update_step(
            run_id,
            "normalize",
            "completed",
            80,
            step_results={
                "count": len(results),
                "results": results,
                "elapsed_ms": elapsed_ms,
                "items_written": summary.get("total", 0),
            },
        )
    except Exception as exc:
        mgr.pipeline_store.update_step(
            run_id,
            "normalize",
            "failed",
            60,
            error=str(exc),
        )
        raise

    return {"results": results}
