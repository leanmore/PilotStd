"""标准依据提供器（单一见证）：只读 standards/standard_validity，不套 drift_mode 三态。"""

# 约定（v6.4 §8 / X4 / F1）：
# 一、标准线是抓取层的另一条数据线；提供器只读现有标准库/时效数据，不改标准主表/标准链。
# 二、单一见证 type="standard"：usable_until 由 standard_validity 的现行状态与到期/下次检查派生；
#    不进入 drift_mode 三态、不要求 list/detail 双见证。
# 三、state_generation 只在来源配置/标准公告刷新时 bump；陈旧结论由 based_on_generation 失效。
# 四、仍须过使用层同一闸门：status=现行 + 有 L2 证据 + fresh witness + 适用性/来源启用。
# 五、无明确到期日的推荐性标准：next_check_at 为空时 usable_until 用远期常量，实际失效靠 generation。

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from pilotstd.core.status import Status, normalize_status

from .freshness import GateDecision, WitnessConclusion, evaluate_basis_gate, get_source_state
from .repository import now_iso

STANDARD_BASIS_SOURCE = "standard_basis"
FAR_FUTURE = "9999-12-31T23:59:59+08:00"
MANDATORY_SCOPE = "mandatory"
RECOMMENDED_SCOPE = "recommended"
UNKNOWN_SCOPE = "unknown"
ADOPTION_BASES = frozenset(
    {
        "law_reference",
        "mandatory_standard_reference",
        "enterprise_declaration",
        "contract",
        "enterprise_document",
    }
)


def ensure_standard_basis_state(db: Any, *, now: str | None = None) -> int:
    """确保标准依据来源态存在；只使用 task_state/generation，不触碰 drift_mode 生命周期。"""
    from .freshness import ensure_source_state

    state = ensure_source_state(db, STANDARD_BASIS_SOURCE, now=now)
    return state.state_generation


def bump_standard_basis_generation(
    db: Any, *, now: str | None = None, reason: str = "standard_announcement_refresh"
) -> int:
    """标准公告/来源配置刷新后 bump generation；旧 based_on_generation 结论立即 stale。"""
    stamp = now or now_iso()
    ensure_standard_basis_state(db, now=stamp)
    db.execute(
        "UPDATE legal_source_state SET state_generation=state_generation+1, updated_at=? WHERE source_site=?",
        (stamp, STANDARD_BASIS_SOURCE),
    )
    _ = reason
    row = db.fetchone("SELECT state_generation FROM legal_source_state WHERE source_site=?", (STANDARD_BASIS_SOURCE,))
    return int(row["state_generation"]) if row else 0


def bump_standard_basis_generation_on_conn(conn: Any, *, now: str | None = None) -> int:
    """公告落库事务内 bump standard basis generation；与公告写入同成同败。"""
    stamp = now or now_iso()
    # 首次公告刷新即从 1 开始：旧 gen0 结论立即 stale；已有行原子 +1。
    conn.execute(
        "INSERT INTO legal_source_state (source_site, state_generation, created_at, updated_at) "
        "VALUES (?, 1, ?, ?) ON CONFLICT(source_site) DO UPDATE SET "
        "state_generation=state_generation+1, updated_at=excluded.updated_at",
        (STANDARD_BASIS_SOURCE, stamp, stamp),
    )
    row = conn.execute(
        "SELECT state_generation FROM legal_source_state WHERE source_site=?", (STANDARD_BASIS_SOURCE,)
    ).fetchone()
    return int(row["state_generation"]) if row is not None else 0


def set_standard_basis_enabled(db: Any, enabled: bool, *, now: str | None = None) -> int:
    """来源配置启用/禁用：task_state 只允许 scheduled/disabled，并 bump generation。"""
    stamp = now or now_iso()
    ensure_standard_basis_state(db, now=stamp)
    new_state = "scheduled" if enabled else "disabled"
    row = db.fetchone("SELECT task_state FROM legal_source_state WHERE source_site=?", (STANDARD_BASIS_SOURCE,))
    # 目标状态未变化时不重复 bump generation，避免无配置变化也让旧结论 stale。
    if row is not None and str(row["task_state"] or "") == new_state:
        return ensure_standard_basis_state(db, now=stamp)
    db.execute(
        "UPDATE legal_source_state SET task_state=?, state_generation=state_generation+1, updated_at=? "
        "WHERE source_site=?",
        (new_state, stamp, STANDARD_BASIS_SOURCE),
    )
    return ensure_standard_basis_state(db, now=stamp)


def classify_standard_scope(standard_number: str) -> str:
    """按标准号前缀判定 P2-B 范围：GB 强制、GB/T 与 GB/Z 推荐，其余未确认。"""
    compact = re.sub(r"\s+", "", str(standard_number or "")).upper()
    # GB/T、GB/Z 是推荐性；先判再判 GB 强制，避免把推荐性误当强制。
    if compact.startswith(("GB/T", "GB/Z")):
        return RECOMMENDED_SCOPE
    if re.match(r"^GB\d", compact):
        return MANDATORY_SCOPE
    return UNKNOWN_SCOPE


