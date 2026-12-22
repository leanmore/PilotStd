"""v6.4 P1 修正：双见证契约、generation 失效、使用层闸门与漂移检测。"""

from __future__ import annotations

from datetime import date, datetime

from pilotstd.core.status import Status

TZ = "+08:00"
NOW = "2026-12-21T12:00:00+08:00"


def _db(tmp_path):
    from pilotstd.core.db import Database

    return Database(str(tmp_path / "fresh.db"))


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def test_migration_adds_freshness_schema_and_is_idempotent(tmp_path) -> None:
    from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS

    db = _db(tmp_path)
    try:
        validity_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(legal_validity)")}
        assert {"list_at", "detail_at", "last_sampled_at", "coverage_annotation"} <= validity_cols
        run_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(legal_sync_run)")}
        assert "pause_reason" in run_cols
        tables = {r["name"] for r in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"legal_source_state", "legal_witness_conclusion"} <= tables
        MIGRATIONS[CURRENT_SCHEMA_VERSION](db)
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_source_state")["n"] == 0
    finally:
        db.close()


def test_state_transition_bumps_generation_only_on_change(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state, transition_source_state

    db = _db(tmp_path)
    try:
        state = ensure_source_state(db, "flk", now=NOW)
        assert state.state_generation == 0
        assert transition_source_state(db, "flk", now=NOW).state_generation == 0
        degraded = transition_source_state(db, "flk", drift_mode="degraded", degraded_at=NOW, now=NOW)
        assert degraded.state_generation == 1 and degraded.drift_mode == "degraded"
        changed = transition_source_state(db, "flk", task_state="paused_circuit_break", now=NOW)
        assert changed.state_generation == 2
    finally:
        db.close()


def test_healthy_conclusions_initial_generation_zero_and_windows(tmp_path) -> None:
    from pilotstd.legal.freshness import derive_conclusions, ensure_source_state

    db = _db(tmp_path)
    try:
        state = ensure_source_state(db, "flk", now=NOW)
        got = derive_conclusions(
            state,
            list_at="2026-12-21T00:00:00+08:00",
            detail_at="2026-12-20T00:00:00+08:00",
        )
        assert got["list"].based_on_generation == 0
        assert got["list"].usable_until == "2026-12-29T00:00:00+08:00"
        assert got["detail"].usable_until == "2027-01-20T00:00:00+08:00"
        assert got["list"].coverage_annotation is None
    finally:
        db.close()


def test_degraded_generation_stales_old_and_grace_uses_min_bound(tmp_path) -> None:
    from pilotstd.legal.freshness import (
        derive_conclusions,
        ensure_source_state,
        evaluate_basis_gate,
        transition_source_state,
    )

    db = _db(tmp_path)
    try:
        state = ensure_source_state(db, "flk", now=NOW)
        list_at = "2026-12-20T00:00:00+08:00"
        detail_at = "2026-12-01T00:00:00+08:00"
        old = derive_conclusions(state, list_at=list_at, detail_at=detail_at)
        degraded = transition_source_state(db, "flk", drift_mode="degraded", degraded_at=NOW, now=NOW)
        got = derive_conclusions(
            degraded,
            list_at=list_at,
            detail_at=detail_at,
            detail_covered_at="2026-12-25T00:00:00+08:00",
        )
        assert got["list"].usable_until == "2026-12-25T00:00:00+08:00"
        assert got["list"].coverage_annotation is not None
        assert got["list"].based_on_generation == 1
        # 旧代 list 仍看似在窗口内，但 generation 落后不得放行。
        gate_old = evaluate_basis_gate(
            status=Status.ACTIVE.value,
            evidence_level="L2",
            has_l2_positive_evidence=True,
            witnesses=[old["list"]],
            now=NOW,
            current_generation=degraded.state_generation,
        )
        assert not gate_old.allowed and gate_old.reason == "stale_witness"
        # 宽限上界：降级时刻+30天；未覆盖时最晚只能到该上界。
        uncov = derive_conclusions(degraded, list_at=list_at, detail_at="")
        assert uncov["list"].usable_until == "2027-01-20T12:00:00+08:00"
    finally:
        db.close()


def test_pending_healthy_flip_and_detail_still_allows_unflipped(tmp_path) -> None:
    from pilotstd.legal.freshness import SourceState, derive_conclusions, evaluate_basis_gate

    state = SourceState(source_site="flk", drift_mode="pending_healthy", state_generation=4)
    flipped = derive_conclusions(
        state,
        list_at="2026-12-21T00:00:00+08:00",
        detail_at="2026-12-20T00:00:00+08:00",
    )
    assert flipped["list"].usable_until is not None
    unflipped = derive_conclusions(
        state,
        list_at="2026-12-20T00:00:00+08:00",
        detail_at="2026-12-20T00:00:00+08:00",
    )
    assert unflipped["list"].usable_until is None
    assert unflipped["detail"].usable_until is not None
    gate = evaluate_basis_gate(
        status=Status.ACTIVE.value,
        evidence_level="L2",
        has_l2_positive_evidence=True,
        witnesses=list(unflipped.values()),
        now=NOW,
        current_generation=4,
    )
    assert gate.allowed and gate.adopted_witness == "detail"
    assert gate.partial_coverage and gate.requires_human_review and gate.confidence_penalty == 1


def test_gate_rejections_and_annotation_obligation(tmp_path) -> None:
    from pilotstd.legal.freshness import SourceState, derive_conclusions, evaluate_basis_gate

    state = SourceState(source_site="flk", state_generation=2)
    witnesses = [
        derive_conclusions(state, list_at="2026-12-20T00:00:00+08:00", detail_at="2026-12-20T00:00:00+08:00")["detail"]
    ]
    base = {
        "status": Status.ACTIVE.value,
        "evidence_level": "L2",
        "has_l2_positive_evidence": True,
        "witnesses": witnesses,
        "now": NOW,
        "current_generation": 2,
    }
    assert evaluate_basis_gate(**base).allowed
    assert not evaluate_basis_gate(**{**base, "status": Status.PENDING.value}).allowed
    superseded = evaluate_basis_gate(**{**base, "status": Status.SUPERSEDED.value})
    assert not superseded.allowed and superseded.reason == "unverifiable_status"
    assert not evaluate_basis_gate(**{**base, "evidence_level": "L1"}).allowed
    assert not evaluate_basis_gate(**{**base, "has_l2_positive_evidence": False}).allowed
    assert not evaluate_basis_gate(**{**base, "now": "2027-02-01T00:00:00+08:00"}).allowed
    assert not evaluate_basis_gate(**{**base, "current_generation": 3}).allowed
    assert not evaluate_basis_gate(**{**base, "applicability_match": False}).allowed
    assert not evaluate_basis_gate(**{**base, "enabled_source": False}).allowed
    assert not evaluate_basis_gate(**{**base, "live_status": Status.WITHDRAWN_NORMALIZED.value}).allowed


def test_circuit_break_and_disabled_block_list_but_not_expired_detail(tmp_path) -> None:
    from pilotstd.legal.freshness import SourceState, derive_conclusions

    for task_state in ("paused_circuit_break", "disabled"):
        state = SourceState(source_site="flk", task_state=task_state, state_generation=1)
        got = derive_conclusions(
            state,
            list_at="2026-12-21T00:00:00+08:00",
            detail_at="2026-12-20T00:00:00+08:00",
        )
        assert got["list"].usable_until is None
        assert got["detail"].usable_until is not None
        assert got["detail"].based_on_generation == 1


def test_refresh_conclusions_persists_generation_and_reads_single_row(tmp_path) -> None:
    from pilotstd.legal.freshness import (
        ensure_source_state,
        read_witness_conclusions,
        refresh_source_conclusions,
        transition_source_state,
    )
    from pilotstd.legal.models import LegalDocumentRecord
    from pilotstd.legal.repository import upsert_document, upsert_validity

    db = _db(tmp_path)
    try:
        rec = LegalDocumentRecord(
            source_site="flk",
            source_doc_id="doc-1",
            title="测试法",
            doc_type="法律",
            issuing_authority="全国人大常委会",
            publish_date="2020-01-01",
            effective_date="2021-01-01",
            validity_status=Status.ACTIVE.value,
            raw_status_code="3",
            source_url="https://example.test/doc-1",
            flfg_code_id="110",
        )
        up = upsert_document(db, rec, now=NOW)
        upsert_validity(
            db,
            up.document_id,
            Status.ACTIVE.value,
            checked_at=NOW,
            detail_at="2026-12-20T00:00:00+08:00",
        )
        ensure_source_state(db, "flk", now=NOW)
        assert refresh_source_conclusions(db, "flk", now=NOW) == 1
        rows, gen = read_witness_conclusions(db, "flk", up.document_id, now=NOW)
        assert gen == 0 and {w.witness_type for w in rows} == {"list", "detail"}
        assert all(w.based_on_generation == 0 for w in rows)
        assert next(w for w in rows if w.witness_type == "detail").usable_until is not None
        transition_source_state(db, "flk", drift_mode="degraded", degraded_at=NOW, now=NOW)
        # 未重算前仍为旧 generation（stale）→ 重算后全部刷新为 gen1。
        old_rows, new_gen = read_witness_conclusions(db, "flk", up.document_id, now=NOW)
        assert new_gen == 1 and all(w.based_on_generation == 0 for w in old_rows)
        refresh_source_conclusions(db, "flk", now=NOW)
        new_rows, _ = read_witness_conclusions(db, "flk", up.document_id, now=NOW)
        assert all(w.based_on_generation == 1 for w in new_rows)
    finally:
        db.close()


def test_incremental_without_completed_full_is_rejected(tmp_path, monkeypatch) -> None:
    from pilotstd.legal.sync import LegalSyncService

    db = _db(tmp_path)
    try:
        svc = LegalSyncService(db, qps=0, sleep=lambda _s: None)
        try:
            svc.run_new("incremental")
            raise AssertionError("incremental should require completed full")
        except ValueError as exc:
            assert "completed full" in str(exc)
        assert svc.run_scheduled_incremental()["status"] == "skipped_no_full_baseline"
    finally:
        db.close()


def test_reconcile_detects_sxx_drift_and_null_schedules_detail(tmp_path) -> None:
    from pilotstd.legal.normalization import document_from_list_row
    from pilotstd.legal.reconcile import reconcile_existing_row
    from pilotstd.legal.repository import upsert_document, upsert_validity

    db = _db(tmp_path)
    try:
        row = {
            "bbbs": "b1",
            "title": "测试法",
            "gbrq": "2020-01-01",
            "sxrq": "2021-01-01",
            "sxx": 3,
            "zdjgName": "全国人大常委会",
            "flxz": "法律",
            "flfgCodeId": 110,
        }
        up = upsert_document(db, document_from_list_row(row, today=date(2026, 12, 21)), now=NOW)
        upsert_validity(db, up.document_id, Status.ACTIVE.value, checked_at=NOW)
        assert reconcile_existing_row(db, source_site="flk", row=row, now=NOW, today="2026-12-21") == "consistent"
        v = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (up.document_id,))
        assert v["list_at"] == NOW and v["detail_at"] == ""
        # 同 bbbs/gbrq 不变，仅列表 sxx 3→1：旧增量抓不到，但 reconcile 必须发现漂移并置待核。
        drifted = {**row, "sxx": 1}
        assert reconcile_existing_row(db, source_site="flk", row=drifted, now=NOW, today="2026-12-21") == "drift"
        v = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (up.document_id,))
        assert v["status"] == Status.PENDING.value and v["next_check_at"] == NOW
        assert v["detail_at"] == "" and v["evidence"] == ""
        # null sxx 不作变更依据，但必须入 detail 队列；不得误判 drift。
        assert (
            reconcile_existing_row(db, source_site="flk", row={**row, "sxx": None}, now=NOW, today="2026-12-21")
            == "null"
        )
        v = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (up.document_id,))
        assert v["next_check_at"] == NOW and v["coverage_annotation"] == "null-sxx-待核"
    finally:
        db.close()


