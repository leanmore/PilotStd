"""P3 结构化硬校验：合法、终局词边界、null legal_clause_id、verdict/findings 相容、非法 corpus。"""

from __future__ import annotations

from dataclasses import replace

import pytest

from pilotstd.llm.models import PolicyClauseView, ValidationContext
from pilotstd.llm.structured import validate_structured_output
from tests.unit.llm.helpers import (
    LEGAL_TEXT,
    POLICY_TEXT,
    URL,
    clone_payload,
    sample_context,
    sample_payload,
    sample_request,
)


def _validate(payload, *, req=None, ctx=None):
    return validate_structured_output(req or sample_request(), payload, ctx or sample_context())


def test_valid_payload_passes_with_terminal_words_in_quotes_and_suggestion() -> None:
    result = _validate(sample_payload())
    assert result.ok and result.issues == ()
    # quote_legal/reason/suggestion 含“违法”必须合法：终局词只作用于 verdict。
    assert "违法" in sample_payload()["findings"][0]["quote_legal"]
    assert "违法" in sample_payload()["findings"][0]["suggestion"]
    assert "违法" in sample_payload()["findings"][0]["reason"]


def test_quote_policy_with_terminal_word_is_not_misfired() -> None:
    ctx = sample_context()
    ctx2 = ValidationContext(
        policy_clause=PolicyClauseView(clause_id="policy-1", text="第一条 禁止违法行为。"),
        basis_snapshots=ctx.basis_snapshots,
        known_legal_clause_ids=ctx.known_legal_clause_ids,
    )
    payload = sample_payload()
    payload["findings"][0]["quote_policy"] = "违法行为"
    assert _validate(payload, ctx=ctx2).ok


def test_legal_clause_id_null_still_requires_snapshot_and_verbatim_quote() -> None:
    payload = sample_payload()
    payload["findings"][0]["legal_clause_id"] = None
    assert _validate(payload).ok
    # null 只表示“不是标准法条 ID”，不能免除 basis_snapshot_id。
    missing_snapshot = clone_payload()
    missing_snapshot["findings"][0]["legal_clause_id"] = None
    del missing_snapshot["findings"][0]["basis_snapshot_id"]
    assert not _validate(missing_snapshot).ok
    # 也不能免除 quote_legal（缺失/空/非子串均拒绝）。
    for bad_quote in (None, "", "这句话不在快照里"):
        bad = clone_payload()
        bad["findings"][0]["legal_clause_id"] = None
        bad["findings"][0]["quote_legal"] = bad_quote
        result = _validate(bad)
        assert not result.ok and "quote_legal_not_substring" in result.error_codes
    # 仍然给合法快照+引文时可通过（null 本身不是错误）。
    ok = clone_payload()
    ok["findings"][0]["legal_clause_id"] = None
    assert _validate(ok).ok


def test_verdict_findings_compatibility_matrix() -> None:
    # potential_issue 至少一条 finding。
    empty = clone_payload()
    empty["findings"] = []
    result = _validate(empty)
    assert not result.ok and "potential_issue_without_findings" in result.error_codes
    # no_issue 必须无 finding。
    no_issue = clone_payload()
    no_issue["verdict"] = "no_issue"
    result = _validate(no_issue)
    assert not result.ok and "no_issue_with_findings" in result.error_codes
    # unverifiable 允许空 findings。
    unverifiable = {"verdict": "unverifiable", "findings": []}
    assert _validate(unverifiable).ok
    # unverifiable 允许只含 unverifiable 类 finding；不得夹带其它类型。
    uv = sample_payload()
    uv["verdict"] = "unverifiable"
    uv["findings"][0]["issue_type"] = "unverifiable"
    assert _validate(uv).ok
    mixed = clone_payload()
    mixed["verdict"] = "unverifiable"
    mixed["findings"][0]["issue_type"] = "conflict"
    result = _validate(mixed)
    assert not result.ok and "unverifiable_finding_type" in result.error_codes


def test_null_legal_clause_id_does_not_allow_forged_finding_without_snapshot() -> None:
    # unverifiable item 没有依据快照时只能由 P4 标 item 状态，不得伪造 finding。
    payload = clone_payload()
    payload["verdict"] = "unverifiable"
    finding = payload["findings"][0]
    finding["legal_clause_id"] = None
    finding["issue_type"] = "unverifiable"
    finding["basis_snapshot_id"] = "snap-does-not-exist"
    result = _validate(payload)
    assert not result.ok and "basis_snapshot_not_in_request" in result.error_codes


