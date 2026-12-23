"""P4 事件反查（basis_outdated）与年度复核：不改快照/历史报告、不注册调度。"""

from __future__ import annotations

import pytest

from pilotstd.compliance import events
from pilotstd.compliance.errors import ComplianceError
from tests.unit.compliance import helpers as h


def _completed_review(db, tmp_path, *, provider_verdict="potential_issue"):
    h.seed_legal_basis(db)
    svc = h.make_service(db, tmp_path, h.make_provider(provider_verdict))
    up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
    rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
    return svc, up, rid


def test_fresh_review_not_marked_outdated(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        svc, _up, rid = _completed_review(db, tmp_path)
        result = svc.reconcile_basis_outdated()
        assert result["marked_count"] == 0
        rep = svc.get_report(rid)
        assert rep["review"]["basis_outdated_at"] == "" and rep["review"]["needs_rereview"] is False
    finally:
        db.close()


@pytest.mark.parametrize("change", ["status", "generation", "text", "expiry"])
def test_basis_change_marks_old_review_and_preserves_snapshot(tmp_path, change) -> None:
    db = h.fresh_db(tmp_path)
    try:
        svc, up, rid = _completed_review(db, tmp_path)
        before = svc.get_report(rid)
        snap_before = before["items"][0]["basis"][0]
        if change == "status":
            db.execute("UPDATE legal_validity SET status='废止' WHERE legal_document_id=1")
        elif change == "generation":
            h.bump_source_generation(db)
        elif change == "text":
            db.execute("UPDATE legal_clause SET text='第一条 禁止未取得许可从事生产活动，违反者从重处罚。' WHERE id=1")
        else:
            db.execute("UPDATE legal_witness_conclusion SET usable_until='2026-12-22T00:00:00+08:00'")
        result = svc.reconcile_basis_outdated()
        assert result["marked_count"] == 1 and result["marked_reviews"][0]["review_id"] == rid
        after = svc.get_report(rid)
        assert after["review"]["basis_outdated_at"] == h.NOW
        assert after["review"]["needs_rereview"] is True
        assert after["review"]["basis_outdated_reason"]
        # 历史快照/正文/原 status 不变；旧报告保留历史但显示过期警告。
        assert after["items"][0]["basis"][0] == snap_before
        assert after["items"][0]["basis"][0]["status_at_review"] == "现行"
        assert after["review"]["status"] == "completed" and after["review"]["basis_outdated_at"]
        # 旧 review 禁止 retry；重审必须新 review 并 supersedes。
        with pytest.raises(ComplianceError) as excinfo:
            svc.retry_review(rid)
        assert excinfo.value.code == "basis_outdated_review"
        new_svc = h.make_service(db, tmp_path, h.make_provider("no_issue"))
        new_rid = new_svc.start_review(
            up["policy_document_id"],
            {"industry": ["manufacturing"]},
            trigger_type="basis_outdated",
            supersedes_review_id=rid,
        )
        new_rep = new_svc.get_report(new_rid)
        assert new_rep["review"]["supersedes_review_id"] == rid
        assert new_rep["review"]["basis_outdated_at"] == ""
        # 幂等：再次 reconcile 不重复标/不改时间。
        again = svc.reconcile_basis_outdated()
        assert again["marked_count"] == 0 and svc.get_report(rid)["review"]["basis_outdated_at"] == h.NOW
    finally:
        db.close()


def test_annual_due_never_old_recent_and_create_pending(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db)
        svc = h.make_service(db, tmp_path, h.make_provider("no_issue"))
        up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
        rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]})
        # 刚到期的 completed 不算 due（365 天内）。
        assert events.annual_review_due(db, now=h.NOW) == []
        # 改成 2025-01-01：超过 365 天。
        db.execute("UPDATE compliance_review SET completed_at='2025-01-01T00:00:00+08:00' WHERE id=?", (rid,))
        due = events.annual_review_due(db, now=h.NOW)
        assert len(due) == 1 and due[0]["reason"] == "annual_due"
        # 新制度从未 completed -> never_completed。
        up2 = svc.upload_policy("p2.txt", h.make_txt([h.POLICY_TEXT + "（二）"]))
        due2 = events.annual_review_due(db, now=h.NOW)
        assert {d["policy_document_id"] for d in due2} == {up["policy_document_id"], up2["policy_document_id"]}
        assert any(d["reason"] == "never_completed" for d in due2)
        before_calls = db.fetchone("SELECT COUNT(*) AS n FROM llm_call_log")["n"]
        created = svc.create_annual_reviews()
        assert created["due_count"] == 2 and len(created["created"]) == 2
        # 默认只建 pending，不自动跑 LLM/不注册调度。
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_call_log")["n"] == before_calls
        for entry in created["created"]:
            review = db.fetchone("SELECT status FROM compliance_review WHERE id=?", (entry["review_id"],))
            assert review["status"] == "pending"
            assert (
                db.fetchone("SELECT trigger_type FROM compliance_review WHERE id=?", (entry["review_id"],))[
                    "trigger_type"
                ]
                == "annual"
            )
    finally:
        db.close()
