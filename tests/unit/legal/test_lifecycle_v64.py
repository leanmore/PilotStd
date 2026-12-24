"""v6.4 P1：抽样选择、滚动生命周期、宽限告警与喂养 contract 全枚举。"""

from __future__ import annotations

from pilotstd.core.status import Status
from tests.unit.legal.test_sync_p1b import NOW, _fresh_db


def _add_doc(
    db,
    doc_id: str,
    *,
    raw: str = "3",
    status: str = Status.ACTIVE.value,
    detail_at: str = "",
    list_at: str = "",
    next_check: str = "",
) -> int:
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
    if list_at:
        db.execute("UPDATE legal_validity SET list_at=? WHERE legal_document_id=?", (list_at, up.document_id))
    return up.document_id


def _window(week: str, samples: int, bad: int, *, deep: bool = False) -> dict[str, object]:
    return {"week_start": week, "sample_count": samples, "inconsistent": bad, "deep_shortfall": deep}


def test_weekly_sample_selection_stratified_and_small_pool_degraded(tmp_path) -> None:
    from pilotstd.legal.drift_sampler import select_weekly_sample

    db = _fresh_db(tmp_path)
    try:
        for i in range(100):
            _add_doc(db, f"d{i}", raw="" if i < 20 else "3")
        pick = select_weekly_sample(db, "flk", now=NOW, week_start="2026-12-21", rng=__import__("random").Random(1))
        assert pick["sample_count"] == 50 and len(set(pick["ids"])) == 50
        assert pick["deep_shortfall"] is False and pick["deep_pool_size"] >= 20
        db2 = _fresh_db(tmp_path / "small")
        try:
            for i in range(5):
                _add_doc(db2, f"s{i}")
            small = select_weekly_sample(db2, "flk", now=NOW, week_start="2026-12-21")
            assert small["sample_count"] == 5 and small["deep_shortfall"] is True
        finally:
            db2.close()
    finally:
        db.close()


def test_sampling_lifecycle_degraded_pending_healthy_flip_and_alert(tmp_path) -> None:
    from pilotstd.legal.alerts import list_alerts
    from pilotstd.legal.drift_sampler import apply_drift_verdict, record_sample_window
    from pilotstd.legal.freshness import derive_conclusions, ensure_source_state, get_source_state

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now="2026-12-01T00:00:00+08:00")
        doc_id = _add_doc(db, "d1", detail_at="2026-12-01T00:00:00+08:00")
        verdict = None
        for i in range(4):
            verdict = record_sample_window(
                db,
                "flk",
                week_start=f"2026-12-{7 + i * 7:02d}",
                sample_count=50,
                inconsistent=3,
                deep_shortfall=False,
                now=NOW,
            )
        assert verdict is not None and verdict.suggestion == "degraded"
        assert apply_drift_verdict(db, "flk", verdict, now=NOW) == "degraded"
        state = get_source_state(db, "flk")
        assert state.state_generation == 1 and state.degraded_at == NOW
        assert any(a["kind"] == "source_degraded" for a in list_alerts(db, "flk"))
        got = derive_conclusions(
            state,
            list_at="2026-12-20T00:00:00+08:00",
            detail_at="2026-12-01T00:00:00+08:00",
        )
        assert got["list"].usable_until == "2027-01-20T12:00:00+08:00"
        assert got["list"].coverage_annotation
        # 4 个全新周窗口全 0 不一致 → pending_healthy；generation bump，双跑未 flip 靠 detail。
        later = "2027-02-01T12:00:00+08:00"
        for i in range(4):
            verdict = record_sample_window(
                db,
                "flk",
                week_start=f"2027-01-{4 + i * 7:02d}",
                sample_count=50,
                inconsistent=0,
                deep_shortfall=False,
                now=later,
            )
        assert verdict is not None and verdict.suggestion == "pending_healthy"
        assert apply_drift_verdict(db, "flk", verdict, now=later) == "pending_healthy"
        state = get_source_state(db, "flk")
        assert state.state_generation == 2
        unflipped = derive_conclusions(
            state,
            list_at="2026-11-30T00:00:00+08:00",
            detail_at="2026-12-01T00:00:00+08:00",
        )
        assert unflipped["list"].usable_until is None and unflipped["detail"].usable_until is not None
        # 逐文档 flip：list_at > detail_at 后才转 list；全部 flip 后回 healthy。
        db.execute(
            "UPDATE legal_validity SET list_at=? WHERE legal_document_id=?",
            ("2027-02-02T00:00:00+08:00", doc_id),
        )
        verdict = record_sample_window(
            db,
            "flk",
            week_start="2027-02-01",
            sample_count=50,
            inconsistent=0,
            deep_shortfall=False,
            now=later,
        )
        assert apply_drift_verdict(db, "flk", verdict, now=later) == "healthy"
        state = get_source_state(db, "flk")
        assert state.state_generation == 3 and state.degraded_at == ""
        flipped = derive_conclusions(
            state,
            list_at="2027-02-02T00:00:00+08:00",
            detail_at="2026-12-01T00:00:00+08:00",
        )
        assert flipped["list"].usable_until is not None
    finally:
        db.close()


