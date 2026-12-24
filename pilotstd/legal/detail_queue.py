"""统一 detail 复检队列：sxx=4 到期、null-sxx、reconcile 漂移确认、degraded 轮转。"""

# 约定：
# 一、按 legal_document_id 去重；优先级只在抓取层使用，使用层不感知这些枚举。
# 二、sxx=4 到期最优先；drift_confirm 当天确认性复检最多占 daily_cap 的 drift_ratio。
# 三、抽样 detail 只写 last_sampled_at，绝不刷 detail_at/evidence。
# 四、确认性 detail 成功后才可写唯一 status/evidence/detail_at；本模块不联网。

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from pilotstd.core.status import Status

from .freshness import DEGRADED, PENDING_HEALTHY, get_source_state
from .repository import now_iso

_logger = logging.getLogger(__name__)


def _dt(value: str | None) -> datetime | None:
    """解析 ISO 时间；空值/坏值返回 None 由调用方按到期/未知处理。"""
    # 空值直接返回 None，避免把空时间当有效见证或误判已到期。
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        # 坏时间戳按到期/无见证处理并告警，避免静默当作已确认新鲜。
        _logger.warning("invalid detail queue timestamp: %r", value)
        return None


def _due(value: str | None, now: datetime) -> bool:
    parsed = _dt(value)
    return parsed is None or parsed <= now


def build_detail_queue(db: Any, source_site: str, *, now: str | None = None) -> list[dict[str, Any]]:
    """返回按优先级/到期排序的去重 detail 复检队列（纯读，不修改数据库）。"""
    stamp = now or now_iso()
    now_dt = _dt(stamp)
    if now_dt is None:
        raise ValueError("invalid now")
    state = get_source_state(db, source_site)
    rows = db.fetchall(
        "SELECT v.*, d.raw_status_code, d.source_site, d.validity_status AS doc_status "
        "FROM legal_validity v JOIN legal_document d ON d.id=v.legal_document_id WHERE d.source_site=?",
        (source_site,),
    )
    queue: dict[int, dict[str, Any]] = {}
    for row in rows:
        doc_id = int(row["legal_document_id"])
        raw = str(row["raw_status_code"] or "")
        annotation = str(row["coverage_annotation"] or "")
        status = str(row["status"] or "")
        next_check = str(row["next_check_at"] or "")
        list_at = str(row["list_at"] or "")
        detail_at = str(row["detail_at"] or "")
        list_dt = _dt(list_at)
        detail_dt = _dt(detail_at)
        degraded_dt = _dt(state.degraded_at)
        next_dt = _dt(next_check)
        next_due = next_dt is not None and next_dt <= now_dt
        null_due = detail_dt is None or detail_dt <= now_dt - timedelta(days=int(state.detail_rotation_days))
        item: dict[str, Any] | None = None
        # 1) sxx=4 到期：按生效日（next_check_at）最优先，不因样本/轮转被挤掉。
        if raw == "4" and _due(next_check, now_dt):
            item = {"kind": "sxx4_due", "priority": 0, "next_check_at": next_check}
        # 2) null-sxx 或缺失 sxrq：保守待核并进 detail；healthy 下也按轮转窗口兜底。
        elif (raw == "" or annotation.startswith("null-sxx")) and (next_due or null_due):
            item = {"kind": "null_sxx", "priority": 1, "next_check_at": next_check or stamp}
        # 3) reconcile 列表不一致已把 status 置待核并置 next_check_at：detail 确认后才可回写。
        elif status == Status.PENDING.value and next_check and _due(next_check, now_dt):
            item = {"kind": "drift_confirm", "priority": 1, "next_check_at": next_check}
        # 4) degraded 轮转：未被首轮 detail 覆盖的文档走 bulk 档。
        elif state.drift_mode == DEGRADED and (
            detail_dt is None or (state.degraded_at and degraded_dt is not None and detail_dt < degraded_dt)
        ):
            item = {"kind": "degraded_rotation", "priority": 2, "next_check_at": next_check or stamp}
        # 5) pending_healthy 双跑：未 flip 文档继续 detail 轮转；flip 后改由 list。
        elif state.drift_mode == PENDING_HEALTHY and (list_dt is None or detail_dt is None or list_dt <= detail_dt):
            item = {"kind": "degraded_rotation", "priority": 2, "next_check_at": next_check or stamp}
        if item is None:
            continue
        item.update(
            {
                "legal_document_id": doc_id,
                "source_site": source_site,
                "list_at": list_at,
                "detail_at": detail_at,
                "next_check_at": str(row["next_check_at"] or ""),
            }
        )
        if doc_id not in queue or item["priority"] < queue[doc_id]["priority"]:
            queue[doc_id] = item
    return sorted(
        queue.values(),
        key=lambda i: (
            int(i["priority"]),
            str(i["next_check_at"]),
            str(i.get("detail_at") or ""),
            int(i["legal_document_id"]),
        ),
    )


def plan_detail_batch(
    queue: list[dict[str, Any]], *, daily_cap: int, drift_ratio: float = 0.10
) -> list[dict[str, Any]]:
    """按总池容量选批：drift_confirm 当天确认数不超过 daily_cap*drift_ratio。"""
    cap = max(0, int(daily_cap))
    drift_cap = max(0, int(cap * max(0.0, float(drift_ratio))))
    selected: list[dict[str, Any]] = []
    drift_used = 0
    for item in queue:
        if len(selected) >= cap:
            break
        # 漂移确认只占每日池有界比例；超额项留待后续窗口，不改其待核状态。
        if item.get("kind") == "drift_confirm" and drift_used >= drift_cap:
            continue
        selected.append(item)
        if item.get("kind") == "drift_confirm":
            drift_used += 1
    return selected


def record_detail_confirmation(
    db: Any,
    document_id: int,
    *,
    status: str,
    evidence: str,
    at: str | None = None,
    evidence_level: str = "L2",
    next_check_at: str = "",
) -> None:
    """确认性 detail 成功后写唯一 status/evidence/detail_at；列表路径不得调用。"""
    stamp = at or now_iso()
    db.execute(
        "UPDATE legal_validity SET status=?, last_status=?, evidence=?, evidence_level=?, last_checked_at=?, "
        "next_check_at=?, detail_at=?, coverage_annotation='' WHERE legal_document_id=?",
        (status, status, evidence, evidence_level, stamp, next_check_at, stamp, document_id),
    )


def mark_detail_sampled(db: Any, document_id: int, *, at: str | None = None) -> None:
    """校验性抽样只记 last_sampled_at；绝不碰 detail_at/evidence/status。"""
    stamp = at or now_iso()
    db.execute("UPDATE legal_validity SET last_sampled_at=? WHERE legal_document_id=?", (stamp, document_id))
