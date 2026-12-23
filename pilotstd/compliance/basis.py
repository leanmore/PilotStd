"""依据检索 + 四闸 + 冻结候选；只读抓取层结论，不自行造依据。"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from pilotstd.core.status import Status
from pilotstd.legal.basis_gate import check_document_basis
from pilotstd.legal.freshness import read_witness_conclusions
from pilotstd.legal.standard_basis import check_standard_basis

from .constants import MAX_BASIS_PER_CLAUSE
from .models import BasisCandidate
from .scope import find_adoption, scope_match

_BIGRAM_RE = re.compile(r"[\u4e00-\u9fff]{2}")  # i18n-allow: 中文检索二元组
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")


def _bigrams(text: str) -> set[str]:
    """中文二元组 + ASCII 词集合，用于确定性候选召回；不声称语义/向量检索。"""
    compact = re.sub(r"\s+", "", str(text or ""))
    grams = {compact[i : i + 2] for i in range(max(0, len(compact) - 1)) if _BIGRAM_RE.match(compact[i : i + 2])}
    tokens = set(_ASCII_TOKEN_RE.findall(str(text or "").lower()))
    return grams | tokens


def _source_enabled(db: Any, source_site: str) -> bool:
    """来源被显式 disabled 时不得放行；缺行沿用既有默认启用语义。"""
    row = db.fetchone("SELECT task_state FROM legal_source_state WHERE source_site=?", (source_site,))
    return row is None or str(row["task_state"] or "") != "disabled"


def _candidate_from_legal(row: Any, gate: Any, witnesses: list[Any], *, now: str) -> BasisCandidate:
    """把已放行法规候选与采用见证折进快照输入；冻结原文不做改写。"""
    adopted = next(
        (w for w in witnesses if w.witness_type == (gate.adopted_witness or "detail")),
        witnesses[0] if witnesses else None,
    )
    annotation = getattr(adopted, "coverage_annotation", None) if adopted is not None else None
    source_url = str(row["clause_url"] or row["doc_url"] or "")
    return BasisCandidate(
        basis_kind="legal",
        source_site=str(row["source_site"] or "flk"),
        source_id=str(row["source_doc_id"] or row["legal_document_id"]),
        legal_document_id=int(row["legal_document_id"]),
        legal_clause_id=int(row["clause_id"]),
        clause_no=str(row["clause_no"] or ""),
        text=str(row["text"] or ""),
        source_url=source_url,
        status_at_review=str(row["status"] or ""),
        evidence_level=str(row["evidence_level"] or ""),
        adopted_witness=str(gate.adopted_witness or (adopted.witness_type if adopted is not None else "")),
        usable_until_at_review=str(getattr(adopted, "usable_until", "") or ""),
        based_on_generation_at_review=int(getattr(adopted, "based_on_generation", 0) or 0),
        coverage_annotation=annotation,
        partial_coverage=bool(gate.partial_coverage),
        status_checked_at=str(row["last_checked_at"] or row["detail_at"] or row["list_at"] or now),
        text_obtained_at=str(getattr(adopted, "at", "") or now),
        metadata={"gate_reason": gate.reason, "legal_clause_text_hash": str(row["text_hash"] or "")},
    )


class BasisRetriever:
    """本地法规候选优先；标准/在线 provider 仅在显式注入时启用。"""

    def __init__(
        self,
        db: Any,
        *,
        scope: dict[str, Any],
        now: str,
        max_basis: int = MAX_BASIS_PER_CLAUSE,
        standard_provider: Any = None,
        online_provider: Any = None,
    ) -> None:
        self._db = db
        self._scope = scope
        self._now = now
        self._max = max_basis
        self._standard_provider = standard_provider
        self._online_provider = online_provider
        self.denial_reasons: list[str] = []

    def retrieve(self, policy_text: str) -> list[BasisCandidate]:
        """返回按确定性排序且已过闸的依据；空列表由调用方标 unverifiable。"""
        candidates = self._legal_candidates(policy_text)
        # 本地已有可用依据时不再请求标准/在线 provider，避免扩大范围/联网。
        if not candidates and self._standard_provider is not None:
            candidates.extend(self._standard_candidates(policy_text))
        # 仅在显式注入在线 provider 且本地/标准无可用依据时现查；只加严不放宽。
        if not candidates and self._online_provider is not None:
            candidates.extend(self._online_candidates(policy_text))
        return candidates[: self._max]

    def _legal_candidates(self, policy_text: str) -> list[BasisCandidate]:
        """扫描本地法规条款并按二元组命中排序；逐个走 check_document_basis。"""
        rows = self._db.fetchall(
            "SELECT c.id AS clause_id, c.legal_document_id, c.clause_no, c.text, c.source_url AS clause_url, "
            "c.text_hash, d.source_site, d.source_doc_id, d.title, d.applicability_tags_json, d.jurisdiction, "
            "d.source_url AS doc_url, d.content_status, v.status, v.evidence, v.evidence_level, v.last_checked_at, "
            "v.detail_at, v.list_at FROM legal_clause c JOIN legal_document d ON d.id=c.legal_document_id "
            "LEFT JOIN legal_validity v ON v.legal_document_id=d.id ORDER BY c.id"
        )
        wanted = _bigrams(policy_text)
        scored: list[tuple[int, Any]] = []
        for row in rows:
            score = len(wanted & _bigrams(str(row["title"] or "") + str(row["text"] or "")))
            # 零关键词命中不进入候选，避免无关法条被模型硬凑成依据。
            if score > 0:
                scored.append((score, row))
        scored.sort(key=lambda item: (-item[0], int(item[1]["clause_id"])))
        result: list[BasisCandidate] = []
        for _score, row in scored:
            doc_view = {"applicability_tags_json": row["applicability_tags_json"], "jurisdiction": row["jurisdiction"]}
            match = scope_match(doc_view, self._scope)
            gate = check_document_basis(
                self._db,
                int(row["legal_document_id"]),
                now=self._now,
                applicability_match=match,
                enabled_source=_source_enabled(self._db, str(row["source_site"] or "flk")),
            )
            # 任一闸门拒绝都不能进入快照；把短 reason 留给上层报告/调试。
            if not gate.allowed:
                self.denial_reasons.append(gate.reason)
                continue
            witnesses, _gen = read_witness_conclusions(
                self._db, str(row["source_site"] or "flk"), int(row["legal_document_id"]), now=self._now
            )
            result.append(_candidate_from_legal(row, gate, witnesses, now=self._now))
            # 达上限即停，避免把大量法条塞给单次模型调用。
            if len(result) >= self._max:
                break
        return result

    def _standard_candidates(self, policy_text: str) -> list[BasisCandidate]:
        """标准 provider 候选逐一过标准闸；无 scope/adoption 证据不放行。"""
        raw = list(self._standard_provider.candidates(policy_text, self._scope, self._now))
        result: list[BasisCandidate] = []
        for candidate in raw:
            number = candidate.standard_number or candidate.source_id
            basis, evidence = find_adoption(self._scope, number)
            override, scope_evidence = "", ""
            gate = check_standard_basis(
                self._db,
                number,
                now=self._now,
                adoption_basis=basis,
                adoption_evidence=evidence,
                applicability_match=bool((basis and evidence) or str(number).upper().startswith("GB ")),
                enabled_source=_source_enabled(self._db, "standard_basis"),
            )
            # 标准闸拒绝（非现行/无证据/无采标）时不得进入快照。
            if not gate.allowed:
                self.denial_reasons.append(gate.reason)
                continue
            result.append(
                BasisCandidate(
                    basis_kind="standard",
                    source_site="standard_basis",
                    source_id=str(number),
                    standard_number=str(number),
                    text=candidate.text,
                    source_url=candidate.source_url,
                    status_at_review=str(candidate.status_at_review or Status.ACTIVE.value),
                    evidence_level=candidate.evidence_level or "L2",
                    adopted_witness=str(gate.adopted_witness or "standard"),
                    usable_until_at_review=candidate.usable_until_at_review,
                    based_on_generation_at_review=candidate.based_on_generation_at_review,
                    coverage_annotation=candidate.coverage_annotation,
                    partial_coverage=bool(gate.partial_coverage),
                    status_checked_at=candidate.status_checked_at or self._now,
                    text_obtained_at=candidate.text_obtained_at or self._now,
                    metadata={
                        "gate_reason": gate.reason,
                        "adoption_basis": basis,
                        "adoption_evidence": evidence,
                        "scope_override": override,
                        "scope_evidence": scope_evidence,
                        **candidate.metadata,
                    },
                )
            )
            # 标准依据同样受单条款上限约束。
            if len(result) >= self._max:
                break
        return result

    def _online_candidates(self, policy_text: str) -> list[BasisCandidate]:
        """显式在线 provider 现查：只收现行+L2+URL+正文，全标 live 快照，不回写。"""
        raw = list(self._online_provider.candidates(policy_text, self._scope, self._now))
        result: list[BasisCandidate] = []
        for candidate in raw:
            # 在线结果也必须满足现行/证据/URL/正文四要素，否则失败即 unverifiable。
            if (
                str(candidate.status_at_review) != Status.ACTIVE.value
                or str(candidate.evidence_level or "") != "L2"
                or not str(candidate.source_url or "").strip()
                or not str(candidate.text or "").strip()
            ):
                self.denial_reasons.append("online_not_usable")
                continue
            result.append(
                BasisCandidate(
                    basis_kind="online",
                    source_site=str(candidate.source_site or "online"),
                    source_id=str(candidate.source_id),
                    legal_document_id=candidate.legal_document_id,
                    legal_clause_id=candidate.legal_clause_id,
                    clause_no=candidate.clause_no,
                    text=candidate.text,
                    source_url=candidate.source_url,
                    status_at_review=candidate.status_at_review,
                    evidence_level="L2",
                    adopted_witness="live",
                    coverage_annotation=None,
                    partial_coverage=False,
                    live_checked_at=self._now,
                    status_checked_at=self._now,
                    text_obtained_at=self._now,
                    response_sha256=hashlib.sha256(candidate.text.encode("utf-8")).hexdigest(),
                    metadata={"gate_reason": "live_checked", **candidate.metadata},
                )
            )
            if len(result) >= self._max:
                break
        return result
