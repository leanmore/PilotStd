"""P4 依据检索/闸门/快照：非现行等 0 放行、标准 adoption、在线只写 P4 快照、内容寻址。"""

from __future__ import annotations

import pytest

from pilotstd.compliance import repository as repo
from pilotstd.compliance.basis import BasisRetriever
from pilotstd.compliance.errors import ComplianceError
from pilotstd.compliance.models import BasisCandidate
from pilotstd.compliance.scope import normalize_scope, scope_hash, scope_match
from pilotstd.compliance.snapshot import freeze_basis
from tests.unit.compliance import helpers as h


class _FakeProvider:
    def __init__(self, candidates: list[BasisCandidate]):
        self._candidates = candidates
        self.calls = 0

    def candidates(self, policy_text, scope, now):
        self.calls += 1
        return list(self._candidates)


def _standard_candidate(number: str = "GB/T 9999-2026") -> BasisCandidate:
    return BasisCandidate(
        basis_kind="standard",
        source_site="standard_basis",
        source_id=number,
        standard_number=number,
        text="标准条款：组织应建立并保持生产许可管理制度。",
        source_url="https://openstd.samr.gov.cn/bzgk/gb/newGbInfo?hcno=demo",
        status_at_review="现行",
        evidence_level="L2",
    )


def _online_candidate(*, status: str = "现行") -> BasisCandidate:
    return BasisCandidate(
        basis_kind="online",
        source_site="flk_live",
        source_id="live-doc-1",
        legal_document_id=None,
        legal_clause_id=None,
        clause_no="第一条",
        text="在线现查：禁止未取得许可从事生产活动。",
        source_url="https://www.samr.gov.cn/live/demo.html",
        status_at_review=status,
        evidence_level="L2",
    )


def _make_pending_review(db, tmp_path):
    svc = h.make_service(db, tmp_path)
    up = svc.upload_policy("p.txt", h.make_txt([h.POLICY_TEXT]))
    rid = svc.start_review(up["policy_document_id"], {"industry": ["manufacturing"]}, run=False)
    items = repo.list_items(db, rid)
    return svc, rid, items[0], repo.get_policy(db, up["policy_document_id"])


def test_legal_candidate_allowed_and_snapshot_frozen_content_addressed(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        seeded = h.seed_legal_basis(db)
        svc, rid, item, _policy = _make_pending_review(db, tmp_path)
        retriever = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW)
        candidates = retriever.retrieve(h.POLICY_TEXT)
        assert len(candidates) == 1
        cand = candidates[0]
        assert cand.basis_kind == "legal" and cand.legal_clause_id == seeded["clause_id"]
        assert cand.status_at_review == "现行" and cand.adopted_witness == "detail"
        snapshots = freeze_basis(
            db,
            review_id=rid,
            item_id=int(item["id"]),
            policy_clause_id=int(item["policy_clause_id"]),
            candidates=candidates,
            now=h.NOW,
        )
        assert len(snapshots) == 1
        snap = snapshots[0]
        assert snap["source_url"] == h.SOURCE_URL and snap["frozen_at"] == h.NOW
        assert snap["coverage_annotation"] is None and snap["partial_coverage"] == 0
        text_row = db.fetchone("SELECT * FROM compliance_basis_text WHERE text_hash=?", (snap["text_hash"],))
        assert text_row["text"] == snap["basis_text"]
        # 重复冻结同一内容不产生第二份 basis_text/第二行 snapshot。
        again = freeze_basis(
            db,
            review_id=rid,
            item_id=int(item["id"]),
            policy_clause_id=int(item["policy_clause_id"]),
            candidates=candidates,
            now=h.NOW,
        )
        assert len(again) == 1 and db.fetchone("SELECT COUNT(*) AS n FROM compliance_basis_text")["n"] == 1
        # 内容寻址表不可被同 hash 不同文本覆盖。
        with pytest.raises(ComplianceError) as excinfo:
            repo.insert_basis_text(db, text_hash=snap["text_hash"], text="篡改正文", now=h.NOW)
        assert excinfo.value.code == "basis_text_hash_conflict"
        assert (
            db.fetchone("SELECT text FROM compliance_basis_text WHERE text_hash=?", (snap["text_hash"],))["text"]
            != "篡改正文"
        )
    finally:
        db.close()


def test_gate_rejects_noncurrent_expired_stale_no_l2_scope(tmp_path) -> None:
    scenarios = [
        ("noncurrent", dict(status="废止"), "status_not_current"),
        (
            "expired",
            dict(detail_until="2026-12-22T00:00:00+08:00", list_until="2026-12-22T00:00:00+08:00"),
            "stale_witness",
        ),
        ("stale_generation", dict(generation=0), "stale_witness"),
        ("no_l2", dict(evidence_level="L1"), "no_l2_positive_evidence"),
        ("scope_mismatch", dict(tags=["finance"]), "scope_not_matched"),
    ]
    for name, kwargs, expected_reason in scenarios:
        case_dir = tmp_path / name
        db = h.fresh_db(case_dir)
        try:
            h.seed_legal_basis(db, **kwargs)
            if name == "stale_generation":
                h.bump_source_generation(db)
            retriever = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW)
            assert retriever.retrieve(h.POLICY_TEXT) == [], name
            assert expected_reason in retriever.denial_reasons, name
        finally:
            db.close()


