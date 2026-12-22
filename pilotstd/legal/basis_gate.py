"""使用层依据闸门服务：读单行见证结论 + 唯一 status/证据，调用纯函数准入判断。"""

# 约定：
# 一、使用层只读合法结论出口，不读 drift_mode/task_state/窗口/flip；兜底现查只加严不回写。
# 二、证据闸只判存在 L2 正面证据（解析正文来自官方 detail 文档）；新鲜度全交新鲜闸。
# 三、sxx=2 等存疑 status 归 unverifiable，绝不放行；现查成功也不能把非现行放宽成现行。

from __future__ import annotations

from datetime import datetime
from typing import Any

from .freshness import GateDecision, evaluate_basis_gate, read_witness_conclusions


def check_document_basis(
    db: Any,
    document_id: int,
    *,
    now: str,
    applicability_match: bool = True,
    enabled_source: bool = True,
    live_status: str | None = None,
) -> GateDecision:
    """按文档当前状态/证据/双见证新鲜度/适用性给出使用层准入决策。"""
    row = db.fetchone(
        "SELECT d.id, d.source_site, d.content_status, v.status, v.evidence, v.evidence_level "
        "FROM legal_document d LEFT JOIN legal_validity v ON v.legal_document_id=d.id WHERE d.id=?",
        (document_id,),
    )
    # 文档或 validity 缺行时不可放行；不能把无证据当现行。
    if row is None or row["status"] is None:
        return GateDecision(False, "not_found")
    clause_row = db.fetchone("SELECT COUNT(*) AS n FROM legal_clause WHERE legal_document_id=?", (document_id,))
    clause_count = int(clause_row["n"] or 0) if clause_row else 0
    # L2 正面证据 = 解析正文存在 + evidence_level L2 + 有证据文本；不在这里看 detail_at 是否过期。
    positive = (
        str(row["content_status"] or "") == "parsed"
        and clause_count > 0
        and str(row["evidence_level"] or "") == "L2"
        and bool(str(row["evidence"] or ""))
    )
    witnesses, generation = read_witness_conclusions(db, str(row["source_site"] or "flk"), document_id, now=now)
    try:
        parsed_now: str | datetime = datetime.fromisoformat(now)
    except ValueError:
        # 调用方传坏时间必须拒绝，不能拿坏时钟放行新鲜度闸。
        return GateDecision(False, "invalid_now")
    return evaluate_basis_gate(
        status=str(row["status"] or ""),
        evidence_level=str(row["evidence_level"] or ""),
        has_l2_positive_evidence=positive,
        witnesses=witnesses,
        now=parsed_now,
        current_generation=generation,
        applicability_match=applicability_match,
        enabled_source=enabled_source,
        live_status=live_status,
    )