def resolve_standard_scope(
    standard_number: str,
    *,
    scope_override: str = "",
    scope_evidence: str = "",
    adoption_basis: str = "",
    adoption_evidence: str = "",
) -> tuple[bool, str]:
    """确认强制/被引用范围；推荐性必须带被引用/采用依据，未知范围必须带范围证据。"""
    override = str(scope_override or "").strip().lower()
    # 人工/外部证据覆盖标准号前缀时必须给范围证据，不能无凭证把未知标准说成强制。
    if override:
        # scope_override 必须附范围证据，避免无凭证把未知标准说成强制。
        if not str(scope_evidence or "").strip():
            return False, "scope_evidence_missing"
        if override not in (MANDATORY_SCOPE, RECOMMENDED_SCOPE):
            return False, "scope_unverifiable"
        scope = override
    else:
        scope = classify_standard_scope(standard_number)
    if scope == MANDATORY_SCOPE:
        return True, "mandatory"
    if scope == RECOMMENDED_SCOPE:
        # 推荐性标准仅在“被法规/强标引用、声明采用、合同约定或企业文件引用”且有凭证时可用。
        if adoption_basis in ADOPTION_BASES and str(adoption_evidence or "").strip():
            return True, "adopted_recommended"
        return False, "recommended_not_referenced"
    # 非 GB/GB-T 标准无法仅凭编号确认强制或被引用，保持 unverifiable。
    return False, "scope_unverifiable"


def derive_standard_usable_until(row: Any) -> str | None:
    """按 standard_validity 现行态与 next_check_at 派生单见证截止时刻。"""
    status = normalize_status(str(row["status"] or ""))
    # 非现行一律不可用；被代替/废止/未知不得作为依据，不能靠时间或现象放宽。
    if status != Status.ACTIVE.value:
        return None
    next_check = str(row["next_check_at"] or "")
    # 有下次检查截止则可信至该时刻；无明确到期（如推荐性标准）用远期常量 + generation 失效。
    if next_check:
        return next_check
    return FAR_FUTURE


def build_standard_witness(
    db: Any, standard_number: str, *, now: str | None = None
) -> tuple[WitnessConclusion | None, int, Any]:
    """单条 JOIN 读 standard_validity 与当前 generation，产出唯一 standard 见证。"""
    stamp = now or now_iso()
    ensure_standard_basis_state(db, now=stamp)
    row = db.fetchone(
        "SELECT v.*, s.state_generation AS current_generation FROM standard_validity v "
        "JOIN legal_source_state s ON s.source_site=? WHERE v.standard_number=?",
        (STANDARD_BASIS_SOURCE, standard_number),
    )
    generation = int(row["current_generation"]) if row is not None else ensure_standard_basis_state(db, now=stamp)
    if row is None:
        return None, generation, None
    witness = WitnessConclusion(
        witness_type="standard",
        usable_until=derive_standard_usable_until(row),
        at=str(row["last_checked_at"] or ""),
        coverage_annotation=None,
        based_on_generation=generation,
    )
    return witness, generation, row


def check_standard_basis(
    db: Any,
    standard_number: str,
    *,
    now: str,
    applicability_match: bool = True,
    enabled_source: bool = True,
    live_status: str | None = None,
    scope_override: str = "",
    scope_evidence: str = "",
    adoption_basis: str = "",
    adoption_evidence: str = "",
) -> GateDecision:
    """标准依据使用层闸门：强制/被引用范围 + status + L2 证据 + witness + 适用性。"""
    witness, generation, row = build_standard_witness(db, standard_number, now=now)
    # 无 validity 行不能当现行；显式 not_found，不伪造 L2 证据。
    if row is None or witness is None:
        return GateDecision(False, "not_found")
    scope_ok, scope_reason = resolve_standard_scope(
        standard_number,
        scope_override=scope_override,
        scope_evidence=scope_evidence,
        adoption_basis=adoption_basis,
        adoption_evidence=adoption_evidence,
    )
    # 强制或被引用范围未确认时拒绝；不能仅凭标准现行就把它当强制依据放行。
    if not scope_ok:
        return GateDecision(False, scope_reason)
    status = normalize_status(str(row["status"] or ""))
    # 标准依据来源被配置禁用时，闸门必须拒绝；disabled 是唯一被 provider 读取的 task_state。
    state = get_source_state(db, STANDARD_BASIS_SOURCE)
    source_enabled = bool(enabled_source) and state.task_state != "disabled"
    # 证据存在性：现行行 + 有 last_checked_at（既有 L2 检查链写入的有效性事实）；不看是否过期。
    has_l2 = bool(str(row["last_checked_at"] or "")) and status == Status.ACTIVE.value
    try:
        parsed_now: datetime | str = datetime.fromisoformat(now)
    except ValueError:
        # 非法 now 直接拒绝闸门，避免把错误时间当有效当前时间放行。
        return GateDecision(False, "invalid_now")
    return evaluate_basis_gate(
        status=status,
        evidence_level="L2" if has_l2 else "L1",
        has_l2_positive_evidence=has_l2,
        witnesses=[witness],
        now=parsed_now,
        current_generation=generation,
        applicability_match=applicability_match,
        enabled_source=source_enabled,
        live_status=live_status,
    )
