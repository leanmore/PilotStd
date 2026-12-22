"""v6.4 抓取层新鲜度契约：双见证 usable_until、state_generation 与使用层闸门（纯逻辑+小 SQL 助手）。"""

# 契约：
# 一、使用层只看 witness_conclusion 的 usable_until/based_on_generation，不读 drift_mode/task_state/窗口。
# 二、来源态/窗口参数任何变化都在单条 UPDATE 内 state_generation+=1；旧代结论立刻 stale。
# 三、usable_until 为唯一新鲜度字段；null 或过期即不可用，不设第二个阈值。
# 四、coverage_annotation 非空只影响 finding 处置（部分覆盖/人工复核），不改变 allowed。
# 五、存储层每文档每见证一行，usable_until 与 based_on_generation 同一行读取，避免跨字段撕裂。
# 六、gate 只产出使用层决策；不写抓取层表，不把现查写回 list_at/detail_at/status。

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Mapping

from pilotstd.core.status import Status

from .repository import now_iso

_logger = logging.getLogger(__name__)

HEALTHY = "healthy"
DEGRADED = "degraded"
PENDING_HEALTHY = "pending_healthy"
DRIFT_MODES = (HEALTHY, DEGRADED, PENDING_HEALTHY)
SCHEDULED = "scheduled"
TASK_STATES = ("scheduled", "paused_daily_cap", "paused_circuit_break", "skipped", "disabled")
BLOCKING_TASK_STATES = ("paused_circuit_break", "disabled")
LIST_WITNESS = "list"
DETAIL_WITNESS = "detail"


@dataclass(frozen=True, slots=True)
class SourceState:
    """来源级状态；generation 仅作版本号，不是额外新鲜度尺。"""

    source_site: str
    drift_mode: str = HEALTHY
    task_state: str = SCHEDULED
    state_generation: int = 0
    degraded_at: str = ""
    reconcile_period_days: int = 7
    detail_rotation_days: int = 30
    last_successful_reconcile_at: str = ""
    catchup_state: str = ""


@dataclass(frozen=True, slots=True)
class WitnessConclusion:
    """抓取层唯一对外折算法：每文档每见证一条。"""

    witness_type: str
    usable_until: str | None
    at: str
    coverage_annotation: str | None
    based_on_generation: int


@dataclass(frozen=True, slots=True)
class GateDecision:
    """使用层准入结果；partial 只影响 finding 处置，不反向改 allowed。"""

    allowed: bool
    reason: str
    partial_coverage: bool = False
    requires_human_review: bool = False
    confidence_penalty: int = 0
    adopted_witness: str | None = None


def _dt(value: str | None) -> datetime | None:
    """解析本地 ISO 时间；空值/坏值视为无见证，避免拿未验证时间放行。"""
    # 空值直接视为无见证，避免把空时间当有效窗口。
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except ValueError:
        # 坏时间戳不能当新鲜见证；记告警后按无见证处理，避免静默吞掉格式漂移。
        _logger.warning("invalid freshness timestamp: %r", value)
        return None


def _iso(value: datetime) -> str:
    return value.isoformat(timespec="seconds")


def _plus(value: str, days: int) -> str | None:
    """在已有时间上加天数；无见证返回 None（而不是 now 或 1970 占位）。"""
    base = _dt(value)
    return _iso(base + timedelta(days=days)) if base is not None else None


def _min_time(left: str | None, right: str | None) -> str | None:
    """取两时间中较早者；单边为空时返回另一边（宽限覆盖时刻/硬上界）。"""
    if left is None:
        return right
    if right is None:
        return left
    left_dt, right_dt = _dt(left), _dt(right)
    if left_dt is None or right_dt is None:
        return left
    return left if left_dt <= right_dt else right


def _is_flip(list_at: str, detail_at: str) -> bool:
    """flip(d) 唯一定义：list_at > detail_at；相等归 detail，不算 flip。"""
    # 缺任一见证不能算 flip，避免无时间的文档被误转 list。
    if not list_at or not detail_at:
        return False
    list_dt, detail_dt = _dt(list_at), _dt(detail_at)
    if list_dt is None or detail_dt is None:
        return False
    return list_dt > detail_dt


