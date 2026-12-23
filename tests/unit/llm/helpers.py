"""P3 LLM 测试夹具：临时库、合规请求/上下文/合法 payload。"""

from __future__ import annotations

import copy
import json

from pilotstd.core.db import Database
from pilotstd.llm.models import (
    BasisSnapshotView,
    LlmRequest,
    PolicyClauseView,
    ValidationContext,
)

NOW = "2026-12-21T12:00:00+08:00"
TODAY = "2026-12-21"
URL = "https://www.samr.gov.cn/zw/zfxxgk/zc/xzgfxwj/art/2026/art_demo.html"
POLICY_TEXT = "第一条 公司应当\n建立合规制度。"
LEGAL_TEXT = "第一条 禁止违法行为，违反者责令改正。\n第二条 其他内容。"


def fresh_db(tmp_path):
    """空库走完整迁移链（含 P3 v99）；绝不碰生产库。"""
    tmp_path.mkdir(parents=True, exist_ok=True) if hasattr(tmp_path, "mkdir") else None
    return Database(str(tmp_path / "llm-test.db"))


def sample_context() -> ValidationContext:
    """P4 将来负责从真实 DB/冻结快照构建的权威上下文（此处为固定夹具）。"""
    return ValidationContext(
        policy_clause=PolicyClauseView(clause_id="policy-1", text=POLICY_TEXT),
        basis_snapshots={
            "snap-1": BasisSnapshotView(
                snapshot_id="snap-1",
                legal_clause_id="legal-1",
                text=LEGAL_TEXT,
                source_url=URL,
                status_at_review="现行",
            )
        },
        known_legal_clause_ids=frozenset({"legal-1"}),
    )


def sample_request(**overrides) -> LlmRequest:
    """默认使用已登记的 review_basis@v1 + review_finding_v1。"""
    data = {
        "prompt_key": "review_basis",
        "prompt_version": "v1",
        "response_schema": "review_finding_v1",
        "variables": {"policy_clause": POLICY_TEXT, "basis_snapshots": LEGAL_TEXT},
        "basis_snapshot_hash": "basis-snapshot-hash-1",
        "policy_clause_id": "policy-1",
        "review_id": 7,
        "review_item_id": 11,
    }
    data.update(overrides)
    return LlmRequest(**data)


def sample_payload() -> dict:
    """合法 potential_issue payload；quote/suggestion/reason 故意含“违法”测试不被误杀。"""
    return {
        "verdict": "potential_issue",
        "findings": [
            {
                "policy_clause_id": "policy-1",
                "legal_clause_id": "legal-1",
                "basis_snapshot_id": "snap-1",
                "issue_type": "conflict",
                "severity": "medium",
                "quote_policy": "公司应当 建立合规制度",
                "quote_legal": "禁止违法行为",
                "source_url": URL,
                "reason": "可能涉及违法风险，需人工核实。",
                "suggestion": "建议立即整改，避免违法行为。",
                "confidence": 0.82,
            }
        ],
    }


def clone_payload() -> dict:
    """深拷贝合法 payload，供逐字段变异 corpus 使用。"""
    return copy.deepcopy(sample_payload())


def sent_request_vars() -> str:
    """提示词变量 JSON（给 evidence/测试构造可复现输入）。"""
    return json.dumps({"policy_clause": POLICY_TEXT, "basis_snapshots": LEGAL_TEXT}, ensure_ascii=False)