def test_pending_healthy_regresses_on_bad_sampling_and_grace_alerts(tmp_path) -> None:
    from pilotstd.legal.alerts import list_alerts
    from pilotstd.legal.drift_sampler import apply_drift_verdict, record_sample_window
    from pilotstd.legal.freshness import ensure_source_state, get_source_state, transition_source_state
    from pilotstd.legal.monitor import check_degraded_grace

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        transition_source_state(db, "flk", drift_mode="pending_healthy", degraded_at=NOW, now=NOW)
        verdict = None
        for i in range(4):
            verdict = record_sample_window(
                db,
                "flk",
                week_start=f"2027-01-{4 + i * 7:02d}",
                sample_count=50,
                inconsistent=4,
                deep_shortfall=False,
                now="2027-02-01T12:00:00+08:00",
            )
        assert verdict is not None and verdict.suggestion == "degraded"
        assert apply_drift_verdict(db, "flk", verdict, now="2027-02-01T12:00:00+08:00") == "degraded"
        state = get_source_state(db, "flk")
        assert state.drift_mode == "degraded" and state.degraded_at == "2027-02-01T12:00:00+08:00"
        # 宽限上界（+30 天）已过仍未 detail 覆盖 → 告警人工介入。
        _add_doc(db, "uncovered", detail_at="")
        assert check_degraded_grace(db, "flk", now="2027-04-01T00:00:00+08:00") == 1
        assert any(a["kind"] == "degraded_grace_expired" for a in list_alerts(db, "flk"))
    finally:
        db.close()


def test_feed_contract_full_matrix_expected_type_and_liveness() -> None:
    from itertools import product

    from pilotstd.legal.feed_contract import expected_type, feed_liveness_ok, feed_plan
    from pilotstd.legal.freshness import SourceState

    times = {
        "flip": ("2026-12-21T00:00:00+08:00", "2026-12-20T00:00:00+08:00"),
        "equal": ("2026-12-20T00:00:00+08:00", "2026-12-20T00:00:00+08:00"),
        "unflip": ("2026-12-19T00:00:00+08:00", "2026-12-20T00:00:00+08:00"),
    }
    for mode, task, sxx_null, (name, (list_at, detail_at)) in product(
        ("healthy", "degraded", "pending_healthy"),
        ("scheduled", "paused_daily_cap", "paused_circuit_break", "skipped", "disabled"),
        (False, True),
        times.items(),
    ):
        state = SourceState(source_site="flk", drift_mode=mode, task_state=task, state_generation=1)
        got = expected_type(state, sxx_null=sxx_null, list_at=list_at, detail_at=detail_at)
        plan = feed_plan(state, sxx_null=sxx_null, list_at=list_at, detail_at=detail_at)
        assert plan.expected_type == got
        if mode == "healthy":
            assert got == ("detail" if sxx_null else "list")
        elif mode == "degraded":
            assert got == "detail"
        elif name == "flip":
            assert got == "list"
        else:
            assert got == "detail"
        blocked = task in ("paused_circuit_break", "disabled")
        assert plan.active is (not blocked)
        assert feed_liveness_ok(state, sxx_null=sxx_null, list_at=list_at, detail_at=detail_at) is (not blocked)
        # 暂停日配额/skipped 只是延后，不能误判为断供；circuit_break/disabled 才断供。
        if task in ("paused_daily_cap", "skipped"):
            assert plan.active is True
        if blocked:
            assert plan.reason
