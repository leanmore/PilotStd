"""P1-B 同步台账、全量分页、续抓、增量与 reconcile 的离线测试。"""

from __future__ import annotations

import json
from datetime import date

import httpx

from tests.unit.legal.helpers import sample_detail, sample_docx, sample_list_row

NOW = "2026-12-21T12:00:00+08:00"
TODAY = "2026-12-21"


def _row(bbbs: str) -> dict:
    row = sample_list_row()
    row["bbbs"] = bbbs
    row["title"] = f"测试法{bbbs}"
    return row


class FakeFlk:
    """可编排的 flk 响应：列表页字典 + 按 bbbs 失败的详情。"""

    def __init__(self, pages, total, *, fail_details=None):
        self.pages = pages
        self.total = total
        self.fail_details = set(fail_details or ())
        self.list_bodies = []
        self.detail_requests = []
        self.enabled = True

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/law-search/search/list":
            body = json.loads(request.content)
            self.list_bodies.append(body)
            rows = self.pages.get(body["pageNum"], [])
            return httpx.Response(200, json={"code": 200, "total": self.total, "rows": rows})
        if path == "/law-search/search/flfgDetails":
            bbbs = request.url.params["bbbs"]
            self.detail_requests.append(bbbs)
            if bbbs in self.fail_details:
                return httpx.Response(500)
            data = sample_detail()
            data["bbbs"] = bbbs
            data["title"] = f"测试法{bbbs}"
            data["lsyg"] = [{"bbbs": bbbs, "title": data["title"], "gbrq": "2021-06-10"}]
            return httpx.Response(200, json={"code": 200, "data": data})
        if path == "/law-search/download/pc":
            return httpx.Response(
                200, json={"code": 200, "data": {"url": "https://files.example.test/prod/test/test.docx?sig=1"}}
            )
        if request.url.host == "files.example.test":
            return httpx.Response(200, content=sample_docx())
        raise AssertionError(f"unexpected {request.url}")


def _fresh_db(tmp_path):
    from pilotstd.core.db import Database

    return Database(str(tmp_path / "p1b.db"))


def _service(db, fake, **kwargs):
    from pilotstd.legal.sync import LegalSyncService

    defaults = {
        "http": httpx.Client(transport=httpx.MockTransport(fake.handler)),
        "qps": 0,
        "daily_cap": 100,
        "page_size": 2,
        "today_provider": lambda: TODAY,
        "now_provider": lambda: NOW,
        "sleep": lambda _seconds: None,
        "max_retries": 0,
        "backoff_base": 0,
    }
    defaults.update(kwargs)
    return LegalSyncService(db, **defaults)


def _job_rows(db, run_id):
    return db.fetchall("SELECT * FROM legal_ingest_job WHERE run_id=? ORDER BY id", (run_id,))


def _seed_completed_full(db) -> int:
    """v6.4 增量前置：先有一条 completed full 基线（不是 paused/failed/reconcile）。"""
    from pilotstd.legal.sync_repository import create_run, update_run

    run_id = create_run(db, "flk", "full", page_size=2, now=NOW)
    update_run(db, run_id, status="completed", finished_at=NOW, total_at_start=0, list_complete=1, next_page=1, now=NOW)
    return run_id


def test_sync_tables_exist_and_current_migration_is_idempotent(tmp_path) -> None:
    from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS

    db = _fresh_db(tmp_path)
    try:
        for table in ("legal_sync_run", "legal_ingest_job"):
            assert db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
        cols = {r["name"] for r in db.fetchall("PRAGMA table_info(legal_sync_run)")}
        assert {
            "source_site",
            "mode",
            "status",
            "window_start",
            "window_end",
            "total_at_start",
            "next_page",
            "list_complete",
            "notes_json",
        } <= cols
        job_cols = {r["name"] for r in db.fetchall("PRAGMA table_info(legal_ingest_job)")}
        assert {"run_id", "source_doc_id", "row_json", "status", "attempts", "last_error"} <= job_cols
        MIGRATIONS[CURRENT_SCHEMA_VERSION](db)
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_sync_run")["n"] == 0
    finally:
        db.close()


def test_full_pagination_enqueues_each_bbbs_once_and_ingests(tmp_path) -> None:
    rows = [_row(f"b{i}") for i in range(1, 6)]
    fake = FakeFlk({1: rows[:2], 2: rows[2:4], 3: rows[4:]}, total=5)
    db = _fresh_db(tmp_path)
    try:
        summary = _service(db, fake, page_size=2).run_new("full")
        assert summary["status"] == "completed"
        assert summary["total_at_start"] == 5
        assert summary["jobs"] == {"pending": 0, "running": 0, "done": 5, "failed": 0}
        assert [b["pageNum"] for b in fake.list_bodies] == [1, 2, 3]
        assert all(b["pageSize"] == 2 for b in fake.list_bodies)
        assert len(_job_rows(db, summary["id"])) == 5
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 5
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause")["n"] == 15
        run = db.fetchone("SELECT * FROM legal_sync_run WHERE id=?", (summary["id"],))
        assert run["list_complete"] == 1 and run["next_page"] == 4
        assert run["finished_at"]
    finally:
        db.close()


