"""P3 集成适配：从真实 DB+冻结快照构建 ValidationContext / LlmRequest，并做 P4 二次核对。"""

from __future__ import annotations

import json
from typing import Any

from pilotstd.core.status import Status
from pilotstd.legal.normalization import normalize_quote_text
from pilotstd.llm.models import (
    BasisSnapshotView,
    LlmRequest,
    PolicyClauseView,
    ValidationContext,
)

from .constants import CONFIDENCE_PENALTY_PER_LEVEL, MVP_ISSUE_TYPES, SEVERITIES
from .errors import ComplianceError
from .snapshot import snapshot_set_hash

PROMPT_KEY = "review_basis"
PROMPT_VERSION = "v2"
RESPONSE_SCHEMA = "review_finding_v1"


def _snapshot_legal_id(snapshot: dict[str, Any]) -> str | None:
    """P3 snapshot legal_clause_id 用字符串；null/空保持 None（标准依据可为 null）。"""
    value = snapshot["legal_clause_id"]
    return str(value) if value is not None and str(value) != "" else None


def build_context(policy_clause: dict[str, Any], snapshots: list[dict[str, Any]]) -> tuple[ValidationContext, str]:
    """只从本次 DB 行快照构建 P3 上下文；known IDs 仅限本次快照。"""
    views: dict[str, BasisSnapshotView] = {}
    known: set[str] = set()
    for snapshot in snapshots:
        sid = str(snapshot["id"])
        legal_id = _snapshot_legal_id(snapshot)
        views[sid] = BasisSnapshotView(
            snapshot_id=sid,
            legal_clause_id=legal_id,
            text=str(snapshot["basis_text"]),
            source_url=str(snapshot["source_url"]),
            status_at_review=str(snapshot["status_at_review"]),
        )
        if legal_id is not None:
            known.add(legal_id)
    context = ValidationContext(
        policy_clause=PolicyClauseView(clause_id=str(policy_clause["id"]), text=str(policy_clause["text"])),
        basis_snapshots=views,
        known_legal_clause_ids=frozenset(known),
    )
    return context, snapshot_set_hash(snapshots)


def build_request(
    review: dict[str, Any],
    item: dict[str, Any],
    policy_clause: dict[str, Any],
    snapshots: list[dict[str, Any]],
) -> LlmRequest:
    """构造 P3 请求；variables 只含本条款 + 冻结快照，不含 scope/路径/密钥。"""
    basis_for_prompt = [
        {
            "snapshot_id": str(s["id"]),
            "legal_clause_id": _snapshot_legal_id(s),
            "clause_no": str(s["clause_no"] or ""),
            "text": str(s["basis_text"]),
            "source_url": str(s["source_url"]),
            "status_at_review": str(s["status_at_review"]),
        }
        for s in snapshots
    ]
    variables = {
        # v2 修复：模型必须拿到真实 policy_clause_id 才能带回 finding；v1 仅给文本导致真实模型编造 ID 被硬校验拒绝。
        "policy_clause_id": str(policy_clause["id"]),
        "policy_clause": str(policy_clause["text"]),
        "basis_snapshots": json.dumps(basis_for_prompt, ensure_ascii=False, sort_keys=True),
    }
    return LlmRequest(
        prompt_key=PROMPT_KEY,
        prompt_version=PROMPT_VERSION,
        response_schema=RESPONSE_SCHEMA,
        variables=variables,
        basis_snapshot_hash=snapshot_set_hash(snapshots),
        policy_clause_id=str(policy_clause["id"]),
        review_id=int(review["id"]),
        review_item_id=int(item["id"]),
    )


def _require_str(value: Any, code: str) -> str:
    """必要文本字段必须非空字符串；空串/非字符串整条拒绝。"""
    # 空文本不是合法字段，避免把空值当有效引用/理由。
    if not isinstance(value, str) or not value.strip():
        raise ComplianceError(code, status_code=422)
    return value


def recheck_findings(
    payload: dict[str, Any],
    *,
    review: dict[str, Any],
    item: dict[str, Any],
    policy_clause: dict[str, Any],
    snapshots: list[dict[str, Any]],
    llm_call_log_id: int | None,
    now: str,
) -> list[dict[str, Any]]:
    """P4 对 P3 已校验 payload 再逐一对照冻结快照；任一不符整条拒绝。"""
    verdict = payload.get("verdict")
    # 三种以外 verdict 不允许；P4 不自行解释/放宽。
    if verdict not in ("no_issue", "potential_issue", "unverifiable"):
        raise ComplianceError("p4_unsupported_verdict", status_code=422)
    findings = payload.get("findings")
    # findings 必须是列表；no_issue/unverifiable 容许空，potential_issue 至少一条。
    # 非列表 findings 必须拒绝，避免部分解析/误判。
    if not isinstance(findings, list):
        raise ComplianceError("p4_findings_not_list", status_code=422)
    if verdict == "no_issue" and findings:
        raise ComplianceError("p4_no_issue_with_findings", status_code=422)
    # potential_issue 零 finding 必须拒绝，避免“有问题却无证据”。
    if verdict == "potential_issue" and not findings:
        raise ComplianceError("p4_potential_without_findings", status_code=422)
    # unverifiable 只允许 unverifiable 类 finding，避免混入确定结论。
    if verdict == "unverifiable" and any(
        not isinstance(f, dict) or f.get("issue_type") != "unverifiable" for f in findings
    ):
        raise ComplianceError("p4_unverifiable_finding_type", status_code=422)
    return _recheck_all(
        findings,
        review=review,
        item=item,
        policy_clause=policy_clause,
        snapshots=snapshots,
        llm_call_log_id=llm_call_log_id,
        now=now,
    )


