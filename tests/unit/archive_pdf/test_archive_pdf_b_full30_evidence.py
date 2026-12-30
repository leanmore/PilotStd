"""B 全量 30 样本页型豁免评估的证据契约测试。

评估轮不改生产行为；本文件不测试尚未实现的页型豁免，而是锁定已落盘证据的完整性：
30 样本/630 页、参考页型与 B 实际处置一致、候选规则可从页级数据复算、无正文泄漏。
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

RESULT_PATH = Path("docs/audits/evidence/2026-12-27-archive-pdf-poc/b-full-30-samples-result.json")
EXPECTED_IDS = [f"S{i:02d}" for i in range(1, 31)]
CANDIDATE_KINDS = ("DRAWING", "TABLE", "FORM", "OTHER")
FORBIDDEN_KEYS = {
    "text",
    "snippet",
    "content",
    "ocr_text",
    "raw_text",
    "body",
    "pdf_bytes",
}
EXPECTED_REFERENCE_COUNTS = {
    "TEXT": 288,
    "DRAWING": 174,
    "OTHER": 70,
    "SCAN": 45,
    "COVER": 21,
    "TABLE": 19,
    "BLANK": 8,
    "MIXED": 5,
    "FORM": 0,
}
EXPECTED_CANDIDATE_BY_SAMPLE = {
    "S13": 23,
    "S14": 90,
    "S15": 61,
    "S16": 4,
    "S23": 1,
}


def _load_result() -> dict[str, Any]:
    return json.loads(RESULT_PATH.read_text(encoding="utf-8"))


def _all_dicts(node: Any) -> list[dict[str, Any]]:
    """递归收集 JSON 中的全部对象，供脱敏键检查。"""
    rows: list[dict[str, Any]] = []
    if isinstance(node, dict):
        rows.append(node)
        for value in node.values():
            rows.extend(_all_dicts(value))
    elif isinstance(node, list):
        for item in node:
            rows.extend(_all_dicts(item))
    return rows


def test_full30_result_scope_and_integrity() -> None:
    """证据必须覆盖 30 样本/630 页，SHA 校验为真，且 B 实际未做页型豁免。"""
    data = _load_result()
    samples = data["samples"]
    assert data["execution_mode"] == "full-30"
    assert data["samples_count"] == 30 and len(samples) == 30
    assert [s["sample_id"] for s in samples] == EXPECTED_IDS
    assert data["pages_total"] == 630 == data["pages_total_expected"]
    assert data["code_baseline"] == "3c4649b2"
    assert len(data["config_snapshot_hash"]) == 64
    assert all(s["eval_status"] == "COMPLETED" for s in samples)
    assert all(s["source_sha_unchanged"] and s["frozen_sha_match"] for s in samples)
    assert all(s["config_snapshot_hash"] == data["config_snapshot_hash"] for s in samples)

    for sample in samples:
        pages = sample["pages"]
        assert len(pages) == sample["total_pages"]
        assert [p["page_no"] for p in pages] == list(range(1, sample["total_pages"] + 1))
        assert sample["status"] in {"COMPLETED", "PARTIAL", "SKIPPED", "FAILED"}
    assert sum(s["total_pages"] for s in samples) == 630

    # B 现行规则：只写 TEXT/SCAN/MIXED/COVER/OTHER；空白豁免全部为 blank_page。
    page_kinds = {p["b_page_kind"] for s in samples for p in s["pages"]}
    assert page_kinds <= {"TEXT", "SCAN", "MIXED", "COVER", "OTHER"}
    assert not page_kinds & {"DRAWING", "TABLE", "FORM"}
    exempt = [p for s in samples for p in s["pages"] if p["b_decision"] == "EXEMPT"]
    assert len(exempt) == 8
    assert all(p["exempt_reason"] == "blank_page" for p in exempt)
    assert all(p["reference_kind"] == "BLANK" and not p["indexed"] for p in exempt)
    assert all(not p["candidate_would_exempt"] for p in exempt)

    # 参考页型分布与冻结阈值 v2 口径一致；FORM 本轮无样本。
    ref_counts = Counter(p["reference_kind"] for s in samples for p in s["pages"])
    assert dict(ref_counts) == {k: v for k, v in EXPECTED_REFERENCE_COUNTS.items() if v}
    assert data["reference_page_kinds_total"].get("FORM", 0) == 0
    assert data["candidate_summary"]["candidate_by_kind"]["FORM"] == 0


def test_candidate_rule_recomputes_from_page_evidence() -> None:
    """候选页只按参考页型 × B 判定 OCR_REQUIRED 计算，且全部为离线假设。"""
    data = _load_result()
    samples = data["samples"]
    pages = [p for s in samples for p in s["pages"]]

    assert data["b_summary"]["pages_has_text"] == 385
    assert data["b_summary"]["pages_ocr_required"] == 237
    assert data["b_summary"]["pages_ocr_attempted"] == 237
    assert data["b_summary"]["pages_exempt"] == 8

    recomputed = [p for p in pages if p["reference_kind"] in CANDIDATE_KINDS and p["b_decision"] == "OCR_REQUIRED"]
    assert len(recomputed) == 179
    assert all(p["candidate_would_exempt"] for p in recomputed)
    assert all(p["candidate_reason"] for p in recomputed)
    assert all(p["candidate_would_exempt"] == (p in recomputed) for p in pages)

    candidate_summary = data["candidate_summary"]
    assert candidate_summary["candidate_pages"] == 179
    assert candidate_summary["remaining_ocr_pages_if_exempt"] == 58
    by_kind = Counter(p["reference_kind"] for p in recomputed)
    assert dict(by_kind) == {"DRAWING": 174, "TABLE": 4, "OTHER": 1}
    assert candidate_summary["candidate_by_kind"] == {
        "DRAWING": 174,
        "TABLE": 4,
        "FORM": 0,
        "OTHER": 1,
    }
    assert candidate_summary["candidate_by_sample"] == EXPECTED_CANDIDATE_BY_SAMPLE
    assert candidate_summary["index_chars_at_risk"] == sum(p["index_chars"] for p in recomputed)
    assert candidate_summary["candidate_ocr_failed_pages"] == sum(1 for p in recomputed if p["ocr_status"] == "FAILED")


def test_kind_and_b_summaries_are_recomputable() -> None:
    """kind_summary / b_summary 必须能从页级证据复算，防止报告与原始数据分叉。"""
    data = _load_result()
    samples = data["samples"]
    all_pages = [p for s in samples for p in s["pages"]]

    b_summary = data["b_summary"]
    assert b_summary["pages_indexed"] == sum(1 for p in all_pages if p["indexed"])
    assert b_summary["pages_ocr_ok"] == sum(1 for p in all_pages if p["ocr_status"] == "OK")
    assert b_summary["pages_ocr_failed"] == sum(1 for p in all_pages if p["ocr_status"] == "FAILED")
    assert b_summary["index_chars"] == sum(p["index_chars"] for p in all_pages)
    assert sum(b_summary["b_status_counts"].values()) == 30
    assert sum(b_summary["eval_status_counts"].values()) == 30

    for kind in ("DRAWING", "TABLE", "FORM", "OTHER", "COVER", "BLANK", "TEXT", "SCAN", "MIXED"):
        kp = [p for p in all_pages if p["reference_kind"] == kind]
        row = data["kind_summary"][kind]
        assert row["reference_pages"] == len(kp)
        assert row["b_has_text"] == sum(1 for p in kp if p["b_decision"] == "HAS_TEXT")
        assert row["b_ocr_required"] == sum(1 for p in kp if p["b_decision"] == "OCR_REQUIRED")
        assert row["b_exempt"] == sum(1 for p in kp if p["b_decision"] == "EXEMPT")
        assert row["candidate_pages"] == sum(1 for p in kp if p["candidate_would_exempt"])
        assert row["index_chars"] == sum(p["index_chars"] for p in kp)


def test_evidence_has_no_raw_text_keys() -> None:
    """脱敏硬约束：证据中不得出现正文/片段字段（页型键 TEXT 不算正文字段）。"""
    data = _load_result()
    found: set[str] = set()
    for row in _all_dicts(data):
        found.update(key for key in row if key in FORBIDDEN_KEYS)
    assert not found
    for sample in data["samples"]:
        for page in sample["pages"]:
            assert "text" not in page and "snippet" not in page
