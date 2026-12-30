"""归档 PDF B 通道（只读文本索引）编排入口。

流程：读取原始字节（计算真实 SHA-256 与旧混合指纹）→ 只读 guard → 事务登记
血缘/作业/尝试 → 抽取与 OCR → 单事务落库并收口。原文件始终只读；失败按状态
白名单留痕，重试只新增 attempt；已完成/跳过作业幂等复用。
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from pilotstd.core.time_utils import iso_now

from .b_classify import TerminalPlan, classify_outcomes, failure_code_for_extraction
from .b_config import BChannelConfig
from .b_extract import ExtractionError, OcrAdapter, PageOutcome, extract_document
from .b_guard import GuardResult, PdfGuardParseError, inspect_pdf
from .b_lease import AttemptFencedError
from .b_repository import StartOutcome, finalize_run, record_guard_skip, result_counts, start_run
from .state import FAILED, INDEX_STATE_FAILED, NA, PERMANENT, RETRYABLE

logger = logging.getLogger(__name__)

# 旧混合指纹口径与既有 file_utils.hash_file_content 一致：<=1MB 全量，超过 1MB 取首 1MB+末 64KB；
# 真实身份仍是全量 SHA-256，两者用途不同，不能互相替代。
_LEGACY_FULL_LIMIT = 1024 * 1024
# 尾采样 64KB 与既有 hash_file_content 口径一致；只用于旧指纹兼容，不影响真实 SHA-256。
_LEGACY_TAIL_LIMIT = 64 * 1024


class BIndexError(RuntimeError):
    """B 索引入口的输入/读取错误（未写任何作业记录）。"""


class BReadError(BIndexError):
    """原始 PDF 无法读取；不登记血缘，避免对不存在的文件伪造身份。"""


@dataclass(frozen=True)
class BIndexResult:
    """一次 B 索引调用的可审计结果摘要（不含 PDF 文本）。"""

    job_id: str
    lineage_id: str
    attempt_id: str | None
    status: str
    result_type: str | None
    index_state: str
    skip_reason: str | None
    failure_code: str | None
    failure_kind: str | None
    reused: bool
    pages_total: int
    pages_indexed: int
    pages_ocr: int
    pages_exempt: int
    pages_failed: int
    index_version: str
    config_snapshot_hash: str
    guard: GuardResult | None = None

    def to_dict(self) -> dict[str, Any]:
        """导出为可 JSON 序列化的摘要；guard 一并展开。"""
        # 摘要不含正文/OCR 文本与文件路径，可直接写日志/证据；正文只在 archive_pdf_text_index。
        return asdict(self)


def legacy_file_hash_from_bytes(raw: bytes) -> str:
    """按现有 `hash_file_content()` 口径从同一份字节计算旧混合指纹。

    旧指纹只是兼容去重/对账，不是标准 SHA-256；从已读字节计算可避免路径读取
    与哈希之间文件被替换造成身份错配。真实身份使用 separate 的全量 SHA-256。
    """
    digest = hashlib.sha256()
    size = len(raw)
    # 分档镜像既有算法：小文件全量、大文件采样；同一份已读字节避免二次读盘的身份漂移。
    if size <= _LEGACY_FULL_LIMIT:
        digest.update(raw)
    else:
        digest.update(raw[:_LEGACY_FULL_LIMIT])
        digest.update(raw[-_LEGACY_TAIL_LIMIT:])
    digest.update(str(size).encode())
    return digest.hexdigest()


def _result_from_job(
    job: dict[str, Any], *, reused: bool, counts: dict[str, int], guard: GuardResult | None, config: BChannelConfig
) -> BIndexResult:
    """把作业行/页级计数整理成摘要。"""
    # 状态/原因取自作业行，页级计数取自最近一次尝试，保证复用与新建两条路径口径一致。
    return BIndexResult(
        job_id=job["job_id"],
        lineage_id=job["lineage_id"],
        attempt_id=job["last_attempt_id"],
        status=job["status"],
        result_type=job["result_type"],
        index_state=job["index_state"],
        skip_reason=job["skip_reason"],
        failure_code=job["failure_code"],
        failure_kind=job["failure_kind"],
        reused=reused,
        pages_total=counts["total"],
        pages_indexed=counts["indexed"],
        pages_ocr=counts["ocr"],
        pages_exempt=counts["exempt"],
        pages_failed=counts["failed"],
        index_version=config.index_version(),
        config_snapshot_hash=config.snapshot_hash(),
        guard=guard,
    )


def _existing_result(
    db: Any, job: dict[str, Any], *, guard: GuardResult | None, config: BChannelConfig
) -> BIndexResult:
    """已有作业复用：不新建 attempt、不重写页结果/索引，只汇总现状。"""
    # 幂等复用必须只读：重复调用不增加尝试、不刷新索引时间，也不改变原文件。
    counts = result_counts(db, job["last_attempt_id"])
    return _result_from_job(job, reused=True, counts=counts, guard=guard, config=config)


def _finalize_safely(
    db: Any,
    *,
    start: StartOutcome,
    config: BChannelConfig,
    sha256: str,
    size: int,
    now: str,
    finished_at: str,
    outcomes: list[PageOutcome],
    plan: TerminalPlan,
    guard: GuardResult | None,
) -> BIndexResult:
    """落库收口；落库失败时回退记为可重试 FAILED，避免作业永久停在 PROCESSING。"""
    assert start.attempt_id is not None
    job = start.job
    try:
        job_row = finalize_run(
            db,
            job_id=job["job_id"],
            attempt_id=start.attempt_id,
            lineage_id=job["lineage_id"],
            sha256=sha256,
            size=size,
            config=config,
            now=finished_at,
            outcomes=outcomes,
            status=plan.status,
            result_type=plan.result_type,
            index_state=plan.index_state,
            skip_reason=plan.skip_reason,
            failure_code=plan.failure_code,
            failure_kind=plan.failure_kind,
            error_detail=plan.error_detail,
        )
    except AttemptFencedError:
        # 旧尝试已被回收/接管：不写入任何结果、也不回退记失败，直接交给 worker 忽略。
        raise
    # 只有收口失败才会进入这里；再记一次失败是为了避免作业卡在 PROCESSING 无法重试。
    except Exception:
        # 收口事务失败已整体回滚；再尝试用空页结果记 FAILED，使作业可被重试而不卡在进行中。
        # i18n-allow: 内部日志
        logger.warning("B 索引收口失败，尝试标记可重试失败: job=%s", job["job_id"], exc_info=True)
        try:
            job_row = finalize_run(
                db,
                job_id=job["job_id"],
                attempt_id=start.attempt_id,
                lineage_id=job["lineage_id"],
                sha256=sha256,
                size=size,
                config=config,
                now=finished_at,
                outcomes=[],
                status=FAILED,
                result_type=NA,
                index_state=INDEX_STATE_FAILED,
                failure_code="index_persist_error",
                failure_kind=RETRYABLE,
                error_detail="index_persist_error",
            )
        except Exception:
            # 失败收口也失败说明数据库/连接层面异常；不掩盖原错误，作业保持 PROCESSING 待人工处理。
            logger.error(
                # i18n-allow: 内部日志
                "B 索引失败收口也失败，作业保持 PROCESSING 待人工/后续恢复: job=%s",
                job["job_id"],
                exc_info=True,
            )
            raise
        counts = result_counts(db, start.attempt_id)
        return _result_from_job(job_row, reused=False, counts=counts, guard=guard, config=config)
    counts = result_counts(db, start.attempt_id)
    return _result_from_job(job_row, reused=False, counts=counts, guard=guard, config=config)


def _finish_extraction_failure(
    db: Any,
    *,
    start: StartOutcome,
    config: BChannelConfig,
    sha256: str,
    size: int,
    now: str,
    finished_at: str,
    failure_code: str,
    failure_kind: str,
    error_detail: str,
    guard: GuardResult | None,
) -> BIndexResult:
    """抽取阶段失败（无页结果）→ FAILED/NA/FAILED，attempt 与 job 同步收口。"""
    # 解析/依赖错误发生在页面产出之前：不伪造页结果，只记作业级失败码/分类。
    plan = TerminalPlan(
        FAILED, NA, INDEX_STATE_FAILED, failure_code=failure_code, failure_kind=failure_kind, error_detail=error_detail
    )
    return _finalize_safely(
        db,
        start=start,
        config=config,
        sha256=sha256,
        size=size,
        now=now,
        finished_at=finished_at,
        outcomes=[],
        plan=plan,
        guard=guard,
    )


def _record_parse_failure(
    db: Any,
    *,
    path: str,
    sha256: str,
    size: int,
    legacy_hash: str,
    config: BChannelConfig,
    now: str,
    finished_at: str,
    batch_id: str,
) -> BIndexResult:
    """guard 解析失败：仍登记血缘/作业/attempt 并记永久失败，便于审计而不是静默丢弃。"""
    # 拦截检查无法解析时既不能证明可读也不能证明加密；按解析失败留痕，绝不进入识别/抽取。
    start = start_run(
        db, path=path, sha256=sha256, size=size, legacy_hash=legacy_hash, config=config, now=now, batch_id=batch_id
    )
    if start.reused:
        return _existing_result(db, start.job, guard=None, config=config)
    return _finish_extraction_failure(
        db,
        start=start,
        config=config,
        sha256=sha256,
        size=size,
        now=now,
        finished_at=finished_at,
        failure_code="pdf_parse_error",
        failure_kind=PERMANENT,
        error_detail="pdf_parse_error",
        guard=None,
    )


def _read_pdf(path: str | Path) -> tuple[str, bytes]:
    """读取原始 PDF 字节；读不到时不登记任何记录，避免对不存在文件伪造身份。"""
    path_text = str(path)
    try:
        return path_text, Path(path).read_bytes()
    except OSError as exc:
        # i18n-allow: 内部异常
        raise BReadError("无法读取 PDF") from exc


def _skip_by_guard(
    db: Any,
    *,
    path: str,
    sha256: str,
    size: int,
    legacy_hash: str,
    config: BChannelConfig,
    now: str,
    finished_at: str,
    guard: GuardResult,
) -> BIndexResult:
    """guard 跳过分支：新作业 reused=False，已有作业 reused=True。"""
    skipped = record_guard_skip(
        db,
        path=path,
        sha256=sha256,
        size=size,
        legacy_hash=legacy_hash,
        config=config,
        now=now,
        finished_at=finished_at,
        # 兜底值仅防调用方绕过跳过原因判断；正常跳过都由拦截检查给出明确原因。
        skip_reason=guard.skip_reason or "guard_skipped",
    )
    if skipped.reused:
        return _existing_result(db, skipped.job, guard=guard, config=config)
    counts = result_counts(db, skipped.job["last_attempt_id"])
    return _result_from_job(skipped.job, reused=False, counts=counts, guard=guard, config=config)


def _log_result(result: BIndexResult) -> None:
    """记录作业摘要；只含状态/计数/错误码，不含 OCR 或正文文本。"""
    # 日志用于运维追踪，不写路径/正文/OCR 文本，避免敏感内容落到日志文件。
    logger.info(
        # i18n-allow: 内部日志
        "B 索引结束: job=%s status=%s pages=%d indexed=%d failed=%d skip=%s failure=%s",
        result.job_id,
        result.status,
        result.pages_total,
        result.pages_indexed,
        result.pages_failed,
        result.skip_reason,
        result.failure_code,
    )


def _run_attempt(
    db: Any,
    *,
    start: StartOutcome,
    raw: bytes,
    config: BChannelConfig,
    sha256: str,
    size: int,
    now: str,
    ocr: OcrAdapter | None,
    guard: GuardResult,
    clock: Callable[[], str],
) -> BIndexResult:
    """执行一次已开始的 attempt：抽取/OCR → 终态判定 → 收口；异常也收口为失败。"""
    try:
        # 仅当拦截检查明确判定“不允许渲染”时禁用空白检测/OCR；未加密或允许渲染时保持正常路径。
        outcomes = extract_document(raw, config, ocr=ocr, allow_render=guard.render_allowed is not False)
    # 抽取阶段的任意异常都必须收口为失败，否则 attempt 会停在 PROCESSING 无法重试。
    except Exception as exc:
        if isinstance(exc, ExtractionError):
            failure_code, failure_kind = failure_code_for_extraction(exc.code, exc.kind)
            detail = failure_code
        else:
            # 未预期异常也要收口为可重试失败，避免作业卡在 PROCESSING；日志只记类型，不记正文。
            # i18n-allow: 内部日志
            logger.exception("B 抽取出现未预期异常: job=%s", start.job["job_id"])
            failure_code, failure_kind, detail = "extraction_error", RETRYABLE, type(exc).__name__
        finished_at = clock()
        return _finish_extraction_failure(
            db,
            start=start,
            config=config,
            sha256=sha256,
            size=size,
            now=now,
            finished_at=finished_at,
            failure_code=failure_code,
            failure_kind=failure_kind,
            error_detail=detail,
            guard=guard,
        )
    plan = classify_outcomes(outcomes)
    finished_at = clock()
    # 终态判定与落库分开：判定是纯逻辑，落库事务负责把页结果/索引/attempt/job 一次写齐。
    result = _finalize_safely(
        db,
        start=start,
        config=config,
        sha256=sha256,
        size=size,
        now=now,
        finished_at=finished_at,
        outcomes=outcomes,
        plan=plan,
        guard=guard,
    )
    _log_result(result)
    return result


def index_pdf(
    db: Any,
    path: str | Path,
    config: BChannelConfig,
    *,
    ocr: OcrAdapter | None = None,
    batch_id: str | None = None,
    clock: Callable[[], str] | None = None,
) -> BIndexResult:
    """对单个 PDF 建立/复用 B 只读文本索引；返回作业摘要。

    `ocr` 为本地 OCR 适配器（测试可注入）；`batch_id` 缺省按本次文件 SHA 生成单文件批次；
    `clock` 可注入固定时钟。原文件只读，文件 SHA 在读取前后由调用方/测试复核。
    """
    # 先读字节再算身份：后续 guard/抽取/索引都基于同一份内存字节，原文件只读不改写。
    path_text, raw = _read_pdf(path)
    sha256 = hashlib.sha256(raw).hexdigest()
    size = len(raw)
    legacy_hash = legacy_file_hash_from_bytes(raw)
    clock_fn = clock or iso_now
    now = clock_fn()
    # 缺省批次按文件 SHA 命名：调用方不传批次时仍可追溯且不依赖时间/路径；显式批次用于多样本成组。
    batch = batch_id or f"b-single-{sha256[:16]}"

    try:
        guard = inspect_pdf(raw)
    except PdfGuardParseError:
        # 解析失败也要落血缘/作业，保证损坏文件可审计；此时没有拦截结果可返回。
        finished_at = clock_fn()
        return _record_parse_failure(
            db,
            path=path_text,
            sha256=sha256,
            size=size,
            legacy_hash=legacy_hash,
            config=config,
            now=now,
            finished_at=finished_at,
            batch_id=batch,
        )

    if guard.skip_reason:
        # 加密需口令/权限不足：直接跳过，不建尝试，也不触碰渲染器/识别引擎读取原文。
        finished_at = clock_fn()
        return _skip_by_guard(
            db,
            path=path_text,
            sha256=sha256,
            size=size,
            legacy_hash=legacy_hash,
            config=config,
            now=now,
            finished_at=finished_at,
            guard=guard,
        )

    start = start_run(
        db, path=path_text, sha256=sha256, size=size, legacy_hash=legacy_hash, config=config, now=now, batch_id=batch
    )
    if start.reused:
        # 已完成/进行中/永久失败：直接返回现有记录，不重复识别、不新增尝试。
        return _existing_result(db, start.job, guard=guard, config=config)

    return _run_attempt(
        db,
        start=start,
        raw=raw,
        config=config,
        sha256=sha256,
        size=size,
        now=now,
        ocr=ocr,
        guard=guard,
        clock=clock_fn,
    )
