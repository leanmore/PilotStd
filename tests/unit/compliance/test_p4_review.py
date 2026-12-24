"""P4 审查/P3 映射/二次核对/人工复核/报告完整性/防泄密。"""

from __future__ import annotations

import json

import pytest

from pilotstd.compliance import repository as repo
from pilotstd.compliance.basis import BasisRetriever
from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.reviewer import build_request, recheck_findings
from pilotstd.compliance.service import ComplianceService
from pilotstd.compliance.snapshot import freeze_basis
from pilotstd.llm.mock import MockProvider
from pilotstd.llm.models import LlmCallOutcome
from pilotstd.llm.service import LlmService
from tests.unit.compliance import helpers as h


class _SequenceLlm:
    """可控 P4 映射测试替身：逐次返回给定 outcome 或按 request 生成合法 payload。"""

    def __init__(self, outcomes):
        self._outcomes = list(outcomes)
        self.calls = 0

    def complete(self, req, context):
        self.calls += 1
        item = self._outcomes.pop(0)
        return item(req) if callable(item) else item


def _upload(db, tmp_path, paragraphs=None, *, text=None):
    svc = h.make_service(db, tmp_path)
    content = h.make_txt(text) if text is not None else h.make_docx(paragraphs or [h.POLICY_TEXT, h.POLICY_TEXT_2])
    name = "p.txt" if text is not None else "p.docx"
    return svc.upload_policy(name, content, title="测试制度")


def test_verdict_mapping_no_issue_unverifiable_potential(tmp_path) -> None:
    for verdict, expected_state, expected_findings in [
        ("no_issue", "reviewed_ok", 0),
        ("unverifiable", "unverifiable", 0),
        ("potential_issue", "finding", 2),
    ]:
        case_dir = tmp_path / verdict
        db = h.fresh_db(case_dir)
        try:
            h.seed_legal_basis(db)
            svc = h.make_service(db, case_dir, h.make_provider(verdict))
            up = svc.upload_policy("p.docx", h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2]))
            rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
            rep = svc.get_report(rid)
            assert rep["review"]["status"] == "completed" and rep["review"]["completed"] is True
            assert [i["state"] for i in rep["items"]] == [expected_state, expected_state]
            assert rep["coverage"]["terminal"] == 2 and rep["coverage"]["incomplete"] == 0
            assert len(rep["findings"]) == expected_findings
            if expected_findings:
                assert all(f["review_status"] == "pending" for f in rep["findings"])
                assert all(f["llm_call_log_id"] in {c["id"] for c in rep["llm_calls"]} for f in rep["findings"])
            # 义务反查标灰：空表、不计覆盖；P4 MVP 不得写 obligation_missing/procedure_gap。
            assert rep["coverage"]["obligations"] == {
                "enabled": False,
                "status": "grey_not_verified",
                "counted_in_coverage": False,
            }
            assert db.fetchone("SELECT COUNT(*) AS n FROM legal_obligation")["n"] == 0
            assert db.fetchone("SELECT COUNT(*) AS n FROM compliance_obligation_check")["n"] == 0
            assert all(f["issue_type"] in {"conflict", "outdated_reference", "unverifiable"} for f in rep["findings"])
            assert rep["quality"]["gold_set_status"] == "missing"
            assert rep["quality"]["recall"] == "unverified"
            assert rep["quality"]["false_positive_rate"] == "unverified"
            assert len(rep["llm_calls"]) == 2
            assert {c["review_item_id"] for c in rep["llm_calls"]} == {i["item_id"] for i in rep["items"]}
        finally:
            db.close()


