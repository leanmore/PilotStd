"""报告聚合与完成闸门：只报告事实/统计，不输出终局法律结论。"""

from __future__ import annotations

import json
from typing import Any

from . import repository as repo
from .constants import (
    ITEM_FAILED,
    ITEM_INVALID_OUTPUT,
    ITEM_PENDING,
    ITEM_STATES,
    REVIEW_COMPLETED,
    REVIEW_INCOMPLETE,
    TERMINAL_ITEM_STATES,
)
from .errors import ComplianceError


def _counts(items: list[dict[str, Any]]) -> dict[str, Any]:
    """覆盖统计：六态各计数 + 终态/未完成合计；必须与总条款数对得上。"""
    counts = {state: 0 for state in ITEM_STATES}
    for item in items:
        state = str(item["state"] or "")
        # 未知状态不计入任何已知桶，但 total 仍包含它以防假完整。
        if state in counts:
            counts[state] += 1
    total = len(items)
    terminal = sum(counts[s] for s in TERMINAL_ITEM_STATES)
    return {
        "total_items": total,
        **counts,
        "terminal": terminal,
        "incomplete": total - terminal,
        "obligations": {"enabled": False, "status": "grey_not_verified", "counted_in_coverage": False},
    }


def completeness(db: Any, review_id: int) -> tuple[bool, list[str], dict[str, Any], list[dict[str, Any]]]:
    """完成闸门：解析成功+>=1条款+每条款恰一item+全部终态；返回(bool, reasons, coverage, items)。"""
    review = repo.get_review(db, review_id)
    # 不存在的 review 不能当作完整报告。
    if review is None:
        raise ComplianceError("review_not_found", status_code=404)
    policy = repo.get_policy(db, int(review["policy_document_id"]))
    clauses = repo.list_policy_clauses(db, int(review["policy_document_id"])) if policy is not None else []
    items = repo.list_items(db, review_id)
    coverage = _counts(items)
    reasons: list[str] = []
    # 解析失败/未验证/零条款绝对不能 completed（即使 item 列表为空）。
    if policy is None or str(policy["parse_status"]) != "parsed":
        reasons.append("policy_not_parsed")
    if not clauses:
        reasons.append("no_policy_clauses")
    if int(policy["clause_count"] or 0) != len(clauses) if policy is not None else True:
        reasons.append("policy_clause_count_mismatch")
    if len(items) != len(clauses) or len(items) == 0:
        reasons.append("item_coverage_mismatch")
    clause_ids = {int(c["id"]) for c in clauses}
    item_clause_ids = [int(i["policy_clause_id"]) for i in items]
    # 缺 item / 多 item / 重复 clause 均视为未覆盖，不用“0 条未完成”掩盖。
    if set(item_clause_ids) != clause_ids or len(item_clause_ids) != len(set(item_clause_ids)):
        reasons.append("item_clause_set_mismatch")
    for state in (ITEM_PENDING, ITEM_INVALID_OUTPUT, ITEM_FAILED):
        if coverage[state]:
            reasons.append(f"{state}_items")
    for item in items:
        if str(item["state"]) not in TERMINAL_ITEM_STATES:
            if f"{item['state']}_items" not in reasons:
                reasons.append(f"nonterminal_{item['state']}")
    return (not reasons), reasons, coverage, items


def refresh_review_status(db: Any, review_id: int, *, now: str) -> dict[str, Any]:
    """按当前 item 事实重算 review 状态/覆盖；完成需过全部闸门，否则 incomplete。"""
    complete, reasons, coverage, _items = completeness(db, review_id)
    review = repo.get_review(db, review_id)
    # 调用方必须传入已存在 review；缺失直接 404 语义。
    if review is None:
        raise ComplianceError("review_not_found", status_code=404)
    status = REVIEW_COMPLETED if complete else REVIEW_INCOMPLETE
    fields: dict[str, Any] = {
        "status": status,
        "coverage_json": json.dumps({**coverage, "incomplete_reasons": reasons}, ensure_ascii=False, sort_keys=True),
        "updated_at": now,
    }
    # 只有闸门通过才写 completed_at；既有 completed 不允许被一次不完整刷新覆盖成“已完成”。
    if complete and not str(review["completed_at"] or ""):
        fields["completed_at"] = now
    # 非完整时清空 completed_at，防止历史脏值把 incomplete 伪装成完成。
    if not complete:
        fields["completed_at"] = ""
    if str(review["status"] or "") == "pending" or str(review["status"] or "") == "running":
        fields["status"] = status
    repo.update_review(db, review_id, **fields)
    return {"status": status, "complete": complete, "reasons": reasons, "coverage": coverage}


