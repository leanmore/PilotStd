"""P2-A SAMR Task 0 离线适配器与广域来源同步测试（MockTransport，不联网）。"""

from __future__ import annotations

import json

import httpx
import pytest

from pilotstd.core.status import Status
from tests.unit.legal.test_sync_p1b import NOW, TODAY, _fresh_db


def _list_html(rows: list[dict], total: int, page_no: int = 1) -> str:
    items = []
    for row in rows:
        items.append(
            '<ul><li style="height:54px;line-height:54px;">1</li>'
            f'<li><div class="gzbt"><a href="{row["href"]}">{row["title"]}</a></div>'
            f'<div class="gzzy">{row["doc_no"]}</div></li>'
            '<li class="gzxz"><a href="/attach/test.pdf?fileName=test.pdf">下载pdf版</a>'
            '<a href="/attach/test.docx?fileName=test.docx">下载文字版</a></li></ul>'
        )
    return (
        "<html><body>" + "".join(items) + f'<div class="pagination" rows="15" count="{total}" '
        f'pageNo="{page_no}"></div></body></html>'
    )


def _detail_html(doc: dict, kind: str) -> str:
    pub = doc["pub"]
    body = "".join(f"<p>{p}</p>" for p in doc["paras"])
    extra = f'<div class="gfxwjcontent">{body}</div>' if kind == "normative" else body
    return (
        f'<html><head><meta name="ArticleTitle" content="{doc["title"]}">'
        f'<meta name="PubDate" content="{pub} 10:00"></head><body>'
        '<div class="gzdownload"><a href="/attach/test.pdf?fileName=test.pdf">下载pdf版</a></div>'
        f'<p class="gztitle">{doc["title"]}</p>'
        + ("" if kind == "normative" else f'<p class="gztz">{doc["gztz"]}</p>')
        + (f'<p class="gztz">{doc["gztz"]}</p><div class="gfxwjcontent">{body}</div>' if kind == "normative" else extra)
        + "</body></html>"
    )


def _doc(aid: str, title: str, pub: str, *, gztz: str = "国市监测试〔2026〕1号") -> dict:
    return {
        "id": aid,
        "title": title,
        "href": f"/zw/zfxxgk/zc/xzgfxwj/art/2026/art_{aid}.html",
        "doc_no": gztz,
        "gztz": gztz,
        "pub": pub,
        "paras": [
            "第一条 为了测试来源适配，制定本办法。",
            "第二条 本办法自2027年1月1日起施行。",
        ],
    }


def _handler(state: dict, kind: str = "normative"):
    def handler(request: httpx.Request) -> httpx.Response:
        docs = {d["id"]: d for d in state["rows"]}
        if request.url.path.endswith("/build/unit"):
            rows = [{"href": d["href"], "title": d["title"], "doc_no": d["doc_no"]} for d in state["rows"]]
            return httpx.Response(
                200,
                json={"data": {"html": _list_html(rows, state["total"], page_no=1)}},
            )
        name = request.url.path.rsplit("/", 1)[-1]
        aid = name.removeprefix("art_").removesuffix(".html")
        # 详情页 URL 是 art_<id>.html，而列表 href 用 art_<id>.html；这里映射回 fixture。
        doc = docs.get(aid) or next((d for d in docs.values() if d["href"].endswith(name)), None)
        if doc is None:
            return httpx.Response(404)
        return httpx.Response(200, text=_detail_html(doc, kind))

    return handler


def _adapter(db, state: dict, *, kind: str = "normative", source: str = "samr_normative"):
    from pilotstd.legal.sources.http import SourceHttp
    from pilotstd.legal.sources.samr import SamrAdapter

    http = httpx.Client(transport=httpx.MockTransport(_handler(state, kind)))
    return SamrAdapter(
        source,
        SourceHttp(
            db,
            source,
            http=http,
            qps=0,
            daily_cap=100,
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
            sleep=lambda _s: None,
            max_retries=0,
        ),
    )


