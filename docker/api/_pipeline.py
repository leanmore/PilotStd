"""管道进度写入的安全封装（体检 D-11）。

四个业务端点（archive/download/normalize/query）在进入各自阶段时写一次
"running" 进度。原实现各自 `try: ... except Exception: pass`——写失败时前端
进度条会停在中间态且无任何痕迹。

统一走本函数：失败只记日志，不阻断业务；日志留 run_id/step/status 以便排查。

2026-11-30 颗粒度审计（D-01~D-06）：同一封装也承载**逐条状态**写入
（`pipeline_runs.items` 子表）。逐条状态是"可观测性增强"，任何写入失败
都不得反过来搞挂下载/归档主链路，故与进度写入同款语义。
"""

import logging
from typing import Any, Iterable

logger = logging.getLogger(__name__)


def safe_update_step(
    store: Any, run_id: str, step: str, status: str, percent: int, **kwargs: Any
) -> None:
    """调用 `store.update_step`；异常只记日志，绝不向上抛。"""
    try:
        store.update_step(run_id, step, status, percent, **kwargs)
    except Exception as e:
        logger.info(
            "pipeline update skipped (run_id=%s, step=%s, status=%s): %s",
            run_id,
            step,
            status,
            e,
        )


def item_store_of(mgr: Any) -> Any | None:
    """取逐条状态存储（`mgr.pipeline_store.items`）；未接线/测试替身缺失时返回 None。"""
    store = getattr(mgr, "pipeline_store", None)
    items = getattr(store, "items", None)
    return items if items is not None else None


def safe_mark_items(mgr: Any, run_id: str | None, entries: Iterable[dict[str, Any]]) -> int:
    """批量写逐条状态；任何异常只记日志，返回实际写入条数（0 表示未接线/失败）。"""
    if not run_id:
        return 0
    store = item_store_of(mgr)
    if store is None:
        return 0
    # 物化一次：生成器/迭代器只允许消费一遍（调用方可能传推导式，内部还要判空）
    rows = list(entries)
    if not rows:
        return 0
    try:
        return int(store.mark_many(run_id, rows) or 0)
    except Exception as e:
        logger.info("pipeline items mark skipped (run_id=%s): %s", run_id, e)
        return 0


def safe_item_summary(mgr: Any, run_id: str | None) -> dict[str, Any] | None:
    """读批级逐条汇总；未接线/失败返回 None（调用方据此跳过展示，不影响主流程）。"""
    if not run_id:
        return None
    store = item_store_of(mgr)
    if store is None:
        return None
    try:
        return dict(store.summary(run_id))
    except Exception as e:
        logger.info("pipeline items summary skipped (run_id=%s): %s", run_id, e)
        return None


def safe_update_batch_status(mgr: Any, run_id: str | None, step: str, percent: int, **step_results: Any) -> str | None:
    """按逐条汇总把运行置为终态（completed/partial/failed，D-05）。

    只在**最后一个阶段**（归档）收尾时调用：`partial` 是批级派生状态，
    不能由某个阶段自身的结果决定（下载阶段 partial 之后还有规范化/归档）。
    `step_results` 会与 `item_summary` 合并进该阶段结果（update_step 按阶段整体替换，
    故两处必须一次写入，避免覆盖掉调用方的 count/results）。
    """
    summary = safe_item_summary(mgr, run_id)
    store = getattr(mgr, "pipeline_store", None)
    if store is None or not run_id:
        return None
    if not summary:
        # 无逐条存储（旧 manager/测试替身）：保持 0.241 及以前的行为（阶段 completed），
        # 不因为可观测性增强缺失而把运行卡在 running。
        safe_update_step(store, run_id, step, "completed", percent, step_results=dict(step_results))
        return "completed"
    batch = str(summary.get("batch_status") or "")
    payload = dict(step_results)
    payload["item_summary"] = summary
    safe_update_step(store, run_id, step, batch or "completed", percent, step_results=payload)
    return batch
