"""P4 传输/内部数据类：依据候选与冻结快照输入。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class BasisCandidate:
    """检索得到、已通过（或由在线 provider 提供待复核）的依据候选。"""

    basis_kind: str
    source_site: str
    source_id: str
    text: str
    source_url: str
    status_at_review: str
    evidence_level: str = "L2"
    legal_document_id: int | None = None
    legal_clause_id: int | None = None
    clause_no: str = ""
    standard_number: str = ""
    adopted_witness: str = ""
    usable_until_at_review: str = ""
    based_on_generation_at_review: int = 0
    coverage_annotation: str | None = None
    partial_coverage: bool = False
    live_checked_at: str = ""
    status_checked_at: str = ""
    text_obtained_at: str = ""
    response_sha256: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)
