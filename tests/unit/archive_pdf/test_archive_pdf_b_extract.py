"""B 通道纯逻辑测试：配置快照、旧指纹、正文清理/覆盖率、空白判定、逐页判定。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pypdf import PdfWriter

from pilotstd.archive_pdf.b_channel import legacy_file_hash_from_bytes
from pilotstd.archive_pdf.b_config import B_ALGORITHM, B_PIPELINE_VERSION, BChannelConfig
from pilotstd.archive_pdf.b_extract import (
    DECISION_EXEMPT,
    DECISION_HAS_TEXT,
    DECISION_OCR_REQUIRED,
    ERROR_OCR_EMPTY_UNEXPECTED,
    ERROR_RENDER_PERMISSION_DENIED,
    OCR_OK,
    OcrLine,
    PageText,
    TextLine,
    blank_ratios,
    clean_pages,
    extract_document,
    union_area,
)
from pilotstd.core.file_utils import hash_file_content

SCAN_FIXTURE = "tests/fixtures/compliance/policies/scan_policy_sample.pdf"
TEXT_FIXTURE = "tests/fixtures/compliance/policies/sample_policy.pdf"


def _line(text: str, y: float) -> TextLine:
    return TextLine(text, 10.0, y, 60.0, y + 8.0)


def _read(path: str | Path) -> bytes:
    return Path(path).read_bytes()


def test_config_snapshot_is_stable_and_scoped_to_thresholds(b_config_factory) -> None:
    config = b_config_factory()
    assert config.snapshot_hash() == b_config_factory().snapshot_hash()
    assert len(config.snapshot_hash()) == 64
    assert config.index_version() == f"{B_ALGORITHM}:{config.snapshot_hash()[:16]}"
    snapshot = config.snapshot_json()
    assert B_PIPELINE_VERSION in snapshot and B_ALGORITHM in snapshot
    changed = b_config_factory(min_ocr_score=0.8)
    assert changed.snapshot_hash() != config.snapshot_hash()
    assert changed.index_version() != config.index_version()


@pytest.mark.parametrize(
    "overrides",
    [
        {"effective_chars_min": -1},
        {"coverage_min": 0.0},
        {"header_band_ratio": 0.6, "footer_band_ratio": 0.5},
        {"repeated_line_min_pages": 0},
        {"repeated_line_page_ratio": 0.0},
        {"repeated_line_max_chars": 1},
        {"blank_render_dpi": 0},
        {"blank_nonwhite_max": 1.0},
        {"blank_pixel_threshold": 256},
        {"ocr_max_pages": -1},
        {"min_ocr_score": 1.2},
    ],
)
def test_config_rejects_invalid_thresholds(b_config_factory, overrides) -> None:
    with pytest.raises(ValueError):
        b_config_factory(**overrides)


def test_config_accepts_explicit_validation_edges(b_config_factory) -> None:
    config = b_config_factory(
        effective_chars_min=0,
        coverage_min=1.0,
        header_band_ratio=0.0,
        footer_band_ratio=0.0,
        blank_nonwhite_max=0.0,
        blank_pixel_threshold=0,
        ocr_max_pages=0,
        min_ocr_score=0.0,
    )
    assert isinstance(config, BChannelConfig)


def test_legacy_hash_matches_existing_hash_file_content(tmp_path) -> None:
    raw = _read(TEXT_FIXTURE)
    small = tmp_path / "small.pdf"
    small.write_bytes(raw)
    assert legacy_file_hash_from_bytes(raw) == hash_file_content(str(small))
    large_bytes = b"a" * (1024 * 1024) + b"b" * 100
    large = tmp_path / "large.bin"
    large.write_bytes(large_bytes)
    assert legacy_file_hash_from_bytes(large_bytes) == hash_file_content(str(large))
    assert hashlib.sha256(raw).hexdigest() != legacy_file_hash_from_bytes(raw)


def test_union_area_deduplicates_overlap() -> None:
    assert union_area([]) == 0.0
    assert union_area([(0, 0, 10, 10)]) == 100.0
    assert union_area([(0, 0, 10, 10), (5, 0, 15, 10)]) == 150.0
    assert union_area([(0, 0, 10, 10), (5, 0, 15, 10), (0, 5, 10, 15)]) == 200.0


def test_clean_pages_removes_page_number_repeated_and_bands(b_config_factory) -> None:
    config = b_config_factory(header_band_ratio=0.1, footer_band_ratio=0.1, repeated_line_min_pages=3)
    pages = [
        PageText(
            page_no,
            100.0,
            100.0,
            (
                _line("标准名称", 1.0),
                _line("共同正文", 30.0),
                _line(f"正文第{page_no}页", 50.0),
                _line(f"— {page_no} —", 70.0),
                _line("版权所有", 95.0),
            ),
        )
        for page_no in (1, 2, 3, 4)
    ]
    cleaned = clean_pages(pages, config)
    assert [page.kept[0].text for page in cleaned] == [f"正文第{page.page.page_no}页" for page in cleaned]
    assert [page.effective_chars for page in cleaned] == [len(f"正文第{page.page.page_no}页") for page in cleaned]
    assert all(page.raw_chars > page.effective_chars for page in cleaned)
    assert cleaned[0].coverage_ratio == pytest.approx(0.04)
    assert cleaned[0].kept[0].y0 > 10.0 and cleaned[0].kept[0].y1 < 90.0


def test_clean_pages_coverage_is_union_not_sum(b_config_factory) -> None:
    config = b_config_factory(header_band_ratio=0.0, footer_band_ratio=0.0, repeated_line_min_pages=10)
    overlap = (TextLine("重叠甲", 10.0, 10.0, 60.0, 20.0), TextLine("重叠乙", 35.0, 10.0, 85.0, 20.0))
    page = PageText(1, 100.0, 100.0, overlap)
    cleaned = clean_pages([page], config)
    assert cleaned[0].effective_chars == len("重叠甲重叠乙")
    assert cleaned[0].coverage_ratio == pytest.approx((50.0 * 10.0 + 50.0 * 10.0 - 25.0 * 10.0) / 10000.0)


def test_blank_ratios_distinguish_blank_from_scan(tmp_path, b_config) -> None:
    blank_path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(str(blank_path))
    blank = blank_ratios(blank_path.read_bytes(), [1], b_config)
    assert blank[1] == pytest.approx(0.0)
    scan = blank_ratios(_read(SCAN_FIXTURE), [1, 2], b_config)
    assert scan[1] is not None and scan[1] > b_config.blank_nonwhite_max
    assert scan[2] is not None and scan[2] > b_config.blank_nonwhite_max


def test_extract_text_document_has_text_and_index_text(b_config) -> None:
    outcomes = extract_document(_read(TEXT_FIXTURE), b_config)
    assert len(outcomes) == 1
    outcome = outcomes[0]
    assert outcome.decision == DECISION_HAS_TEXT
    assert outcome.page_kind == "TEXT"
    assert outcome.indexed is True
    assert "Article 1" in (outcome.index_text or "")
    assert "Article 2" in (outcome.index_text or "")
    assert outcome.effective_chars >= b_config.effective_chars_min
    assert 0.0 < outcome.coverage_ratio <= 1.0


def test_extract_blank_document_exempts_blank_page(tmp_path, b_config) -> None:
    blank_path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(str(blank_path))
    outcomes = extract_document(blank_path.read_bytes(), b_config)
    assert len(outcomes) == 1
    assert outcomes[0].decision == DECISION_EXEMPT
    assert outcomes[0].exempt_reason == "blank_page"
    # schema v101 暂无 BLANK；过渡映射为 OTHER + EXEMPT + blank_page。
    assert outcomes[0].page_kind == "OTHER"
    assert outcomes[0].indexed is False
    assert outcomes[0].index_text is None


def test_extract_scan_cover_and_content_pages_are_both_ocr_targets(b_config) -> None:
    raw = _read(SCAN_FIXTURE)
    outcomes = extract_document(raw, b_config, ocr=lambda _raw, page_no: [OcrLine(f"扫描页{page_no}", 0.99)])
    assert len(outcomes) == 2
    assert [o.decision for o in outcomes] == [DECISION_OCR_REQUIRED, DECISION_OCR_REQUIRED]
    assert [o.page_kind for o in outcomes] == ["COVER", "SCAN"]
    assert all(o.exempt_reason is None for o in outcomes)
    assert all(o.ocr_status == OCR_OK and o.indexed is True for o in outcomes)
    assert [o.index_text for o in outcomes] == ["扫描页1", "扫描页2"]


def test_non_blank_ocr_empty_is_unexpected_not_exempt(b_config) -> None:
    raw = _read(SCAN_FIXTURE)
    outcomes = extract_document(raw, b_config, ocr=lambda _raw, _page_no: [])
    assert all(o.decision == DECISION_OCR_REQUIRED for o in outcomes)
    for target in outcomes:
        assert target.ocr_status == "FAILED"
        assert target.indexed is False
        assert target.error_code == ERROR_OCR_EMPTY_UNEXPECTED
        assert target.exempt_reason is None


def test_ocr_score_filter_and_empty_after_filter(b_config_factory) -> None:
    raw = _read(SCAN_FIXTURE)
    config = b_config_factory(min_ocr_score=0.7)
    low_only = extract_document(raw, config, ocr=lambda _raw, _page_no: [OcrLine("低置信", 0.2)])
    assert low_only[1].error_code == ERROR_OCR_EMPTY_UNEXPECTED
    mixed = extract_document(raw, config, ocr=lambda _raw, _page_no: [OcrLine("低置信", 0.2), OcrLine("高置信", 0.9)])
    assert mixed[1].ocr_status == OCR_OK
    assert mixed[1].index_text == "高置信"


def test_without_render_permission_ocr_is_not_attempted(b_config) -> None:
    raw = _read(SCAN_FIXTURE)
    calls = []

    def fake_ocr(_raw, page_no):
        calls.append(page_no)
        return [OcrLine("不应调用", 0.99)]

    outcomes = extract_document(raw, b_config, ocr=fake_ocr, allow_render=False)
    assert calls == []
    assert all(o.decision == DECISION_OCR_REQUIRED for o in outcomes)
    assert all(o.error_code == ERROR_RENDER_PERMISSION_DENIED for o in outcomes)
    assert all(o.ocr_attempted is False and o.indexed is False for o in outcomes)


def test_without_render_permission_blank_page_is_not_auto_exempt(tmp_path, b_config) -> None:
    blank_path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(str(blank_path))
    outcomes = extract_document(blank_path.read_bytes(), b_config, allow_render=False)
    assert len(outcomes) == 1
    assert outcomes[0].decision == DECISION_OCR_REQUIRED
    assert outcomes[0].exempt_reason is None
    assert outcomes[0].error_code == ERROR_RENDER_PERMISSION_DENIED
