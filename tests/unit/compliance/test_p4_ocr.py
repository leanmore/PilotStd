"""P4 制度 OCR 接通：触发、质量闸、错误短码、清理与引文硬校验（离线 fake provider）。"""

from __future__ import annotations

import pytest

from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.policy_ocr import clean_ocr_text, ocr_config_from_settings, run_policy_ocr
from pilotstd.compliance.policy_parser import parse_policy
from pilotstd.legal.normalization import normalize_quote_text
from tests.unit.compliance import helpers as h

EXPECTED_NOS = ["第一条", "第二条", "第三条", "第四条", "第五条", "第六条"]
EXPECTED_TEXTS = [
    "为加强安全生产管理，落实安全生产责任，制定本制度。",
    "公司应当依法取得生产许可，方可从事生产活动。",
    "公司应当建立安全生产责任制，明确各岗位责任人员。",
    "公司应当定期开展安全检查，及时发现并消除事故隐患。",
    "公司应当如实记录安全检查情况，记录保存期限不少于三年。",
    "本制度自发布之日起施行。",
]
OCR_RAW = """XX公司文件
X安【2026】12号
XX公司安全生产管理制度
第一条
为加强安全生产管理，落实安全生产责任，制定本制度。
第二条
公司应当依法取得生产许可，方可从事生产活动。
第三条
公司应当建立安全生产责任制，明确各岗位责任人员。
第四条
公司应当定期开展安全检查，及时发现并消除事故隐患。
第1页共2页
XX公司文件
X安【2026）12号（续）
第五条
公司应当如实记录安全检查情况，记录保存期限不少于三年。
第六条
本制度自发布之日起施行。
附表：安全检查记录表
检查项目
消防设施
安全生产
管理专用章
第2页共2页
"""


def _use_provider(monkeypatch, provider) -> None:
    monkeypatch.setattr("pilotstd.announcement.ocr.create_ocr_provider", lambda config, data_dir="": provider)


def test_ocr_triggered_on_textless_pdf_and_recovers_clauses(monkeypatch) -> None:
    provider = h.FakeOcrProvider(OCR_RAW)
    _use_provider(monkeypatch, provider)
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    assert provider.calls == 1
    assert result.parse_status == "parsed" and result.error_code == ""
    assert [c.clause_no for c in result.clauses] == EXPECTED_NOS
    joined = "\n".join(c.text for c in result.clauses)
    for token in ("附表", "检查项目", "专用章", "第1页共2页", "第2页共2页", "XX公司文件"):
        assert token not in joined
    assert normalize_quote_text(EXPECTED_TEXTS[3]) in normalize_quote_text(result.clauses[3].text)


def test_quote_verbatim_keeps_strict_punctuation_after_span(monkeypatch) -> None:
    provider = h.FakeOcrProvider(OCR_RAW)
    _use_provider(monkeypatch, provider)
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    clause = result.clauses[3].text
    # 错字（隐惠）/错标点不能被接受；只允许既有 normalize_quote_text 的空白折叠，不做模糊匹配。
    assert "公司应当定期开展安全检查，及时发现并消除事故隐患。" in clause
    assert "公司应当定期开展安全检查，及时发现并消除事故隐患，" not in clause
    assert "公司应当定期开展安全检查，及时发现并消除事故隐惠。" not in clause


def test_ocr_not_configured_keeps_p4_behaviour(monkeypatch) -> None:
    provider = h.FakeOcrProvider(OCR_RAW)
    _use_provider(monkeypatch, provider)
    result = parse_policy("scan.pdf", h.make_pdf([]))
    assert provider.calls == 0
    assert result.parse_status == "unverifiable"
    assert result.error_code == "no_text_or_clauses"
    assert result.clauses == ()


def test_ocr_unavailable_keeps_unverifiable(monkeypatch) -> None:
    _use_provider(monkeypatch, None)
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    assert result.parse_status == "unverifiable"
    assert result.error_code == "ocr_unavailable"
    assert result.clauses == ()


