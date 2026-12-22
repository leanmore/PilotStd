"""v6.4 P1：统一 detail 复检 worker、成功回写与抽样不污染。"""

from __future__ import annotations

import json

import httpx

from pilotstd.core.status import Status
from tests.unit.legal.helpers import DOC_BBBS, sample_detail, sample_docx
from tests.unit.legal.test_sync_p1b import NOW, TODAY, _fresh_db


def _handler(*, sxx: int = 3, sxrq: str = "2021-09-01", bad_docx: bool = False):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/law-search/search/flfgDetails":
            data = sample_detail()
            data["bbbs"] = request.url.params["bbbs"]
            data["sxx"] = sxx
            data["sxrq"] = sxrq
            return httpx.Response(200, json={"code": 200, "data": data})
        if path == "/law-search/download/pc":
            return httpx.Response(
                200, json={"code": 200, "data": {"url": "https://files.example.test/prod/test/test.docx?sig=1"}}
            )
        if request.url.host == "files.example.test":
            return httpx.Response(200, content=b"not a docx" if bad_docx else sample_docx())
        raise AssertionError(f"unexpected {request.url}")

    return handler


def _add_doc(db, *, raw: str, status: str, next_check: str, detail_at: str = "") -> int:
    from pilotstd.legal.models import LegalDocumentRecord
    from pilotstd.legal.repository import upsert_document, upsert_validity

    rec = LegalDocumentRecord(
        source_site="flk",
        source_doc_id=DOC_BBBS,
        title="中华人民共和国安全生产法",
        doc_type="法律",
        issuing_authority="全国人民代表大会常务委员会",
        publish_date="2021-06-10",
        effective_date="2021-09-01",
        validity_status=status,
        raw_status_code=raw,
        source_url="https://example.test/doc",
        flfg_code_id="110",
    )
    up = upsert_document(db, rec, now=NOW)
    upsert_validity(
        db,
        up.document_id,
        status,
        evidence="old-list",
        checked_at=NOW,
        next_check_at=next_check,
        detail_at=detail_at or None,
    )
    return up.document_id


def _worker(db, handler, **kwargs):
    from pilotstd.legal.detail_recheck import DetailRecheckService

    defaults = {
        "http": httpx.Client(transport=httpx.MockTransport(handler)),
        "qps": 0,
        "daily_cap": 100,
        "today_provider": lambda: TODAY,
        "now_provider": lambda: NOW,
        "sleep": lambda _s: None,
        "max_retries": 0,
        "backoff_base": 0,
    }
    defaults.update(kwargs)
    return DetailRecheckService(db, **defaults)


