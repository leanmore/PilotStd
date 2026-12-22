"""P2 A6：SAMR 官方规章有效性目录解析/唯一匹配/回写与待确认边界。"""

from __future__ import annotations

import httpx

from pilotstd.core.status import Status
from pilotstd.legal.models import LegalDocumentRecord
from pilotstd.legal.repository import upsert_document, upsert_validity
from tests.unit.legal.test_sync_p1b import NOW, TODAY, _fresh_db


def _doc(db, doc_id: str, title: str, source: str = "samr_gz_zjh") -> int:
    rec = LegalDocumentRecord(
        source_site=source,
        source_doc_id=doc_id,
        title=title,
        doc_type="部门规章" if source.startswith("samr_gz") else "部门规范性文件",
        issuing_authority="国家市场监督管理总局",
        publish_date="2026-01-01",
        effective_date="",
        validity_status=Status.PENDING.value,
        raw_status_code="",
        source_url=f"https://www.samr.gov.cn/{doc_id}.html",
        flfg_code_id="",
    )
    up = upsert_document(db, rec, now=NOW)
    upsert_validity(db, up.document_id, Status.PENDING.value, evidence="page", evidence_level="L1", checked_at=NOW)
    return up.document_id


def test_parse_directory_rows_conflict_and_non_rule_filtered() -> None:
    from pilotstd.legal.sources.samr_validity import normalize_title, parse_directory_rows

    rows = [
        ["l1", "测试办法一", "规章", 2001, "类别", "2026-01-01"],
        ["l2", "测试办法一", "规章", 2001, "类别", "2026-01-01"],
        ["l3", "冲突办法", "规章", 2001],
        ["l4", "冲突办法", "规章", 2002],
        ["l5", "不是规章", "行政法规", 2001],
    ]
    result = parse_directory_rows(rows)
    assert normalize_title("《测试 办法一》") == normalize_title("测试办法一")
    assert result["测试办法一"]["status"] == Status.ACTIVE.value and not result["测试办法一"]["conflict"]
    assert result["冲突办法"]["conflict"] is True and result["冲突办法"]["status"] == ""
    assert "不是规章" not in result


def test_fetch_and_apply_rule_validity_directory(tmp_path) -> None:
    from pilotstd.legal.sources.samr_validity import (
        apply_directory_to_rules,
        fetch_rule_directory,
    )

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        assert request.url.path.endswith("/getLawStore.do")
        form = request.content.decode("utf-8")
        assert "validLevel=%E8%A7%84%E7%AB%A0" in form or "validLevel=规章" in form
        rows = [
            ["l1", "测试办法一", "规章", 2001, "类别", "2026-01-01"],
            ["l2", "测试办法二", "规章", 2002, "类别", "2026-02-01"],
            ["l3", "测试办法三", "规章", 2001],
            ["l4", "测试办法三", "规章", 2002],
            ["l5", "测试办法四", "规章", 9999],
            ["l6", "规范性文件一", "行政规范性文件", 2001],
        ]
        return httpx.Response(200, json={"page": {"pageNo": 1, "pageSize": 50, "count": len(rows), "result": rows}})

    db = _fresh_db(tmp_path)
    try:
        d1 = _doc(db, "d1", "测试办法一")
        d2 = _doc(db, "d2", "测试办法二")
        d3 = _doc(db, "d3", "测试办法三")
        d4 = _doc(db, "d4", "测试办法四")
        d5 = _doc(db, "d5", "目录没有的规章")
        dn = _doc(db, "dn", "测试办法一", source="samr_normative")
        http = httpx.Client(transport=httpx.MockTransport(handler))
        directory = fetch_rule_directory(
            db, http=http, qps=0, daily_cap=100, page_size=50, today_provider=lambda: TODAY, now_provider=lambda: NOW
        )
        assert len(directory) == 4 and calls["n"] == 1
        summary = apply_directory_to_rules(db, directory, now=NOW)
        assert summary["total"] == 5 and summary["updated"] == 2
        assert summary["conflict"] == 1 and summary["unmatched"] == 1 and summary["unknown_status"] == 1
        v1 = db.fetchone("SELECT * FROM legal_validity WHERE legal_document_id=?", (d1,))
        assert v1["status"] == Status.ACTIVE.value and v1["evidence_level"] == "L2"
        assert "lawId=l1" in v1["evidence"] and "timeValid=2001" in v1["evidence"]
        assert (
            db.fetchone("SELECT validity_status,raw_status_code FROM legal_document WHERE id=?", (d1,))[
                "raw_status_code"
            ]
            == "2001"
        )
        assert (
            db.fetchone("SELECT status FROM legal_validity WHERE legal_document_id=?", (d2,))["status"]
            == Status.UPCOMING.value
        )
        # 冲突/未知/无匹配/非规章来源均保持待确认，不能猜现行。
        for doc_id in (d3, d4, d5, dn):
            assert (
                db.fetchone("SELECT status FROM legal_validity WHERE legal_document_id=?", (doc_id,))["status"]
                == Status.PENDING.value
            )
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_source_snapshot")["n"] == 1
    finally:
        db.close()