def test_samr_adapter_parses_list_detail_clauses_and_pending_status(tmp_path) -> None:

    state = {"total": 2, "rows": [_doc("a1", "测试办法一", "2026-12-01"), _doc("a2", "测试办法二", "2026-12-02")]}
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state)
        page = adapter.fetch_page(page_num=1, page_size=50, run={})
        assert page.total == 2 and page.has_more is False and len(page.rows) == 2
        assert page.rows[0]["source_doc_id"] == "art_a1"
        result = adapter.collect_row(page.rows[0], now=NOW)
        assert result.status == "ok" and result.clause_count == 2
        doc = db.fetchone("SELECT * FROM legal_document WHERE source_doc_id='art_a1'")
        assert doc["doc_type"] == "部门规范性文件"
        assert doc["validity_status"] == Status.PENDING.value
        assert doc["publish_date"] == "2026-12-01"
        validity = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (doc["id"],))
        assert validity["status"] == Status.PENDING.value
        assert validity["evidence_level"] == "L1"
        assert validity["detail_at"] == NOW and validity["list_at"] == NOW
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause WHERE legal_document_id=?", (doc["id"],))["n"] == 2
        # 同文档重抓幂等 unchanged。
        assert adapter.collect_row(page.rows[0], now=NOW).status == "unchanged"
        # 窗口外的新文档只 skipped，不落库。
        skipped = adapter.collect_row(page.rows[1], window_start="2026-12-10", window_end="2026-12-20", now=NOW)
        assert skipped.status == "skipped"
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 1
        snap = db.fetchall("SELECT fetch_mode FROM legal_source_snapshot ORDER BY id")
        assert [s["fetch_mode"] for s in snap] == ["list", "detail", "detail", "detail"]
    finally:
        db.close()


def test_samr_rule_adapter_extracts_issuer_effective_and_dates(tmp_path) -> None:
    state = {
        "total": 1,
        "rows": [
            _doc(
                "r1",
                "涉企收费测试办法",
                "2026-12-04",
                gztz="（2026年10月30日国家市场监督管理总局、中华人民共和国财政部令第131号公布 自2027年1月1日起施行）",
            )
        ],
    }
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state, kind="rules", source="samr_gz_zjh")
        page = adapter.fetch_page(page_num=1, page_size=50, run={})
        res = adapter.collect_row(page.rows[0], now=NOW)
        assert res.status == "ok"
        doc = db.fetchone("SELECT * FROM legal_document")
        assert doc["doc_type"] == "部门规章"
        assert doc["issuing_authority"] == "国家市场监督管理总局、中华人民共和国财政部"
        assert doc["effective_date"] == "2027-01-01"
        assert doc["publish_date"] == "2026-12-04"
    finally:
        db.close()


def test_source_sync_full_then_incremental_window_with_skips(tmp_path) -> None:
    from pilotstd.legal.freshness import get_source_state, read_witness_conclusions
    from pilotstd.legal.source_sync import SourceSyncService

    state = {"total": 1, "rows": [_doc("a1", "测试办法一", "2026-12-01")]}
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state)
        svc = SourceSyncService(db, adapter, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW)
        full = svc.run_new("full")
        assert full["status"] == "completed"
        assert full["total_at_start"] == 1 and full["jobs"]["done"] == 1
        assert get_source_state(db, "samr_normative").catchup_state == "done"
        # 增量：列表新增 B（窗口内）与 C（窗口外），A 已存在只刷新 list_at。
        state["rows"] = [
            _doc("a1", "测试办法一", "2026-12-01"),
            _doc("b2", "测试办法二", "2026-12-22"),
            _doc("c3", "测试办法三", "2026-12-10"),
        ]
        state["total"] = 3
        inc = svc.run_new("incremental", window_start="2026-12-20", window_end="2026-12-23")
        assert inc["status"] == "completed"
        assert inc["total_at_start"] == 3 and inc["jobs"]["done"] == 2 and inc["jobs"]["failed"] == 0
        assert inc["notes"].get("window_skipped") == 1
        assert inc["notes"].get("list_seen") == 3 and inc["notes"].get("existing_rows") == 1
        docs = db.fetchall("SELECT source_doc_id FROM legal_document ORDER BY source_doc_id")
        assert [d["source_doc_id"] for d in docs] == ["art_a1", "art_b2"]
        # 来源态同套：generation 0、健康、双见证已落盘。
        source_state = get_source_state(db, "samr_normative")
        assert source_state.state_generation == 0 and source_state.drift_mode == "healthy"
        doc_a = db.fetchone("SELECT id FROM legal_document WHERE source_doc_id='art_a1'")
        witnesses, gen = read_witness_conclusions(db, "samr_normative", doc_a["id"], now=NOW)
        assert gen == 0 and {w.witness_type for w in witnesses} == {"list", "detail"}
    finally:
        db.close()