def _add_doc(db, doc_id: str, *, raw: str, status: str, detail_at: str = "", next_check: str = ""):
    from pilotstd.legal.models import LegalDocumentRecord
    from pilotstd.legal.repository import upsert_document, upsert_validity

    rec = LegalDocumentRecord(
        source_site="flk",
        source_doc_id=doc_id,
        title=f"文档{doc_id}",
        doc_type="法律",
        issuing_authority="全国人大常委会",
        publish_date="2020-01-01",
        effective_date="2021-01-01",
        validity_status=status,
        raw_status_code=raw,
        source_url=f"https://example.test/{doc_id}",
        flfg_code_id="110",
    )
    up = upsert_document(db, rec, now=NOW)
    upsert_validity(db, up.document_id, status, checked_at=NOW, next_check_at=next_check, detail_at=detail_at or None)
    return up.document_id


def test_detail_queue_priority_and_drift_budget(tmp_path) -> None:
    from pilotstd.legal.detail_queue import build_detail_queue, plan_detail_batch
    from pilotstd.legal.freshness import ensure_source_state, transition_source_state

    db = _db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        sxx4 = _add_doc(db, "sxx4", raw="4", status=Status.UPCOMING.value, next_check=NOW)
        drift1 = _add_doc(db, "drift1", raw="3", status=Status.PENDING.value, next_check=NOW)
        _add_doc(db, "drift2", raw="3", status=Status.PENDING.value, next_check=NOW)
        null_doc = _add_doc(db, "null", raw="", status=Status.PENDING.value, next_check=NOW)
        degraded_doc = _add_doc(db, "rot", raw="3", status=Status.ACTIVE.value, detail_at="2026-12-01T00:00:00+08:00")
        # aging：同为 degraded 轮转档时，detail_at 更早的文档排在前面，避免高 id 长期饿死。
        rot_old = _add_doc(db, "z_rot_old", raw="3", status=Status.ACTIVE.value, detail_at="2026-11-01T00:00:00+08:00")
        rot_new = _add_doc(db, "a_rot_new", raw="3", status=Status.ACTIVE.value, detail_at="2026-12-19T00:00:00+08:00")
        q = build_detail_queue(db, "flk", now=NOW)
        assert q[0]["legal_document_id"] == sxx4 and q[0]["kind"] == "sxx4_due"
        kinds = {item["legal_document_id"]: item["kind"] for item in q}
        assert kinds[drift1] == "drift_confirm" and kinds[null_doc] == "null_sxx"
        assert degraded_doc not in kinds
        # 降级后：旧 detail 未覆盖文档进入 bulk，且 reconciliation 漂移确认仍受限 10%。
        transition_source_state(db, "flk", drift_mode="degraded", degraded_at=NOW, now=NOW)
        q2 = build_detail_queue(db, "flk", now=NOW)
        assert any(i["legal_document_id"] == degraded_doc and i["kind"] == "degraded_rotation" for i in q2)
        rotation_order = [i["legal_document_id"] for i in q2 if i["kind"] == "degraded_rotation"]
        assert rotation_order.index(rot_old) < rotation_order.index(rot_new)
        selected = plan_detail_batch(q2, daily_cap=10, drift_ratio=0.10)
        assert len([i for i in selected if i["kind"] == "drift_confirm"]) <= 1
        assert selected[0]["kind"] == "sxx4_due"
    finally:
        db.close()


