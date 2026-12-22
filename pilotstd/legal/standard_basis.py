"""标准依据提供器（单一见证）：只读 standards/standard_validity，不套 drift_mode 三态。"""

# 约定（v6.4 §8 / X4 / F1）：
# 一、标准线是抓取层的另一条数据线；提供器只读现有标准库/时效数据，不改标准主表/标准链。
# 二、单一见证 type="standard"：usable_until 由 standard_validity 的现行状态与到期/下次检查派生；
#    不进入 drift_mode 三态、不要求 list/detail 双见证。
# 三、state_generation 只在来源配置/标准公告刷新时 bump；陈旧结论由 based_on_generation 失效。
# 四、仍须过使用层同一闸门：status=现行 + 有 L2 证据 + fresh witness + 适用性/来源启用。
# 五、无明确到期日的推荐性标准：next_check_at 为空时 usable_until 用远期常量，实际失效靠 generation。

from __future__ import annotations

from datetime import datetime
from typing import Any

from pilotstd.core.status import Status, normalize_status

from .freshness import GateDecision, WitnessConclusion, evaluate_basis_gate, get_source_state
from .repository import now_iso

STANDARD_BASIS_SOURCE = "standard_basis"
FAR_FUTURE = "9999-12-31T23:59:59+08:00"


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
) -> GateDecision:
    """标准依据使用层闸门：status 现行 + L2 证据 + fresh standard witness + 适用性。"""
    witness, generation, row = build_standard_witness(db, standard_number, now=now)
    # 无 validity 行不能当现行；显式 not_found，不伪造 L2 证据。
    if row is None or witness is None:
        return GateDecision(False, "not_found")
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
