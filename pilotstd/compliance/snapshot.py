"""冻结依据快照：内容寻址 canonical 文本 + 唯一引用来源元数据。"""

# 约定：快照文本只做空白规范化，不改字/不删标点；与 P3 引文校验同一口径。
# 约定：basis_text 同 hash 同内容、只增不改不删；快照冻结后不受后续来源变化影响。
# 约定：空正文/空 URL 候选直接跳过，不能补造可引用依据。

from __future__ import annotations

import hashlib
import json
from typing import Any

from pilotstd.legal.normalization import normalize_quote_text

from . import repository as repo
from .models import BasisCandidate


def canonical_text(text: str) -> str:
    """快照正文 canonical 化：只做 P3 同款空白规范化，不做模糊/标点删改。"""
    return normalize_quote_text(text)


def text_hash(text: str) -> str:
    """内容寻址 hash 只由 canonical 全文决定；同 hash 必须同内容。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def freeze_basis(
    db: Any,
    *,
    review_id: int,
    item_id: int,
    policy_clause_id: int,
    candidates: list[BasisCandidate],
    now: str,
) -> list[dict[str, Any]]:
    """写入 basis_text + snapshot（只增不改），返回本次 item 的完整快照行。"""
    for candidate in candidates:
        text = canonical_text(candidate.text)
        url = str(candidate.source_url or "").strip()
        # 无正文/无 URL 的候选不能成为可引用依据，直接跳过而非补造。
        if not text or not url:
            continue
        digest = text_hash(text)
        repo.insert_basis_text(db, text_hash=digest, text=text, now=now)
        metadata = {
            **candidate.metadata,
            "scope": "frozen_at_review",
            "source_status": candidate.status_at_review,
        }
        repo.insert_snapshot(
            db,
            review_id=review_id,
            review_item_id=item_id,
            policy_clause_id=policy_clause_id,
            candidate=candidate,
            text_hash=digest,
            metadata=metadata,
            now=now,
        )
    return repo.list_item_snapshots(db, item_id)


def snapshot_set_hash(snapshots: list[dict[str, Any]]) -> str:
    """本次 item 快照集聚合 hash（排序后 id/text_hash/来源/状态），进 P3 cache_key。"""
    material = [
        {
            "id": int(s["id"]),
            "text_hash": str(s["text_hash"]),
            "source_site": str(s["source_site"]),
            "source_id": str(s["source_id"]),
            "legal_clause_id": s["legal_clause_id"],
            "status_at_review": str(s["status_at_review"]),
            "source_url": str(s["source_url"]),
            "partial_coverage": int(s["partial_coverage"] or 0),
        }
        for s in snapshots
    ]
    payload = json.dumps(material, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
