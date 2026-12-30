"""B 通道终态判定：逐页结果 → 合法终态三元组与失败分类（纯逻辑，不访问 DB/文件）。

与 schema v101 的合法组合一致：全部豁免=SKIPPED/NA/NOT_NEEDED；全部目标页成功=
COMPLETED/B/INDEXED；部分成功=PARTIAL/B/PARTIALLY_INDEXED；全部目标页失败=
FAILED/NA/FAILED。状态/失败分类只依赖页级结果，便于单测和后续阈值调整。
"""

from __future__ import annotations

from dataclasses import dataclass

from .b_extract import (
    DECISION_EXEMPT,
    ERROR_OCR_DEPENDENCY_MISSING,
    ERROR_OCR_EMPTY_UNEXPECTED,
    ERROR_OCR_ENGINE_ERROR,
    ERROR_OCR_PAGE_LIMIT_EXCEEDED,
    ERROR_PDF_PARSE_ERROR,
    ERROR_PDFIUM_DEPENDENCY_MISSING,
    ERROR_RENDER_PERMISSION_DENIED,
    PageOutcome,
)
from .state import (
    COMPLETED,
    FAILED,
    INDEX_STATE_FAILED,
    INDEXED,
    NA,
    NOT_NEEDED,
    PARTIAL,
    PARTIALLY_INDEXED,
    PERMANENT,
    RETRYABLE,
    SKIPPED,
    B,
)

# 页级 OCR 错误码 → 文档级失败码/分类：依赖缺失可补装修复后重试；页数上限是配置问题，重试同配置无意义。
_PAGE_FAILURES: dict[str, tuple[str, str]] = {
    ERROR_RENDER_PERMISSION_DENIED: ("render_permission_denied", PERMANENT),
    ERROR_OCR_DEPENDENCY_MISSING: ("ocr_dependency_missing", RETRYABLE),
    ERROR_OCR_PAGE_LIMIT_EXCEEDED: ("ocr_page_limit_exceeded", PERMANENT),
    ERROR_OCR_ENGINE_ERROR: ("ocr_engine_error", RETRYABLE),
    ERROR_OCR_EMPTY_UNEXPECTED: ("ocr_empty_unexpected", RETRYABLE),
}
# 文档级抽取错误（PDFium 缺失/PDF 解析失败）→ 失败码/分类；解析失败重试同一文件无意义。
_EXTRACTION_FAILURES: dict[str, tuple[str, str]] = {
    ERROR_PDFIUM_DEPENDENCY_MISSING: ("pdfium_dependency_missing", RETRYABLE),
    ERROR_PDF_PARSE_ERROR: ("pdf_parse_error", PERMANENT),
}


@dataclass(frozen=True)
class TerminalPlan:
    """终态三元组与可选原因；error_detail 只含错误码，不含正文/OCR 文本。"""

    status: str
    result_type: str
    index_state: str
    skip_reason: str | None = None
    failure_code: str | None = None
    failure_kind: str | None = None
    error_detail: str | None = None


def failure_code_for_extraction(code: str, kind: str) -> tuple[str, str]:
    """抽取阶段错误码映射为作业失败码/分类；未知错误保留原 kind。"""
    return _EXTRACTION_FAILURES.get(code, (code.lower(), kind))


def _failure_summary(outcomes: list[PageOutcome]) -> tuple[str, str]:
    """从失败页错误码归纳文档级失败码与分类。"""
    codes = {outcome.error_code for outcome in outcomes if outcome.error_code}
    for code, summary in _PAGE_FAILURES.items():
        if code in codes:
            return summary
    return "extraction_incomplete", RETRYABLE


def _error_detail(outcomes: list[PageOutcome]) -> str | None:
    """汇总失败页错误码计数（只含代码，不含 OCR/正文文本）。"""
    counts: dict[str, int] = {}
    for outcome in outcomes:
        if outcome.error_code:
            counts[outcome.error_code] = counts.get(outcome.error_code, 0) + 1
    # 无失败页时返回空 detail，避免把空串写进 attempt.error_detail 造成“有失败”的误判。
    if not counts:
        return None
    return ",".join(f"{code}={counts[code]}" for code in sorted(counts))


def classify_outcomes(outcomes: list[PageOutcome]) -> TerminalPlan:
    """逐页结果 → 合法终态：全部豁免=SKIPPED；全成功=COMPLETED；部分成功=PARTIAL；全失败=FAILED。"""
    targets = [outcome for outcome in outcomes if outcome.decision != DECISION_EXEMPT]
    failed = [outcome for outcome in targets if outcome.error_code]
    indexed = [outcome for outcome in targets if outcome.indexed]
    detail = _error_detail(targets)
    # 没有目标页（全空白/全封面等豁免）时只能跳过；不能凭空集合判 COMPLETED。
    if not targets:
        all_blank = bool(outcomes) and all(outcome.exempt_reason == "blank_page" for outcome in outcomes)
        return TerminalPlan(
            SKIPPED, NA, NOT_NEEDED, skip_reason="blank_document" if all_blank else "no_indexable_pages"
        )
    # 只有全部目标页都成功索引才算完成；任一失败页存在都不能用 COMPLETED 掩盖。
    if not failed and len(indexed) == len(targets):
        return TerminalPlan(COMPLETED, B, INDEXED)
    if indexed:
        # PARTIAL 的 job/attempt CHECK 要求 failure_code/failure_kind 为空；失败原因只进页级 error_code。
        return TerminalPlan(PARTIAL, B, PARTIALLY_INDEXED, error_detail=detail)
    if targets and all(outcome.error_code == ERROR_RENDER_PERMISSION_DENIED for outcome in targets):
        # 仅允许提取、不允许渲染：所有目标页都无法 OCR，按权限跳过而不是记引擎失败。
        return TerminalPlan(SKIPPED, NA, NOT_NEEDED, skip_reason="render_permission_denied")
    failure_code, failure_kind = _failure_summary(failed or targets)
    return TerminalPlan(
        FAILED, NA, INDEX_STATE_FAILED, failure_code=failure_code, failure_kind=failure_kind, error_detail=detail
    )