def test_partial_coverage_annotation_flags_candidate_and_snapshot(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_legal_basis(db, coverage_annotation="partial_coverage_degraded_rotation")
        _svc, rid, item, _policy = _make_pending_review(db, tmp_path)
        candidates = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW).retrieve(h.POLICY_TEXT)
        assert candidates and candidates[0].partial_coverage is True
        snapshots = freeze_basis(
            db,
            review_id=rid,
            item_id=int(item["id"]),
            policy_clause_id=int(item["policy_clause_id"]),
            candidates=candidates,
            now=h.NOW,
        )
        assert snapshots[0]["partial_coverage"] == 1
        assert snapshots[0]["coverage_annotation"] == "partial_coverage_degraded_rotation"
    finally:
        db.close()


def test_standard_provider_gate_and_no_auto_use_without_adoption(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        h.seed_standard_basis(db, "GB/T 9999-2026")
        provider = _FakeProvider([_standard_candidate()])
        scope = normalize_scope(
            {
                "industry": ["manufacturing"],
                "standard_adoptions": [
                    {
                        "standard_number": "GB/T 9999-2026",
                        "adoption_basis": "enterprise_document",
                        "adoption_evidence": "制度正文第2条明确采用",
                    }
                ],
            }
        )
        retriever = BasisRetriever(db, scope=scope, now=h.NOW, standard_provider=provider)
        candidates = retriever.retrieve(h.POLICY_TEXT)
        assert len(candidates) == 1
        cand = candidates[0]
        assert cand.basis_kind == "standard" and cand.legal_clause_id is None
        assert cand.source_site == "standard_basis" and cand.adopted_witness == "standard"
        # 没有 adoption 证据：推荐性标准不得放行。
        retriever2 = BasisRetriever(
            db,
            scope={"industry": ["manufacturing"]},
            now=h.NOW,
            standard_provider=_FakeProvider([_standard_candidate()]),
        )
        assert retriever2.retrieve(h.POLICY_TEXT) == []
        assert retriever2.denial_reasons
        # 本地已有法规依据时标准 provider 不被调用（不扩大范围/不自动启用）。
        h.seed_legal_basis(db)
        p2 = _FakeProvider([_standard_candidate()])
        r3 = BasisRetriever(db, scope=scope, now=h.NOW, standard_provider=p2)
        assert r3.retrieve(h.POLICY_TEXT)[0].basis_kind == "legal" and p2.calls == 0
    finally:
        db.close()


def test_online_provider_only_when_local_empty_and_writes_only_p4_snapshot(tmp_path) -> None:
    db = h.fresh_db(tmp_path)
    try:
        _svc, rid, item, _policy = _make_pending_review(db, tmp_path)
        provider = _FakeProvider([_online_candidate()])
        retriever = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW, online_provider=provider)
        candidates = retriever.retrieve(h.POLICY_TEXT)
        assert len(candidates) == 1 and candidates[0].basis_kind == "online"
        assert candidates[0].adopted_witness == "live" and candidates[0].live_checked_at == h.NOW
        snapshots = freeze_basis(
            db,
            review_id=rid,
            item_id=int(item["id"]),
            policy_clause_id=int(item["policy_clause_id"]),
            candidates=candidates,
            now=h.NOW,
        )
        assert snapshots[0]["basis_kind"] == "online" and snapshots[0]["live_checked_at"] == h.NOW
        # 现查不回写抓取层：没有 legal_document/validity/witness 新增。
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_document")["n"] == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM legal_validity")["n"] == 0
        # 在线候选非现行必须拒绝，不能凭“现查”放宽。
        p_bad = _FakeProvider([_online_candidate(status="废止")])
        r_bad = BasisRetriever(db, scope={"industry": ["manufacturing"]}, now=h.NOW, online_provider=p_bad)
        assert r_bad.retrieve(h.POLICY_TEXT) == []
    finally:
        db.close()


def test_scope_normalization_and_match(tmp_path) -> None:
    scope = normalize_scope({"industry": [" manufacturing ", "manufacturing"], "region": ["CN"]})
    assert scope["industry"] == ["manufacturing"] and scope_hash(scope) == scope_hash(scope)
    assert scope_match({"applicability_tags_json": '["manufacturing"]', "jurisdiction": "CN"}, scope) is True
    assert scope_match({"applicability_tags_json": "[]", "jurisdiction": "CN"}, scope) is True
    assert scope_match({"applicability_tags_json": '["finance"]', "jurisdiction": "US"}, scope) is False
    assert scope_match({"applicability_tags_json": '["manufacturing"]', "jurisdiction": "CN"}, {}) is False
    with pytest.raises(ComplianceError):
        normalize_scope({"industry": "not-a-list"})
    with pytest.raises(ComplianceError):
        normalize_scope({"standard_adoptions": [{"standard_number": "GB/T 1", "adoption_basis": "contract"}]})
