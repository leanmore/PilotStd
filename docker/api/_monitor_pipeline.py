# 容器//监控—链路（管道运行）只读接口
"""链路级只读视图（颗粒度审计批次4 T-02/T-04 的数据源）。

生产证据：`pipeline_runs` 30 天仅 3 行、无 download/normalize/archive 阶段——因为只有
Web `/api/scan` 会创建 run，自动管道没接链路指标。批次4 起：

- `pipeline_runs` 增 `stage_metrics`（每阶段 started/finished/duration/counts）、`outcome`、
  `finished_at`、`trigger`（迁移 v81）；自动管道经 `pilotstd/task/pipeline_metrics.py` 接线；
- 本模块提供**只读**的 run 列表 / run 阶段详情，供 `/monitor/tasks` 的「链路」区块消费。

口径：`outcome` 为 run 终态（success/partial/failed/stopped/interrupted）；历史行
没有 outcome，按 `unknown` 返回（**不把历史成功猜成 success**）。阶段耗时由
`PipelineRunStore.update_step` 自动折算，本模块只读取与排序，不做任何写操作。

**与主线 0.243 `pipeline_items` 的整合（2026-12-01）**：主线 v80 已建逐条状态子表
`pipeline_items` 并提供 `PipelineItemStore.summary()`（批级 `by_status`/succeeded/failed/
batch_status）。本模块不重复建表，直接在 run 视图里**复用该汇总**：
- run 级附 `items_summary`（批级逐条口径）；
- `_ordered_stages` 用汇总的 `by_status` + 主线 `item_status.item_stage()` 反推各阶段
  「有多少条标准走到过该阶段」，作为阶段的 `items` 计数（与 stage_metrics 的阶段计数
  并存，前者是逐条口径、后者是阶段操作计数）。

早期版本 `pipeline_runs` 有 `step_results` 但没有 items（历史行），两种情况都按空处理。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import Depends, HTTPException, Query, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.task_reason import redact_error
from pilotstd.task.item_status import item_stage

from ..auth import require_role
from ..manager import get_manager_dep
from ._pipeline import safe_item_summary

logger = logging.getLogger(__name__)
router = APIRouter(tags=["monitor"])

# 阶段展示顺序（链路语义顺序；历史/新增阶段按出现顺序追加在后）
_STAGE_ORDER = ("scan", "query", "download", "normalize", "archive")


class PipelineStageItem(BaseModel):
    """单个阶段的链路指标：状态、起止时间、耗时与计数。"""

    step: str
    status: str = "unknown"
    started_at: str | None = None
    finished_at: str | None = None
    duration_ms: int | None = None
    counts: dict[str, int] = {}
    error: str | None = None
    # 逐条口径（复用主线 `pipeline_items` 汇总的 by_status）：有多少条标准走到过该阶段。
    # 与 counts（阶段操作计数）并存，二者不同口径，前端可分别展示。
    items: int | None = None


class PipelineRunItem(BaseModel):
    """一次批处理的链路摘要。"""

    run_id: str
    current_step: str
    status: str
    outcome: str
    trigger: str = ""
    progress: int = 0
    created_at: str = ""
    updated_at: str = ""
    finished_at: str | None = None
    duration_ms: int | None = None
    stages: list[PipelineStageItem] = []
    error_summary: str | None = None
    # 主线 v80 `pipeline_items` 的批级汇总（逐条状态分布/succeeded/failed/batch_status）；
    # None = 该 run 无逐条数据（历史行或未接线），空 dict = 有表但无条目。
    items_summary: dict[str, Any] | None = None


class PipelineRunsResponse(BaseModel):
    """链路运行列表（limit/offset 分页）。"""

    total: int
    limit: int
    offset: int
    items: list[PipelineRunItem]


class PipelineRunDetailResponse(PipelineRunItem):
    """链路运行详情：在摘要基础上附原始 step_results（阶段明细下钻）。"""

    step_results: dict[str, Any] = {}


def _parse_time(value: Any) -> Optional[datetime]:
    """解析链路时间戳（兼容本地 `YYYY-MM-DD HH:MM:SS` 与带时区 ISO）。"""
    if not value or not isinstance(value, str):
        return None
    # 历史列 created_at/updated_at 由 pipeline_store 以本地时间空格格式写入；
    # 阶段指标与 finished_at 用带时区 ISO —— 两种格式都要能算耗时，否则链路视图出现 "-"。
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        # 非法时间不阻断链路视图：该时间戳按"不可解析"处理（耗时显示 "-"），并留痕便于排查
        logger.info("pipeline timestamp unparsable: %r (%s)", text, exc)
        return None
    if parsed.tzinfo is None:
        # 无时区按 UTC 处理（与 task_health.parse_ts 同口径，避免本机时区把差值放大/缩小）
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _duration_ms(started: Any, finished: Any) -> Optional[int]:
    """两个时间戳之间的毫秒差；任一不可解析返回 None。"""
    begin = _parse_time(started)
    end = _parse_time(finished)
    if begin is None or end is None:
        return None
    return max(0, int((end - begin).total_seconds() * 1000))


def _stage_metrics(row: dict[str, Any]) -> dict[str, Any]:
    """解析 `stage_metrics` JSON；损坏/缺失按空对象处理（历史行不可统计）。

    历史 run（v79 之前）没有阶段指标，返回空 dict 让前端显示「历史批次不可统计」，
    而不是把"没有数据"误读成"全部阶段 0 耗时"。
    """
    raw = row.get("stage_metrics") or "{}"
    try:
        parsed: Any = json.loads(raw)
    except (json.JSONDecodeError, TypeError) as exc:
        logger.warning(  # i18n-allow: 内部日志
            "pipeline stage_metrics 损坏，按空对象返回: run_id=%s (%s)",
            row.get("run_id"),
            exc,
        )
        parsed = None
    return parsed if isinstance(parsed, dict) else {}


def _item_counts_by_stage(items_summary: Optional[dict[str, Any]]) -> dict[str, int]:
    """把主线 `pipeline_items` 汇总的 `by_status` 折算成阶段 → 条数。

    复用主线 `item_status.item_stage()` 的**唯一**状态→阶段映射（不在这里另写一份），
    只统计链路语义阶段（_STAGE_ORDER）；`failed`/未知状态归 `other`，不塞进某个阶段
    （失败条数由 `items_summary.failed` 单独给出，避免"失败也走到归档"的误读）。
    """
    by_status = (items_summary or {}).get("by_status")
    if not isinstance(by_status, dict):
        return {}
    counts: dict[str, int] = {}
    for status, value in by_status.items():
        if not isinstance(value, int) or value <= 0:
            continue
        stage = item_stage(str(status))
        if stage in _STAGE_ORDER:
            counts[stage] = counts.get(stage, 0) + value
    return counts


def _ordered_stages(
    metrics: dict[str, Any], items_summary: Optional[dict[str, Any]] = None
) -> list[dict[str, Any]]:
    """按链路语义顺序排列阶段；未识别阶段追加在已知阶段之后。

    `items_summary`（主线 `pipeline_items` 批级汇总）用于给每个阶段补 `items`
    逐条计数；历史 run 没有 items 时该字段为 None（不伪造）。
    """
    stage_items = _item_counts_by_stage(items_summary)
    names = [name for name in _STAGE_ORDER if name in metrics]
    names += [name for name in metrics if name not in _STAGE_ORDER]
    stages: list[dict[str, Any]] = []
    for name in names:
        raw = metrics.get(name)
        if not isinstance(raw, dict):
            continue
        counts = raw.get("counts")
        stages.append(
            {
                "step": name,
                "status": str(raw.get("status") or "unknown"),
                "started_at": raw.get("started_at"),
                "finished_at": raw.get("finished_at"),
                "duration_ms": raw.get("duration_ms"),
                "counts": {str(k): int(v) for k, v in (counts or {}).items() if isinstance(v, int)},
                "error": redact_error(raw.get("error")) or None,
                "items": stage_items.get(name),
            }
        )
    return stages


def _run_item(
    row: dict[str, Any],
    *,
    include_results: bool = False,
    items_summary: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """DB 行 → 链路摘要 item（outcome 空串=历史未知；错误摘要脱敏）。"""
    metrics = _stage_metrics(row)
    outcome = str(row.get("outcome") or "").strip().lower() or "unknown"
    finished_at = row.get("finished_at")
    item: dict[str, Any] = {
        "run_id": str(row.get("run_id") or ""),
        "current_step": str(row.get("current_step") or ""),
        "status": str(row.get("status") or ""),
        "outcome": outcome,
        "trigger": str(row.get("trigger") or ""),
        "progress": int(row.get("progress") or 0),
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
        "finished_at": finished_at,
        "duration_ms": _duration_ms(row.get("created_at"), finished_at or row.get("updated_at")),
        "stages": _ordered_stages(metrics, items_summary),
        "error_summary": redact_error(row.get("error_message")) or None,
        "items_summary": items_summary,
    }
    if include_results:
        # 下钻用原始阶段结果：非法 JSON 不让整个只读接口 500，降级为空对象并留痕
        try:
            step_results: Any = json.loads(row.get("step_results") or "{}")
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning(  # i18n-allow: 内部日志
                "pipeline step_results 解析失败: run_id=%s (%s)",
                row.get("run_id"),
                exc,
            )
            step_results = None
        item["step_results"] = step_results if isinstance(step_results, dict) else {}
    return item


@router.get("/api/monitor/pipeline-runs", response_model=PipelineRunsResponse)
@require_role("admin")
def get_monitor_pipeline_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    mgr=Depends(get_manager_dep),
):
    """只读查询最近批处理的链路摘要（按创建时间倒序，含各阶段耗时/计数）。"""
    data = mgr.pipeline_store.list_runs(limit=limit, offset=offset)
    items = []
    for row in data["items"]:
        row_dict = dict(row)
        # 逐条汇总来自主线 v80 的 `pipeline_items`（复用 PipelineItemStore，不重复建表）；
        # 未接线/历史行返回 None，链路视图仍可用（阶段性指标独立存在）。
        items.append(_run_item(row_dict, items_summary=safe_item_summary(mgr, row_dict.get("run_id"))))
    return {
        "total": data["total"],
        "limit": data["limit"],
        "offset": data["offset"],
        "items": items,
    }


@router.get("/api/monitor/pipeline-runs/{run_id}", response_model=PipelineRunDetailResponse)
@require_role("admin")
def get_monitor_pipeline_run_detail(
    request: Request,
    run_id: str,
    mgr=Depends(get_manager_dep),
):
    """只读查询单次批处理的阶段耗时/计数与原始阶段结果（下钻用）。"""
    row = mgr.pipeline_store.get(run_id)
    if row is None:
        raise HTTPException(status_code=404, detail="pipeline run not found")
    return _run_item(
        dict(row),
        include_results=True,
        items_summary=safe_item_summary(mgr, run_id),
    )
