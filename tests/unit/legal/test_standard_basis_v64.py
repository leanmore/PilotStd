"""P2 标准依据提供器：单一见证、无 drift_mode、generation 失效与同一使用层闸门。"""

from __future__ import annotations

from pilotstd.legal.freshness import witness_fresh
from tests.unit.legal.test_sync_p1b import NOW, _fresh_db


def _insert_validity(
    db,
    number: str,
    *,
    status: str = "现行",
    checked: str = "2026-12-20T00:00:00+08:00",
    next_check: str = "2027-01-17T00:00:00+08:00",
) -> None:
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, last_checked_at, next_check_at, last_status) "
        "VALUES (?, ?, ?, ?, ?)",
        (number, status, checked, next_check, status),
    )


def test_standard_basis_single_witness_gate_and_generation(tmp_path) -> None:
    from pilotstd.legal.standard_basis import (
        build_standard_witness,
        bump_standard_basis_generation,
        check_standard_basis,
        set_standard_basis_enabled,
    )

    db = _fresh_db(tmp_path)
    try:
        _insert_validity(db, "GB/T 1.1-2020")
        decision = check_standard_basis(db, "GB/T 1.1-2020", now=NOW)
        assert decision.allowed and decision.adopted_witness == "standard"
        assert decision.partial_coverage is False
        witness, gen, _row = build_standard_witness(db, "GB/T 1.1-2020", now=NOW)
        assert witness is not None and witness.witness_type == "standard"
        assert witness.usable_until == "2027-01-17T00:00:00+08:00" and gen == 0
        # generation bump 后旧见证 stale；新读见证带新 generation 才可放行。
        assert bump_standard_basis_generation(db, now=NOW) == 1
        assert witness_fresh(witness, now=NOW, current_generation=1) is False  # based_on 0 != current 1
        new_w, new_gen, _ = build_standard_witness(db, "GB/T 1.1-2020", now=NOW)
        assert new_w is not None and new_gen == 1 and new_w.based_on_generation == 1
        assert check_standard_basis(db, "GB/T 1.1-2020", now=NOW).allowed
        # disabled：task_state 只允许 scheduled/disabled，bump generation，闸门拒绝。
        assert set_standard_basis_enabled(db, False, now=NOW) == 2
        disabled = check_standard_basis(db, "GB/T 1.1-2020", now=NOW)
        assert not disabled.allowed and disabled.reason == "source_not_enabled"
        assert set_standard_basis_enabled(db, True, now=NOW) == 3
        assert check_standard_basis(db, "GB/T 1.1-2020", now=NOW).allowed
    finally:
        db.close()


def test_standard_basis_rejects_noncurrent_expired_or_no_evidence(tmp_path) -> None:
    from pilotstd.legal.standard_basis import FAR_FUTURE, check_standard_basis

    db = _fresh_db(tmp_path)
    try:
        _insert_validity(db, "GB/T 1.1-2020", status="已废止")
        assert not check_standard_basis(db, "GB/T 1.1-2020", now=NOW).allowed
        _insert_validity(db, "GB/T 2.1-2020", next_check="2026-12-20T00:00:00+08:00")
        expired = check_standard_basis(db, "GB/T 2.1-2020", now=NOW)
        assert not expired.allowed and expired.reason == "stale_witness"
        _insert_validity(db, "GB/T 3.1-2020", checked="")
        no_evidence = check_standard_basis(db, "GB/T 3.1-2020", now=NOW)
        assert not no_evidence.allowed and no_evidence.reason == "no_l2_positive_evidence"
        # 无明确到期日（next_check_at 为空）→ 远期常量；实际失效靠 generation bump。
        _insert_validity(db, "GB/T 4.1-2020", next_check="")
        far = check_standard_basis(db, "GB/T 4.1-2020", now=NOW)
        assert far.allowed
        from pilotstd.legal.standard_basis import build_standard_witness

        witness, _gen, _row = build_standard_witness(db, "GB/T 4.1-2020", now=NOW)
        assert witness is not None and witness.usable_until == FAR_FUTURE
        # 不存在的标准不能放行。
        missing = check_standard_basis(db, "GB/T 999999-2099", now=NOW)
        assert not missing.allowed and missing.reason == "not_found"
    finally:
        db.close()


def test_standard_basis_does_not_enter_drift_mode(tmp_path) -> None:
    from pilotstd.legal.freshness import get_source_state
    from pilotstd.legal.standard_basis import STANDARD_BASIS_SOURCE, bump_standard_basis_generation

    db = _fresh_db(tmp_path)
    try:
        bump_standard_basis_generation(db, now=NOW)
        state = get_source_state(db, STANDARD_BASIS_SOURCE)
        # 只使用 task_state/generation；不要求 degraded/pending_healthy 生命周期。
        assert state.drift_mode == "healthy" and state.task_state in ("scheduled", "disabled")
        assert state.state_generation == 1
    finally:
        db.close()
