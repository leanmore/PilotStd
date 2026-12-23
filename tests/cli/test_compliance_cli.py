"""P5 合规 CLI：真实解析/派发、退出码 0/2/1、复核、审计、无泄漏。"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace

from tests.unit.compliance import helpers as h


def _args(**kw):
    return SimpleNamespace(**kw)


def _wire(monkeypatch, tmp_path, db, svc):
    from pilotstd.cli.commands import compliance as mod

    monkeypatch.setattr(mod, "_get_db", lambda: db)
    monkeypatch.setattr(mod, "_load_config", lambda: h.llm_config())
    monkeypatch.setattr(mod, "_service", lambda _db, _cfg: svc)
    return mod


def test_parser_registers_compliance_and_parse_error_exit_1(monkeypatch, capsys) -> None:
    from pilotstd.cli.commands import build_parser, main

    args = build_parser().parse_args(["compliance", "review", "--file", "x.docx", "--scope-json", "{}"])
    assert args.command == "compliance" and args.compliance_command == "review" and callable(args.func)
    monkeypatch.setattr(sys, "argv", ["pilotstd", "compliance", "finding", "--finding-id", "1", "--action", "bogus"])
    rc = main()
    assert rc == 1


def test_cli_review_json_exit_0_and_audit_no_raw(tmp_path, monkeypatch, capsys) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        svc = h.make_service(db, tmp_path, h.make_provider("potential_issue"))
        mod = _wire(monkeypatch, tmp_path, db, svc)
        pdf = tmp_path / "p.docx"
        pdf.write_bytes(h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2]))
        args = _args(
            file=str(pdf),
            title="CLI 测试",
            scope_json='{"industry":["manufacturing"]}',
            format="json",
            func=mod._cmd_review,
        )
        rc = mod.cmd_compliance(args)
        assert rc == 0
        rep = json.loads(capsys.readouterr().out)
        assert rep["review"]["completed"] is True and len(rep["findings"]) == 2
        assert rep["items"][0]["state"] == "finding"
        actions = [r["action"] for r in db.fetchall("SELECT action FROM audit_logs ORDER BY id")]
        assert "COMPLIANCE_POLICY_UPLOAD" in actions and "COMPLIANCE_REVIEW_START" in actions
        audit_text = json.dumps([dict(r) for r in db.fetchall("SELECT * FROM audit_logs")], ensure_ascii=False)
        assert h.POLICY_TEXT not in audit_text and "llm.api_key" not in audit_text
    finally:
        db.close()


def test_cli_review_disabled_exit_2_and_scope_required_exit_1(tmp_path, monkeypatch, capsys) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        disabled_cfg = h.llm_config(**{"llm.enabled": False})
        from pilotstd.compliance.service import ComplianceService
        from pilotstd.llm.service import LlmService

        llm = LlmService(db, disabled_cfg, today_provider=lambda: h.TODAY, now_provider=lambda: h.NOW)
        svc = ComplianceService(
            db, storage_root=tmp_path / "storage", llm_service=llm, llm_config=disabled_cfg, now_provider=lambda: h.NOW
        )
        mod = _wire(monkeypatch, tmp_path, db, svc)
        p = tmp_path / "p.txt"
        p.write_bytes(h.make_txt([h.POLICY_TEXT]))
        rc = mod._cmd_review(_args(file=str(p), title="", scope_json='{"industry":["manufacturing"]}', format="json"))
        assert rc == 2
        rep = json.loads(capsys.readouterr().out)
        assert rep["review"]["status"] == "incomplete" and rep["items"][0]["state"] == "failed"
        rc2 = mod._cmd_review(_args(file=str(p), title="", scope_json="", format="text"))
        assert rc2 == 1
        assert "scope_required" in capsys.readouterr().err
    finally:
        db.close()


def test_cli_finding_transition_and_report_no_secret(tmp_path, monkeypatch, capsys) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        svc = h.make_service(db, tmp_path, h.make_provider("potential_issue"))
        mod = _wire(monkeypatch, tmp_path, db, svc)
        p = tmp_path / "p.txt"
        p.write_bytes(h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(
            svc.upload_policy("p.txt", p.read_bytes())["policy_document_id"], {"industry": ["manufacturing"]}
        )
        rep = svc.get_report(rid)
        fid = rep["findings"][0]["finding_id"]
        rc = mod._cmd_finding(_args(finding_id=fid, action="confirmed", note="CLI 复核", format="json"))
        assert rc == 0
        out = capsys.readouterr().out
        assert json.loads(out)["findings"][0]["review_status"] == "confirmed"
        assert h.POLICY_TEXT not in out or "CLI 复核" in out
        rc2 = mod._cmd_finding(_args(finding_id=fid, action="rejected", note="", format="text"))
        assert rc2 == 1 and "invalid_finding_transition" in capsys.readouterr().err
        actions = [r["action"] for r in db.fetchall("SELECT action FROM audit_logs ORDER BY id")]
        assert "COMPLIANCE_FINDING_REVIEW" in actions
        # report JSON 可读且无 stored_path/密钥。
        rc3 = mod._cmd_report(_args(review_id=rid, format="json"))
        assert rc3 == 0 and "stored_path" not in capsys.readouterr().out
    finally:
        db.close()


def test_cli_readonly_commands_status_annual_due(tmp_path, monkeypatch, capsys) -> None:
    db = h.fresh_db(tmp_path)
    try:
        svc = h.make_service(db, tmp_path, h.make_provider("no_issue"))
        mod = _wire(monkeypatch, tmp_path, db, svc)
        assert mod._cmd_status(_args(format="json")) == 0
        status = json.loads(capsys.readouterr().out)
        assert status["schema_version"] >= 100 and status["scheduler_registered"] is False
        assert "api_key" not in status
        assert mod._cmd_annual_due(_args(format="json")) == 0
        assert json.loads(capsys.readouterr().out)["due"] == []
        assert mod._cmd_reconcile(_args(format="json")) == 0
        assert json.loads(capsys.readouterr().out)["marked_count"] == 0
    finally:
        db.close()
