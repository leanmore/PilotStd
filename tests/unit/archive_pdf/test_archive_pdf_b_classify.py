"""B 通道终态判定纯逻辑测试：SKIPPED/COMPLETED/PARTIAL/FAILED 与失败分类。"""

from __future__ import annotations

import pytest

from pilotstd.archive_pdf.b_classify import classify_outcomes, failure_code_for_extraction
from pilotstd.archive_pdf.b_extract import (
    DECISION_EXEMPT,
    DECISION_HAS_TEXT,
    DECISION_OCR_REQUIRED,
    ERROR_OCR_DEPENDENCY_MISSING,
    ERROR_OCR_EMPTY_UNEXPECTED,
    ERROR_OCR_ENGINE_ERROR,
    ERROR_OCR_PAGE_LIMIT_EXCEEDED,
    ERROR_PDF_PARSE_ERROR,
    ERROR_PDFIUM_DEPENDENCY_MISSING,
    ERROR_RENDER_PERMISSION_DENIED,
    PageOutcome,
)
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


def _text(page_no: int = 1) -> PageOutcome:
    return PageOutcome(page_no, "TEXT", DECISION_HAS_TEXT, indexed=True, index_text="正文")


def _ocr(page_no: int, *, indexed: bool = True, error: str | None = None) -> PageOutcome:
    return PageOutcome(page_no, "SCAN", DECISION_OCR_REQUIRED, indexed=indexed, error_code=error)


def _exempt(page_no: int = 1, reason: str = "blank_page") -> PageOutcome:
    return PageOutcome(page_no, "OTHER", DECISION_EXEMPT, exempt_reason=reason)


def test_empty_and_all_exempt_documents_are_skipped() -> None:
    empty = classify_outcomes([])
    assert (empty.status, empty.result_type, empty.index_state) == (SKIPPED, NA, NOT_NEEDED)
    assert empty.skip_reason == "no_indexable_pages"
    blank = classify_outcomes([_exempt(1), _exempt(2)])
    assert blank.skip_reason == "blank_document"
    mixed_exempt = classify_outcomes([_exempt(1, "other_exempt"), _exempt(2)])
    assert mixed_exempt.skip_reason == "no_indexable_pages"


def test_all_targets_indexed_is_completed() -> None:
    plan = classify_outcomes([_text(1), _ocr(2), _exempt(3)])
    assert (plan.status, plan.result_type, plan.index_state) == (COMPLETED, B, INDEXED)
    assert plan.failure_code is None and plan.failure_kind is None and plan.error_detail is None


def test_mixed_success_and_failure_is_partial_with_detail_only() -> None:
    plan = classify_outcomes(
        [
            _text(1),
            _ocr(2),
            _ocr(3, indexed=False, error=ERROR_OCR_EMPTY_UNEXPECTED),
            _ocr(4, indexed=False, error=ERROR_OCR_EMPTY_UNEXPECTED),
        ]
    )
    assert (plan.status, plan.result_type, plan.index_state) == (PARTIAL, B, PARTIALLY_INDEXED)
    assert plan.failure_code is None and plan.failure_kind is None
    assert plan.error_detail == "OCR_EMPTY_UNEXPECTED=2"


def test_all_targets_failed_maps_failure_code_and_kind() -> None:
    empty = classify_outcomes([_exempt(1), _ocr(2, indexed=False, error=ERROR_OCR_EMPTY_UNEXPECTED)])
    assert (empty.status, empty.result_type, empty.index_state) == (FAILED, NA, INDEX_STATE_FAILED)
    assert (empty.failure_code, empty.failure_kind) == ("ocr_empty_unexpected", RETRYABLE)
    assert empty.error_detail == "OCR_EMPTY_UNEXPECTED=1"
    engine = classify_outcomes([_ocr(2, indexed=False, error=ERROR_OCR_ENGINE_ERROR)])
    assert (engine.failure_code, engine.failure_kind) == ("ocr_engine_error", RETRYABLE)
    missing = classify_outcomes([_ocr(2, indexed=False, error=ERROR_OCR_DEPENDENCY_MISSING)])
    assert (missing.failure_code, missing.failure_kind) == ("ocr_dependency_missing", RETRYABLE)
    limited = classify_outcomes([_ocr(2, indexed=False, error=ERROR_OCR_PAGE_LIMIT_EXCEEDED)])
    assert (limited.failure_code, limited.failure_kind) == ("ocr_page_limit_exceeded", PERMANENT)


def test_target_without_error_but_not_indexed_falls_back_retryable() -> None:
    plan = classify_outcomes([PageOutcome(1, "TEXT", DECISION_HAS_TEXT, indexed=False)])
    assert (plan.status, plan.failure_code, plan.failure_kind) == (FAILED, "extraction_incomplete", RETRYABLE)


def test_render_permission_denied_all_targets_is_skipped_not_failed() -> None:
    plan = classify_outcomes([_ocr(1, indexed=False, error=ERROR_RENDER_PERMISSION_DENIED), _exempt(2)])
    assert (plan.status, plan.result_type, plan.index_state) == (SKIPPED, NA, NOT_NEEDED)
    assert plan.skip_reason == "render_permission_denied"
    assert plan.failure_code is None and plan.failure_kind is None


def test_render_permission_denied_with_indexed_text_is_partial() -> None:
    plan = classify_outcomes([_text(1), _ocr(2, indexed=False, error=ERROR_RENDER_PERMISSION_DENIED)])
    assert (plan.status, plan.result_type, plan.index_state) == (PARTIAL, B, PARTIALLY_INDEXED)
    assert plan.error_detail == "RENDER_PERMISSION_DENIED=1"


def test_render_permission_denied_mixed_with_transient_failure_is_permanent_failed() -> None:
    plan = classify_outcomes(
        [
            _ocr(1, indexed=False, error=ERROR_RENDER_PERMISSION_DENIED),
            _ocr(2, indexed=False, error=ERROR_OCR_ENGINE_ERROR),
        ]
    )
    assert (plan.status, plan.result_type, plan.index_state) == (FAILED, NA, INDEX_STATE_FAILED)
    assert (plan.failure_code, plan.failure_kind) == ("render_permission_denied", PERMANENT)


@pytest.mark.parametrize(
    ("code", "kind", "expected"),
    [
        (ERROR_PDFIUM_DEPENDENCY_MISSING, "PERMANENT", ("pdfium_dependency_missing", RETRYABLE)),
        (ERROR_PDF_PARSE_ERROR, "RETRYABLE", ("pdf_parse_error", PERMANENT)),
        ("WEIRD_CODE", "RETRYABLE", ("weird_code", "RETRYABLE")),
    ],
)
def test_extraction_failure_mapping(code, kind, expected) -> None:
    assert failure_code_for_extraction(code, kind) == expected
