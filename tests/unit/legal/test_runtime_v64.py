"""v6.4 P1 运行期：预算、熔断、full 后追平与监控告警。"""

from __future__ import annotations

import pytest

from tests.unit.legal.test_sync_p1b import NOW, TODAY, FakeFlk, _fresh_db, _row, _service


def test_daily_budget_reservation_is_atomic_and_capped(tmp_path) -> None:
    from pilotstd.legal.budget import remaining_requests, requests_used, reserve_daily_request

    db = _fresh_db(tmp_path)
    try:
        assert reserve_daily_request(db, day=TODAY, cap=2, now=NOW) is True
        assert reserve_daily_request(db, day=TODAY, cap=2, now=NOW) is True
        assert reserve_daily_request(db, day=TODAY, cap=2, now=NOW) is False
        assert requests_used(db, day=TODAY) == 2
        assert remaining_requests(db, day=TODAY, cap=2) == 0
    finally:
        db.close()


def test_rotation_budget_prioritizes_primary_source_and_defers() -> None:
    from pilotstd.legal.budget import allocate_rotation_budget

    got = allocate_rotation_budget(
        [
            {"source_site": "samr", "rotation_need": 100},
            {"source_site": "flk", "rotation_need": 80, "is_primary": True},
            {"source_site": "miit", "rotation_need": 40},
        ],
        budget_cap=120,
    )
    assert got["flk"] == {"allocated": 80, "deferred": 0}
    assert got["samr"] == {"allocated": 40, "deferred": 60}
    assert got["miit"] == {"allocated": 0, "deferred": 40}


def test_circuit_break_trips_after_consecutive_rate_limits_and_pauses_run(tmp_path) -> None:
    import httpx

    from pilotstd.legal.alerts import list_alerts
    from pilotstd.legal.freshness import get_source_state

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(307)

    db = _fresh_db(tmp_path)
    try:
        http = httpx.Client(transport=httpx.MockTransport(handler))
        svc = _service(db, FakeFlk({}, total=0), http=http, max_retries=0, circuit_break_threshold=2)
        first = svc.run_new("full")
        # 第一次 307 只按瞬态暂停（可续），不触发熔断。
        assert first["status"] == "paused" and first["pause_reason"] == "transient"
        second = svc.resume_run(first["id"])
        assert second["status"] == "paused" and second["pause_reason"] == "circuit_break"
        state = get_source_state(db, "flk")
        assert state.task_state == "paused_circuit_break"
        assert any(a["kind"] == "circuit_break" for a in list_alerts(db, "flk"))
        with pytest.raises(ValueError):
            svc.resume_run(first["id"])
        assert "busy" in svc.run_scheduled_incremental()
    finally:
        db.close()


def test_post_full_catchup_fill_then_sxx_and_blocks_incremental(tmp_path) -> None:
    from pilotstd.legal.alerts import list_alerts
    from pilotstd.legal.freshness import get_source_state

    rows = [_row(f"b{i}") for i in range(1, 6)]
    fake = FakeFlk({1: rows[:2], 2: rows[2:4], 3: rows[4:]}, total=5)
    db = _fresh_db(tmp_path)
    try:
        svc = _service(db, fake, page_size=2)
        full = svc.run_new("full")
        assert full["status"] == "completed"
        assert get_source_state(db, "flk").catchup_state == "fill_pending"
        with pytest.raises(ValueError, match="catch-up is pending"):
            svc.run_new("incremental")
        # 填充期出现一篇全量后新增文档：fill 阶段只补缺，不比较 sxx、不写 list_at。
        all_rows = rows + [_row("b6")]
        fake.total = 6
        fake.pages = {1: all_rows[:2], 2: all_rows[2:4], 3: all_rows[4:]}
        fill = svc.run_post_full_catchup()
        assert fill["status"] == "completed"
        assert fill["mode"] == "reconcile"
        assert get_source_state(db, "flk").catchup_state == "sxx_pending"
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_validity WHERE list_at<>''")["n"] == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 6
        # 首次 sxx 对比追平：b1 的 sxx 3→1，b2..b6 一致；逐文档写 list_at。
        drift_rows = [dict(r) for r in all_rows]
        drift_rows[0]["sxx"] = 1
        fake.pages = {1: drift_rows[:2], 2: drift_rows[2:4], 3: drift_rows[4:]}
        sxx = svc.run_post_full_catchup()
        assert sxx["status"] == "completed"
        state = get_source_state(db, "flk")
        assert state.catchup_state == "done"
        b1 = db.fetchone(
            "SELECT v.* FROM legal_validity v JOIN legal_document d ON d.id=v.legal_document_id "
            "WHERE d.source_doc_id='b1'"
        )
        assert b1["status"] == "待确认" and b1["next_check_at"]
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_validity WHERE list_at<>''")["n"] == 5
        assert b1["list_at"] == ""
        # 单周期漂移 1/6≥5% → 直接 degraded（不等抽样）并告警。
        assert state.drift_mode == "degraded"
        assert any(a["kind"] == "source_degraded" for a in list_alerts(db, "flk"))
        # 追平完成且退化态下，增量（若显式启动）不再被 catch-up 门拦住。
        after = get_source_state(db, "flk")
        assert after.catchup_state == "done"
    finally:
        db.close()


