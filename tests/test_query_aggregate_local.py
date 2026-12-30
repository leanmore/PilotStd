"""聚合入口本地正文命中 + 本地 PDF 打开路由测试。"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api import archive_pdf, query_aggregate
from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_search_metrics import load_metrics, metrics_path
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.core.db import Database
from pilotstd.query.aggregation import CONFIG_ENABLED, CONFIG_PER_SITE_TIMEOUT, CONFIG_TOTAL_BUDGET
from pilotstd.query.models import QueryResult

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


class _Cfg:
    def __init__(self, *, enabled: bool = True, search_enabled: bool = True, root: str = "") -> None:
        self._enabled = enabled
        self._search_enabled = search_enabled
        self._root = root

    def get(self, key: str, default: object = None) -> object:
        if key == CONFIG_ENABLED:
            return self._enabled
        if key == CONFIG_PER_SITE_TIMEOUT:
            return 2.0
        if key == CONFIG_TOTAL_BUDGET:
            return 3.0
        if key == "archive_pdf.search.enabled":
            return self._search_enabled
        if key == "storage.root_dir":
            return self._root
        return default


class _Adapter:
    def __init__(self, empty: bool = False) -> None:
        self._empty = empty

    @property
    def site_name(self) -> str:
        return "fake_site"

    def _search_candidates(self, term: str) -> list[QueryResult]:
        if self._empty:
            return []
        return [QueryResult(standard_number="GB/T 1.1-2020", standard_name="导则", status="现行")]


class _Engine:
    def __init__(self, adapter=None) -> None:
        self._adapter = adapter or _Adapter()

    def get_all_sites(self) -> list[str]:
        return ["fake_site"]

    def get_adapter(self, site: str):
        return self._adapter if site == "fake_site" else None


def _index_source(db, source: Path, *, with_meta: bool = True):
    if with_meta:
        db.execute(
            "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (str(source), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-27T00:00:00+08:00"),
        )
    return index_pdf(db, source, config_from_settings(None))


def _client(db, cfg, *, empty_adapter: bool = False) -> TestClient:
    app = FastAPI()
    app.include_router(query_aggregate.router)
    app.include_router(archive_pdf.router)
    mgr = SimpleNamespace(query_engine=_Engine(_Adapter(empty_adapter)), cfg=cfg, db=db)
    app.dependency_overrides[query_aggregate.get_manager_dep] = lambda: mgr
    app.dependency_overrides[archive_pdf.get_manager_dep] = lambda: mgr
    return TestClient(app)


def test_aggregate_response_includes_local_pdf_hits_and_stats(tmp_path) -> None:
    db = Database(str(tmp_path / "local-hits.db"))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _index_source(db, source)
        client = _client(db, _Cfg())
        resp = client.get("/api/query/aggregate", params={"query": "Article 1", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["local_pdf_hits"], "本地正文应命中 Article 1"
        hit = payload["local_pdf_hits"][0]
        assert hit["standard_number"] == "GB/T 1-2020" and hit["standard_name"] == "测试标准"
        assert hit["page_no"] == 1 and hit["status"] == "现行" and hit["file_name"] == "sample.pdf"
        assert "Article 1" in hit["snippet"] and "lineage_id" in hit
        assert "current_path" not in hit
        assert payload["stats"]["local_pdf_hits"] == len(payload["local_pdf_hits"])
        assert payload["stats"]["local_pdf_state"] == {"status": "ok", "error": ""}
        coverage = payload["stats"]["local_pdf_coverage"]
        assert coverage["total_active_pdfs"] == 1 and coverage["indexed_active_pdfs"] == 1
        assert coverage["unindexed_active_pdfs"] == 0 and coverage["indexed_pages"] >= 1
        assert coverage["jobs"]["completed"] == 1 and coverage["jobs"]["failed"] == 0
    finally:
        db.close()


def test_local_hits_survive_empty_external_results(tmp_path) -> None:
    db = Database(str(tmp_path / "local-only.db"))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _index_source(db, source)
        client = _client(db, _Cfg(), empty_adapter=True)
        resp = client.get("/api/query/aggregate", params={"query": "Article 1", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["items"] == []
        assert payload["local_pdf_hits"], "外部无结果时本地正文仍应返回"
        assert payload["stats"]["local_pdf_hits"] >= 1
    finally:
        db.close()


def test_aggregate_local_search_records_web_metric_without_raw_query(tmp_path) -> None:
    """Web 真实聚合入口记录 source=web 的脱敏指标；不含查询原文/片段/路径。"""
    db = Database(str(tmp_path / "local-metrics.db"))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _index_source(db, source)
        client = _client(db, _Cfg())
        resp = client.get("/api/query/aggregate", params={"query": "Article 1", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        log = load_metrics()
        assert log.file_present is True and len(log.records) == 1
        record = log.records[0]
        assert record["source"] == "web" and record["outcome"] == "ok"
        assert record["query_chars"] == 9 and record["term_lengths"] == [7, 1]
        assert record["is_single_char"] is False and record["is_short_word"] is True
        assert record["matched_pages"] >= 1
        assert record["returned_hits"] == len(payload["local_pdf_hits"]) == 1
        assert str(tmp_path) in str(metrics_path()), "测试指标路径应隔离在临时目录"
        raw = metrics_path().read_text(encoding="utf-8")
        for sensitive in ("Article", "sample.pdf", str(tmp_path)):
            assert sensitive not in raw
    finally:
        db.close()


def test_local_hits_can_be_disabled_without_breaking_external(tmp_path) -> None:
    db = Database(str(tmp_path / "local-disabled.db"))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _index_source(db, source)
        client = _client(db, _Cfg(search_enabled=False))
        resp = client.get("/api/query/aggregate", params={"query": "压力容器", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["local_pdf_hits"] == []
        assert payload["stats"]["local_pdf_state"] == {"status": "disabled", "error": ""}
        assert payload["items"], "关闭本地检索不应影响外部聚合结果"
    finally:
        db.close()


def test_local_timeout_or_error_is_reported_without_breaking_external(tmp_path, monkeypatch) -> None:
    """P2-08/P3-07：本地超时/异常返回 local_pdf_state 供 Web 展示与重试；外部仍照常。"""
    from pilotstd.archive_pdf.b_search import SearchTimeoutError

    db = Database(str(tmp_path / "local-state.db"))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _index_source(db, source)
        client = _client(db, _Cfg())

        def timeout(*_args, **_kwargs):
            raise SearchTimeoutError("timeout")

        monkeypatch.setattr(query_aggregate, "search_local_pdf_text", timeout)
        payload = client.get("/api/query/aggregate", params={"query": "压力容器", "max_sites": 2}).json()
        assert payload["local_pdf_hits"] == []
        assert payload["stats"]["local_pdf_state"] == {"status": "timeout", "error": "local_search_timeout"}
        assert payload["items"], "本地超时不得阻断外部结果"

        def fail(*_args, **_kwargs):
            raise RuntimeError("local boom")

        monkeypatch.setattr(query_aggregate, "search_local_pdf_text", fail)
        payload = client.get("/api/query/aggregate", params={"query": "压力容器", "max_sites": 2}).json()
        assert payload["local_pdf_hits"] == []
        assert payload["stats"]["local_pdf_state"]["status"] == "error"
        assert payload["items"], "本地异常不得阻断外部结果"
    finally:
        db.close()


def test_local_pdf_route_streams_only_allowed_active_pdf(tmp_path, monkeypatch) -> None:
    library = tmp_path / "library"
    library.mkdir()
    db = Database(str(tmp_path / "local-route.db"))
    try:
        source = library / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        result = _index_source(db, source)
        monkeypatch.setenv("STANDARD_ROOT", str(library))
        client = _client(db, _Cfg(root=str(library)))
        resp = client.get(f"/api/query/local-pdf/{result.lineage_id}")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("application/pdf")
        assert "inline" in resp.headers["content-disposition"]
        assert resp.content == source.read_bytes()

        assert client.get("/api/query/local-pdf/" + "0" * 26).status_code == 404
        assert client.get("/api/query/local-pdf/not-a-ulid").status_code == 404
        db.execute("UPDATE archive_pdf_lineage SET file_status='MISSING' WHERE lineage_id=?", (result.lineage_id,))
        assert client.get(f"/api/query/local-pdf/{result.lineage_id}").status_code == 404
    finally:
        db.close()


def test_local_pdf_route_rejects_path_outside_library_root(tmp_path, monkeypatch) -> None:
    library = tmp_path / "library"
    library.mkdir()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(TEXT_FIXTURE.read_bytes())
    db = Database(str(tmp_path / "local-route-outside.db"))
    try:
        result = _index_source(db, outside)
        monkeypatch.setenv("STANDARD_ROOT", str(library))
        client = _client(db, _Cfg(root=str(library)))
        assert client.get(f"/api/query/local-pdf/{result.lineage_id}").status_code == 404
    finally:
        db.close()