def test_full_pagination_short_page_fails_not_completed(tmp_path) -> None:
    rows = [_row("b1"), _row("b2")]
    fake = FakeFlk({1: rows, 2: []}, total=5)
    db = _fresh_db(tmp_path)
    try:
        summary = _service(db, fake, page_size=2).run_new("full")
        assert summary["status"] == "failed"
        assert summary["last_error"]
        assert summary["jobs"].get("done", 0) == 0
        assert (
            db.fetchone("SELECT list_complete FROM legal_sync_run WHERE id=?", (summary["id"],))["list_complete"] == 0
        )
    finally:
        db.close()


def test_dynamic_total_change_is_note_not_chase(tmp_path) -> None:
    pages = {1: [_row("b1"), _row("b2")], 2: [_row("b3"), _row("b4")]}

    class DriftFlk(FakeFlk):
        def handler(self, request):
            if request.url.path == "/law-search/search/list":
                body = json.loads(request.content)
                self.list_bodies.append(body)
                return httpx.Response(
                    200,
                    json={
                        "code": 200,
                        "total": 4 if body["pageNum"] == 1 else 5,
                        "rows": self.pages.get(body["pageNum"], []),
                    },
                )
            return super().handler(request)

    fake = DriftFlk(pages, total=5)
    db = _fresh_db(tmp_path)
    try:
        summary = _service(db, fake, page_size=2).run_new("full")
        assert summary["status"] == "completed"
        assert summary["total_at_start"] == 4
        assert [b["pageNum"] for b in fake.list_bodies] == [1, 2]
        notes = json.loads(
            db.fetchone("SELECT notes_json FROM legal_sync_run WHERE id=?", (summary["id"],))["notes_json"]
        )
        assert notes.get("last_seen_total") == 5
    finally:
        db.close()


def test_pause_resume_keeps_done_and_recovers_stale_running(tmp_path) -> None:
    rows = [_row("b1"), _row("b2"), _row("b3")]
    fake = FakeFlk({1: rows[:2], 2: rows[2:]}, total=3)
    db = _fresh_db(tmp_path)
    try:
        svc = _service(db, fake, page_size=2, max_jobs=1)
        first = svc.run_new("full")
        assert first["status"] == "paused"
        assert first["jobs"] == {"pending": 2, "running": 0, "done": 1, "failed": 0}
        run_id = first["id"]
        jobs = _job_rows(db, run_id)
        done_id = next(j["id"] for j in jobs if j["status"] == "done")
        # 模拟进程崩溃遗留 running job
        pending_id = next(j["id"] for j in jobs if j["status"] == "pending")
        db.execute("UPDATE legal_ingest_job SET status='running', attempts=attempts+1 WHERE id=?", (pending_id,))
        resumed = svc.resume_run(run_id)
        assert resumed["status"] == "completed"
        assert resumed["jobs"] == {"pending": 0, "running": 0, "done": 3, "failed": 0}
        assert db.fetchall("SELECT id FROM legal_ingest_job WHERE run_id=? AND status='done'", (run_id,)).__len__() == 3
        assert db.fetchone("SELECT attempts FROM legal_ingest_job WHERE id=?", (done_id,))["attempts"] == 1
        notes = json.loads(db.fetchone("SELECT notes_json FROM legal_sync_run WHERE id=?", (run_id,))["notes_json"])
        assert notes.get("recovered_running") == 1
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause")["n"] == 9
    finally:
        db.close()


def test_retry_failed_accumulates_attempts_and_clears_last_error(tmp_path) -> None:
    rows = [_row("b1"), _row("b2")]
    fake = FakeFlk({1: rows}, total=2, fail_details={"b2"})
    db = _fresh_db(tmp_path)
    try:
        svc = _service(db, fake, page_size=2)
        first = svc.run_new("full")
        assert first["status"] == "completed_with_failures"
        failed = db.fetchone("SELECT * FROM legal_ingest_job WHERE source_doc_id='b2'")
        assert failed["attempts"] == 1 and failed["last_error"]
        run_id = first["id"]
        # 修复上游后 retry：attempts 继续累加，last_error 清空
        fake.fail_details.clear()
        second = svc.resume_run(run_id, retry_failed=True)
        assert second["status"] == "completed"
        retried = db.fetchone("SELECT * FROM legal_ingest_job WHERE source_doc_id='b2'")
        assert retried["status"] == "done"
        assert retried["attempts"] == 2
        assert retried["last_error"] == ""
        notes = json.loads(db.fetchone("SELECT notes_json FROM legal_sync_run WHERE id=?", (run_id,))["notes_json"])
        assert notes.get("retried_failed") == 1
    finally:
        db.close()