def _safe_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """报告依据块：冻结原文/URL/状态/见证/coverage；不含内部存储路径。"""
    try:
        metadata = json.loads(str(snapshot.get("metadata_json") or "{}"))
    # metadata 损坏按空处理，避免报告读取炸掉/伪造来源。
    except (TypeError, ValueError):
        metadata = {}
    return {
        "snapshot_id": int(snapshot["id"]),
        "policy_clause_id": int(snapshot["policy_clause_id"]),
        "basis_kind": str(snapshot["basis_kind"]),
        "source_site": str(snapshot["source_site"]),
        "source_id": str(snapshot["source_id"]),
        "legal_clause_id": snapshot["legal_clause_id"],
        "clause_no": str(snapshot["clause_no"] or ""),
        "standard_number": str(snapshot["standard_number"] or ""),
        "text_hash": str(snapshot["text_hash"]),
        "text": str(snapshot["basis_text"]),
        "source_url": str(snapshot["source_url"]),
        "status_at_review": str(snapshot["status_at_review"]),
        "evidence_level": str(snapshot["evidence_level"]),
        "adopted_witness": str(snapshot["adopted_witness"]),
        "usable_until_at_review": str(snapshot["usable_until_at_review"]),
        "based_on_generation_at_review": int(snapshot["based_on_generation_at_review"] or 0),
        "coverage_annotation": snapshot["coverage_annotation"],
        "partial_coverage": bool(snapshot["partial_coverage"]),
        "live_checked_at": str(snapshot["live_checked_at"] or ""),
        "status_checked_at": str(snapshot["status_checked_at"] or ""),
        "text_obtained_at": str(snapshot["text_obtained_at"] or ""),
        "frozen_at": str(snapshot["frozen_at"] or ""),
        "metadata": metadata if isinstance(metadata, dict) else {},
    }


def _safe_finding(finding: dict[str, Any], snapshot: dict[str, Any] | None) -> dict[str, Any]:
    """报告 finding：初始/当前复核状态、引文、置信度原始+有效值、关联日志。"""
    return {
        "finding_id": int(finding["id"]),
        "review_item_id": int(finding["review_item_id"]),
        "policy_clause_id": int(finding["policy_clause_id"]),
        "legal_clause_id": finding["legal_clause_id"],
        "basis_snapshot_id": int(finding["basis_snapshot_id"]),
        "basis_snapshot": snapshot,
        "issue_type": str(finding["issue_type"]),
        "severity": str(finding["severity"]),
        "quote_policy": str(finding["quote_policy"]),
        "quote_legal": str(finding["quote_legal"]),
        "source_url": str(finding["source_url"]),
        "reason": str(finding["reason"]),
        "suggestion": str(finding["suggestion"]),
        "confidence_raw": float(finding["confidence_raw"]),
        "confidence_penalty": int(finding["confidence_penalty"] or 0),
        "confidence_effective": float(finding["confidence_effective"]),
        "partial_coverage": bool(finding["partial_coverage"]),
        "review_status": str(finding["review_status"]),
        "reviewer": str(finding["reviewer"] or ""),
        "review_note": str(finding["review_note"] or ""),
        "reviewed_at": str(finding["reviewed_at"] or ""),
        "llm_call_log_id": finding["llm_call_log_id"],
    }


def _safe_llm_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """报告只列 P3 日志短元数据；绝不带 prompt/变量/响应体/密钥。"""
    return [
        {
            "id": int(c["id"]),
            "review_item_id": c["review_item_id"],
            "attempt": int(c["attempt"] or 0),
            "provider": str(c["provider"] or ""),
            "model": str(c["model"] or ""),
            "status": str(c["status"] or ""),
            "error_code": str(c["error_code"] or ""),
            "input_tokens": int(c["input_tokens"] or 0),
            "output_tokens": int(c["output_tokens"] or 0),
            "usage_source": str(c["usage_source"] or ""),
            "cached": bool(c["cached"]),
            "latency_ms": int(c["latency_ms"] or 0),
            "created_at": str(c["created_at"] or ""),
        }
        for c in calls
    ]