def derive_conclusions(
    state: SourceState,
    *,
    list_at: str,
    detail_at: str,
    coverage_annotation: str | None = None,
    detail_covered_at: str = "",
) -> dict[str, WitnessConclusion]:
    """按 v6.4 §5.7/§5.8 把窗口/降级/flip/断供/宽限全部折算为两条结论。"""
    gen = state.state_generation
    list_until: str | None = None
    detail_until: str | None = None
    list_ann = coverage_annotation
    detail_ann = coverage_annotation
    list_window = int(state.reconcile_period_days) + 1
    detail_window = int(state.detail_rotation_days) + 1
    if state.drift_mode == HEALTHY:
        list_until = _plus(list_at, list_window)
    elif state.drift_mode == DEGRADED:
        # 降级后旧 list 只保留有限宽限；上限不得超出降级时刻+轮转周期。
        bound = _plus(state.degraded_at, int(state.detail_rotation_days)) if state.degraded_at else None
        detail_dt, degraded_dt = _dt(detail_at), _dt(state.degraded_at)
        covered = detail_covered_at or (
            detail_at
            if detail_at and detail_dt is not None and degraded_dt is not None and detail_dt >= degraded_dt
            else ""
        )
        # 仅当旧 list 见证存在才给宽限；无见证不得凭空造可用。
        if list_at and bound:
            list_until = _min_time(covered, bound) if covered else bound
        # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
        list_ann = coverage_annotation or "降级宽限·旧列表见证"
        # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
        detail_ann = coverage_annotation or "降级轮转中"
    elif state.drift_mode == PENDING_HEALTHY:
        # 双跑：已 flip 文档转 list；未 flip 文档只能靠 detail，不能只把 list 置空。
        if _is_flip(list_at, detail_at):
            list_until = _plus(list_at, list_window)
        else:
            # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
            list_ann = coverage_annotation or "有漏检窗口"
        # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
        detail_ann = coverage_annotation or ("降级轮转中" if not _is_flip(list_at, detail_at) else coverage_annotation)
    detail_until = _plus(detail_at, detail_window)
    # 断供/人工停用：list 见证立即作废；已有 detail 见证仍只按自身窗口折算。
    if state.task_state in BLOCKING_TASK_STATES:
        list_until = None
        # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
        list_ann = coverage_annotation or "断供"
    return {
        LIST_WITNESS: WitnessConclusion(LIST_WITNESS, list_until, list_at, list_ann, gen),
        DETAIL_WITNESS: WitnessConclusion(DETAIL_WITNESS, detail_until, detail_at, detail_ann, gen),
    }


def witness_fresh(
    witness: WitnessConclusion | Mapping[str, Any],
    *,
    now: str | datetime,
    current_generation: int,
) -> bool:
    """使用层新鲜闸：窗口有效且 generation 匹配；不读 drift_mode/task_state。"""
    if isinstance(witness, Mapping):
        usable_until = witness.get("usable_until")
        generation = int(witness.get("based_on_generation", -1))
    else:
        usable_until = witness.usable_until
        generation = witness.based_on_generation
    now_dt = now if isinstance(now, datetime) else _dt(now)
    until = _dt(usable_until)
    # 任一条件不满足都按不可信处理；不得退化为“无到期日=永久有效”。
    return bool(now_dt is not None and until is not None and now_dt <= until and generation == current_generation)


def evaluate_basis_gate(
    *,
    status: str,
    evidence_level: str,
    has_l2_positive_evidence: bool,
    witnesses: list[WitnessConclusion] | tuple[WitnessConclusion, ...],
    now: str | datetime,
    current_generation: int,
    applicability_match: bool = True,
    live_status: str | None = None,
    enabled_source: bool = True,
) -> GateDecision:
    """使用层固定四闸：status/证据/新鲜度/适用性；现查只加严、绝不放宽。"""
    # 适用性、启用范围、状态、证据按固定顺序判；失败原因显式返回便于审计。
    if not enabled_source:
        return GateDecision(False, "source_not_enabled")
    # 适用性不命中必须拒绝，避免把无关法规当依据。
    if not applicability_match:
        return GateDecision(False, "scope_not_matched")
    # 状态不是抓取层仲裁后的现行就必须拒绝，使用层不得自行放宽。
    if status != Status.ACTIVE.value:
        reason = (
            "unverifiable_status" if status in (Status.SUPERSEDED.value, Status.UNKNOWN.value) else "status_not_current"
        )
        return GateDecision(False, reason)
    # 证据闸只判存在性：必须 L2 正面证据；不在此看 detail_at 是否过期（交新鲜闸）。
    if evidence_level != "L2" or not has_l2_positive_evidence:
        return GateDecision(False, "no_l2_positive_evidence")
    fresh = [w for w in witnesses if witness_fresh(w, now=now, current_generation=current_generation)]
    # 没有新鲜见证时不得放行；即使现查成功也不放宽（现查结果只能更保守）。
    if not fresh:
        return GateDecision(False, "stale_witness")
    # 优先采用 detail 见证（L2 文本时刻），否则采用 list 见证。
    adopted = next((w for w in fresh if w.witness_type == DETAIL_WITNESS), fresh[0])
    # 现查只加严：抓取层已放行但现查非现行时，拒绝并说明保守覆盖。
    if live_status is not None and live_status != Status.ACTIVE.value:
        return GateDecision(False, "live_check_more_conservative", adopted_witness=adopted.witness_type)
    partial = adopted.coverage_annotation is not None
    return GateDecision(
        True,
        "ok_partial" if partial else "ok",
        partial_coverage=partial,
        requires_human_review=partial,
        confidence_penalty=1 if partial else 0,
        adopted_witness=adopted.witness_type,
    )


