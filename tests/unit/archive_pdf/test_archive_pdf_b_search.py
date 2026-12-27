"""本地正文检索服务测试：当前身份、去重、通配符转义、缺失文件、片段与元数据。"""

from __future__ import annotations

import json
from pathlib import Path

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_search import LocalPdfHit, search_local_pdf_text
from pilotstd.core.db import Database
from pilotstd.core.std_utils import build_standard_number

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def _index_text(db, tmp_path, b_config, *, name="sample.pdf", with_meta=True):
    target = tmp_path / name
    target.write_bytes(TEXT_FIXTURE.read_bytes())
    if with_meta:
        db.execute(
            "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (str(target), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-27T00:00:00+08:00"),
        )
    result = index_pdf(db, target, b_config)
    assert result.status == "COMPLETED"
    return target, result


def test_search_returns_current_page_hit_with_metadata_and_snippet(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        hits = search_local_pdf_text(db, "Article 1", limit=20, snippet_chars=80)
        assert len(hits) == 1
        hit = hits[0]
        assert isinstance(hit, LocalPdfHit)
        assert hit.lineage_id == result.lineage_id and hit.page_no == 1
        assert hit.standard_number == build_standard_number("GB/T", 1, None, 2020)
        assert hit.standard_name == "测试标准" and hit.status == "现行"
        assert hit.file_name == "sample.pdf"
        assert "Article 1" in hit.snippet
        assert set(hit.to_dict()) == {
            "lineage_id",
            "standard_number",
            "standard_name",
            "status",
            "page_no",
            "snippet",
            "file_name",
        }
        assert str(tmp_path) not in json.dumps(hit.to_dict(), ensure_ascii=False)
    finally:
        db.close()


def test_search_uses_latest_index_version_and_current_sha(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search-version.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        db.execute(
            "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
            "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
            (
                result.lineage_id,
                "f" * 64,
                1,
                "Article 1 OLD SHA",
                "b-text-v1:old",
                "c" * 64,
                "2026-12-27T00:00:00+08:00",
            ),
        )
        db.execute(
            "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
            "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
            (
                result.lineage_id,
                _current_sha(db, result.lineage_id),
                1,
                "Article 1 FRESH",
                "b-text-v1:future",
                "c" * 64,
                "2027-01-01T00:00:00+08:00",
            ),
        )
        hits = search_local_pdf_text(db, "Article 1")
        assert len(hits) == 1
        assert "FRESH" in hits[0].snippet and "OLD SHA" not in hits[0].snippet
    finally:
        db.close()


def _current_sha(db, lineage_id: str) -> str:
    row = db.fetchone("SELECT current_sha256 FROM archive_pdf_lineage WHERE lineage_id=?", (lineage_id,))
    assert row is not None
    return str(row["current_sha256"])


def test_search_terms_are_and_and_like_wildcards_are_literal(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search-terms.db"))
    try:
        _index_text(db, tmp_path, b_config)
        assert search_local_pdf_text(db, "Article permit")
        assert search_local_pdf_text(db, "Article zzz") == []
        assert search_local_pdf_text(db, "%") == []
        assert search_local_pdf_text(db, "_") == []
        assert search_local_pdf_text(db, "   ") == []
        assert search_local_pdf_text(None, "Article") == []
    finally:
        db.close()


def test_search_filters_missing_files(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search-missing.db"))
    try:
        target, _result = _index_text(db, tmp_path, b_config)
        assert search_local_pdf_text(db, "Article 1")
        target.unlink()
        assert search_local_pdf_text(db, "Article 1") == []
    finally:
        db.close()


def test_search_without_metadata_falls_back_to_file_name(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search-nometa.db"))
    try:
        _target, _result = _index_text(db, tmp_path, b_config, name="no-meta.pdf", with_meta=False)
        hits = search_local_pdf_text(db, "Article")
        assert len(hits) == 1
        assert hits[0].standard_number == "" and hits[0].standard_name == "" and hits[0].status == ""
        assert hits[0].file_name == "no-meta.pdf"
    finally:
        db.close()


def test_search_limit_and_snippet_width(tmp_path, b_config) -> None:
    db = Database(str(tmp_path / "search-limit.db"))
    try:
        target, result = _index_text(db, tmp_path, b_config)
        sha = _current_sha(db, result.lineage_id)
        for page_no in (2, 3, 4):
            db.execute(
                "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
                "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
                (
                    result.lineage_id,
                    sha,
                    page_no,
                    "Article 1 extra page " + str(page_no),
                    b_config.index_version(),
                    b_config.snapshot_hash(),
                    "2026-12-27T23:00:00+08:00",
                ),
            )
        limited = search_local_pdf_text(db, "Article 1", limit=2, snippet_chars=40)
        assert len(limited) == 2
        for hit in limited:
            assert len(hit.snippet) <= 42
        assert search_local_pdf_text(db, "Article 1", limit=999)
        assert len(search_local_pdf_text(db, "Article 1", limit=999)) == 4
        assert target.exists()
    finally:
        db.close()