def test_sampling_and_confirmation_never_poison_each_other(tmp_path) -> None:
    from pilotstd.legal.detail_queue import mark_detail_sampled, record_detail_confirmation

    db = _db(tmp_path)
    try:
        doc_id = _add_doc(db, "d", raw="3", status=Status.ACTIVE.value, detail_at="2026-12-01T00:00:00+08:00")
        before = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        mark_detail_sampled(db, doc_id, at=NOW)
        after = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        assert after["last_sampled_at"] == NOW
        assert after["detail_at"] == before["detail_at"] and after["evidence"] == before["evidence"]
        record_detail_confirmation(db, doc_id, status=Status.ACTIVE.value, evidence="official detail", at=NOW)
        row = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        assert row["detail_at"] == NOW and row["evidence"] == "official detail"
        assert row["status"] == Status.ACTIVE.value
    finally:
        db.close()


def test_drift_sampler_rolling_four_windows_requires_sample_and_two_detections() -> None:
    from pilotstd.legal.drift_sampler import evaluate_drift_windows

    def win(samples: int, bad: int, deep: bool = False) -> dict[str, object]:
        return {"sample_count": samples, "inconsistent": bad, "deep_shortfall": deep}

    assert evaluate_drift_windows([win(50, 3)] * 4).suggestion == "degraded"
    assert evaluate_drift_windows([win(50, 10), win(50, 0), win(50, 0), win(50, 0)]).suggestion == "keep"
    assert evaluate_drift_windows([win(49, 3)] * 4).suggestion == "keep"
    assert evaluate_drift_windows([win(50, 0)] * 4).suggestion == "pending_healthy"
    assert evaluate_drift_windows([win(50, 0, deep=True)] * 4).suggestion == "keep"


