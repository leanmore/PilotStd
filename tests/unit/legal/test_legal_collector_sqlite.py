"""迁移 + 持久化 + 采集器（真实 Database 临时库 + httpx.MockTransport）。"""

from __future__ import annotations

import hashlib

import httpx
import pytest

from tests.unit.legal.helpers import DOC_BBBS, sample_detail, sample_docx, sample_list_row


def _fresh_db(tmp_path):
    from pilotstd.core.db import Database

    return Database(str(tmp_path / "legal.db"))


def _handler(docx: bytes, *, detail_calls: dict | None = None, link_path: str = "prod/test/test.docx"):
    state = detail_calls if detail_calls is not None else {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/law-search/search/flfgDetails":
            state["n"] += 1
            if state.get("first_307") and state["n"] == 1:
                return httpx.Response(307, headers={"Location": "/law-search/search/flfgDetails"})
            return httpx.Response(200, json={"code": 200, "data": sample_detail()})
        if request.url.path == "/law-search/download/pc":
            return httpx.Response(
                200,
                json={"code": 200, "data": {"url": f"https://files.example.test/{link_path}?sig=x"}},
            )
        if request.url.host == "files.example.test":
            return httpx.Response(200, content=docx)
        raise AssertionError(f"unexpected {request.url}")

    return handler


def _collector(db, handler, **kwargs):
    from pilotstd.legal.collector import build_flk_collector

    params = {
        "qps": 0,
        "daily_cap": 100,
        "sleep": lambda _seconds: None,
        "today_provider": lambda: "2026-12-21",
        "now_provider": lambda: "2026-12-21T00:30:00+08:00",
        "max_retries": 2,
        "backoff_base": 0,
    }
    params.update(kwargs)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return build_flk_collector(db, http=http, **params)


def test_fresh_database_has_legal_tables_and_registers_current_migration(tmp_path) -> None:
    from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS

    db = _fresh_db(tmp_path)
    try:
        assert sorted(MIGRATIONS) == list(range(2, CURRENT_SCHEMA_VERSION + 1))
        for table in (
            "legal_document",
            "legal_version",
            "legal_clause",
            "legal_validity",
            "legal_source_snapshot",
        ):
            row = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
            assert row is not None, table
        cols = {r["name"] for r in db.fetchall("PRAGMA table_info(legal_document)")}
        assert {"jurisdiction", "applicability_tags_json", "raw_file_sha256", "content_status"} <= cols
        # 幂等：再执行一次当前迁移不报错，数据不丢
        MIGRATIONS[CURRENT_SCHEMA_VERSION](db)
        assert db.fetchone("SELECT 1 AS x")["x"] == 1
    finally:
        db.close()


def test_list_page_records_snapshot_and_returns_rows(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/law-search/search/list"
            return httpx.Response(200, json={"code": 200, "total": 1, "rows": [sample_list_row()]})

        collector = _collector(db, handler)
        page = collector.list_page(1, 5, search_content="安全", search_type=1)
        assert page.total == 1
        assert page.rows[0]["bbbs"] == DOC_BBBS
        snapshot = db.fetchone("SELECT * FROM legal_source_snapshot")
        assert snapshot["fetch_mode"] == "list"
        assert snapshot["http_status"] == 200
    finally:
        db.close()


def test_collect_document_persists_document_validity_versions_clauses_and_snapshots(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:
        docx = sample_docx()
        collector = _collector(db, _handler(docx))
        result = collector.collect_document(sample_list_row())
        assert result.status == "ok"
        assert result.clause_count == 3
        assert result.content_changed is True
        assert result.validity_changed is False
        doc = db.fetchone("SELECT * FROM legal_document WHERE source_doc_id=?", (DOC_BBBS,))
        assert doc["title"] == "中华人民共和国安全生产法"
        assert doc["validity_status"] == "现行"
        assert doc["content_status"] == "parsed"
        assert doc["raw_file_sha256"] == hashlib.sha256(docx).hexdigest()
        assert len(doc["content_hash"]) == 64
        assert doc["jurisdiction"] == ""
        validity = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc["id"],))
        assert validity["status"] == "现行"
        assert validity["check_count"] == 1
        clauses = db.fetchall(
            "SELECT clause_no, text FROM legal_clause WHERE legal_document_id=? ORDER BY ordinal", (doc["id"],)
        )
        assert [c["clause_no"] for c in clauses] == ["第一条", "第二条", "第三条"]
        assert "台账应当保存三年。" in clauses[1]["text"]
        versions = db.fetchall("SELECT * FROM legal_version WHERE legal_document_id=?", (doc["id"],))
        assert len(versions) == 2
        assert sum(int(v["is_current"]) for v in versions) == 1
        snaps = db.fetchall("SELECT * FROM legal_source_snapshot ORDER BY id")
        assert [s["fetch_mode"] for s in snaps] == ["detail", "download_link:docx", "download_file:docx"]
        assert [s["http_status"] for s in snaps] == [200, 200, 200]
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 1

        # 二次采同一行：不重复插入，正文未变标 unchanged，状态检查计数递增
        again = collector.collect_document(sample_list_row())
        assert again.status == "unchanged"
        assert again.document_id == result.document_id
        assert again.content_changed is False
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause")["n"] == 3
        assert db.fetchone("SELECT check_count FROM legal_validity")["check_count"] == 2
    finally:
        db.close()


def test_content_null_detail_still_parses_docx_and_is_not_failure(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:
        # sample_detail() 的 content 已是 None；仍必须成功下载解析
        assert sample_detail()["content"] is None
        result = _collector(db, _handler(sample_docx())).collect_document(sample_list_row())
        assert result.status == "ok"
        assert db.fetchone("SELECT content_status FROM legal_document")["content_status"] == "parsed"
    finally:
        db.close()


def test_transient_307_is_retried_and_snapshot_records_all_attempts(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:
        state = {"n": 0, "first_307": True}
        result = _collector(db, _handler(sample_docx(), detail_calls=state)).collect_document(sample_list_row())
        assert result.status == "ok"
        assert state["n"] == 2
        modes = [r["fetch_mode"] for r in db.fetchall("SELECT fetch_mode FROM legal_source_snapshot ORDER BY id")]
        assert modes.count("detail") == 2
        statuses = [r["http_status"] for r in db.fetchall("SELECT http_status FROM legal_source_snapshot ORDER BY id")]
        assert statuses.count(307) == 1
        assert statuses.count(200) == 3
    finally:
        db.close()


def test_object_path_mismatch_rejects_content_and_marks_row_failed(tmp_path) -> None:
    db = _fresh_db(tmp_path)
    try:
        collector = _collector(db, _handler(sample_docx(), link_path="prod/test/other.docx"))
        results = collector.collect_rows([sample_list_row()])
        assert results[0].status == "failed"
        assert "FlkProtocolError" in results[0].error
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause")["n"] == 0
        doc = db.fetchone("SELECT content_status, raw_file_sha256 FROM legal_document")
        assert doc["content_status"] == "pending"
        assert doc["raw_file_sha256"] == ""
    finally:
        db.close()


def test_daily_cap_zero_blocks_before_any_http_and_reports_failed(tmp_path) -> None:
    from pilotstd.legal.collector import DailyCapReached

    db = _fresh_db(tmp_path)
    try:
        collector = _collector(db, _handler(sample_docx()), daily_cap=0)
        with pytest.raises(DailyCapReached):
            collector.collect_document(sample_list_row())
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_source_snapshot")["n"] == 0
        result = collector.collect_rows([sample_list_row()])[0]
        assert result.status == "failed"
        assert "DailyCapReached" in result.error
    finally:
        db.close()