def test_validity_directory_periodic_rerun_breaks_old_generation(tmp_path) -> None:
    from pilotstd.legal.basis_gate import check_document_basis
    from pilotstd.legal.freshness import read_witness_conclusions, refresh_source_conclusions, witness_fresh
    from pilotstd.legal.models import ParsedClause
    from pilotstd.legal.repository import replace_clauses, update_document_content
    from pilotstd.legal.source_jobs import run_scheduled_ministry_validity_refresh_job
    from pilotstd.legal.sources.samr_validity import run_samr_rule_validity_enrichment

    def handler(request: httpx.Request) -> httpx.Response:
        rows = [["l1", "测试办法一", "规章", 2001, "类别", "2026-01-01"]]
        return httpx.Response(200, json={"page": {"pageNo": 1, "pageSize": 50, "count": 1, "result": rows}})

    db = _fresh_db(tmp_path)
    try:
        doc_id = _doc(db, "d1", "测试办法一")
        db.execute("UPDATE legal_validity SET list_at=?, detail_at=? WHERE legal_document_id=?", (NOW, NOW, doc_id))
        replace_clauses(
            db,
            doc_id,
            [ParsedClause(clause_no="第一条", text="第一条 测试。", ordinal=0)],
            "https://www.samr.gov.cn/d1.html",
        )
        update_document_content(db, doc_id, content_status="parsed", content_hash="h1", raw_file_sha256="", now=NOW)
        refresh_source_conclusions(db, "samr_gz_zjh", now=NOW)
        old_witnesses, old_gen = read_witness_conclusions(db, "samr_gz_zjh", doc_id, now=NOW)
        assert old_gen == 0 and old_witnesses
        assert not check_document_basis(db, doc_id, now=NOW).allowed  # 尚未拿到现行目录证据
        http = httpx.Client(transport=httpx.MockTransport(handler))
        cfg = {"legal.ministry.qps": 0, "legal.ministry.daily_cap": 100}
        result = run_samr_rule_validity_enrichment(
            db,
            http=http,
            config=cfg,
            now=NOW,
            page_size=50,
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
            sleep=lambda _s: None,
        )
        assert result["changed"] == 1 and result["generation_bumped"] == ["samr_gz_zjh"]
        assert witness_fresh(old_witnesses[0], now=NOW, current_generation=1) is False
        new_witnesses, new_gen = read_witness_conclusions(db, "samr_gz_zjh", doc_id, now=NOW)
        assert new_gen == 1 and all(w.based_on_generation == 1 for w in new_witnesses)
        decision = check_document_basis(db, doc_id, now=NOW)
        assert decision.allowed
        # 第二次目录重跑幂等：状态/证据未变，不 bump、不无故失效新见证。
        again = run_samr_rule_validity_enrichment(
            db,
            http=http,
            config=cfg,
            now=NOW,
            page_size=50,
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
            sleep=lambda _s: None,
        )
        assert again["changed"] == 0 and again["generation_bumped"] == []
        assert (
            db.fetchone("SELECT state_generation FROM legal_source_state WHERE source_site='samr_gz_zjh'")[
                "state_generation"
            ]
            == 1
        )
        assert check_document_basis(db, doc_id, now=NOW).allowed
        # 定期入口默认关闭；开启后走同一目录刷新链。
        assert run_scheduled_ministry_validity_refresh_job(db=db, config={"legal.ministry.enabled": False}) is None
        scheduled = run_scheduled_ministry_validity_refresh_job(
            db=db,
            config={
                "legal.ministry.enabled": True,
                "legal.ministry.validity_refresh.enabled": True,
                "legal.ministry.qps": 0,
                "legal.ministry.daily_cap": 100,
            },
            http=http,
            now=NOW,
            page_size=50,
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
            sleep=lambda _s: None,
        )
        assert scheduled["status"] == "completed" and scheduled["changed"] == 0
    finally:
        db.close()
