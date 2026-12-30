"""B 通道端到端测试：只读、guard、空白/OCR/部分失败、幂等、重试与血缘冲突。"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.constants import UserAccessPermissions

import pilotstd.archive_pdf.b_channel as b_channel
from pilotstd.archive_pdf.b_channel import BReadError, index_pdf
from pilotstd.archive_pdf.b_config import B_PIPELINE_VERSION
from pilotstd.archive_pdf.b_extract import (
    ERROR_OCR_DEPENDENCY_MISSING,
    ERROR_OCR_EMPTY_UNEXPECTED,
    ERROR_OCR_ENGINE_ERROR,
    ERROR_OCR_PAGE_LIMIT_EXCEEDED,
    ERROR_RENDER_PERMISSION_DENIED,
    OcrDependencyError,
    OcrLine,
)
from pilotstd.archive_pdf.b_repository import LineageConflictError
from pilotstd.archive_pdf.state import (
    COMPLETED,
    FAILED,
    INDEX_STATE_FAILED,
    INDEXED,
    NA,
    NOT_NEEDED,
    PARTIAL,
    PARTIALLY_INDEXED,
    PERMANENT,
    RETRYABLE,
    SKIPPED,
    B,
)
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SCAN_FIXTURE = Path("tests/fixtures/compliance/policies/scan_policy_sample.pdf")
FIXED_NOW = "2026-12-27T18:00:00+08:00"


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "b-channel.db"))
    try:
        yield database
    finally:
        database.close()


def _copy(tmp_path, source: Path, name: str) -> Path:
    target = tmp_path / name
    target.write_bytes(source.read_bytes())
    return target


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _combined(tmp_path) -> Path:
    """3 页：p1 文本 + p2/p3 扫描；用于 PARTIAL/OCR 上限等场景。"""
    target = tmp_path / "combined.pdf"
    writer = PdfWriter()
    writer.append(str(TEXT_FIXTURE))
    writer.append(str(SCAN_FIXTURE))
    writer.write(str(target))
    return target


def _blank(tmp_path) -> Path:
    target = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(str(target))
    return target


def _encrypted(
    tmp_path,
    *,
    user_password: str,
    permissions_flag: int | None = None,
    source: Path = TEXT_FIXTURE,
    name: str | None = None,
) -> Path:
    target = tmp_path / (name or f"encrypted-{user_password or 'empty'}-{permissions_flag}.pdf")
    writer = PdfWriter()
    writer.append(str(source))
    if permissions_flag is None:
        writer.encrypt(user_password, owner_password="owner")
    else:
        writer.encrypt(user_password, owner_password="owner", permissions_flag=permissions_flag)
    writer.write(str(target))
    return target


def _signed(tmp_path) -> Path:
    target = _copy(tmp_path, TEXT_FIXTURE, "signed.pdf")
    target.write_bytes(target.read_bytes() + b"\n% /ByteRange [0 1 2 3] /Type /Sig\n")
    return target


def _ocr_ok(raw: bytes, page_no: int):
    return [OcrLine(f"扫描页{page_no}内容", 0.99)]


def _ocr_p2_only(raw: bytes, page_no: int):
    return [OcrLine("第二页OCR成功", 0.99)] if page_no == 2 else []


def _ocr_raises(raw: bytes, page_no: int):
    raise RuntimeError("engine boom")


def _ocr_missing(raw: bytes, page_no: int):
    raise OcrDependencyError("missing rapidocr")


def test_text_pdf_completed_indexed_and_read_only(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    original = source.read_bytes()
    sha = hashlib.sha256(original).hexdigest()
    result = index_pdf(db, source, b_config, batch_id="batch-1", clock=lambda: FIXED_NOW)
    assert result.status == COMPLETED and result.result_type == B and result.index_state == INDEXED
    assert result.reused is False
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_exempt, result.pages_failed) == (
        1,
        1,
        0,
        0,
        0,
    )
    assert result.index_version == b_config.index_version()
    assert result.config_snapshot_hash == b_config.snapshot_hash()
    assert result.guard is not None and result.guard.allowed and not result.guard.signature_detected
    assert json.loads(json.dumps(result.to_dict(), ensure_ascii=False))["status"] == COMPLETED
    assert source.read_bytes() == original

    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (result.job_id,))
    assert job is not None
    assert job["pipeline_version"] == B_PIPELINE_VERSION
    assert job["config_snapshot"] == b_config.snapshot_json()
    assert job["attempt_count"] == 1
    assert job["expected_before_sha256"] == sha and job["target_sha256"] == sha
    assert job["expected_before_size"] == len(original) and job["target_size"] == len(original)
    assert job["created_at"] == FIXED_NOW and job["finished_at"] == FIXED_NOW
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None and attempt["batch_id"] == "batch-1"
    assert attempt["status"] == COMPLETED and attempt["result_type"] == B and attempt["index_state"] == INDEXED
    assert attempt["before_sha256"] == sha and attempt["target_sha256"] == sha
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None
    assert page["page_kind"] == "TEXT" and page["decision"] == "HAS_TEXT"
    assert page["indexed"] == 1 and page["ocr_attempted"] == 0 and page["ocr_status"] == "NOT_NEEDED"
    assert page["effective_chars"] >= b_config.effective_chars_min and page["coverage_ratio"] > 0
    rows = db.fetchall("SELECT * FROM archive_pdf_text_index WHERE lineage_id=?", (result.lineage_id,))
    assert len(rows) == 1
    assert "Article 1" in rows[0]["text"] and "Article 2" in rows[0]["text"]
    assert rows[0]["current_sha256"] == sha and rows[0]["index_version"] == result.index_version
    assert rows[0]["config_snapshot_hash"] == b_config.snapshot_hash() and rows[0]["indexed_at"] == FIXED_NOW
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job WHERE result_type='A'")["n"] == 0


def test_second_run_reuses_completed_job_without_new_attempt(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    original = source.read_bytes()
    first = index_pdf(db, source, b_config)
    second = index_pdf(db, source, b_config)
    assert second.reused is True
    assert (second.job_id, second.attempt_id, second.status) == (first.job_id, first.attempt_id, COMPLETED)
    assert second.pages_indexed == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result")["n"] == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 1
    assert source.read_bytes() == original


def test_finished_at_reflects_completion_not_start_time(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    started = "2026-12-27T18:00:00+08:00"
    finished = "2026-12-27T18:00:05+08:00"
    times = iter([started, finished])
    result = index_pdf(db, source, b_config, clock=lambda: next(times))
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (result.job_id,))
    assert job is not None
    assert job["created_at"] == started and job["finished_at"] == finished and job["updated_at"] == finished
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None and attempt["started_at"] == started and attempt["finished_at"] == finished
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None and page["created_at"] == finished
    row = db.fetchone("SELECT * FROM archive_pdf_text_index WHERE lineage_id=?", (result.lineage_id,))
    assert row is not None and row["indexed_at"] == finished


def test_signed_pdf_routes_to_b_without_modification(db, tmp_path, b_config) -> None:
    source = _signed(tmp_path)
    original = source.read_bytes()
    result = index_pdf(db, source, b_config)
    assert result.guard is not None and result.guard.signature_detected and result.guard.allowed
    assert result.guard.encryption_detected is False
    assert result.status == COMPLETED and result.result_type == B and result.pages_indexed == 1
    assert source.read_bytes() == original
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job WHERE status='COMPLETED'")["n"] == 1


def test_encrypted_empty_password_with_extract_permission_is_indexed(db, tmp_path, b_config) -> None:
    source = _encrypted(tmp_path, user_password="")
    original = source.read_bytes()
    result = index_pdf(db, source, b_config)
    assert result.guard is not None and result.guard.encryption_detected and result.guard.allowed
    assert result.guard.permissions is not None
    assert int(result.guard.permissions) & int(UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS)
    assert result.guard.render_allowed is True
    assert result.status == COMPLETED and result.result_type == B and result.pages_indexed == 1
    assert source.read_bytes() == original
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 1


@pytest.mark.parametrize(
    ("user_password", "permissions_flag", "skip_reason"),
    [
        ("secret", None, "encrypted_password_required"),
        ("", int(UserAccessPermissions.PRINT), "extract_permission_denied"),
    ],
)
def test_encrypted_pdfs_skip_without_attempt_or_index(
    db, tmp_path, b_config, user_password, permissions_flag, skip_reason
) -> None:
    source = _encrypted(tmp_path, user_password=user_password, permissions_flag=permissions_flag)
    original = source.read_bytes()
    result = index_pdf(db, source, b_config)
    assert result.status == SKIPPED and result.result_type == NA and result.index_state == NOT_NEEDED
    assert result.skip_reason == skip_reason
    assert result.attempt_id is None and result.reused is False
    assert (result.pages_total, result.pages_indexed, result.pages_failed) == (0, 0, 0)
    assert result.failure_code is None and result.failure_kind is None
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (result.job_id,))
    assert job is not None and job["attempt_count"] == 0 and job["last_attempt_id"] is None
    assert source.read_bytes() == original


def test_encrypted_extract_only_indexes_existing_text_without_rendering(db, tmp_path, b_config) -> None:
    source = _encrypted(
        tmp_path, user_password="", permissions_flag=int(UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS)
    )
    original = source.read_bytes()
    calls = []

    def fake_ocr(raw, page_no):
        calls.append(page_no)
        raise RuntimeError("render/OCR must not run")

    result = index_pdf(db, source, b_config, ocr=fake_ocr)
    assert result.guard is not None and result.guard.allowed and result.guard.render_allowed is False
    assert result.status == COMPLETED and result.result_type == B and result.pages_indexed == 1
    assert result.pages_ocr == 0 and calls == []
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None
    assert page["decision"] == "HAS_TEXT" and page["ocr_attempted"] == 0 and page["ocr_status"] == "NOT_NEEDED"
    assert source.read_bytes() == original
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 1


def test_encrypted_extract_only_scan_skips_render_permission_denied(db, tmp_path, b_config) -> None:
    source = _encrypted(
        tmp_path,
        user_password="",
        permissions_flag=int(UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS),
        source=SCAN_FIXTURE,
        name="scan-extract-only.pdf",
    )
    original = source.read_bytes()
    calls = []

    def fake_ocr(raw, page_no):
        calls.append(page_no)
        raise RuntimeError("render/OCR must not run")

    result = index_pdf(db, source, b_config, ocr=fake_ocr)
    assert result.guard is not None and result.guard.allowed and result.guard.render_allowed is False
    assert result.status == SKIPPED and result.result_type == NA and result.index_state == NOT_NEEDED
    assert result.skip_reason == "render_permission_denied"
    assert result.attempt_id is not None and result.failure_code is None and result.failure_kind is None
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_failed) == (2, 0, 0, 2)
    assert calls == []
    pages = db.fetchall(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? ORDER BY page_no", (result.attempt_id,)
    )
    assert [(p["page_kind"], p["decision"]) for p in pages] == [("COVER", "OCR_REQUIRED"), ("SCAN", "OCR_REQUIRED")]
    assert all(p["error_code"] == ERROR_RENDER_PERMISSION_DENIED for p in pages)
    assert all(p["ocr_attempted"] == 0 and p["ocr_status"] == "NOT_ATTEMPTED" and p["indexed"] == 0 for p in pages)
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None and attempt["status"] == SKIPPED and attempt["skip_reason"] == "render_permission_denied"
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    assert source.read_bytes() == original


def test_encrypted_extract_only_mixed_document_is_partial(db, tmp_path, b_config) -> None:
    source = _encrypted(
        tmp_path,
        user_password="",
        permissions_flag=int(UserAccessPermissions.EXTRACT_TEXT_AND_GRAPHICS),
        source=_combined(tmp_path),
        name="combined-extract-only.pdf",
    )
    original = source.read_bytes()
    calls = []

    def fake_ocr(raw, page_no):
        calls.append(page_no)
        raise RuntimeError("render/OCR must not run")

    result = index_pdf(db, source, b_config, ocr=fake_ocr)
    assert result.guard is not None and result.guard.allowed and result.guard.render_allowed is False
    assert result.status == PARTIAL and result.result_type == B and result.index_state == PARTIALLY_INDEXED
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_failed) == (3, 1, 0, 2)
    assert result.failure_code is None and result.failure_kind is None and calls == []
    pages = db.fetchall(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? ORDER BY page_no", (result.attempt_id,)
    )
    assert [p["decision"] for p in pages] == ["HAS_TEXT", "OCR_REQUIRED", "OCR_REQUIRED"]
    assert [p["error_code"] for p in pages] == [None, ERROR_RENDER_PERMISSION_DENIED, ERROR_RENDER_PERMISSION_DENIED]
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 1
    assert source.read_bytes() == original


def test_blank_pdf_skipped_blank_document_with_blank_page_result(db, tmp_path, b_config) -> None:
    source = _blank(tmp_path)
    original = source.read_bytes()
    result = index_pdf(db, source, b_config)
    assert result.status == SKIPPED and result.result_type == NA and result.index_state == NOT_NEEDED
    assert result.skip_reason == "blank_document" and result.attempt_id is not None
    assert (result.pages_total, result.pages_exempt, result.pages_indexed, result.pages_failed) == (1, 1, 0, 0)
    assert result.failure_code is None and result.failure_kind is None
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None
    assert page["page_kind"] == "OTHER" and page["decision"] == "EXEMPT" and page["exempt_reason"] == "blank_page"
    assert page["indexed"] == 0 and page["ocr_status"] == "NOT_NEEDED"
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None and attempt["status"] == SKIPPED and attempt["result_type"] == NA
    assert attempt["index_state"] == NOT_NEEDED and attempt["skip_reason"] == "blank_document"
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    assert source.read_bytes() == original


def test_low_text_cover_is_ocr_target_and_indexed(db, tmp_path, b_config_factory) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "cover.pdf")
    config = b_config_factory(effective_chars_min=1000, coverage_min=1.0)
    result = index_pdf(db, source, config, ocr=lambda _raw, _page_no: [OcrLine("封面标题", 0.99)])
    assert result.status == COMPLETED and result.result_type == B and result.index_state == INDEXED
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_exempt) == (1, 1, 1, 0)
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None
    assert page["page_kind"] == "COVER" and page["decision"] == "OCR_REQUIRED"
    assert page["ocr_status"] == "OK" and page["indexed"] == 1 and page["exempt_reason"] is None
    rows = db.fetchall("SELECT text FROM archive_pdf_text_index WHERE lineage_id=?", (result.lineage_id,))
    assert [row["text"] for row in rows] == ["封面标题"]


def test_low_text_cover_ocr_empty_fails_not_exempt(db, tmp_path, b_config_factory) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "cover-empty.pdf")
    config = b_config_factory(effective_chars_min=1000, coverage_min=1.0)
    result = index_pdf(db, source, config, ocr=lambda _raw, _page_no: [])
    assert result.status == FAILED and result.failure_code == "ocr_empty_unexpected"
    assert result.failure_kind == RETRYABLE and result.pages_failed == 1 and result.pages_exempt == 0
    page = db.fetchone("SELECT * FROM archive_pdf_page_result WHERE attempt_id=?", (result.attempt_id,))
    assert page is not None
    assert page["page_kind"] == "COVER" and page["decision"] == "OCR_REQUIRED"
    assert page["ocr_status"] == "FAILED" and page["error_code"] == ERROR_OCR_EMPTY_UNEXPECTED
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0


def test_scan_ocr_success_completes_and_indexes_ocr_text(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, SCAN_FIXTURE, "scan.pdf")
    original = source.read_bytes()
    result = index_pdf(db, source, b_config, ocr=_ocr_ok)
    assert result.status == COMPLETED and result.result_type == B and result.index_state == INDEXED
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_exempt, result.pages_failed) == (
        2,
        2,
        2,
        0,
        0,
    )
    pages = db.fetchall(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? ORDER BY page_no", (result.attempt_id,)
    )
    assert [(p["page_kind"], p["decision"], p["exempt_reason"]) for p in pages] == [
        ("COVER", "OCR_REQUIRED", None),
        ("SCAN", "OCR_REQUIRED", None),
    ]
    assert all(p["ocr_attempted"] == 1 and p["ocr_status"] == "OK" and p["indexed"] == 1 for p in pages)
    rows = db.fetchall("SELECT * FROM archive_pdf_text_index WHERE lineage_id=?", (result.lineage_id,))
    assert [(r["page_no"], r["text"]) for r in rows] == [(1, "扫描页1内容"), (2, "扫描页2内容")]
    assert source.read_bytes() == original


def test_partial_when_non_blank_ocr_empty(db, tmp_path, b_config) -> None:
    source = _combined(tmp_path)
    original = source.read_bytes()
    result = index_pdf(db, source, b_config, ocr=_ocr_p2_only)
    assert result.status == PARTIAL and result.result_type == B and result.index_state == PARTIALLY_INDEXED
    assert (result.pages_total, result.pages_indexed, result.pages_ocr, result.pages_failed) == (3, 2, 2, 1)
    assert result.failure_code is None and result.failure_kind is None
    pages = db.fetchall(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? ORDER BY page_no", (result.attempt_id,)
    )
    assert [p["decision"] for p in pages] == ["HAS_TEXT", "OCR_REQUIRED", "OCR_REQUIRED"]
    assert pages[2]["ocr_status"] == "FAILED" and pages[2]["indexed"] == 0
    assert pages[2]["error_code"] == ERROR_OCR_EMPTY_UNEXPECTED and pages[2]["exempt_reason"] is None
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (result.attempt_id,))
    assert attempt is not None
    assert attempt["status"] == PARTIAL and attempt["result_type"] == B and attempt["index_state"] == PARTIALLY_INDEXED
    assert attempt["failure_code"] is None and attempt["failure_kind"] is None
    assert attempt["error_detail"] == "OCR_EMPTY_UNEXPECTED=1"
    rows = db.fetchall("SELECT * FROM archive_pdf_text_index WHERE lineage_id=? ORDER BY page_no", (result.lineage_id,))
    assert [r["page_no"] for r in rows] == [1, 2]
    assert source.read_bytes() == original


def test_partial_retry_completes_with_new_attempt(db, tmp_path, b_config) -> None:
    source = _combined(tmp_path)
    first = index_pdf(db, source, b_config, ocr=_ocr_p2_only)
    assert first.status == PARTIAL
    second = index_pdf(db, source, b_config, ocr=_ocr_ok)
    assert second.status == COMPLETED and second.reused is False
    assert second.attempt_id != first.attempt_id and second.pages_indexed == 3
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (second.job_id,))
    assert job is not None and job["attempt_count"] == 2 and job["last_attempt_id"] == second.attempt_id
    attempts = db.fetchall("SELECT * FROM archive_pdf_attempt WHERE job_id=? ORDER BY attempt_no", (second.job_id,))
    assert [(a["attempt_no"], a["status"], a["index_state"]) for a in attempts] == [
        (1, PARTIAL, PARTIALLY_INDEXED),
        (2, COMPLETED, INDEXED),
    ]
    assert (
        db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result WHERE attempt_id=?", (first.attempt_id,))["n"]
        == 3
    )
    assert (
        db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result WHERE attempt_id=?", (second.attempt_id,))["n"]
        == 3
    )
    rows = db.fetchall("SELECT * FROM archive_pdf_text_index WHERE lineage_id=? ORDER BY page_no", (second.lineage_id,))
    assert [r["page_no"] for r in rows] == [1, 2, 3]


def test_all_ocr_fail_then_retry_creates_new_attempt(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, SCAN_FIXTURE, "scan.pdf")
    first = index_pdf(db, source, b_config, ocr=_ocr_raises)
    assert first.status == FAILED and first.result_type == NA and first.index_state == INDEX_STATE_FAILED
    assert first.failure_code == "ocr_engine_error" and first.failure_kind == RETRYABLE
    assert first.pages_indexed == 0 and first.pages_failed == 2
    failed_page = db.fetchone(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? AND page_no=2", (first.attempt_id,)
    )
    assert failed_page is not None
    assert failed_page["ocr_status"] == "FAILED" and failed_page["error_code"] == ERROR_OCR_ENGINE_ERROR
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0

    second = index_pdf(db, source, b_config, ocr=_ocr_ok)
    assert second.status == COMPLETED and second.reused is False and second.pages_indexed == 2
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (second.job_id,))
    assert job is not None and job["attempt_count"] == 2
    assert job["failure_code"] is None and job["failure_kind"] is None
    attempts = db.fetchall("SELECT * FROM archive_pdf_attempt WHERE job_id=? ORDER BY attempt_no", (second.job_id,))
    assert [(a["attempt_no"], a["status"], a["failure_code"]) for a in attempts] == [
        (1, FAILED, "ocr_engine_error"),
        (2, COMPLETED, None),
    ]
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 2


def test_ocr_dependency_missing_is_retryable(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, SCAN_FIXTURE, "scan.pdf")
    first = index_pdf(db, source, b_config, ocr=_ocr_missing)
    assert first.status == FAILED and first.failure_code == "ocr_dependency_missing"
    assert first.failure_kind == RETRYABLE
    assert (
        db.fetchone(
            "SELECT error_code FROM archive_pdf_page_result WHERE attempt_id=? AND page_no=2", (first.attempt_id,)
        )["error_code"]
        == ERROR_OCR_DEPENDENCY_MISSING
    )
    second = index_pdf(db, source, b_config, ocr=_ocr_ok)
    assert second.status == COMPLETED and second.reused is False
    attempts = db.fetchall("SELECT status FROM archive_pdf_attempt ORDER BY attempt_no")
    assert [a["status"] for a in attempts] == [FAILED, COMPLETED]


def test_ocr_page_limit_yields_partial(db, tmp_path, b_config_factory) -> None:
    source = _combined(tmp_path)
    config = b_config_factory(ocr_max_pages=1)
    result = index_pdf(db, source, config, ocr=_ocr_ok)
    assert result.status == PARTIAL and result.index_state == PARTIALLY_INDEXED
    assert (result.pages_indexed, result.pages_ocr, result.pages_failed) == (2, 1, 1)
    pages = db.fetchall(
        "SELECT * FROM archive_pdf_page_result WHERE attempt_id=? ORDER BY page_no", (result.attempt_id,)
    )
    limited = pages[2]
    assert limited["decision"] == "OCR_REQUIRED" and limited["ocr_attempted"] == 0
    assert limited["ocr_status"] == "NOT_ATTEMPTED" and limited["indexed"] == 0
    assert limited["error_code"] == ERROR_OCR_PAGE_LIMIT_EXCEEDED
    assert pages[1]["ocr_attempted"] == 1 and pages[1]["indexed"] == 1


def test_zero_ocr_limit_all_targets_failed_is_permanent_and_not_retried(db, tmp_path, b_config_factory) -> None:
    source = _copy(tmp_path, SCAN_FIXTURE, "scan.pdf")
    config = b_config_factory(ocr_max_pages=0)
    first = index_pdf(db, source, config, ocr=_ocr_ok)
    assert first.status == FAILED and first.result_type == NA and first.index_state == INDEX_STATE_FAILED
    assert first.failure_code == "ocr_page_limit_exceeded" and first.failure_kind == PERMANENT
    second = index_pdf(db, source, config, ocr=_ocr_ok)
    assert second.reused is True and second.status == FAILED
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 1


def test_lineage_conflict_when_path_content_changes(db, tmp_path, b_config) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    first = index_pdf(db, source, b_config)
    assert first.status == COMPLETED
    new_bytes = SCAN_FIXTURE.read_bytes()
    source.write_bytes(new_bytes)
    with pytest.raises(LineageConflictError):
        index_pdf(db, source, b_config, ocr=_ocr_ok)
    job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (first.job_id,))
    assert job is not None and job["status"] == COMPLETED
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 1
    rows = db.fetchall("SELECT * FROM archive_pdf_text_index WHERE lineage_id=?", (first.lineage_id,))
    assert len(rows) == 1 and "Article 1" in rows[0]["text"]
    assert source.read_bytes() == new_bytes


def test_read_error_does_not_create_records(db, tmp_path, b_config) -> None:
    with pytest.raises(BReadError):
        index_pdf(db, tmp_path / "missing.pdf", b_config)
    for table in ("archive_pdf_lineage", "archive_pdf_job", "archive_pdf_attempt", "archive_pdf_text_index"):
        assert db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"] == 0


def test_corrupt_pdf_records_permanent_failure(db, tmp_path, b_config) -> None:
    source = tmp_path / "corrupt.pdf"
    source.write_bytes(b"not a pdf")
    original = source.read_bytes()
    result = index_pdf(db, source, b_config)
    assert result.status == FAILED and result.result_type == NA and result.index_state == INDEX_STATE_FAILED
    assert result.failure_code == "pdf_parse_error" and result.failure_kind == PERMANENT
    assert result.pages_total == 0 and result.attempt_id is not None
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_page_result")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0
    assert source.read_bytes() == original


def test_logs_and_result_do_not_leak_ocr_text(db, tmp_path, b_config, caplog) -> None:
    secret = "绝密敏感文本ABC"
    source = _copy(tmp_path, SCAN_FIXTURE, "scan.pdf")
    caplog.set_level(logging.DEBUG)
    result = index_pdf(db, source, b_config, ocr=lambda _raw, page_no: [OcrLine(secret, 0.99)])
    assert result.status == COMPLETED
    assert secret not in caplog.text
    assert secret not in json.dumps(result.to_dict(), ensure_ascii=False)
    rows = db.fetchall("SELECT text FROM archive_pdf_text_index WHERE lineage_id=?", (result.lineage_id,))
    assert [row["text"] for row in rows] == [secret, secret]


def test_unexpected_extraction_exception_recorded_retryable(db, tmp_path, b_config, monkeypatch) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    original = b_channel.extract_document

    def boom(*args, **kwargs):
        raise RuntimeError("unexpected")

    monkeypatch.setattr(b_channel, "extract_document", boom)
    first = index_pdf(db, source, b_config)
    assert first.status == FAILED and first.failure_code == "extraction_error"
    assert first.failure_kind == RETRYABLE and first.pages_total == 0
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (first.attempt_id,))
    assert attempt is not None and attempt["status"] == FAILED and attempt["error_detail"] == "RuntimeError"
    monkeypatch.setattr(b_channel, "extract_document", original)
    second = index_pdf(db, source, b_config)
    assert second.status == COMPLETED and second.reused is False and second.pages_indexed == 1
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_attempt")["n"] == 2


def test_finalize_failure_falls_back_to_retryable_and_retry_completes(db, tmp_path, b_config, monkeypatch) -> None:
    source = _copy(tmp_path, TEXT_FIXTURE, "text.pdf")
    original = b_channel.finalize_run
    calls = {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("persist boom")
        return original(*args, **kwargs)

    monkeypatch.setattr(b_channel, "finalize_run", flaky)
    first = index_pdf(db, source, b_config)
    assert first.status == FAILED and first.failure_code == "index_persist_error"
    assert first.failure_kind == RETRYABLE and first.pages_total == 0
    attempt = db.fetchone("SELECT * FROM archive_pdf_attempt WHERE attempt_id=?", (first.attempt_id,))
    assert attempt is not None and attempt["status"] == FAILED and attempt["failure_code"] == "index_persist_error"
    second = index_pdf(db, source, b_config)
    assert second.status == COMPLETED and second.reused is False and second.pages_indexed == 1
    attempts = db.fetchall("SELECT status FROM archive_pdf_attempt ORDER BY attempt_no")
    assert [a["status"] for a in attempts] == [FAILED, COMPLETED]
