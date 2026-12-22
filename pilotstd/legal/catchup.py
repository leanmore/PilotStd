"""全量完成后的两类一次性追平：先填充期追平（reconcile 只补缺），再首次 sxx 对比。"""

# 约定：
# 一、full completed 才允许追平；追平阶段存 source_state.catchup_state，不 bump generation。
# 二、分日由既有 daily_cap 暂停/续跑天然拆分；逐文档 list_at 由 reconcile 单独写。
# 三、先 fill（只补缺失）completed 后再 sxx（列表 sxx 比对）；不允许两阶段同一窗口叠加。
# 四、追平未完成时拒绝直接启动日常增量，避免拿残留缺口开始日增。

from __future__ import annotations

from typing import Any, cast

from . import sync_repository as repo
from .freshness import get_source_state

PENDING_STATES = ("fill_pending", "sxx_pending")


def run_post_full_catchup(service: Any, *, max_jobs: int | None = None) -> dict[str, Any]:
    """执行下一段追平：fill_pending→fill reconcile，sxx_pending→sxx compare reconcile。"""
    db, source = service._db, service._source
    # 没有 completed full 基线就拒绝追平，避免把填充期/残缺数据当完整。
    if not repo.has_completed_full(db, source):
        raise ValueError("post-full catchup requires a completed full baseline")
    state = get_source_state(db, source)
    if state.catchup_state not in PENDING_STATES:
        return {"status": "none", "catchup_state": state.catchup_state or "done"}
    unfinished = repo.find_unfinished_run(db, source)
    # 暂停的追平 run 必须续跑，不能另建 run 丢掉游标；circuit_break 交人工，不自动续。
    if unfinished is not None:
        # 仅暂停的追平 run 允许自动续跑；circuit_break 必须人工确认，不能自动继续。
        if unfinished["status"] == "paused" and unfinished.get("pause_reason") != "circuit_break":
            return cast("dict[str, Any]", service.resume_run(unfinished["id"], max_jobs=max_jobs))
        summary = repo.run_summary(db, unfinished["id"])
        summary["busy"] = True
        return summary
    phase = "fill" if state.catchup_state == "fill_pending" else "sxx"
    return cast(
        "dict[str, Any]",
        service.run_new("reconcile", max_jobs=max_jobs, notes={"catchup_phase": phase}),
    )