def test_disabled_llm_maps_failed_incomplete_then_retry_clears(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        disabled_cfg = h.llm_config(**{"llm.enabled": False})
        disabled_llm = LlmService(db, disabled_cfg, today_provider=lambda: h.TODAY, now_provider=lambda: h.NOW)
        svc = ComplianceService(
            db,
            storage_root=tmp_path / "storage",
            llm_service=disabled_llm,
            llm_config=disabled_cfg,
            now_provider=lambda: h.NOW,
        )
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        item = rep["items"][0]
        assert item["state"] == "failed" and item["error_code"] == "llm_disabled"
        assert rep["review"]["status"] == "incomplete" and rep["review"]["completed"] is False
        assert rep["findings"] == []
        log = db.fetchone("SELECT * FROM llm_call_log")
        assert log["status"] == "disabled" and log["review_id"] == rid and log["review_item_id"] == item["item_id"]
        # 用启用后的同一服务配置重试：复用已冻结快照，不重复 snapshot，成功后才 completed。
        enabled = h.make_service(db, tmp_path)
        retried = enabled.retry_review(rid)
        assert retried["review"]["status"] == "completed"
        assert retried["items"][0]["state"] == "finding" and retried["items"][0]["attempt_count"] == 2
        assert db.fetchone("SELECT COUNT(*) AS n FROM compliance_basis_snapshot")["n"] == 1
        statuses = [r["status"] for r in db.fetchall("SELECT status FROM llm_call_log ORDER BY id")]
        assert statuses == ["disabled", "ok"]
    finally:
        db.close()


@pytest.mark.parametrize(
    ("outcome", "expected_state", "expected_error"),
    [
        (
            lambda req: LlmCallOutcome(status="invalid_output", error_code="missing_required_field"),
            "invalid_output",
            "missing_required_field",
        ),
        (
            lambda req: LlmCallOutcome(status="budget_exceeded", error_code="llm_daily_call_budget_exceeded"),
            "failed",
            "llm_daily_call_budget_exceeded",
        ),
        (lambda req: LlmCallOutcome(status="provider_error", error_code="timeout"), "failed", "timeout"),
        (
            lambda req: LlmCallOutcome(status="config_error", error_code="llm_config_incomplete"),
            "failed",
            "llm_config_incomplete",
        ),
    ],
)
def test_failed_outcomes_nonterminal_incomplete_and_retry(tmp_path, outcome, expected_state, expected_error) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        first = outcome

        def second(req):
            return LlmCallOutcome(status="ok", payload=h.dynamic_payload()(req))

        fake = _SequenceLlm([first, second])
        svc = ComplianceService(db, storage_root=tmp_path / "storage", llm_service=fake, now_provider=lambda: h.NOW)
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        assert rep["items"][0]["state"] == expected_state
        assert rep["items"][0]["error_code"] == expected_error
        assert rep["review"]["status"] == "incomplete" and rep["review"]["completed"] is False
        assert rep["findings"] == []
        retried = svc.retry_review(rid)
        assert retried["review"]["status"] == "completed"
        assert retried["items"][0]["state"] == "finding" and retried["items"][0]["attempt_count"] == 2
        assert len(retried["findings"]) == 1
    finally:
        db.close()


def test_p4_recheck_rejects_cross_snapshot_url_legal_id_quote_grey_issue(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        svc = h.make_service(db, tmp_path)
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]}, run=False)
        item = repo.list_items(db, rid)[0]
        policy_clause = db.fetchone("SELECT * FROM policy_clause WHERE id=?", (item["policy_clause_id"],))
        candidates = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW).retrieve(h.POLICY_TEXT)
        snapshots = freeze_basis(
            db,
            review_id=rid,
            item_id=item["id"],
            policy_clause_id=item["policy_clause_id"],
            candidates=candidates,
            now=h.NOW,
        )
        review = repo.get_review(db, rid)
        req = build_request(review, item, policy_clause, snapshots)
        payload = h.dynamic_payload()(req)
        ok = recheck_findings(
            payload,
            review=review,
            item=item,
            policy_clause=policy_clause,
            snapshots=snapshots,
            llm_call_log_id=None,
            now=h.NOW,
        )
        assert len(ok) == 1 and ok[0]["confidence_effective"] == 0.8
        mutations = [
            ("basis_snapshot_id", "99999", "p4_basis_snapshot_not_in_item"),
            ("legal_clause_id", "99999", "p4_legal_clause_mismatch"),
            ("source_url", "https://evil.example/x", "p4_source_url_mismatch"),
            ("issue_type", "obligation_missing", "p4_issue_type_not_enabled"),
            ("quote_legal", "不在快照里的引文", "p4_quote_legal_not_verbatim"),
        ]
        for key, value, expected in mutations:
            bad = json.loads(json.dumps(payload, ensure_ascii=False))
            bad["findings"][0][key] = value
            with pytest.raises(ComplianceError) as excinfo:
                recheck_findings(
                    bad,
                    review=review,
                    item=item,
                    policy_clause=policy_clause,
                    snapshots=snapshots,
                    llm_call_log_id=None,
                    now=h.NOW,
                )
            assert excinfo.value.code == expected, key
    finally:
        db.close()