def test_property_matrix_conclusion_windows_generation_and_gate() -> None:
    """枚举 mode×task_state×sxx-null×见证组合×generation 匹配：闸门只信折算结论。"""
    from itertools import product

    from pilotstd.legal.freshness import (
        SourceState,
        derive_conclusions,
        evaluate_basis_gate,
        witness_fresh,
    )

    now = NOW
    times = {
        "both_new": ("2026-12-21T00:00:00+08:00", "2026-12-19T00:00:00+08:00"),
        "equal": ("2026-12-20T00:00:00+08:00", "2026-12-20T00:00:00+08:00"),
        "list_only": ("2026-12-21T00:00:00+08:00", ""),
        "detail_only": ("", "2026-12-20T00:00:00+08:00"),
        "none": ("", ""),
    }
    modes = ("healthy", "degraded", "pending_healthy")
    tasks = ("scheduled", "paused_daily_cap", "paused_circuit_break", "skipped", "disabled")
    for mode, task, sxx_null, (tname, (list_at, detail_at)), gen_match in product(
        modes, tasks, (False, True), times.items(), (True, False)
    ):
        state = SourceState(
            source_site="flk",
            drift_mode=mode,
            task_state=task,
            state_generation=1,
            degraded_at="2026-12-20T12:00:00+08:00",
            detail_rotation_days=30,
        )
        ann = "null-sxx-待核" if sxx_null else None
        got = derive_conclusions(
            state,
            list_at=list_at,
            detail_at=detail_at,
            coverage_annotation=ann,
            detail_covered_at="2026-12-25T00:00:00+08:00" if mode == "degraded" else "",
        )
        assert all(w.based_on_generation == 1 for w in got.values())
        # 断供/disabled 必须把 list 折成 null；不能只看时间窗。
        if task in ("paused_circuit_break", "disabled"):
            assert got["list"].usable_until is None
        # pending_healthy 未 flip（含相等）只能走 detail；已 flip 才有 list。
        if mode == "pending_healthy":
            if task not in ("paused_circuit_break", "disabled"):
                if list_at and detail_at and list_at > detail_at:
                    assert got["list"].usable_until is not None
                else:
                    assert got["list"].usable_until is None
            if detail_at:
                assert got["detail"].usable_until is not None
        # 闸门仅按各见证 usable_until/generation 判；generation 落后永不放行。
        witnesses = list(got.values())
        fresh = any(
            witness_fresh(w, now=now, current_generation=state.state_generation + (0 if gen_match else 1))
            for w in witnesses
        )
        gate = evaluate_basis_gate(
            status=Status.ACTIVE.value,
            evidence_level="L2",
            has_l2_positive_evidence=True,
            witnesses=witnesses,
            now=now,
            current_generation=state.state_generation + (0 if gen_match else 1),
        )
        assert gate.allowed == fresh
        if not gen_match:
            assert not gate.allowed and gate.reason == "stale_witness"
        if gate.allowed:
            adopted = next(w for w in witnesses if w.witness_type == gate.adopted_witness)
            assert gate.partial_coverage == (adopted.coverage_annotation is not None)
            assert gate.requires_human_review == gate.partial_coverage