def ensure_source_state(db: Any, source_site: str, *, now: str | None = None) -> SourceState:
    """按 X3：首建 state_generation=0；不因建态把已有结论全判 stale。"""
    stamp = now or now_iso()
    db.execute(
        "INSERT OR IGNORE INTO legal_source_state (source_site, created_at, updated_at) VALUES (?, ?, ?)",
        (source_site, stamp, stamp),
    )
    return get_source_state(db, source_site)


def get_source_state(db: Any, source_site: str) -> SourceState:
    """读来源态；缺行时按初值 0 返回但不隐式写库。"""
    row = db.fetchone("SELECT * FROM legal_source_state WHERE source_site=?", (source_site,))
    if row is None:
        return SourceState(source_site=source_site)
    return SourceState(
        source_site=source_site,
        drift_mode=str(row["drift_mode"] or HEALTHY),
        task_state=str(row["task_state"] or SCHEDULED),
        state_generation=int(row["state_generation"] or 0),
        degraded_at=str(row["degraded_at"] or ""),
        reconcile_period_days=int(row["reconcile_period_days"] or 7),
        detail_rotation_days=int(row["detail_rotation_days"] or 30),
        last_successful_reconcile_at=str(row["last_successful_reconcile_at"] or ""),
        catchup_state=str(row["catchup_state"] or ""),
    )


def set_catchup_state(db: Any, source_site: str, value: str, *, now: str | None = None) -> SourceState:
    """更新 full 后追平阶段；它不影响 usable_until，因此不 bump generation。"""
    ensure_source_state(db, source_site, now=now)
    db.execute(
        "UPDATE legal_source_state SET catchup_state=?, updated_at=? WHERE source_site=?",
        (value, now or now_iso(), source_site),
    )
    return get_source_state(db, source_site)


def mark_reconcile_success(db: Any, source_site: str, *, now: str | None = None) -> None:
    """reconcile completed 时记成功时刻，供 1.5×周期无成功 reconcile 告警判断。"""
    stamp = now or now_iso()
    ensure_source_state(db, source_site, now=stamp)
    db.execute(
        "UPDATE legal_source_state SET last_reconcile_at=?, last_successful_reconcile_at=?, updated_at=? "
        "WHERE source_site=?",
        (stamp, stamp, stamp, source_site),
    )


def transition_source_state(
    db: Any,
    source_site: str,
    *,
    drift_mode: str | None = None,
    task_state: str | None = None,
    reconcile_period_days: int | None = None,
    detail_rotation_days: int | None = None,
    degraded_at: str | None = None,
    now: str | None = None,
) -> SourceState:
    """改来源态/窗口参数：单条 UPDATE 同步 state_generation+=1；无变化不 bump。"""
    current = ensure_source_state(db, source_site, now=now)
    new_drift = current.drift_mode if drift_mode is None else drift_mode
    new_task = current.task_state if task_state is None else task_state
    new_period = current.reconcile_period_days if reconcile_period_days is None else int(reconcile_period_days)
    new_rotation = current.detail_rotation_days if detail_rotation_days is None else int(detail_rotation_days)
    new_degraded = current.degraded_at if degraded_at is None else degraded_at
    if new_drift not in DRIFT_MODES:
        raise ValueError(f"unknown drift_mode: {new_drift}")
    if new_task not in TASK_STATES:
        raise ValueError(f"unknown task_state: {new_task}")
    # 无实际变化时不得无故 bump；否则每次读态都会误伤所有结论。
    if (new_drift, new_task, new_period, new_rotation, new_degraded) == (
        current.drift_mode,
        current.task_state,
        current.reconcile_period_days,
        current.detail_rotation_days,
        current.degraded_at,
    ):
        return current
    stamp = now or now_iso()
    db.execute(
        "UPDATE legal_source_state SET drift_mode=?, task_state=?, state_generation=state_generation+1, "
        "degraded_at=?, reconcile_period_days=?, detail_rotation_days=?, updated_at=? WHERE source_site=?",
        (new_drift, new_task, new_degraded, new_period, new_rotation, stamp, source_site),
    )
    return get_source_state(db, source_site)