def test_incremental_window_uses_only_completed_and_passes_gbrq(tmp_path) -> None:
    rows = [_row("b1")]
    fake = FakeFlk({1: rows}, total=1)
    db = _fresh_db(tmp_path)
    try:
        _seed_completed_full(db)
        svc = _service(db, fake, page_size=2, lookback_days=30, overlap_days=30)
        first = svc.run_new("incremental")
        assert first["status"] == "completed"
        assert first["window_start"] == "2026-11-21"
        assert first["window_end"] == "2026-12-21"
        assert fake.list_bodies[-1]["gbrq"] == ["2026-11-21", "2026-12-21"]
        # 造一条 completed_with_failures 的更晚 window_end：不得作为水位
        db.execute(
            "INSERT INTO legal_sync_run (source_site, mode, status, started_at, updated_at, window_start, window_end, "
            "page_size, next_page, list_complete, notes_json) VALUES ('flk','incremental','completed_with_failures',"
            "'2026-12-21T00:00:00+08:00','2026-12-21T00:00:00+08:00','2026-12-01','2026-12-31',50,1,1,'{}')"
        )
        from pilotstd.legal.sync import compute_incremental_window

        start, end = compute_incremental_window(db, today="2027-01-02", lookback_days=30, overlap_days=30)
        # 只认 completed 的 2026-12-21 → 2026-12-21 - 29 天；不是 2026-12-31 那条
        assert start == "2026-11-22"
        assert end == "2027-01-02"
        # 下一次完整 incremental 也走同一水位
        fake2 = FakeFlk({1: rows}, total=1)
        next_svc = _service(
            db, fake2, page_size=2, lookback_days=30, overlap_days=30, today_provider=lambda: "2027-01-02"
        )
        # first 是 2026-12-21 completed；更晚的 completed_with_failures 不推进水位
        second = next_svc.run_new("incremental")
        assert second["window_start"] == "2026-11-22"
        assert second["window_end"] == "2027-01-02"
    finally:
        db.close()


def test_reconcile_only_enqueues_missing_bbbs(tmp_path) -> None:
    existing = _row("b1")
    missing = _row("b2")
    fake = FakeFlk({1: [existing, missing]}, total=2)
    db = _fresh_db(tmp_path)
    try:
        from pilotstd.legal.normalization import document_from_list_row
        from pilotstd.legal.repository import upsert_document

        upsert_document(db, document_from_list_row(existing, today=date(2026, 12, 21)))
        summary = _service(db, fake, page_size=5).run_new("reconcile")
        assert summary["status"] == "completed"
        jobs = _job_rows(db, summary["id"])
        assert [j["source_doc_id"] for j in jobs] == ["b2"]
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 2
    finally:
        db.close()


def test_scheduled_incremental_disabled_does_not_request_and_unfinished_resume(tmp_path) -> None:
    from pilotstd.legal.sync import run_scheduled_incremental_job

    rows = [_row("b1"), _row("b2")]
    fake = FakeFlk({1: rows}, total=2)
    db = _fresh_db(tmp_path)
    try:
        _seed_completed_full(db)
        http = httpx.Client(transport=httpx.MockTransport(fake.handler))
        cfg = {"legal.collector.enabled": True, "legal.incremental.enabled": False}
        assert (
            run_scheduled_incremental_job(db=db, config=cfg, http=http, qps=0, daily_cap=100, sleep=lambda _s: None)
            is None
        )
        assert fake.list_bodies == []
        assert (
            run_scheduled_incremental_job(
                db=db,
                config={"legal.collector.enabled": True, "legal.incremental.enabled": True},
                http=http,
                qps=0,
                daily_cap=100,
                sleep=lambda _s: None,
                max_jobs=1,
                today_provider=lambda: TODAY,
                now_provider=lambda: NOW,
            )["status"]
            == "paused"
        )
        # 第二次调度发现 paused run，优先续跑而不是新建
        result = run_scheduled_incremental_job(
            db=db,
            config={"legal.collector.enabled": True, "legal.incremental.enabled": True},
            http=http,
            qps=0,
            daily_cap=100,
            sleep=lambda _s: None,
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
        )
        assert result["status"] == "completed"
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_sync_run WHERE mode='incremental'")["n"] == 1
    finally:
        db.close()
