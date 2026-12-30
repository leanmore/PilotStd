"""P2-05 本地正文索引覆盖率：只读计数、分母口径与降级。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_coverage import LocalPdfCoverage, local_pdf_coverage
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def _insert_file_index(db: Database, path: str, *, status: str = "现行") -> None:
    """写一条 file_index（file_status 默认 active，测试可显式造 missing）。"""
    db.execute(
        "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (path, "GB/T", 1, 2020, -1, "测试标准", "legacy", status, "2026-12-29T00:00:00+08:00"),
    )


def test_coverage_counts_only_active_pdfs_and_jobs(tmp_path) -> None:
    """分母=active PDF file_index；分子=当前身份有文本索引的 ACTIVE lineage；作业按状态计数。"""
    db = Database(str(tmp_path / "coverage.db"))
    try:
        source = tmp_path / "indexed.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        _insert_file_index(db, str(source))
        result = index_pdf(db, source, config_from_settings(None))
        assert result.index_state == "INDEXED"
        _insert_file_index(db, str(tmp_path / "historical.pdf"))
        _insert_file_index(db, str(tmp_path / "missing.pdf"))
        db.execute("UPDATE file_index SET file_status='missing' WHERE file_path=?", (str(tmp_path / "missing.pdf"),))
        _insert_file_index(db, str(tmp_path / "not-a-pdf.docx"))

        coverage = local_pdf_coverage(db)
        assert isinstance(coverage, LocalPdfCoverage)
        assert coverage.total_active_pdfs == 2
        assert coverage.indexed_active_pdfs == 1
        assert coverage.unindexed_active_pdfs == 1
        assert coverage.indexed_pages >= 1 and coverage.indexed_chars > 0
        assert coverage.jobs["completed"] == 1
        assert coverage.jobs["failed"] == 0 and coverage.jobs["pending"] == 0
    finally:
        db.close()


def test_coverage_none_or_empty_db_returns_zeros(tmp_path) -> None:
    """无 DB 返回全 0；空库计数为 0，不抛错。"""
    none_cov = local_pdf_coverage(None)
    assert none_cov.total_active_pdfs == 0 and none_cov.jobs["completed"] == 0
    db = Database(str(tmp_path / "empty-coverage.db"))
    try:
        empty = local_pdf_coverage(db)
        assert empty.total_active_pdfs == 0 and empty.indexed_active_pdfs == 0
        assert empty.indexed_pages == 0 and empty.indexed_chars == 0
        assert set(empty.jobs) == {"pending", "processing", "completed", "partial", "skipped", "failed"}
    finally:
        db.close()