def _recheck_all(
    findings: list[Any],
    *,
    review: dict[str, Any],
    item: dict[str, Any],
    policy_clause: dict[str, Any],
    snapshots: list[dict[str, Any]],
    llm_call_log_id: int | None,
    now: str,
) -> list[dict[str, Any]]:
    """逐条对照冻结快照校验 finding；任一不符抛 ComplianceError，不返回部分结果。"""
    by_id = {str(s["id"]): s for s in snapshots}
    policy_text = normalize_quote_text(str(policy_clause["text"]))
    result: list[dict[str, Any]] = []
    for raw in findings:
        # 每条 finding 必须完整引用本次 item 快照集内的一个 snapshot，不得跨条款/跨 review。
        if not isinstance(raw, dict):
            raise ComplianceError("p4_finding_not_object", status_code=422)
        sid = str(raw.get("basis_snapshot_id") or "")
        snapshot = by_id.get(sid)
        # 引用不在本次快照集内的依据（或不存在）整条拒绝，避免伪造/越界引用。
        if snapshot is None:
            raise ComplianceError("p4_basis_snapshot_not_in_item", status_code=422)
        expected_legal = _snapshot_legal_id(snapshot)
        actual_legal = raw.get("legal_clause_id")
        actual_legal = str(actual_legal) if actual_legal is not None and str(actual_legal) != "" else None
        # legal_clause_id（含 null）必须与冻结快照一致；null 仍由 quote_legal 约束。
        if actual_legal != expected_legal:
            raise ComplianceError("p4_legal_clause_mismatch", status_code=422)
        issue_type = str(raw.get("issue_type") or "")
        # P4 MVP 不启用义务/程序缺口：即使 P3 枚举允许也拒绝落库/计覆盖。
        if issue_type not in MVP_ISSUE_TYPES:
            raise ComplianceError("p4_issue_type_not_enabled", status_code=422)
        severity = str(raw.get("severity") or "")
        if severity not in SEVERITIES:
            raise ComplianceError("p4_invalid_severity", status_code=422)
        policy_id = str(raw.get("policy_clause_id") or "")
        # 跨条款 finding 必须拒绝，避免张冠李戴。
        if policy_id != str(policy_clause["id"]):
            raise ComplianceError("p4_policy_clause_mismatch", status_code=422)
        quote_policy = _require_str(raw.get("quote_policy"), "p4_quote_policy_missing")
        quote_legal = _require_str(raw.get("quote_legal"), "p4_quote_legal_missing")
        # 引文只能逐字来自对应冻结文本（空白规范化后连续子串），不做模糊匹配。
        if normalize_quote_text(quote_policy) not in policy_text:
            raise ComplianceError("p4_quote_policy_not_verbatim", status_code=422)
        if normalize_quote_text(quote_legal) not in normalize_quote_text(str(snapshot["basis_text"])):
            raise ComplianceError("p4_quote_legal_not_verbatim", status_code=422)
        # URL/状态/来源必须逐项等于该冻结快照，不能借别的快照的 URL/状态。
        if str(raw.get("source_url") or "") != str(snapshot["source_url"]):
            raise ComplianceError("p4_source_url_mismatch", status_code=422)
        # 快照状态非现行必须拒绝，避免引用失效依据。
        if str(snapshot["status_at_review"]) != Status.ACTIVE.value:
            raise ComplianceError("p4_basis_not_current", status_code=422)
        confidence_raw = raw.get("confidence")
        # confidence 必须是 0..1 数字（bool 不是数字），否则不能定档。
        if isinstance(confidence_raw, bool) or not isinstance(confidence_raw, (int, float)):
            raise ComplianceError("p4_invalid_confidence", status_code=422)
        confidence_raw = float(confidence_raw)
        if confidence_raw < 0 or confidence_raw > 1:
            raise ComplianceError("p4_invalid_confidence", status_code=422)
        partial = bool(int(snapshot["partial_coverage"] or 0))
        penalty = 1 if partial else 0
        effective = round(max(0.0, confidence_raw - CONFIDENCE_PENALTY_PER_LEVEL * penalty), 4)
        result.append(
            {
                "review_id": int(review["id"]),
                "review_item_id": int(item["id"]),
                "policy_clause_id": int(policy_clause["id"]),
                "legal_clause_id": int(snapshot["legal_clause_id"]) if expected_legal is not None else None,
                "basis_snapshot_id": int(snapshot["id"]),
                "issue_type": issue_type,
                "severity": severity,
                "quote_policy": quote_policy,
                "quote_legal": quote_legal,
                "source_url": str(snapshot["source_url"]),
                "reason": _require_str(raw.get("reason"), "p4_reason_missing"),
                "suggestion": _require_str(raw.get("suggestion"), "p4_suggestion_missing"),
                "confidence_raw": confidence_raw,
                "confidence_penalty": penalty,
                "confidence_effective": effective,
                "partial_coverage": partial,
                "llm_call_log_id": llm_call_log_id,
                "created_at": now,
                "updated_at": now,
            }
        )
    return result
