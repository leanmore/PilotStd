"""法规来源运行期监控：无成功 reconcile 超期与 degraded 宽限上界告警。"""

# 约定：
# 一、熔断告警优先：存在开放 circuit_break 告警时抑制 reconcile 过期提醒，避免噪音。
# 二、1.5×reconcile_period_days 无成功 reconcile → 告警（不自动改状态）。
# 三、degraded 宽限上界（degraded_at + detail_rotation_days）后仍未被 detail 覆盖 → 告警人工介入。

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from .alerts import has_open_alert, record_alert
from .freshness import DEGRADED, get_source_state

_logger = logging.getLogger(__name__)


def _dt(value: str | None) -> datetime | None:
    """解析 ISO 时间；空值/坏值返回 None 由告警判定按无起点处理。"""
    # 空时间返回 None，避免把无起点当成已成功 reconcile 的计时。
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        # 坏时间不能当可靠起点；告警后按无时间处理，避免静默吞格式问题。
        _logger.warning("invalid monitor timestamp: %r", value)
        return None


def check_reconcile_staleness(db: Any, source_site: str, *, now: str, period_days: int | None = None) -> int | None:
    """超过 1.5×周期无成功 reconcile 时写告警；熔断开放时直接抑制。"""
    state = get_source_state(db, source_site)
    if state.task_state == "paused_circuit_break" or has_open_alert(db, source_site, "circuit_break"):
        return None
    period = int(period_days or state.reconcile_period_days or 7)
    now_dt = _dt(now)
    if now_dt is None:
        return None
    last = _dt(state.last_successful_reconcile_at)
    if last is None:
        row = db.fetchone("SELECT created_at FROM legal_source_state WHERE source_site=?", (source_site,))
        last = _dt(str(row["created_at"] or "")) if row else None
    # 从未建态/无起点时不制造假过期；由首次 reconcile 成功后开始计时。
    if last is None or now_dt <= last + timedelta(days=period * 1.5):
        return None
    if has_open_alert(db, source_site, "reconcile_stale"):
        return None
    _logger.warning("legal reconcile stale source=%s period_days=%s", source_site, period)
    return record_alert(
        db,
        source_site,
        "reconcile_stale",
        f"no successful reconcile for > {period * 1.5:g} days",
        now=now,
        payload={"period_days": period, "last_successful_reconcile_at": state.last_successful_reconcile_at},
    )


def check_degraded_grace(db: Any, source_site: str, *, now: str) -> int:
    """degraded 宽限上界已过仍有未覆盖文档 → 告警；返回仍未覆盖篇数。"""
    state = get_source_state(db, source_site)
    # 非 degraded 或未记录降级时刻时无需宽限告警，避免制造假停摆。
    if state.drift_mode != DEGRADED or not state.degraded_at:
        return 0
    now_dt, degraded_dt = _dt(now), _dt(state.degraded_at)
    if now_dt is None or degraded_dt is None:
        return 0
    bound = degraded_dt + timedelta(days=int(state.detail_rotation_days))
    if now_dt <= bound:
        return 0
    rows = db.fetchall(
        "SELECT v.legal_document_id, v.detail_at FROM legal_validity v JOIN legal_document d "
        "ON d.id=v.legal_document_id WHERE d.source_site=?",
        (source_site,),
    )
    uncovered: list[int] = []
    for row in rows:
        detail_dt = _dt(str(row["detail_at"] or ""))
        # 宽限上界已过仍无 detail 或 detail 早于降级时刻：视为未被首轮轮转覆盖。
        if detail_dt is None or detail_dt < degraded_dt:
            uncovered.append(int(row["legal_document_id"]))
    if uncovered and not has_open_alert(db, source_site, "degraded_grace_expired"):
        record_alert(
            db,
            source_site,
            "degraded_grace_expired",
            "degraded grace upper bound passed with documents not covered by detail rotation",
            now=now,
            payload={"uncovered": len(uncovered)},
        )
    return len(uncovered)