def test_detail_recheck_sxx4_due_confirms_and_turns_active(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state, read_witness_conclusions

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        doc_id = _add_doc(db, raw="4", status=Status.UPCOMING.value, next_check=NOW)
        worker = _worker(db, _handler(sxx=4, sxrq="2021-09-01"))
        result = worker.run(max_items=1)
        assert result["selected"] == 1 and result["done"] == 1 and result["failed"] == 0
        row = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        # sxx=4 但生效日已过：到期复检重判为现行；证据来自 detail。
        assert row["status"] == Status.ACTIVE.value
        assert "source=detail" in row["evidence"] and row["evidence_level"] == "L2"
        assert row["detail_at"] == NOW and row["next_check_at"] == ""
        rows, _gen = read_witness_conclusions(db, "flk", doc_id, now=NOW)
        assert next(w for w in rows if w.witness_type == "detail").usable_until is not None
    finally:
        db.close()


def test_detail_recheck_drift_confirm_clears_pending_and_coverage(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state, read_witness_conclusions
    from pilotstd.legal.reconcile import reconcile_existing_row

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        doc_id = _add_doc(db, raw="3", status=Status.ACTIVE.value, next_check="")
        # 先经 reconcile 制造漂移：status 立刻待核、next_check_at 入队、detail_at 仍空。
        row = {
            "bbbs": DOC_BBBS,
            "title": "中华人民共和国安全生产法",
            "gbrq": "2021-06-10",
            "sxrq": "2021-09-01",
            "sxx": 1,
            "zdjgName": "全国人民代表大会常务委员会",
            "flxz": "法律",
            "flfgCodeId": 110,
        }
        assert reconcile_existing_row(db, source_site="flk", row=row, now=NOW, today=TODAY) == "drift"
        pending = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        assert pending["status"] == Status.PENDING.value and pending["detail_at"] == ""
        # detail 复检成功（detail 返回 sxx=3 现行）后，才写 status/evidence/detail_at。
        result = _worker(db, _handler(sxx=3)).run(max_items=1)
        assert result["done"] == 1
        row2 = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        assert row2["status"] == Status.ACTIVE.value and "source=detail" in row2["evidence"]
        assert row2["detail_at"] == NOW and row2["coverage_annotation"] == ""
        rows, _gen = read_witness_conclusions(db, "flk", doc_id, now=NOW)
        assert next(w for w in rows if w.witness_type == "detail").usable_until is not None
    finally:
        db.close()


def test_detail_recheck_bad_content_does_not_fake_success(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        doc_id = _add_doc(db, raw="4", status=Status.UPCOMING.value, next_check=NOW)
        result = _worker(db, _handler(bad_docx=True)).run(max_items=1)
        assert result["done"] == 0 and result["failed"] == 1
        row = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        # 坏档不能把状态写成现行，也不能产出新鲜 detail_at/evidence。
        assert row["status"] == Status.UPCOMING.value and row["evidence"] == "old-list"
        assert row["detail_at"] == "" and row["next_check_at"] == NOW
    finally:
        db.close()


def test_weekly_sampling_only_writes_last_sampled_at_and_persists_window(tmp_path) -> None:
    from pilotstd.legal.freshness import ensure_source_state

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        doc_id = _add_doc(
            db,
            raw="3",
            status=Status.ACTIVE.value,
            next_check="",
            detail_at="2026-12-01T00:00:00+08:00",
        )
        before = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        result = _worker(db, _handler(sxx=3)).run_sampling(week_start="2026-12-21", max_samples=1, seed=7)
        assert result["observed"] == 1 and result["inconsistent"] == 0
        after = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc_id,))
        assert after["last_sampled_at"] == NOW
        for key in ("status", "evidence", "detail_at", "list_at"):
            assert after[key] == before[key]
        state = db.fetchone("SELECT sample_state_json FROM legal_source_state WHERE source_site='flk'")
        weeks = json.loads(state["sample_state_json"])["weeks"]
        assert weeks[-1]["week_start"] == "2026-12-21" and weeks[-1]["sample_count"] == 1
    finally:
        db.close()


def test_basis_gate_service_reads_single_snapshot_and_generation_stales(tmp_path) -> None:
    from pilotstd.legal.basis_gate import check_document_basis
    from pilotstd.legal.freshness import (
        ensure_source_state,
        refresh_source_conclusions,
        transition_source_state,
    )

    db = _fresh_db(tmp_path)
    try:
        ensure_source_state(db, "flk", now=NOW)
        doc_id = _add_doc(db, raw="4", status=Status.UPCOMING.value, next_check=NOW)
        assert _worker(db, _handler(sxx=4, sxrq="2021-09-01")).run(max_items=1)["done"] == 1
        allowed = check_document_basis(db, doc_id, now=NOW)
        assert allowed.allowed, allowed
        # 来源态变化 bump generation 后，旧结论 stale：即使现查现行也不得放宽。
        transition_source_state(db, "flk", task_state="skipped", now=NOW)
        stale = check_document_basis(db, doc_id, now=NOW, live_status=Status.ACTIVE.value)
        assert not stale.allowed and stale.reason == "stale_witness"
        # 重算写新 generation 后才重新可用；证据仍来自 detail。
        refresh_source_conclusions(db, "flk", now=NOW)
        assert check_document_basis(db, doc_id, now=NOW).allowed
    finally:
        db.close()