def test_real_p3_invalid_payload_maps_invalid_output_no_findings_no_cache(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        bad = {
            "verdict": "potential_issue",
            "findings": [
                {
                    "policy_clause_id": "1",
                    "legal_clause_id": "1",
                    "basis_snapshot_id": "1",
                    "issue_type": "conflict",
                    "severity": "medium",
                    "quote_policy": "x",
                    "quote_legal": "x",
                    "source_url": h.SOURCE_URL,
                    "reason": "x",
                    "suggestion": "x",
                    "confidence": 0.5,
                }
            ],
        }
        provider = MockProvider(payload=bad, input_tokens=5, output_tokens=5)
        svc = h.make_service(db, tmp_path, provider)
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        assert rep["items"][0]["state"] == "invalid_output"
        assert rep["items"][0]["error_code"] in {
            "invalid_verdict",
            "missing_required_field",
            "quote_policy_not_substring",
        }
        assert rep["review"]["status"] == "incomplete" and rep["review"]["completed"] is False
        assert rep["findings"] == [] and db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
    finally:
        db.close()


def test_unverifiable_verdict_may_carry_unverifiable_findings_pending(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)

        def payload(req):
            base = h.dynamic_payload("potential_issue")(req)
            base["verdict"] = "unverifiable"
            base["findings"][0]["issue_type"] = "unverifiable"
            return base

        fake = _SequenceLlm([lambda req: LlmCallOutcome(status="ok", payload=payload(req))])
        svc = ComplianceService(db, storage_root=tmp_path / "storage", llm_service=fake, now_provider=lambda: h.NOW)
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        assert rep["items"][0]["state"] == "unverifiable"
        assert rep["review"]["status"] == "completed"
        assert len(rep["findings"]) == 1 and rep["findings"][0]["issue_type"] == "unverifiable"
        assert rep["findings"][0]["review_status"] == "pending"
    finally:
        db.close()


def test_manual_review_transitions_and_partial_coverage_penalty(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db, coverage_annotation="partial_coverage_degraded_rotation")
        svc = h.make_service(db, tmp_path, h.make_provider("potential_issue", confidence=0.8))
        up = svc.upload_policy("p.docx", h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        f1, f2 = rep["findings"]
        assert f1["partial_coverage"] is True and f1["confidence_raw"] == 0.8
        assert f1["confidence_effective"] == 0.7 and f1["confidence_penalty"] == 1
        assert f1["review_status"] == "pending" and rep["review"]["status"] == "completed"
        # 人工 confirmed / rejected / fixed；item 始终保留 finding，不篡改历史。
        r1 = svc.review_finding(f1["finding_id"], "confirmed", "7", note="确认")
        assert r1["findings"][0]["review_status"] == "confirmed"
        assert r1["items"][0]["state"] == "finding"
        with pytest.raises(ComplianceError) as excinfo:
            svc.review_finding(f1["finding_id"], "rejected", "7")
        assert excinfo.value.code == "invalid_finding_transition"
        r2 = svc.review_finding(f2["finding_id"], "rejected", "7", note="误报")
        assert r2["findings"][1]["review_status"] == "rejected"
        assert r2["items"][1]["state"] == "finding" and r2["review"]["status"] == "completed"
        assert r2["coverage"]["finding_review_status"] == {"pending": 0, "confirmed": 1, "rejected": 1, "fixed": 0}
        with pytest.raises(ComplianceError):
            svc.review_finding(f2["finding_id"], "fixed", "7")
        with pytest.raises(ComplianceError):
            svc.review_finding(f1["finding_id"], "confirmed", "7")  # 已终态不可重入
    finally:
        db.close()


def test_report_completion_gate_missing_item_and_no_leak(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        cfg = h.llm_config(**{"llm.api_key": "fake-secret-marker-123"})
        svc = h.make_service(db, tmp_path, h.make_provider("no_issue"), config=cfg)
        up = svc.upload_policy("p.docx", h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        rep = svc.get_report(rid)
        assert rep["review"]["completed"] is True and rep["findings"] == []
        # 泄漏检查：报告不含内部路径、密钥、prompt 原文、变量/cache dump。
        text = json.dumps(rep, ensure_ascii=False)
        assert str(tmp_path) not in text and "fake-secret-marker-123" not in text
        assert "stored_path" not in text and "llm_cache" not in text
        assert "你是企业合规审查的辅助工具" not in text
        log_text = json.dumps([dict(r) for r in db.fetchall("SELECT * FROM llm_call_log")], ensure_ascii=False)
        assert "fake-secret-marker-123" not in log_text and h.POLICY_TEXT not in log_text
        # 缺一条 item / 非终态：即使存储状态曾 completed，报告也不得 completed。
        db.execute(
            "UPDATE compliance_review_item SET state='pending' WHERE review_id=? AND id=?",
            (rid, rep["items"][0]["item_id"]),
        )
        degraded = svc.get_report(rid)
        assert degraded["review"]["status"] == "incomplete" and degraded["review"]["completed"] is False
        assert "pending_items" in degraded["review"]["incomplete_reasons"]
        db.execute("DELETE FROM compliance_basis_snapshot WHERE review_id=?", (rid,))
        db.execute("DELETE FROM compliance_review_item WHERE id=?", (rep["items"][0]["item_id"],))
        missing = svc.get_report(rid)
        assert missing["review"]["completed"] is False
        assert "item_coverage_mismatch" in missing["review"]["incomplete_reasons"]
    finally:
        db.close()