def _build_items(
    db: Any, items: list[dict[str, Any]], findings: list[dict[str, Any]], calls: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按 item 组装制度条款/依据/复核/日志摘要；finding 只关联本 item 快照。"""
    findings_by_item: dict[int, list[dict[str, Any]]] = {}
    snaps_by_item: dict[int, list[dict[str, Any]]] = {}
    for item in items:
        item_id = int(item["id"])
        raw_snaps = repo.list_item_snapshots(db, item_id)
        snaps_by_item[item_id] = raw_snaps
        item_findings: list[dict[str, Any]] = []
        for finding in findings:
            # 只组装属于本 item 的 finding，避免跨 item 错挂快照/重复计数。
            if int(finding["review_item_id"]) != item_id:
                continue
            snap = next((s for s in raw_snaps if int(s["id"]) == int(finding["basis_snapshot_id"])), None)
            item_findings.append(_safe_finding(finding, _safe_snapshot(snap) if snap is not None else None))
        findings_by_item[item_id] = item_findings
    report_items: list[dict[str, Any]] = []
    for item in items:
        item_id = int(item["id"])
        report_items.append(
            {
                "item_id": item_id,
                "policy_clause_id": int(item["policy_clause_id"]),
                "clause_no": str(item["clause_no"] or ""),
                "path": str(item["path"] or ""),
                "policy_text": str(item["clause_text"] or ""),
                "state": str(item["state"]),
                "verdict": str(item["verdict"] or ""),
                "error_code": str(item["error_code"] or ""),
                "attempt_count": int(item["attempt_count"] or 0),
                "terminal_at": str(item["terminal_at"] or ""),
                "llm_calls": [c for c in calls if c["review_item_id"] == item_id],
                "basis": [_safe_snapshot(s) for s in snaps_by_item.get(item_id, [])],
                "findings": findings_by_item.get(item_id, []),
            }
        )
    flat = [f for item in report_items for f in item["findings"]]
    return report_items, flat


def _policy_block(policy: Any) -> dict[str, Any] | None:
    """制度摘要：只输出展示/复现字段，不含 stored_path/meta。"""
    return (
        None
        if policy is None
        else {
            "id": int(policy["id"]),
            "title": str(policy["title"] or ""),
            "original_filename": str(policy["original_filename"] or ""),
            "file_ext": str(policy["file_ext"] or ""),
            "file_sha256": str(policy["file_sha256"] or ""),
            "size_bytes": int(policy["size_bytes"] or 0),
            "parse_status": str(policy["parse_status"] or ""),
            "parse_error": str(policy["parse_error"] or ""),
            "clause_count": int(policy["clause_count"] or 0),
            "doc_no": str(policy["doc_no"] or ""),
            "issuer": str(policy["issuer"] or ""),
            "effective_date": str(policy["effective_date"] or ""),
        }
    )


def _review_block(review: Any, *, complete: bool, reasons: list[str]) -> dict[str, Any]:
    """review 块：completed 仅在事实完整且存储 completed 时成立；过期标记独立。"""
    stored = str(review["status"] or "")
    effective = (
        REVIEW_COMPLETED
        if (complete and stored == REVIEW_COMPLETED)
        else (REVIEW_INCOMPLETE if stored == REVIEW_COMPLETED and not complete else stored)
    )
    return {
        "id": int(review["id"]),
        "status": effective,
        "stored_status": stored,
        "completed": effective == REVIEW_COMPLETED,
        "complete": complete,
        "incomplete_reasons": reasons,
        "trigger_type": str(review["trigger_type"] or ""),
        "supersedes_review_id": review["supersedes_review_id"],
        "scope": json.loads(str(review["scope_json"] or "{}")),
        "scope_hash": str(review["scope_hash"] or ""),
        "prompt_set_version": str(review["prompt_set_version"] or ""),
        "model_config": json.loads(str(review["model_config_json"] or "{}")),
        "basis_snapshot_hash": str(review["basis_snapshot_hash"] or ""),
        "basis_outdated_at": str(review["basis_outdated_at"] or ""),
        "basis_outdated_reason": str(review["basis_outdated_reason"] or ""),
        "needs_rereview": bool(review["needs_rereview"]),
        "created_at": str(review["created_at"] or ""),
        "started_at": str(review["started_at"] or ""),
        "completed_at": str(review["completed_at"] or ""),
        "updated_at": str(review["updated_at"] or ""),
    }


def build_report(db: Any, review_id: int, *, gold_set: dict[str, Any] | None = None) -> dict[str, Any]:
    """构建完整报告；质量无金集一律 unverified；不输出合规/违法终局结论。"""
    review = repo.get_review(db, review_id)
    # 报告查询必须显式 404，不把缺失 review 当空报告。
    if review is None:
        raise ComplianceError("review_not_found", status_code=404)
    policy = repo.get_policy(db, int(review["policy_document_id"]))
    complete, reasons, coverage, items = completeness(db, review_id)
    findings = repo.list_findings(db, review_id)
    calls = _safe_llm_calls(repo.list_llm_calls(db, review_id))
    report_items, flat_findings = _build_items(db, items, findings, calls)
    review_counts = {
        s: sum(1 for f in flat_findings if f["review_status"] == s)
        for s in ("pending", "confirmed", "rejected", "fixed")
    }
    quality = {
        "gold_set_status": "missing" if gold_set is None else "provided",
        "recall": "unverified",
        "precision": "unverified",
        "false_positive_rate": "unverified",
        "note": "No user gold set; recall/false-positive not verified. Not a regulatory benchmark.",
    }
    return {
        "review": _review_block(review, complete=complete, reasons=reasons),
        "policy": _policy_block(policy),
        "coverage": {**coverage, "findings": len(flat_findings), "finding_review_status": review_counts},
        "items": report_items,
        "findings": flat_findings,
        "llm_calls": calls,
        "quality": quality,
        "disclaimer": "Assistive output only; findings are pending human review and not a final legal conclusion.",
    }
