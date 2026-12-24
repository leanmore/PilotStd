"""P4 制度上传/解析：docx/pdf/txt、条款树、扫描件不造条款、解析失败不可 completed。"""

from __future__ import annotations

import json

import pytest

from pilotstd.compliance import report as report_mod
from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.policy_parser import parse_policy
from pilotstd.compliance.storage import validate_policy_upload
from tests.unit.compliance import helpers as h


def test_upload_docx_txt_pdf_and_dedupe(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        svc = h.make_service(db, tmp_path)
        docx = h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2])
        up1 = svc.upload_policy("制度.docx", docx, title="测试制度")
        assert up1["parse_status"] == "parsed" and up1["clause_count"] == 2
        assert "stored_path" not in json.dumps(up1, ensure_ascii=False)
        # 同 sha 重复上传复用文档，不重复条款。
        up2 = svc.upload_policy("renamed.docx", docx)
        assert up2["deduplicated"] is True and up2["policy_document_id"] == up1["policy_document_id"]
        clauses = db.fetchall(
            "SELECT * FROM policy_clause WHERE policy_document_id=? ORDER BY ordinal", (up1["policy_document_id"],)
        )
        assert len(clauses) == 2 and clauses[1]["parent_id"] is None
        # TXT
        up3 = svc.upload_policy("制度.txt", h.make_txt([h.POLICY_TEXT, h.POLICY_TEXT_2]))
        assert up3["parse_status"] == "parsed" and up3["clause_count"] == 2
        # 带文本层 PDF（ASCII 正文，真实 pypdf 抽取）。
        pdf = h.make_pdf(
            ["Article 1 Company shall obtain permit before production.", "Article 2 Company shall inspect safety."]
        )
        up4 = svc.upload_policy("policy.pdf", pdf)
        assert up4["parse_status"] == "parsed" and up4["file_ext"] == "pdf"
    finally:
        db.close()


def test_numeric_clause_tree_parent_level_path(tmp_path) -> None:
    text = "1 总则\n1.1 公司应当建立制度。\n1.2 公司应当定期检查。\n2 附则\n2.1 本制度自发布之日起施行。"
    result = parse_policy("tree.txt", text.encode("utf-8"))
    assert result.parse_status == "parsed"
    clauses = result.clauses
    assert [c.clause_no for c in clauses] == ["1.1", "1.2", "2.1"]
    assert clauses[0].ordinal == 0 and clauses[1].level == 0
    idx = {c.clause_no: c for c in clauses}
    assert idx["1.1"].parent_ordinal is None
    # 平级 1.1/1.2 无 1 节点；2.1 同样保持根；不编造不存在的父节点。
    assert idx["2.1"].level == 0
    nested = "1.1 一级\n1.1.1 二级\n1.1.2 二级二"
    r2 = parse_policy("tree2.txt", nested.encode("utf-8"))
    by = {c.clause_no: c for c in r2.clauses}
    assert by["1.1.1"].level == 1 and by["1.1.1"].parent_ordinal == by["1.1"].ordinal
    assert by["1.1.1"].path == "1.1/1.1.1"


def test_scanned_pdf_and_corrupt_docx_no_fabricated_clauses(monkeypatch, tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        # 扫描件现在触发公告 OCR；质量闸判定无条款结构 → 仍 unverifiable、0 条款、不造全文。
        provider = h.FakeOcrProvider("XX公司文件\n公司应当依法取得生产许可。\n")
        monkeypatch.setattr("pilotstd.announcement.ocr.create_ocr_provider", lambda config, data_dir="": provider)
        svc = h.make_service(db, tmp_path, ocr_config={"provider": "local"})
        scan = h.make_pdf([])
        up = svc.upload_policy("scan.pdf", scan)
        assert up["parse_status"] == "unverifiable" and up["clause_count"] == 0
        assert up["parse_error"] == "ocr_quality_insufficient"
        assert provider.calls == 1
        assert db.fetchone("SELECT COUNT(*) AS n FROM policy_clause")["n"] == 0
        # 扫描件/未解析不能开审，也不能 completed。
        with pytest.raises(ComplianceError) as excinfo:
            svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        assert excinfo.value.code == "policy_not_ready_for_review"
        # 损坏 DOCX -> failed、0 条款。
        bad = svc.upload_policy("bad.docx", b"PK\x03\x04not-a-real-docx")
        assert bad["parse_status"] == "failed" and bad["clause_count"] == 0
        with pytest.raises(ComplianceError):
            svc.start_review(bad["policy_document_id"], {"industry": ["manufacturing"]})
    finally:
        db.close()


def test_upload_validation_rejects_ext_magic_size_empty() -> None:
    for filename, content, code in [
        ("a.exe", b"MZ", "unsupported_policy_type"),
        ("a.pdf", b"not-pdf", "policy_magic_mismatch"),
        ("a.docx", b"not-zip", "policy_magic_mismatch"),
        ("a.txt", b"\x00binary", "policy_magic_mismatch"),
        ("a.txt", b"", "empty_policy_file"),
        ("a.txt", b"x" * (20 * 1024 * 1024 + 1), "policy_file_too_large"),
    ]:
        with pytest.raises(ComplianceError) as excinfo:
            validate_policy_upload(filename, content)
        assert excinfo.value.code == code
    assert validate_policy_upload("a.TXT", b"hello") == "txt"


def test_parse_failure_has_no_clause_and_report_gate_zero_clauses(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        svc = h.make_service(db, tmp_path)
        up = svc.upload_policy("scan.pdf", h.make_pdf([]))
        # 直接造一个空 review 行也不能被门禁判 completed（零条款/无 item）。
        db.execute(
            "INSERT INTO compliance_review (policy_document_id,status) VALUES (?, 'completed')",
            (up["policy_document_id"],),
        )
        rid = int(db.fetchone("SELECT MAX(id) AS id FROM compliance_review")["id"])
        complete, reasons, coverage, items = report_mod.completeness(db, rid)
        assert complete is False and items == []
        assert "policy_not_parsed" in reasons and "no_policy_clauses" in reasons
        rep = svc.get_report(rid)
        assert rep["review"]["completed"] is False and rep["review"]["status"] == "incomplete"
        assert rep["review"]["complete"] is False
    finally:
        db.close()