def test_source_sync_pause_resume_max_jobs_and_date_window_validation(tmp_path) -> None:
    from pilotstd.legal.source_sync import SourceSyncService

    state = {
        "total": 2,
        "rows": [_doc("a1", "测试办法一", "2026-12-21"), _doc("a2", "测试办法二", "2026-12-21")],
    }
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state)
        svc = SourceSyncService(db, adapter, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW)
        with pytest.raises(ValueError):
            svc.run_new("incremental")
        first = svc.run_new("full", max_jobs=1)
        assert first["status"] == "paused" and first["jobs"]["done"] == 1 and first["jobs"]["pending"] == 1
        resumed = svc.resume_run(first["id"])
        assert resumed["status"] == "completed" and resumed["jobs"]["done"] == 2
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 2
    finally:
        db.close()


def test_source_sync_batch_manifest_records_provenance_and_dedupes(tmp_path) -> None:
    from pilotstd.legal.source_sync import SourceSyncService

    state = {
        "total": 2,
        "rows": [_doc("a1", "测试办法一", "2026-12-21"), _doc("a2", "测试办法二", "2026-12-22")],
    }
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state)
        svc = SourceSyncService(db, adapter, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW)
        entries = [
            {"source_doc_id": "art_a1", "url": state["rows"][0]["href"]},
            {"source_doc_id": "art_a2", "source_url": state["rows"][1]["href"], "source_site": "samr_normative"},
        ]
        # manifest 中的相对 href 不是官方绝对 URL：补全后再交 service（CLI 清单要求官方 URL）。
        for entry in entries:
            entry["url"] = entry.pop("url", None) or entry.pop("source_url")
            entry["url"] = "https://www.samr.gov.cn" + entry["url"]
        result = svc.run_batch(
            entries, operator="tester", batch_id="samr-batch-01", manifest_sha256="deadbeef", max_jobs=None
        )
        assert result["mode"] == "batch" and result["status"] == "completed"
        assert result["jobs"]["done"] == 2 and result["jobs"]["failed"] == 0
        assert result["notes"]["operator"] == "tester" and result["notes"]["manifest_sha256"] == "deadbeef"
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 2
        with pytest.raises(ValueError):
            svc.run_batch(
                [{"source_doc_id": "x", "url": "https://example.test/x", "source_site": "other"}],
                operator="tester",
                batch_id="bad",
                manifest_sha256="x",
            )
    finally:
        db.close()


