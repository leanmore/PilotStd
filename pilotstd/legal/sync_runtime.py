"""法规同步运行期辅助（调度入口/暂停收尾/完成收口），从 sync.py 拆出守 G-010。"""

# 约定：
# 一、调度入口只处理本来源的未完成 run、full 后追平、已完成 full 基线；不偷偷跑全量。
# 二、暂停/失败必须写 pause_reason 并同步 task_state；circuit_break 不自动续跑。
# 三、终态收口统一刷新来源态/双见证；full 完成进入 fill→sxx 追平；reconcile 完成记成功与漂移率。
# 四、generation 只在来源态/窗口参数真正变化时由 transition 单条 UPDATE bump。

from __future__ import annotations

import json
from typing import Any, cast

from . import sync_repository as repo
from .alerts import record_alert
from .drift_sampler import apply_reconcile_drift_rate
from .freshness import (
    ensure_source_state,
    get_source_state,
    mark_reconcile_success,
    refresh_source_conclusions,
    set_catchup_state,
    transition_source_state,
)


def run_scheduled_incremental(service: Any) -> dict[str, Any]:
    """调度入口：paused 未完成 run 优先续跑；有 full 未追平先追平；否则新建增量。"""
    db, source = service._db, service._source
    unfinished = repo.find_unfinished_run(db, source)
    # 已有未完成 run 时调度只续跑或报忙，禁止新建并发 run 以免重复抓取。
    if unfinished is not None:
        # circuit_break 必须人工处理，调度不得自动续跑；只返回忙态待人工确认。
        if unfinished["status"] == "paused" and unfinished.get("pause_reason") != "circuit_break":
            return cast("dict[str, Any]", service.resume_run(unfinished["id"]))
        summary = repo.run_summary(db, unfinished["id"])
        summary["busy"] = True
        return summary
    # 无 completed full 时调度不偷偷首次覆盖，也不自动启动全量；留待人工先跑 full。
    # 没有 completed full 时只返回 skipped，避免首次覆盖假完整或把残缺来源当基线。
    if not repo.has_completed_full(db, source):
        return {"status": "skipped_no_full_baseline"}
    # full 后追平优先于日常增量：先 fill（只补缺）再 sxx（比对），两阶段串行分日。
    if get_source_state(db, source).catchup_state in ("fill_pending", "sxx_pending"):
        return cast("dict[str, Any]", service.run_post_full_catchup())
    from .sync import compute_incremental_window

    start, end = compute_incremental_window(
        db,
        today=service._today(),
        lookback_days=service._lookback_days,
        overlap_days=service._overlap_days,
        source_site=source,
    )
    return cast("dict[str, Any]", service.run_new("incremental", window_start=start, window_end=end))


def run_scheduled_reconcile(service: Any) -> dict[str, Any]:
    """调度入口：无未完成 run、已有 completed full 时新建 reconcile 对账。"""
    db, source = service._db, service._source
    unfinished = repo.find_unfinished_run(db, source)
    # 同来源有未完成 run 时只返回忙，不新建对账以免与全量/增量并发。
    if unfinished is not None:
        summary = repo.run_summary(db, unfinished["id"])
        summary["busy"] = True
        return summary
    # 无 completed full 时定时 reconcile 跳过并告警，不把不完整来源当正式对账。
    if not repo.has_completed_full(db, source):
        record_alert(db, source, "reconcile_skipped", "reconcile skipped: no completed full", now=service._now())
        return {"status": "skipped_no_full_baseline"}
    return cast("dict[str, Any]", service.run_new("reconcile"))


def stop_run(service: Any, run_id: int, status: str, reason: str, pause_reason: str = "") -> dict[str, Any]:
    """把 run 置 paused/failed，写原因、同步 task_state、刷新结论并告警。"""
    db, source, now = service._db, service._source, service._now()
    finished = "" if status == "paused" else now
    repo.update_run(
        db,
        run_id,
        status=status,
        last_error=str(reason)[:2000],
        finished_at=finished,
        pause_reason=pause_reason if status == "paused" else "",
        now=now,
    )
    if status == "paused":
        # task_state 与 pause_reason 同刻变更；transition 单条 UPDATE bump generation。
        task_map = {
            "daily_cap": "paused_daily_cap",
            "circuit_break": "paused_circuit_break",
            "max_jobs": "skipped",
            "pending": "skipped",
            "transient": "skipped",
        }
        transition_source_state(db, source, task_state=task_map.get(pause_reason, "skipped"), now=now)
        refresh_source_conclusions(db, source, now=now)
    run = repo.get_run(db, run_id)
    # reconcile 是主检测路径：暂停/失败必须告警；熔断告警全局优先留痕。
    if run is not None and (run["mode"] == "reconcile" or pause_reason == "circuit_break"):
        kind = (
            "circuit_break"
            if pause_reason == "circuit_break"
            else ("reconcile_failed" if status == "failed" else "reconcile_paused")
        )
        record_alert(db, source, kind, str(reason)[:500], now=now)
    return repo.run_summary(db, run_id)


def finalize_run(service: Any, run_id: int, status: str) -> dict[str, Any]:
    """终态收口：state/period/task 同步、双见证刷新、full→追平、reconcile 成功/漂移率。"""
    db, source, now = service._db, service._source, service._now()
    # 首建/完成即按当前 generation 落两见证结论；X3 首建 generation=0 不得全员 stale。
    state = ensure_source_state(db, source, now=now)
    if (
        state.reconcile_period_days != service._reconcile_period_days
        or state.detail_rotation_days != service._detail_rotation_days
    ):
        transition_source_state(
            db,
            source,
            reconcile_period_days=service._reconcile_period_days,
            detail_rotation_days=service._detail_rotation_days,
            now=now,
        )
    transition_source_state(db, source, task_state="scheduled", now=now)
    refresh_source_conclusions(db, source, now=now)
    run = repo.get_run(db, run_id)
    notes = json.loads(str(run["notes_json"] or "{}")) if run else {}
    mode = str(run["mode"] or "") if run else ""
    if status == "completed" and mode == "full":
        # 全量完成即进入待追平：先 fill 再 sxx；不改变 usable_until，因此不 bump generation。
        set_catchup_state(db, source, "fill_pending", now=now)
    if mode == "reconcile":
        if status == "completed":
            mark_reconcile_success(db, source, now=now)
        phase = str(notes.get("catchup_phase") or "")
        if status == "completed" and phase == "fill":
            set_catchup_state(db, source, "sxx_pending", now=now)
        elif status == "completed" and phase == "sxx":
            set_catchup_state(db, source, "done", now=now)
        checked = int(notes.get("drift_checked") or 0)
        detected = int(notes.get("drift_detected") or 0)
        # 单周期 reconcile 检出漂移≥5% 直接降级，不等每周抽样；fill 阶段不触发。
        if phase != "fill" and checked:
            apply_reconcile_drift_rate(db, source, detected=detected, checked=checked, now=now)
    return repo.run_summary(db, run_id)