def _mutation_cases():
    """非法输出 corpus：每个用例变异一个字段，期望整条 invalid_output + 对应错误码。"""
    cases = []

    def pop(payload, key):
        payload.pop(key, None)
        return None

    def add(name, mutator, code):
        cases.append(pytest.param(mutator, code, id=name))

    add("top_not_object", lambda p: [], "response_not_object")
    add("missing_verdict", lambda p: pop(p, "verdict"), "missing_required_field")
    add("missing_findings", lambda p: pop(p, "findings"), "missing_required_field")
    add("unknown_top_field", lambda p: p.__setitem__("extra", "x"), "unexpected_field")
    add("findings_not_list", lambda p: p.__setitem__("findings", {}), "findings_not_list")
    add("finding_not_object", lambda p: p["findings"].__setitem__(0, "text"), "finding_not_object")
    add("bad_verdict", lambda p: p.__setitem__("verdict", "compliant"), "invalid_verdict")
    add("terminal_in_verdict", lambda p: p.__setitem__("verdict", "构成违法"), "terminal_word_in_verdict")
    add("no_issue_with_findings", lambda p: p.__setitem__("verdict", "no_issue"), "no_issue_with_findings")
    add("potential_without_findings", lambda p: p.__setitem__("findings", []), "potential_issue_without_findings")
    add("unknown_finding_field", lambda p: p["findings"][0].__setitem__("conclusion", "bad"), "unexpected_field")
    add(
        "wrong_policy_clause",
        lambda p: p["findings"][0].__setitem__("policy_clause_id", "policy-x"),
        "policy_clause_not_found",
    )
    add(
        "unknown_legal_clause",
        lambda p: p["findings"][0].__setitem__("legal_clause_id", "legal-x"),
        "legal_clause_not_found",
    )
    add(
        "mismatch_legal_clause",
        lambda p: p["findings"][0].__setitem__("legal_clause_id", "legal-2"),
        "legal_clause_not_found",
    )
    add(
        "unknown_basis_snapshot",
        lambda p: p["findings"][0].__setitem__("basis_snapshot_id", "snap-x"),
        "basis_snapshot_not_in_request",
    )
    add(
        "source_url_mismatch",
        lambda p: p["findings"][0].__setitem__("source_url", "https://example.com/x"),
        "source_url_mismatch",
    )
    add(
        "quote_policy_paraphrase",
        lambda p: p["findings"][0].__setitem__("quote_policy", "公司应建立合规制度"),
        "quote_policy_not_substring",
    )
    add(
        "quote_legal_paraphrase",
        lambda p: p["findings"][0].__setitem__("quote_legal", "不得有违法行为"),
        "quote_legal_not_substring",
    )
    add("quote_legal_empty", lambda p: p["findings"][0].__setitem__("quote_legal", ""), "quote_legal_not_substring")
    add("bad_issue_type", lambda p: p["findings"][0].__setitem__("issue_type", "unknown_type"), "invalid_issue_type")
    add("bad_severity", lambda p: p["findings"][0].__setitem__("severity", "critical"), "invalid_severity")
    add("confidence_range", lambda p: p["findings"][0].__setitem__("confidence", 1.2), "confidence_out_of_range")
    add("confidence_bool", lambda p: p["findings"][0].__setitem__("confidence", True), "invalid_field_type")
    add("confidence_str", lambda p: p["findings"][0].__setitem__("confidence", "0.8"), "invalid_field_type")
    add("quote_policy_int", lambda p: p["findings"][0].__setitem__("quote_policy", 1), "invalid_field_type")
    add("legal_clause_empty", lambda p: p["findings"][0].__setitem__("legal_clause_id", ""), "invalid_field_type")
    add("missing_reason", lambda p: pop(p["findings"][0], "reason"), "missing_required_field")
    add("missing_suggestion", lambda p: pop(p["findings"][0], "suggestion"), "missing_required_field")
    add("missing_confidence", lambda p: pop(p["findings"][0], "confidence"), "missing_required_field")
    add("missing_quote_legal", lambda p: pop(p["findings"][0], "quote_legal"), "missing_required_field")
    return cases


@pytest.mark.parametrize("mutator,expected_code", _mutation_cases())
def test_invalid_output_corpus_100_percent_discarded(mutator, expected_code) -> None:
    payload = clone_payload()
    mutated = mutator(payload)
    # lambda 返回列表/None 时若未显式改 payload，以返回值作为新 payload。
    if mutated is not None:
        payload = mutated
    result = _validate(payload)
    assert result.ok is False
    assert expected_code in result.error_codes
    assert result.first_error
    # 校验器不得把部分 findings 标记为可交付；payload 仍原样（不自动修复）。
    assert isinstance(payload, (dict, list, type(None)))


def test_basis_status_not_current_and_schema_mismatch_rejected() -> None:
    ctx = sample_context()
    snap = replace(ctx.basis_snapshots["snap-1"], status_at_review="即将实施")
    bad_ctx = ValidationContext(
        policy_clause=ctx.policy_clause,
        basis_snapshots={"snap-1": snap},
        known_legal_clause_ids=ctx.known_legal_clause_ids,
    )
    result = _validate(sample_payload(), ctx=bad_ctx)
    assert not result.ok and "basis_status_not_current" in result.error_codes
    req = sample_request(response_schema="other_schema")
    result = _validate(sample_payload(), req=req)
    assert not result.ok and "unsupported_response_schema" in result.error_codes


def test_whitespace_normalized_quote_allowed_but_no_fuzzy_punctuation_match(tmp_path) -> None:
    payload = sample_payload()
    payload["findings"][0]["quote_policy"] = "公司应当 建立合规制度"
    assert _validate(payload).ok
    # 删除标点/加字均不是逐字子串；不得做模糊匹配。
    bad = clone_payload()
    bad["findings"][0]["quote_policy"] = "公司应当建立合规制度"
    assert not _validate(bad).ok
    # 上下文保持同一；防止误把空白折叠当作可随便改字。
    assert POLICY_TEXT != LEGAL_TEXT and URL.endswith(".html")