def test_source_sync_batch_local_path_html_evidence_and_same_path(tmp_path) -> None:
    from pilotstd.legal.freshness import read_witness_conclusions
    from pilotstd.legal.source_sync import SourceSyncService

    state = {"total": 0, "rows": []}
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state)
        doc = _doc("local1", "本地测试办法", "2026-12-22")
        url = "https://www.samr.gov.cn/zw/zfxxgk/zc/xzgfxwj/art/2026/art_local1.html"
        local_file = tmp_path / "local1.html"
        local_file.write_text(_detail_html(doc, "normative"), encoding="utf-8")
        import hashlib

        local_sha = hashlib.sha256(local_file.read_bytes()).hexdigest()
        entries = [
            {
                "source_doc_id": "art_local1",
                "title": doc["title"],
                "source_url": url,
                "local_path": str(local_file),
                "publish_date": "2026-12-22",
                "doc_no": doc["gztz"],
            }
        ]
        svc = SourceSyncService(db, adapter, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW)
        result = svc.run_batch(entries, operator="alice", batch_id="batch-local-01", manifest_sha256="manifest-sha")
        assert result["status"] == "completed" and result["jobs"]["done"] == 1
        assert result["notes"]["local_path_entries"] == 1
        row = db.fetchone("SELECT * FROM legal_document")
        assert row["source_url"] == url and row["content_status"] == "parsed"
        meta = json.loads(row["meta_json"])
        assert meta["raw_source"] == "local_file" and meta["local_path"] == str(local_file)
        assert meta["local_file_sha256"] == local_sha and meta["credential_url"] == url
        assert meta["batch_id"] == "batch-local-01" and meta["operator"] == "alice"
        assert meta["manifest_sha256"] == "manifest-sha"
        v = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (row["id"],))
        assert v["status"] == Status.PENDING.value and v["evidence_level"] == "L1"
        assert local_sha in v["evidence"] and url in v["evidence"]
        assert v["detail_at"] == NOW and v["list_at"] == NOW
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause WHERE legal_document_id=?", (row["id"],))["n"] == 2
        snap = db.fetchone("SELECT * FROM legal_source_snapshot")
        assert snap["fetch_mode"] == "local_file" and snap["http_status"] == 0
        assert snap["method"] == "LOCAL" and snap["response_sha256"] == local_sha
        assert snap["request_url"] == url
        # 本地文件不消耗共享 HTTP 日预算。
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_daily_budget")["n"] == 0
        witnesses, gen = read_witness_conclusions(db, "samr_normative", row["id"], now=NOW)
        assert gen == 0 and {w.witness_type for w in witnesses} == {"list", "detail"}
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_source_snapshot")["n"] == 1
    finally:
        db.close()


def test_source_sync_batch_local_path_docx_and_rejects_missing_credential(tmp_path) -> None:
    from docx import Document

    from pilotstd.legal.source_sync import SourceSyncService

    state = {"total": 0, "rows": []}
    db = _fresh_db(tmp_path)
    try:
        adapter = _adapter(db, state, kind="rules", source="samr_gz_zjh")
        svc = SourceSyncService(db, adapter, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW)
        docx_path = tmp_path / "local.docx"
        d = Document()
        d.add_paragraph("第一条 为规范测试，制定本办法。")
        d.add_paragraph("第二条 本办法自2027年1月1日起施行。")
        d.save(docx_path)
        base = {
            "source_doc_id": "art_local_docx",
            "title": "本地规章测试办法",
            "source_url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2026/art_local_docx.html",
            "local_path": str(docx_path),
        }
        with pytest.raises(ValueError):
            svc.run_batch([{**base, "source_url": ""}], operator="alice", batch_id="b1", manifest_sha256="h")
        with pytest.raises(ValueError):
            svc.run_batch(
                [{**base, "source_url": "https://example.com/x.html"}],
                operator="alice",
                batch_id="b2",
                manifest_sha256="h",
            )
        with pytest.raises(ValueError):
            svc.run_batch([{**base, "title": ""}], operator="alice", batch_id="b3", manifest_sha256="h")
        ok = svc.run_batch([base], operator="alice", batch_id="b4", manifest_sha256="h")
        assert ok["status"] == "completed" and ok["jobs"]["done"] == 1
        row = db.fetchone("SELECT * FROM legal_document")
        assert row["doc_type"] == "部门规章" and row["content_status"] == "parsed"
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_clause")["n"] == 2
        assert db.fetchone("SELECT fetch_mode FROM legal_source_snapshot")["fetch_mode"] == "local_file"
        # 哈希不符的 manifest 条目必须失败，不产生文档。
        bad = {**base, "source_doc_id": "art_local_bad", "local_file_sha256": "deadbeef"}
        failed = svc.run_batch([bad], operator="alice", batch_id="b5", manifest_sha256="h")
        assert failed["status"] == "completed_with_failures" and failed["jobs"]["failed"] == 1
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 1
    finally:
        db.close()