def test_reconcile_staleness_alerts_and_circuit_alarm_suppresses(tmp_path) -> None:
    from pilotstd.legal.alerts import list_alerts, record_alert
    from pilotstd.legal.freshness import ensure_source_state, transition_source_state
    from pilotstd.legal.monitor import check_reconcile_staleness

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now="2026-12-01T00:00:00+08:00")
        # 16 天无成功 reconcile > 1.5×7=10.5 天 → 告警。
        assert check_reconcile_staleness(db, "flk", now=NOW, period_days=7) is not None
        assert any(a["kind"] == "reconcile_stale" for a in list_alerts(db, "flk"))
        # 有开放 circuit_break 告警时优先并抑制过期告警。
        record_alert(db, "flk", "circuit_break", "manual test", now=NOW)
        transition_source_state(db, "flk", task_state="paused_circuit_break", now=NOW)
        db.execute("UPDATE legal_source_alert SET resolved_at='' WHERE source_site='flk'")
        db.execute("UPDATE legal_source_state SET last_successful_reconcile_at='' WHERE source_site='flk'")
        before = len(list_alerts(db, "flk"))
        assert check_reconcile_staleness(db, "flk", now=NOW, period_days=7) is None
        assert len(list_alerts(db, "flk")) == before
    finally:
        db.close()


def test_full_collector_sets_next_check_for_upcoming(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state

    rows = [_row("b1")]
    rows[0]["sxx"] = 4
    rows[0]["sxrq"] = "2027-01-01"
    fake = FakeFlk({1: rows}, total=1)
    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        result = _service(db, fake, page_size=2).run_new("full")
        assert result["status"] == "completed"
        validity = db.fetchone("SELECT * FROM legal_validity")
        assert validity["status"] == "即将实施"
        assert validity["next_check_at"] == "2027-01-01T00:00:00+08:00"
        assert validity["detail_at"] == NOW
    finally:
        db.close()


def test_degraded_reconcile_skips_sxx_compare(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state, get_source_state, transition_source_state
    from pilotstd.legal.models import LegalDocumentRecord
    from pilotstd.legal.repository import upsert_document, upsert_validity

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        transition_source_state(db, "flk", drift_mode="degraded", degraded_at=NOW, now=NOW)
        rec = LegalDocumentRecord(
            source_site="flk",
            source_doc_id="b1",
            title="测试法b1",
            doc_type="法律",
            issuing_authority="全国人大常委会",
            publish_date="2021-06-10",
            effective_date="2021-09-01",
            validity_status="现行",
            raw_status_code="3",
            source_url="https://example.test/b1",
            flfg_code_id="110",
        )
        up = upsert_document(db, rec, now=NOW)
        upsert_validity(db, up.document_id, "现行", checked_at=NOW)
        drifted = _row("b1")
        drifted["sxx"] = 1
        fake = FakeFlk({1: [drifted]}, total=1)
        summary = _service(db, fake, page_size=5).run_new("reconcile")
        assert summary["status"] == "completed"
        validity = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (up.document_id,))
        # degraded 时停用 sxx 比对：不得因列表漂移写待核，也不能写 list_at。
        assert validity["status"] == "现行" and validity["list_at"] == "" and validity["next_check_at"] == ""
        assert get_source_state(db, "flk").drift_mode == "degraded"
    finally:
        db.close()


def test_collector_shares_daily_budget_with_other_legal_work(tmp_path) -> None:
    import httpx

    from pilotstd.legal.budget import reserve_daily_request
    from pilotstd.legal.collector import DailyCapReached, build_flk_collector
    from tests.unit.legal.helpers import sample_list_row

    def must_not_call(request: httpx.Request) -> httpx.Response:
        raise AssertionError("HTTP request should be blocked by shared daily budget")

    db = _fresh_db(tmp_path)
    try:
        assert reserve_daily_request(db, day=TODAY, cap=1, now=NOW) is True
        collector = build_flk_collector(
            db,
            qps=0,
            daily_cap=1,
            http=httpx.Client(transport=httpx.MockTransport(must_not_call)),
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
            sleep=lambda _s: None,
            max_retries=0,
        )
        with pytest.raises(DailyCapReached):
            collector.collect_document(sample_list_row())
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_source_snapshot")["n"] == 0
    finally:
        db.close()
