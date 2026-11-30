# 模块：项目//流水线_脚本
"""自动管道的链路指标接线（颗粒度审计批次4 T-02）。

生产证据：`pipeline_runs` 30 天仅 3 行——只有 Web `/api/scan` 会 `create()`，
自动管道（`pilotstd/manager/facade/_auto.py`）走另一入口、从未创建 run，于是
"查询→下载→规范化→归档"整链在任务监控页不可见。

本模块把「创建 run / 记阶段 / 结束 run」收敛为三个**不抛异常**的小函数，
自动管道按阶段调用即可获得与 Web 管道一致的 `stage_metrics`/`outcome` 口径：

- `start_run(store, trigger)`：创建 run，失败返回 None（观测失败不阻断业务）；
- `record_stage(store, run_id, step, counts=...)`：复用 `PipelineRunStore.update_step`；
- `finish_run(store, run_id, outcome, error=...)`：写 run 终态；
- `outcome_from_counts(...)`：按计数判定 success/partial/failed 的公共规则。

`store` 允许为 None（facade 未接线 pipeline_store 的测试替身），全部函数 no-op。
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)


def start_run(store: Any, trigger: str = "auto") -> Optional[str]:
    """创建一条自动管道的 run 记录；store 不可用或写库失败时返回 None。"""
    if store is None:
        # facade 未接线 pipeline_store（测试替身/旧调用方）：观测整体降级为 no-op
        return None
    try:
        # trigger 区分 web/auto/manual：链路视图据此回答"这条 run 是哪条入口产生的"
        run_id = store.create(trigger=trigger)
    except Exception as exc:  # noqa: BLE001 - 观测失败不得阻断管道
        logger.warning("pipeline metrics: create run failed: %s", exc, exc_info=True)
        return None
    return str(run_id) if run_id else None


def record_scan_stage(store: Any, run_id: Optional[str], total: int) -> None:
    """扫描阶段：记录文件总数（自动管道与 Web 扫描同口径）。"""
    record_stage(store, run_id, "scan", counts={"total": total}, progress=20)


def record_query_stage(store: Any, run_id: Optional[str], stats: Any) -> None:
    """查询阶段：记录 total/found/downloadable/not_found（stats 允许缺字段）。"""
    record_stage(
        store,
        run_id,
        "query",
        counts={
            "total": getattr(stats, "total", 0),
            "found": getattr(stats, "found", 0),
            "downloadable": getattr(stats, "downloadable", 0),
            "not_found": getattr(stats, "not_found", 0),
        },
        progress=40,
    )


def record_download_stage(store: Any, run_id: Optional[str], stats: Any) -> None:
    """下载阶段：success/failed/skipped（skipped 取 `skipped_exists` 口径）。"""
    record_stage(
        store,
        run_id,
        "download",
        counts={
            "success": getattr(stats, "success", 0),
            "failed": getattr(stats, "failed", 0),
            "skipped": getattr(stats, "skipped_exists", 0),
        },
        progress=60,
    )


def record_archive_stage(store: Any, run_id: Optional[str], result: Optional[dict[str, Any]]) -> None:
    """归档阶段：moved/failed/skipped_exists/conflict_pending（阶段终态由 store 推导）。"""
    payload = result or {}
    record_stage(
        store,
        run_id,
        "archive",
        counts={
            "moved": int(payload.get("moved", 0) or 0),
            "failed": int(payload.get("failed", 0) or 0),
            "skipped_exists": int(payload.get("skipped_exists", 0) or 0),
            "conflict_pending": int(payload.get("conflict_pending", 0) or 0),
        },
        progress=100,
    )


def record_stage(
    store: Any,
    run_id: Optional[str],
    step: str,
    counts: Optional[dict[str, Any]] = None,
    progress: int = 0,
    error: str = "",
) -> None:
    """记录一个阶段完成（耗时由 `PipelineRunStore.update_step` 自动折算）。"""
    if store is None or not run_id:
        return
    try:
        payload = _numeric_payload(counts)
        store.update_step(
            run_id,
            step,
            "failed" if error else "completed",
            progress,
            step_results=payload or None,
            error=error,
        )
    except Exception as exc:  # noqa: BLE001 - 观测失败不得阻断管道
        logger.warning("pipeline metrics: record stage %s failed: %s", step, exc, exc_info=True)


def finish_run(
    store: Any,
    run_id: Optional[str],
    outcome: str = "success",
    error: str = "",
) -> None:
    """结束自动管道 run（写 outcome/finished_at）。"""
    if store is None or not run_id:
        return
    try:
        # 失败不抛：链路指标是旁路可观测性，不能反过来让一次批处理失败
        store.finish_run(run_id, outcome, error=error)
    except Exception as exc:  # noqa: BLE001 - 观测失败不得阻断管道
        logger.warning("pipeline metrics: finish run failed: %s", exc, exc_info=True)


def outcome_from_counts(succeeded: int = 0, failed: int = 0, processed: int = 0) -> str:
    """按计数判定 run 终态：有失败且有成功=partial；全失败=failed；否则 success。"""
    succeeded = max(0, int(succeeded or 0))
    failed = max(0, int(failed or 0))
    processed = max(processed or 0, succeeded + failed)
    if failed <= 0:
        return "success"
    if succeeded > 0:
        return "partial"
    return "failed" if processed > 0 else "success"


def _numeric_payload(counts: Optional[dict[str, Any]]) -> dict[str, int]:
    """把阶段计数收敛为纯数字 dict（忽略非数字值，避免把对象写进 step_results）。"""
    if not isinstance(counts, dict):
        return {}
    payload: dict[str, int] = {}
    for key, value in counts.items():
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            payload[str(key)] = int(value)
    return payload
