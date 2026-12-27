"""归档 PDF B 异步队列：归档后入队 PENDING 作业，worker 逐条调用 index_pdf。

队列复用 `archive_pdf_job`：PENDING 且无 attempt 的作业就是待处理任务；入队只做
字节哈希 + 血缘/PENDING 作业登记（不 OCR、不阻塞归档）。worker 领取后仍由
`index_pdf` 的 BEGIN IMMEDIATE 事务完成 PENDING→PROCESSING 认领，因此多 worker
重复扫描同一 PENDING 作业也只有一方真正执行，其他方按幂等返回。
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Sequence

from pilotstd.core.time_utils import iso_now

from .b_channel import BIndexError, BIndexResult, index_pdf, legacy_file_hash_from_bytes
from .b_config import B_PIPELINE_VERSION, BChannelConfig
from .b_repository import LineageConflictError, enqueue_pending_job, mark_pending_job_skipped

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EnqueueSummary:
    """一次归档批量入队的结果；errors 只含短原因，不含 OCR/正文文本。"""

    created_job_ids: tuple[str, ...]
    existing_job_ids: tuple[str, ...]
    errors: tuple[str, ...]


@dataclass(frozen=True)
class QueueDrainSummary:
    """一次队列消费的结果摘要；skipped 是入队后因源缺失/血缘冲突等原因跳过的 job。"""

    attempted: int
    results: tuple[BIndexResult, ...]
    skipped_job_ids: tuple[str, ...]
    errors: tuple[str, ...]
    remaining_pending: int


def _read_identity(path: str | Path) -> tuple[str, str, int, str]:
    """读取 PDF 字节并计算入队身份；读取失败抛 BIndexError。"""
    path_text = str(path)
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        # 归档后文件可能被外部移走；入队失败只记录，不能让归档主流程失败。
        # i18n-allow: 内部异常
        raise BIndexError("无法读取待入队 PDF") from exc
    sha256 = hashlib.sha256(raw).hexdigest()
    return path_text, sha256, len(raw), legacy_file_hash_from_bytes(raw)


def enqueue_archived_paths(
    db: Any,
    paths: Sequence[str | Path],
    config: BChannelConfig,
    *,
    requested_by: str = "archive",
    clock: Callable[[], str] | None = None,
) -> EnqueueSummary:
    """把归档成功后的 PDF 轻量入队为 PENDING 作业；重复路径/已有作业不重复入队。"""
    now_fn = clock or iso_now
    created: list[str] = []
    existing: list[str] = []
    errors: list[str] = []
    seen: set[str] = set()
    for raw_path in paths:
        path_text = str(raw_path)
        if path_text in seen:
            continue
        seen.add(path_text)
        if not path_text.lower().endswith(".pdf"):
            # B 只处理 PDF；Word 镜像/模板文件等其他产物不入队。
            continue
        try:
            path_text, sha256, size, legacy_hash = _read_identity(path_text)
            now = now_fn()
            job, was_created = enqueue_pending_job(
                db,
                path=path_text,
                sha256=sha256,
                size=size,
                legacy_hash=legacy_hash,
                config=config,
                now=now,
            )
        except (BIndexError, LineageConflictError, OSError, ValueError) as exc:
            # 单个文件入队失败不能回滚归档；把短原因留在结果/日志，便于补入队。
            errors.append(f"{Path(path_text).name}:{type(exc).__name__}")
            # i18n-allow: 内部日志
            logger.warning("archive_pdf 入队跳过: %s (%s)", Path(path_text).name, type(exc).__name__)
            continue
        if was_created:
            created.append(str(job["job_id"]))
        else:
            existing.append(str(job["job_id"]))
    logger.info(
        # i18n-allow: 内部日志
        "archive_pdf 入队: requested_by=%s created=%d existing=%d errors=%d",
        requested_by,
        len(created),
        len(existing),
        len(errors),
    )
    return EnqueueSummary(tuple(created), tuple(existing), tuple(errors))


def _pending_rows(db: Any, limit: int) -> list[dict[str, Any]]:
    """取最老的 PENDING 作业（只含本流水线）；排序稳定，避免饿死。"""
    rows = db.fetchall(
        "SELECT j.job_id, j.config_snapshot, j.config_snapshot_hash, l.current_path "
        "FROM archive_pdf_job j JOIN archive_pdf_lineage l ON l.lineage_id=j.lineage_id "
        "WHERE j.status='PENDING' AND j.pipeline_version=? ORDER BY j.created_at, j.job_id LIMIT ?",
        (B_PIPELINE_VERSION, max(1, limit)),
    )
    return list(rows)


def _pending_count(db: Any) -> int:
    """剩余 PENDING 作业数（用于 worker/观测；查询失败返回 -1）。"""
    row = db.fetchone(
        "SELECT COUNT(*) AS n FROM archive_pdf_job WHERE status='PENDING' AND pipeline_version=?",
        (B_PIPELINE_VERSION,),
    )
    return int(row["n"]) if row else 0


def _config_for_job(row: dict[str, Any]) -> BChannelConfig:
    """按 job 快照还原配置并校验哈希；防止当前配置覆盖入队时的阈值口径。"""
    config = BChannelConfig.from_snapshot_json(str(row["config_snapshot"]))
    if config.snapshot_hash() != str(row["config_snapshot_hash"]):
        # i18n-allow: 内部配置校验
        raise ValueError("配置快照哈希不一致")
    return config


def drain_pending_jobs(
    db: Any,
    *,
    limit: int = 10,
    ocr: Any = None,
    clock: Callable[[], str] | None = None,
) -> QueueDrainSummary:
    """消费一批 PENDING 作业；worker 与单测入口共用。异常保留 PENDING 供下次重试。"""
    now_fn = clock or iso_now
    results: list[BIndexResult] = []
    skipped: list[str] = []
    errors: list[str] = []
    rows = _pending_rows(db, limit)
    for row in rows:
        job_id = str(row["job_id"])
        try:
            config = _config_for_job(row)
            result = index_pdf(
                db,
                str(row["current_path"]),
                config,
                ocr=ocr,
                batch_id=f"b-queue-{job_id[:12]}",
                clock=now_fn,
            )
            results.append(result)
        except (BIndexError, LineageConflictError) as exc:
            # 入队后源文件缺失/被替换：不能继续用旧身份索引；把 PENDING 收口为 SKIPPED 留痕。
            reason = "lineage_conflict" if isinstance(exc, LineageConflictError) else "source_unavailable"
            changed = mark_pending_job_skipped(db, job_id, reason=reason, now=now_fn())
            skipped.append(job_id)
            # i18n-allow: 内部日志
            logger.warning("archive_pdf 队列跳过: job=%s reason=%s changed=%s", job_id, type(exc).__name__, changed)
        except Exception:
            # 未预期异常（如数据库瞬断）保留 PENDING；下一轮重试，不把任务永久丢掉。
            errors.append(job_id)
            # i18n-allow: 内部日志
            logger.exception("archive_pdf 队列消费异常: job=%s", job_id)
    return QueueDrainSummary(
        attempted=len(rows),
        results=tuple(results),
        skipped_job_ids=tuple(skipped),
        errors=tuple(errors),
        remaining_pending=_pending_count(db),
    )


def pending_job_count(db: Any) -> int:
    """只读查看待处理 PENDING 作业数。"""
    return _pending_count(db)
