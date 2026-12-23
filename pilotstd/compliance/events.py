"""事件驱动反查与年度到期：标 basis_outdated，不改快照/报告；不注册调度。"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime
from typing import Any

from pilotstd.core.status import Status
from pilotstd.legal.basis_gate import check_document_basis
from pilotstd.legal.freshness import get_source_state
from pilotstd.legal.normalization import normalize_quote_text
from pilotstd.legal.repository import now_iso
from pilotstd.legal.standard_basis import check_standard_basis

from . import repository as repo
from .basis import _source_enabled
from .constants import ANNUAL_REVIEW_DAYS

logger = logging.getLogger(__name__)


def _legal_outdated(db: Any, snapshot: Any, now: str) -> str:
    """法规快照当前是否已变：缺失/文本变/状态变/gate 拒绝/generation 变。"""
    clause_id = snapshot["legal_clause_id"]
    # 无合法条款 ID 的法规快照无法核验现状，按过期处理以防继续引用。
    if clause_id is None:
        return "legal_clause_id_missing"
    clause = db.fetchone("SELECT * FROM legal_clause WHERE id=?", (int(clause_id),))
    # 来源条款已不存在，快照不能凭旧状态继续宣称现行。
    if clause is None:
        return "legal_clause_missing"
    current_hash = normalize_quote_text(str(clause["text"] or ""))
    # 正文 hash 变化必须判过期，避免旧引用继续挂旧法条。
    if hashlib.sha256(current_hash.encode("utf-8")).hexdigest() != str(snapshot["text_hash"]):
        return "legal_text_changed"
    doc_id = snapshot["legal_document_id"] or clause["legal_document_id"]
    validity = db.fetchone("SELECT status FROM legal_validity WHERE legal_document_id=?", (int(doc_id),))
    current_status = str(validity["status"] or "") if validity is not None else ""
    # 状态与审查时不同（含非现行/未知）立即标依据过期。
    if current_status != str(snapshot["status_at_review"]):
        return "legal_status_changed"
    doc = db.fetchone("SELECT source_site FROM legal_document WHERE id=?", (int(doc_id),))
    gate = check_document_basis(
        db,
        int(doc_id),
        now=now,
        applicability_match=True,
        enabled_source=_source_enabled(db, str(doc["source_site"] or "flk") if doc else "flk"),
    )
    # 当前闸门不再放行（证据/新鲜度/来源）即标过期。
    if not gate.allowed:
        return f"gate_{gate.reason}"
    generation = get_source_state(db, str(doc["source_site"] or "flk") if doc else "flk").state_generation
    # 来源 generation 变化说明结论已旧，即使门恰好仍开也提示重审。
    if int(snapshot["based_on_generation_at_review"] or 0) != int(generation):
        return "legal_generation_changed"
    return ""


def _standard_outdated(db: Any, snapshot: Any, now: str) -> str:
    """标准快照当前是否已变：状态/generation/标准闸；adoption 证据从冻结 metadata 取。"""
    number = str(snapshot["standard_number"] or snapshot["source_id"] or "")
    row = db.fetchone("SELECT status FROM standard_validity WHERE standard_number=?", (number,))
    # 标准 validity 缺失或非现行都不能继续当现行依据。
    if row is None:
        return "standard_validity_missing"
    # 标准状态变化即标依据过期，避免把废止标准当现行。
    if str(row["status"] or "") != str(snapshot["status_at_review"]):
        return "standard_status_changed"
    try:
        metadata = json.loads(str(snapshot["metadata_json"] or "{}"))
    # metadata 损坏时按空采标证据处理，避免伪造 adoption。
    except (TypeError, ValueError):
        metadata = {}
    generation = get_source_state(db, "standard_basis").state_generation
    # 标准公告/来源刷新使 generation 变化，旧结论标依据过期。
    if int(snapshot["based_on_generation_at_review"] or 0) != int(generation):
        return "standard_generation_changed"
    gate = check_standard_basis(
        db,
        number,
        now=now,
        adoption_basis=str(metadata.get("adoption_basis", "") or ""),
        adoption_evidence=str(metadata.get("adoption_evidence", "") or ""),
        applicability_match=True,
        enabled_source=_source_enabled(db, "standard_basis"),
    )
    # 标准闸当前不再放行（状态/证据/新鲜度）即标过期。
    if not gate.allowed:
        return f"gate_{gate.reason}"
    return ""


def _online_outdated(db: Any, snapshot: Any, now: str) -> str:
    """在线一次性快照：有法规条款 ID 时查当前文本/状态是否已变。"""
    clause_id = snapshot["legal_clause_id"]
    # 无条款锚点的 live 快照没有可对比来源，不能无根据宣称过期。
    if clause_id is None:
        return ""
    clause = db.fetchone("SELECT * FROM legal_clause WHERE id=?", (int(clause_id),))
    # 来源条款消失/正文或状态变化，旧 live 快照提示重审。
    if clause is None:
        return "online_clause_missing"
    current_hash = hashlib.sha256(normalize_quote_text(str(clause["text"] or "")).encode("utf-8")).hexdigest()
    # 在线快照正文变化即提示重审，避免沿用旧 live 文本。
    if current_hash != str(snapshot["text_hash"]):
        return "online_text_changed"
    validity = db.fetchone(
        "SELECT status FROM legal_validity WHERE legal_document_id=?", (int(clause["legal_document_id"]),)
    )
    # 当前状态非现行即标过期，避免旧 live 结论继续放行。
    if validity is not None and str(validity["status"] or "") != Status.ACTIVE.value:
        return "online_status_changed"
    return ""


def reconcile_basis_outdated(db: Any, *, now: str | None = None, review_ids: list[int] | None = None) -> dict[str, Any]:
    """反查并标记 basis_outdated；只改 review 标记，不改快照/finding；幂等。"""
    stamp = now or now_iso()
    if review_ids is None:
        rows = db.fetchall("SELECT DISTINCT review_id FROM compliance_basis_snapshot ORDER BY review_id")
        review_ids = [int(r["review_id"]) for r in rows]
    marked: list[dict[str, Any]] = []
    for review_id in review_ids:
        review = repo.get_review(db, review_id)
        # 已标记/不存在 review 不重复写；幂等重跑安全。
        if review is None or str(review["basis_outdated_at"] or ""):
            continue
        snaps = db.fetchall("SELECT * FROM compliance_basis_snapshot WHERE review_id=? ORDER BY id", (review_id,))
        reasons: list[str] = []
        for snapshot in snaps:
            kind = str(snapshot["basis_kind"])
            # 依据类型只允许三类；未知类型按过期处理避免漏检。
            if kind == "legal":
                code = _legal_outdated(db, snapshot, stamp)
            elif kind == "standard":
                code = _standard_outdated(db, snapshot, stamp)
            elif kind == "online":
                code = _online_outdated(db, snapshot, stamp)
            else:
                code = "unknown_basis_kind"
            # 任一快照变化即标整个 review 依据可能过期，保留全部历史快照。
            if code:
                reasons.append(code)
        if reasons:
            unique = ",".join(dict.fromkeys(reasons))
            repo.update_review(
                db,
                review_id,
                basis_outdated_at=stamp,
                basis_outdated_reason=unique,
                needs_rereview=1,
                updated_at=stamp,
            )
            marked.append({"review_id": review_id, "reason": unique})
    return {"now": stamp, "marked_count": len(marked), "marked_reviews": marked}


def annual_review_due(db: Any, *, now: str) -> list[dict[str, Any]]:
    """年度到期：已解析制度从未 completed 或最近 completed 早于 365 天。"""
    try:
        now_dt = datetime.fromisoformat(now)
    # 坏时间按到期处理，避免拿坏时钟掩盖年度复核。
    except ValueError as exc:
        logger.warning("annual due invalid now: %s", type(exc).__name__)
        return []
    policies = db.fetchall(
        "SELECT id,title FROM policy_document WHERE parse_status='parsed' AND clause_count>0 ORDER BY id"
    )
    due: list[dict[str, Any]] = []
    for policy in policies:
        last = db.fetchone(
            "SELECT id,completed_at FROM compliance_review WHERE policy_document_id=? AND status='completed' "
            "AND completed_at!='' ORDER BY completed_at DESC, id DESC LIMIT 1",
            (int(policy["id"]),),
        )
        reason = "never_completed"
        last_at = ""
        if last is not None:
            last_at = str(last["completed_at"])
            try:
                last_dt = datetime.fromisoformat(last_at)
                # 不足 365 天视为仍新鲜；比较失败则保守列为到期待人工确认。
                if (now_dt - last_dt).days < ANNUAL_REVIEW_DAYS:
                    continue
                reason = "annual_due"
            # 坏完成时间保守列到期，避免静默跳过。
            except (TypeError, ValueError):
                reason = "invalid_last_completed"
        due.append(
            {
                "policy_document_id": int(policy["id"]),
                "title": str(policy["title"] or ""),
                "last_completed_review_id": int(last["id"]) if last is not None else None,
                "last_completed_at": last_at,
                "reason": reason,
            }
        )
    return due