def refresh_source_conclusions(
    db: Any,
    source_site: str,
    *,
    now: str | None = None,
    coverage_by_doc: Mapping[int, str | None] | None = None,
    detail_covered_at_by_doc: Mapping[int, str] | None = None,
) -> int:
    """按当前来源态重算全部文档全部见证；可重跑，写后代结论原子带 generation。"""
    state = ensure_source_state(db, source_site, now=now)
    stamp = now or now_iso()
    rows = db.fetchall(
        "SELECT v.legal_document_id, v.list_at, v.detail_at, v.coverage_annotation, d.raw_status_code, v.next_check_at "
        "FROM legal_validity v JOIN legal_document d ON d.id=v.legal_document_id WHERE d.source_site=?",
        (source_site,),
    )
    coverage_by_doc = coverage_by_doc or {}
    detail_covered_at_by_doc = detail_covered_at_by_doc or {}
    for row in rows:
        doc_id = int(row["legal_document_id"])
        ann = coverage_by_doc.get(doc_id) or (str(row["coverage_annotation"] or "") or None)
        # 列表 sxx 为空时标“null-sxx-待核”，提示使用层走 detail 复检而非把空行当变更。
        if ann is None and row["raw_status_code"] in (None, ""):
            # i18n-allow: 抓取层内部覆盖标注，供审计与 finding 处置，不是 UI 文案
            ann = "null-sxx-待核"
        conclusions = derive_conclusions(
            state,
            list_at=str(row["list_at"] or ""),
            detail_at=str(row["detail_at"] or ""),
            coverage_annotation=ann,
            detail_covered_at=detail_covered_at_by_doc.get(doc_id, ""),
        )
        for witness in conclusions.values():
            db.execute(
                "INSERT INTO legal_witness_conclusion (legal_document_id, witness_type, usable_until, at, "
                "coverage_annotation, based_on_generation, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(legal_document_id, witness_type) DO UPDATE SET usable_until=excluded.usable_until, "
                "at=excluded.at, coverage_annotation=excluded.coverage_annotation, "
                "based_on_generation=excluded.based_on_generation, updated_at=excluded.updated_at",
                (
                    doc_id,
                    witness.witness_type,
                    witness.usable_until,
                    witness.at,
                    witness.coverage_annotation,
                    witness.based_on_generation,
                    stamp,
                ),
            )
    return len(rows)


def read_witness_conclusions(
    db: Any, source_site: str, document_id: int, *, now: str | None = None
) -> tuple[list[WitnessConclusion], int]:
    """单次 JOIN 查询当前 generation 与两见证行；不拆字段分次读，避免状态翻转撕裂。"""
    state = ensure_source_state(db, source_site, now=now)
    rows = db.fetchall(
        "SELECT c.witness_type, c.usable_until, c.at, c.coverage_annotation, c.based_on_generation, "
        "s.state_generation AS current_generation FROM legal_witness_conclusion c "
        "JOIN legal_document d ON d.id=c.legal_document_id "
        "JOIN legal_source_state s ON s.source_site=d.source_site "
        "WHERE d.source_site=? AND c.legal_document_id=?",
        (source_site, document_id),
    )
    generation = int(rows[0]["current_generation"]) if rows else state.state_generation
    return (
        [
            WitnessConclusion(
                witness_type=str(r["witness_type"]),
                usable_until=str(r["usable_until"]) if r["usable_until"] is not None else None,
                at=str(r["at"] or ""),
                coverage_annotation=str(r["coverage_annotation"]) if r["coverage_annotation"] is not None else None,
                based_on_generation=int(r["based_on_generation"] or 0),
            )
            for r in rows
        ],
        generation,
    )
