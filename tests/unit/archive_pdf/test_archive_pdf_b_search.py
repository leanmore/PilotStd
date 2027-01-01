"""本地正文检索服务测试：当前身份、去重、通配符转义、缺失文件、片段与元数据。

另覆盖 P1-03（大库候选不做预去重窗口截断）与 P2-10（同页多 index_version 先取最新行再匹配）。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_search import LocalPdfHit, search_local_pdf_text
from pilotstd.core.db import Database, DatabaseError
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
        future_indexed_at = (datetime.now().astimezone() + timedelta(days=2)).isoformat(
            timespec="seconds"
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
                # 相对当前时间 +2 天：避免写死未来日期到期后早于 _index_text 生成的当前时间
                future_indexed_at,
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


def test_search_does_not_truncate_candidates_at_old_fetch_window(tmp_path, b_config) -> None:
    """P1-03：匹配页超过旧 160 行预取窗口时，仍按全量候选评分排序，不丢高相关页。"""
    db = Database(str(tmp_path / "search-window.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        sha = _current_sha(db, result.lineage_id)
        # 220 个匹配页：第 1 页词频最高但最早写入；旧实现按 indexed_at DESC, id DESC 取前 160 行，
        # 会直接挤掉第 1 页以及第 2..60 页（它们都排在 61..220 页之后）。
        for page_no in range(2, 221):
            db.execute(
                "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
                "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
                (
                    result.lineage_id,
                    sha,
                    page_no,
                    "needle 普通页",
                    b_config.index_version(),
                    b_config.snapshot_hash(),
                    "2026-12-27T00:00:00+08:00",
                ),
            )
        db.execute(
            "UPDATE archive_pdf_text_index SET text=? WHERE lineage_id=? AND page_no=1",
            ("needle " * 30 + "高分页", result.lineage_id),
        )
        hits = search_local_pdf_text(db, "needle", limit=50, snippet_chars=40)
        assert [hit.page_no for hit in hits] == list(range(1, 51))
        assert all("needle" in hit.snippet for hit in hits)
        # 默认 limit=20：第 1 页（最高分）与第 2..20 页都在旧窗口之外，修复后必须全部返回。
        top20 = search_local_pdf_text(db, "needle", limit=20, snippet_chars=40)
        assert [hit.page_no for hit in top20] == list(range(1, 21))
    finally:
        db.close()


def test_search_same_page_multiversion_uses_latest_row_before_matching(tmp_path, b_config) -> None:
    """P2-10：同页多 index_version 先取最新行再匹配；旧版独有词不返回，多词不跨版本拼命中。"""
    db = Database(str(tmp_path / "search-version-rules.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        sha = _current_sha(db, result.lineage_id)
        # 旧版仅含“旧版关键词”，新版仅含“新版内容/普通词”，且新版 indexed_at 更晚。
        db.execute(
            "UPDATE archive_pdf_text_index SET text=?, index_version=?, indexed_at=? WHERE lineage_id=? AND page_no=1",
            ("旧版关键词 只在旧版本出现", "b-text-v1:old", "2026-12-27T10:00:00+08:00", result.lineage_id),
        )
        db.execute(
            "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
            "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
            (
                result.lineage_id,
                sha,
                1,
                "新版内容 只有普通词",
                "b-text-v2:new",
                b_config.snapshot_hash(),
                "2026-12-28T10:00:00+08:00",
            ),
        )
        # 旧版独有词：最新版行不命中 → 不返回旧版本行。
        assert search_local_pdf_text(db, "旧版关键词") == []
        new_hits = search_local_pdf_text(db, "新版内容")
        assert [(hit.lineage_id, hit.page_no) for hit in new_hits] == [(result.lineage_id, 1)]
        assert "新版内容" in new_hits[0].snippet and "旧版关键词" not in new_hits[0].snippet
        # 两词分属不同版本行：不能跨版本拼接命中。
        assert search_local_pdf_text(db, "普通词 旧版关键词") == []
        assert [hit.lineage_id for hit in search_local_pdf_text(db, "普通词")] == [result.lineage_id]
    finally:
        db.close()


def test_search_same_page_same_indexed_at_and_per_page_latest_row(tmp_path, b_config) -> None:
    """P2-10：indexed_at 相同取 id 更大者；每页独立取最新行，不被其他页旧版本影响。"""
    db = Database(str(tmp_path / "search-version-tie.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        sha = _current_sha(db, result.lineage_id)
        base = db.fetchone(
            "SELECT indexed_at FROM archive_pdf_text_index WHERE lineage_id=? AND page_no=1",
            (result.lineage_id,),
        )
        assert base is not None
        same_at = str(base["indexed_at"])
        db.execute(
            "UPDATE archive_pdf_text_index SET text=?, index_version=?, indexed_at=? WHERE lineage_id=? AND page_no=1",
            ("旧版同刻词", "b-text-v1:tie", same_at, result.lineage_id),
        )
        # 同 indexed_at 的第二行 id 更大 → 按规则视为最新行。
        db.execute(
            "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
            "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
            (
                result.lineage_id,
                sha,
                1,
                "新版同刻词",
                "b-text-v2:tie",
                b_config.snapshot_hash(),
                same_at,
            ),
        )
        # 第 2 页仅有一行旧版本词：每页独立取最新，因此该页仍可命中。
        db.execute(
            "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
            "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
            (
                result.lineage_id,
                sha,
                2,
                "旧版同刻词 第二页",
                "b-text-v1:tie",
                b_config.snapshot_hash(),
                same_at,
            ),
        )
        old_hits = search_local_pdf_text(db, "旧版同刻词")
        assert [hit.page_no for hit in old_hits] == [2]
        new_hits = search_local_pdf_text(db, "新版同刻词")
        assert [hit.page_no for hit in new_hits] == [1]
    finally:
        db.close()


def test_search_standard_number_and_name_weighting_preserved(tmp_path, b_config) -> None:
    """标准号/名称命中加权保持：+5/+2 只影响排序，不改变“全分词都命中”的集合。"""
    db = Database(str(tmp_path / "search-weighting.db"))
    try:
        _plain_target, plain = _index_text(db, tmp_path, b_config, name="plain.pdf", with_meta=False)
        name_target, name_doc = _index_text(db, tmp_path, b_config, name="name.pdf")
        number_target, number_doc = _index_text(db, tmp_path, b_config, name="number.pdf")
        db.execute(
            "UPDATE file_index SET std_name=? WHERE file_path=?",
            ("Article 1 专项名称", str(name_target)),
        )
        db.execute(
            "UPDATE file_index SET logical_code=?, number=?, std_name=? WHERE file_path=?",
            ("Article 1", 2, "普通名称", str(number_target)),
        )
        hits = search_local_pdf_text(db, "Article 1")
        assert [hit.lineage_id for hit in hits] == [
            number_doc.lineage_id,
            name_doc.lineage_id,
            plain.lineage_id,
        ]
        assert hits[0].standard_number == "Article 1 2-2020"
        assert hits[1].standard_name == "Article 1 专项名称"
        assert search_local_pdf_text(db, "Article zzz") == []
    finally:
        db.close()


def test_search_falls_back_when_stream_connect_unavailable(tmp_path, b_config) -> None:
    """仅实现 fetchall 的只读替身（以及内存库回退路径）仍可检索，不因流式连接缺失而失败。"""

    class _FetchOnlyDb:
        def __init__(self, inner: Database) -> None:
            self._inner = inner

        def fetchall(self, sql: str, params=()):
            return self._inner.fetchall(sql, params)

    db = Database(str(tmp_path / "search-fallback.db"))
    try:
        _target, result = _index_text(db, tmp_path, b_config)
        hits = search_local_pdf_text(_FetchOnlyDb(db), "Article 1")
        assert [hit.lineage_id for hit in hits] == [result.lineage_id]
    finally:
        db.close()


def test_search_wraps_db_errors_without_swallowing() -> None:
    """查询失败必须记录并抛出 DatabaseError，不能静默返回空结果。"""

    class _BrokenDb:
        def fetchall(self, sql: str, params=()):
            raise sqlite3.OperationalError("simulated query failure")

    with pytest.raises(DatabaseError):
        search_local_pdf_text(_BrokenDb(), "Article")