def test_ocr_empty_keeps_unverifiable(monkeypatch) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider("第1页共2页\n"))
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    assert result.parse_status == "unverifiable"
    assert result.error_code == "ocr_empty"
    assert result.clauses == ()


def test_ocr_quality_gate_rejects_unstructured_text(monkeypatch) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider("XX公司文件\n公司应当依法取得生产许可。\n检查项目 消防设施\n"))
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    assert result.parse_status == "unverifiable"
    assert result.error_code == "ocr_quality_insufficient"
    assert result.clauses == ()


def test_ocr_exception_is_short_code_without_leaking_detail(monkeypatch) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider(error=ValueError("SECRET_KEY=sk-leak /private/path")))
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"})
    assert result.parse_status == "unverifiable"
    assert result.error_code == "ocr_failed"
    assert result.clauses == ()
    assert "SECRET_KEY" not in result.error_code and "private" not in result.error_code


def test_ocr_timeout_is_short_code(monkeypatch) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider("第一条\n公司应当依法取得生产许可。\n", delay=0.25))
    result = parse_policy("scan.pdf", h.make_pdf([]), ocr_config={"provider": "local"}, ocr_timeout=0.05)
    assert result.parse_status == "unverifiable"
    assert result.error_code == "ocr_timeout"
    assert result.clauses == ()


def test_clean_ocr_text_strips_page_furniture_and_attachment_block() -> None:
    cleaned = clean_ocr_text(OCR_RAW)
    joined = "\n".join(cleaned.lines)
    assert cleaned.removed_furniture >= 4
    assert cleaned.truncated_attachment is True and cleaned.attachment_lines_dropped > 0
    for token in ("第1页共2页", "第2页共2页", "XX公司文件", "12号", "附表", "检查项目", "专用章"):
        assert token not in joined
    assert "第六条" in joined and "本制度自发布之日起施行。" in joined


def test_service_upload_scanned_pdf_triggers_ocr_and_creates_clauses(monkeypatch, tmp_path) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider(OCR_RAW))
    db = h.fresh_db(tmp_path)
    try:
        svc = h.make_service(db, tmp_path, ocr_config={"provider": "local"})
        up = svc.upload_policy("scan.pdf", h.make_pdf([]))
        assert up["parse_status"] == "parsed" and up["clause_count"] == 6
        assert db.fetchone("SELECT COUNT(*) AS n FROM policy_clause")["n"] == 6
        review_id = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        assert isinstance(review_id, int)
    finally:
        db.close()


def test_service_ocr_quality_failure_keeps_unverifiable_and_blocks_review(monkeypatch, tmp_path) -> None:
    _use_provider(monkeypatch, h.FakeOcrProvider("XX公司文件\n公司应当依法取得生产许可。\n"))
    db = h.fresh_db(tmp_path)
    try:
        svc = h.make_service(db, tmp_path, ocr_config={"provider": "local"})
        up = svc.upload_policy("scan.pdf", h.make_pdf([]))
        assert up["parse_status"] == "unverifiable"
        assert up["parse_error"] == "ocr_quality_insufficient"
        assert up["clause_count"] == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM policy_clause")["n"] == 0
        with pytest.raises(ComplianceError) as exc:
            svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        assert exc.value.code == "policy_not_ready_for_review"
    finally:
        db.close()


def test_run_policy_ocr_unavailable_without_config() -> None:
    attempt = run_policy_ocr(b"not-a-pdf", ocr_config=None)
    assert attempt.error_code == "ocr_unavailable" and attempt.text == ""


def test_ocr_config_from_settings_reuses_existing_ocr_keys_and_policy_scale() -> None:
    cfg = ocr_config_from_settings(
        {"ocr.provider": "local", "ocr.baidu_api_key": "k", "ocr.local_model_dir": r"C:\models"}
    )
    assert cfg is not None
    assert cfg["provider"] == "local" and cfg["baidu_api_key"] == "k"
    assert cfg["local_model_dir"] == r"C:\models"
    assert cfg["local_scale"] == 300 / 72 and cfg["local_max_side"] == 4000
    assert ocr_config_from_settings(None) is None
