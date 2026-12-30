"""归档 PDF 历史文件只读文本索引全量回填（P2-06）。

候选口径：`file_index` 行 `file_status` 为 active（大小写不敏感）、扩展名 `.pdf`、解析后路径在库根内且为已存在
普通文件，且当前身份（文件内容全量 SHA-256）尚无可用文本索引。“可用文本索引”指 `archive_pdf_text_index` 存在
该路径血缘、`current_sha256` 等于当前身份且文本非空的行（任意 index_version）。同路径血缘身份不一致或非
ACTIVE 不自动改血缘，计入 identity_conflict / lineage_inactive；当前配置下已有 SKIPPED、最终 FAILED 或
PROCESSING 作业的计入 terminal_skipped / terminal_failed / in_progress，不重复 OCR。

回填只串行调用既有 `b_channel.index_pdf`：不改 PDF、不新增表/迁移/配置键；state 与报告是外部
运行文件，报告不含 OCR 正文/片段/PDF 字节/凭据/账号。dry-run 走只读连接，不调用 index_pdf、不写 state。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pilotstd.core.time_utils import iso_now

from .b_channel import BReadError, index_pdf
from .b_config import B_ALGORITHM, B_PIPELINE_VERSION, BChannelConfig
from .b_repository import LineageConflictError
from .b_retry import MAX_ATTEMPTS
from .ids import build_job_key, new_ulid

logger = logging.getLogger(__name__)
__all__ = ["BackfillError", "ReadOnlyDatabase", "run_backfill", "select_candidates"]

# 默认每批文件数与相邻文件最小间隔秒数；单进程串行执行，间隔给 OCR/磁盘留出余量。
DEFAULT_BATCH_SIZE = 10
# 默认限速 0.5 秒，避免回填占满磁盘/CPU；仅默认值，可由参数覆盖。
DEFAULT_MIN_INTERVAL_SECONDS = 0.5
_BATCH_PREFIX = "archive-pdf-backfill"
# 状态文件格式版本，仅结构不兼容时递增，便于拒绝旧/损坏状态。
_STATE_SCHEMA = 1
_RUN_KEYS = ("completed", "partial", "skipped", "failed", "in_progress")
_TOTAL_KEYS = ("pages_total", "pages_indexed", "pages_ocr", "pages_exempt", "pages_failed", "text_rows", "index_chars")
# 每行恰归一类的排除原因；候选数 + 排除数 = file_index 总行数，便于核对。
_EXCLUDED_KEYS = (
    "inactive", "not_pdf", "outside_root", "missing_file", "identity_conflict",
    "lineage_inactive", "already_indexed", "terminal_skipped", "terminal_failed", "in_progress",
)
_STATUS_KEYS = {"COMPLETED": "completed", "PARTIAL": "partial", "SKIPPED": "skipped",
                "FAILED": "failed", "PROCESSING": "in_progress"}
_COUNT_SQL = {
    "file_index": "SELECT COUNT(*) AS n FROM file_index",
    "archive_pdf_lineage": "SELECT COUNT(*) AS n FROM archive_pdf_lineage",
    "archive_pdf_job": "SELECT COUNT(*) AS n FROM archive_pdf_job",
    "archive_pdf_attempt": "SELECT COUNT(*) AS n FROM archive_pdf_attempt",
    "archive_pdf_page_result": "SELECT COUNT(*) AS n FROM archive_pdf_page_result",
    "archive_pdf_text_index": "SELECT COUNT(*) AS n FROM archive_pdf_text_index",
}


class BackfillError(RuntimeError):
    """回填的参数/状态/库根错误（未开始或无法继续执行）。"""


@dataclass(frozen=True)
class Candidate:
    """待回填候选：file_index 主键、原始路径串与文件名（报告只出文件名）。"""

    file_index_id: int
    file_path: str
    file_name: str


class ReadOnlyDatabase:
    """dry-run 用只读库包装：不迁移、不建库、不写业务表，只提供查询。"""

    def __init__(self, db_path: str | Path) -> None:
        """以 SQLite mode=ro 打开已存在的库；文件不存在时显式失败，不创建空库。"""
        path = Path(db_path).resolve()
        # 只读预览要求库已存在，避免隐式创建空库后误判为 0 候选。
        if not path.is_file():
            raise BackfillError("数据库不存在，无法只读预览")  # i18n-allow: 内部异常
        # `path` 与 `Database.path` 同口径；只读 URI 禁止写业务行，引擎可能按需建伴随文件。
        self.path = str(path)
        self._conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        self._conn.row_factory = sqlite3.Row

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        """只读查询返回字典行（与 Database.fetchall 同形状）。"""
        return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """只读查询返回首行或 None。"""
        rows = self.fetchall(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        """关闭只读连接。"""
        self._conn.close()


def _is_within(path: Path, root: Path) -> bool:
    """判断已解析路径是否位于库根内（Windows 路径按平台语义大小写不敏感）。"""
    return path == root or root in path.parents


def _sha256_file(path: Path) -> str:
    """只读计算文件全量 SHA-256；与 B 通道身份口径一致。"""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _job_exclusion(db: Any, lineage_id: str, config: BChannelConfig) -> str:
    """按当前配置 job 判定排除原因：跳过/最终失败/进行中；否则返回空串。"""
    job_key = build_job_key(lineage_id, B_PIPELINE_VERSION, config.snapshot_hash())
    row = db.fetchone("SELECT status, failure_kind, attempt_count FROM archive_pdf_job WHERE job_key=?", (job_key,))
    if row is None:
        return ""
    status = str(row["status"] or "")
    if status in ("SKIPPED", "PROCESSING"):
        return {"SKIPPED": "terminal_skipped", "PROCESSING": "in_progress"}[status]
    # 与 B 重试口径一致：PERMANENT 或次数耗尽的 FAILED 不会再被 index_pdf 重跑，避免每轮空转。
    if status == "FAILED" and (row["failure_kind"] == "PERMANENT" or int(row["attempt_count"] or 0) >= MAX_ATTEMPTS):
        return "terminal_failed"
    return ""


def _classify_row(
    db: Any, row: dict[str, Any], root: Path, config: BChannelConfig
) -> tuple[str | None, Candidate | None]:
    """把一条 file_index 行归为候选或唯一排除原因（返回 (原因, 候选)）。"""
    # 仅 ACTIVE 文件进入候选，避免重建已移除/失效记录。
    if str(row.get("file_status") or "active").strip().lower() != "active":
        return "inactive", None
    raw_path = str(row.get("file_path") or "")
    # 仅 .pdf 视为历史归档候选，避免误处理其它文件。
    if Path(raw_path).suffix.lower() != ".pdf":
        return "not_pdf", None
    try:
        resolved = Path(raw_path).resolve(strict=False)
    # stat 失败按不可读候选跳过并留痕，避免整批中止。
    except OSError:
        return "missing_file", None
    # 只处理库根内文件，防止越界扫描或索引外部路径。
    if not _is_within(resolved, root):
        return "outside_root", None
    # 不存在的候选跳过，避免为悬空路径创建作业。
    if not resolved.is_file():
        return "missing_file", None
    candidate = Candidate(int(row["id"]), raw_path, Path(raw_path).name)
    # 血缘按 file_index 原始路径串匹配，保证新建 lineage.current_path 与 file_index.file_path 一致（检索 JOIN 依赖）。
    lineage = db.fetchone(
        "SELECT lineage_id, current_sha256, file_status FROM archive_pdf_lineage WHERE current_path=?", (raw_path,)
    )
    if lineage is None:
        return None, candidate
    try:
        actual_sha = _sha256_file(resolved)
    except OSError:
        # 读不到字节无法证明身份一致；仍列候选，由 index_pdf 记读取失败并计入失败数。
        return None, candidate
    if str(lineage["current_sha256"]) != actual_sha:
        # 文件内容已变但未对账；B 通道会拒绝挂旧血缘，回填不越权改血缘。
        return "identity_conflict", None
    if str(lineage["file_status"]) != "ACTIVE":
        # 本地检索只命中 ACTIVE 血缘；MISSING 需先走既有对账恢复，回填不擅自改状态。
        return "lineage_inactive", None
    indexed = db.fetchone(
        "SELECT 1 AS hit FROM archive_pdf_text_index WHERE lineage_id=? AND current_sha256=? "
        "AND length(trim(text)) > 0 LIMIT 1", (lineage["lineage_id"], actual_sha),
    )
    # 已有当前文本索引则跳过，避免重复 OCR 与重复计费。
    if indexed is not None:
        return "already_indexed", None
    job_exclusion = _job_exclusion(db, str(lineage["lineage_id"]), config)
    return (job_exclusion, None) if job_exclusion else (None, candidate)


def select_candidates(
    db: Any, *, library_root: str | Path, config: BChannelConfig
) -> tuple[list[Candidate], dict[str, Any]]:
    """只读选出候选并给出漏斗计数；候选按 file_index.id 升序稳定排序。"""
    root = Path(library_root).resolve()
    rows = db.fetchall("SELECT id, file_path, file_status FROM file_index ORDER BY id")
    excluded = {key: 0 for key in _EXCLUDED_KEYS}
    candidates: list[Candidate] = []
    for row in rows:
        reason, candidate = _classify_row(db, row, root, config)
        if candidate is not None:
            candidates.append(candidate)
        else:
            excluded[str(reason)] += 1
    # 除 `inactive`/`not_pdf` 外的行即 `active` 且 `.pdf`；每行恰归一类，`active_pdf_rows` 可由总数反推。
    active_pdf_rows = len(rows) - excluded["inactive"] - excluded["not_pdf"]
    return candidates, {
        "file_index_rows": len(rows), "active_pdf_rows": active_pdf_rows, "candidates": len(candidates),
        "candidate_ids": [candidate.file_index_id for candidate in candidates], "selected": 0, "selected_ids": [],
        "resumed": 0, "excluded": excluded,
    }


def _new_state(*, db_path: str, root: Path, config: BChannelConfig, clock: Callable[[], str]) -> dict[str, Any]:
    """初始化可续跑运行状态（run_id 绑定状态文件，批次号跨续跑递增）。"""
    now = clock()
    return {
        "schema_version": _STATE_SCHEMA, "run_id": new_ulid(), "db_path": db_path, "library_root": str(root),
        "config_snapshot_hash": config.snapshot_hash(), "index_version": config.index_version(),
        "started_at": now, "updated_at": now, "next_batch_no": 0, "known_candidate_ids": [], "items": {},
    }


def _load_state(path: Path, *, db_path: str, root: Path, config: BChannelConfig) -> dict[str, Any]:
    """读取既有状态并校验同库/同库根/同配置；不匹配显式失败，要求 --fresh 或换 state 文件。"""
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        # i18n-allow: 内部异常
        raise BackfillError("状态文件无法读取或解析") from exc
    # 状态格式不匹配时拒绝续跑，避免按错误结构写坏断点。
    if not isinstance(state, dict) or state.get("schema_version") != _STATE_SCHEMA:
        # i18n-allow: 内部异常
        raise BackfillError("状态文件版本不兼容，请使用 --fresh 重新开始")
    expected = {"db_path": db_path, "library_root": str(root), "config_snapshot_hash": config.snapshot_hash()}
    for key, value in expected.items():
        # 库/参数变化时不续用旧状态，避免把不同回填范围混在一起。
        if state.get(key) != value:
            # i18n-allow: 内部异常
            raise BackfillError(f"状态文件与当前运行不匹配（{key}），请使用 --fresh 或更换 --state-file")
    return state


def _save_state(path: Path | None, state: dict[str, Any]) -> None:
    """原子写状态：先写同目录临时文件再替换；path 为 None 时只在内存保留。"""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _failed_pages(db: Any, attempt_id: str | None) -> list[dict[str, Any]]:
    """读取某次尝试的失败页摘要（仅页码/页型/判定/错误码，不取正文）。"""
    # 无 attempt 说明尚未真正执行，跳过失败页统计以免误报。
    if not attempt_id:
        return []
    rows = db.fetchall(
        "SELECT page_no, page_kind, decision, ocr_status, error_code, indexed FROM archive_pdf_page_result "
        "WHERE attempt_id=? AND (ocr_status='FAILED' OR error_code IS NOT NULL) ORDER BY page_no", (attempt_id,),
    )
    return [dict(row, page_no=int(row["page_no"]), indexed=bool(row["indexed"])) for row in rows]


def _failed_item(candidate: Candidate, batch_id: str, elapsed_s: float, exc: Exception) -> dict[str, Any]:
    """index_pdf 抛出异常时的失败项：记短期错误码与异常类型，批次继续处理。"""
    if isinstance(exc, BReadError):
        code = "read_error"
    elif isinstance(exc, LineageConflictError):
        code = "lineage_conflict"
    else:
        code = "backfill_index_error"
    logger.error(
        # i18n-allow: 内部日志
        "回填异常: id=%s batch=%s code=%s type=%s",
        candidate.file_index_id, batch_id, code, type(exc).__name__, exc_info=True,
    )
    zeros = {"pages_total": 0, "pages_indexed": 0, "pages_ocr": 0, "pages_exempt": 0, "pages_failed": 0}
    return {
        "file_index_id": candidate.file_index_id, "file_name": candidate.file_name, "batch_id": batch_id,
        "status": "FAILED", "failure_code": code, "elapsed_s": elapsed_s, "text_rows": 0, "index_chars": 0,
        "failed_pages": [], "error_type": type(exc).__name__, **zeros,
    }


def _item_from_result(db: Any, candidate: Candidate, batch_id: str, result: Any, elapsed_s: float) -> dict[str, Any]:
    """把 B 索引结果与库内页/文本计数整理成单文件审计项（不含正文）。"""
    lineage = db.fetchone(
        "SELECT current_sha256 FROM archive_pdf_lineage WHERE lineage_id=?", (result.lineage_id,)
    ) or {}
    text = db.fetchone(
        "SELECT COUNT(*) AS n, COALESCE(SUM(length(text)), 0) AS chars FROM archive_pdf_text_index "
        "WHERE lineage_id=? AND current_sha256=?", (result.lineage_id, str(lineage.get("current_sha256") or "")),
    ) or {"n": 0, "chars": 0}
    job = db.fetchone("SELECT attempt_count FROM archive_pdf_job WHERE job_id=?", (result.job_id,)) or {}
    return {
        "file_index_id": candidate.file_index_id, "file_name": candidate.file_name, "batch_id": batch_id,
        "status": result.status, "result_type": result.result_type, "index_state": result.index_state,
        "skip_reason": result.skip_reason, "failure_code": result.failure_code, "failure_kind": result.failure_kind,
        "reused": bool(result.reused), "elapsed_s": elapsed_s,
        "pages_total": int(result.pages_total), "pages_indexed": int(result.pages_indexed),
        "pages_ocr": int(result.pages_ocr), "pages_exempt": int(result.pages_exempt),
        "pages_failed": int(result.pages_failed), "text_rows": int(text["n"] or 0),
        "index_chars": int(text["chars"] or 0), "index_version": result.index_version,
        "job_id": result.job_id, "lineage_id": result.lineage_id, "attempt_count": int(job.get("attempt_count") or 0),
        "failed_pages": _failed_pages(db, result.attempt_id),
    }


def _process_item(
    db: Any, config: BChannelConfig, candidate: Candidate, batch_id: str, ocr: Any,
    clock: Callable[[], str], monotonic: Callable[[], float],
) -> dict[str, Any]:
    """处理单个候选：调用 index_pdf；异常收敛为失败项并记录，保证整批可继续。"""
    started = monotonic()
    try:
        result = index_pdf(db, candidate.file_path, config, ocr=ocr, batch_id=batch_id, clock=clock)
    # 单文件失败不中断整批，保留失败原因供报告/续跑定位。
    except Exception as exc:  # 单文件失败不终止整批；_failed_item 记录错误码/类型并带栈日志
        return _failed_item(candidate, batch_id, round(monotonic() - started, 3), exc)
    return _item_from_result(db, candidate, batch_id, result, round(monotonic() - started, 3))


def _sleep_interruptible(seconds: float, stop_event: Any, sleep: Callable[[float], None]) -> None:
    """限速等待；有停止事件时拆成 0.1 秒片以尽快响应，无停止事件时一次等待。"""
    if stop_event is None:
        sleep(seconds)
        return
    remaining = seconds
    while remaining > 0 and not stop_event.is_set():
        step = min(remaining, 0.1)
        sleep(step)
        remaining -= step


def _execute_batches(
    db: Any, config: BChannelConfig, selected: list[Candidate], *, state: dict[str, Any], state_path: Path | None,
    batch_size: int, min_interval_seconds: float, ocr: Any, stop_event: Any,
    clock: Callable[[], str], monotonic: Callable[[], float], sleep: Callable[[float], None],
) -> dict[str, Any]:
    """按批串行执行选中候选；每项完成即原子写 state；停止事件在文件边界生效并保留断点。"""
    run_started_at = clock()
    started = monotonic()
    counts = {key: 0 for key in _RUN_KEYS}
    processed_ids: list[int] = []
    interrupted = False
    last_start: float | None = None
    for offset in range(0, len(selected), batch_size):
        batch_no = int(state.get("next_batch_no", 0))
        batch_id = f"{_BATCH_PREFIX}-{state['run_id']}-b{batch_no:03d}"
        # 先占批次号并落盘：中途中断后下一轮用新批次号，已处理文件不混入新批。
        state["next_batch_no"], state["updated_at"] = batch_no + 1, clock()
        _save_state(state_path, state)
        for candidate in selected[offset : offset + batch_size]:
            if stop_event is not None and stop_event.is_set():
                interrupted = True
                break
            if last_start is not None and min_interval_seconds > 0:
                remaining = min_interval_seconds - (monotonic() - last_start)
                if remaining > 0:
                    _sleep_interruptible(remaining, stop_event, sleep)
                    if stop_event is not None and stop_event.is_set():
                        interrupted = True
                        break
            last_start = monotonic()
            item = _process_item(db, config, candidate, batch_id, ocr, clock, monotonic)
            state["items"][str(candidate.file_index_id)] = item
            state["updated_at"] = clock()
            _save_state(state_path, state)
            processed_ids.append(candidate.file_index_id)
            counts[_STATUS_KEYS.get(str(item["status"]), "failed")] += 1
            logger.info(
                # i18n-allow: 内部日志
                "回填进度: file_index_id=%s batch=%s status=%s pages=%s text_rows=%s chars=%s elapsed=%ss",
                candidate.file_index_id, batch_id, item["status"], item["pages_total"], item["text_rows"],
                item["index_chars"], item["elapsed_s"],
            )
        if interrupted:
            break
    return {
        "started_at": run_started_at, "finished_at": clock(), "elapsed_s": round(monotonic() - started, 3),
        "processed": len(processed_ids), **counts, "interrupted": interrupted, "processed_ids": processed_ids,
    }


def _coverage(count: int, known: int) -> dict[str, Any]:
    """覆盖口径：数量/已知候选总数；分母为 0 时视为无事可做（1.0）。"""
    ratio = round(count / known, 4) if known else 1.0
    return {"count": count, "known": known, "label": f"{count}/{known}", "ratio": ratio}


def _overall(state: dict[str, Any]) -> dict[str, Any]:
    """汇总状态文件内的全部已尝试项，给出跨续跑的候选覆盖与已索引覆盖。"""
    items = list(state.get("items", {}).values())
    counts = {key: 0 for key in _RUN_KEYS}
    totals = dict.fromkeys(_TOTAL_KEYS, 0)
    failed_pages: list[dict[str, Any]] = []
    for item in items:
        counts[_STATUS_KEYS.get(str(item.get("status") or ""), "failed")] += 1
        for key in totals:
            totals[key] += int(item.get(key) or 0)
        for page in item.get("failed_pages") or []:
            failed_pages.append({"file_index_id": item.get("file_index_id"), "batch_id": item.get("batch_id"), **page})
    known, attempted = len(state.get("known_candidate_ids") or []), len(items)
    indexed = sum(1 for item in items if int(item.get("text_rows") or 0) > 0)
    return {
        "known_candidates": known, "attempted": attempted, "indexed_candidates": indexed, **counts,
        "candidate_coverage": _coverage(attempted, known), "indexed_coverage": _coverage(indexed, known),
        **totals, "failed_pages": failed_pages,
        "sum_item_elapsed_s": round(sum(float(item.get("elapsed_s") or 0.0) for item in items), 3),
        "first_started_at": state.get("started_at"), "last_finished_at": state.get("updated_at"),
    }


def _db_counts(db: Any) -> dict[str, int]:
    """统计库内六张相关表行数（只读 COUNT；供核对作业/尝试/文本/页规模）。"""
    counts: dict[str, int] = {}
    for table, sql in _COUNT_SQL.items():
        row = db.fetchone(sql)
        counts[table] = int(row["n"]) if row else 0
    return counts


def _build_report(
    *, db: Any, config: BChannelConfig, root: Path, db_path: str, state_file: Path | None,
    selection: dict[str, Any], state: dict[str, Any] | None, dry_run: bool, run_meta: dict[str, Any],
) -> dict[str, Any]:
    """组装脱敏 JSON 报告：只含计数/状态/错误码/页码，不含正文/片段/PDF 字节/凭据。"""
    items = [] if state is None else [state["items"][key] for key in sorted(state["items"], key=int)]
    return {
        "schema_version": 1, "kind": "archive-pdf-backfill", "generated_at": iso_now(), "dry_run": dry_run,
        "run_id": None if state is None else state.get("run_id"), "db_path": db_path, "library_root": str(root),
        "state_file": None if state is None or state_file is None else str(state_file),
        "config": {
            "algorithm": B_ALGORITHM, "pipeline_version": B_PIPELINE_VERSION,
            "snapshot_hash": config.snapshot_hash(), "index_version": config.index_version(),
        },
        "selection": selection, "run": run_meta, "overall": None if state is None else _overall(state),
        "items": items, "db_counts": _db_counts(db),
        "redaction": {"excludes": ["ocr_text", "snippets", "pdf_bytes", "credentials", "desktop_account"],
                      "note": "counts/status/error codes/page numbers only"},
    }


def run_backfill(
    db: Any, config: BChannelConfig, *, library_root: str | Path, state_path: str | Path | None = None,
    batch_size: int = DEFAULT_BATCH_SIZE, limit: int | None = None,
    min_interval_seconds: float = DEFAULT_MIN_INTERVAL_SECONDS, dry_run: bool = False, fresh: bool = False,
    ocr: Any = None, stop_event: Any = None, clock: Callable[[], str] = iso_now,
    monotonic: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """执行历史文件回填并返回脱敏报告；dry-run 只读候选，不调用 index_pdf、不写 state。"""
    # 参数非法直接拒绝，避免负间隔/零批次导致忙等或空转。
    if batch_size < 1 or (limit is not None and limit < 1) or min_interval_seconds < 0:
        raise BackfillError("batch_size/limit 必须 >= 1，min_interval_seconds 不能为负")  # i18n-allow: 内部异常
    root = Path(library_root).resolve()
    # 库根不存在则失败退出，避免在错误目录上产生索引。
    if not root.is_dir():
        raise BackfillError("库根目录不存在或不是目录")  # i18n-allow: 内部异常
    db_path = str(getattr(db, "path", "") or "")
    candidates, selection = select_candidates(db, library_root=root, config=config)
    selected = candidates[:limit] if limit else candidates
    selection["selected"] = len(selected)
    selection["selected_ids"] = [candidate.file_index_id for candidate in selected]
    state_file = Path(state_path) if state_path is not None else None
    if dry_run:
        now = clock()
        run_meta = {
            "started_at": now, "finished_at": now, "elapsed_s": 0.0, "processed": 0,
            **{key: 0 for key in _RUN_KEYS}, "interrupted": False, "processed_ids": [],
        }
        return _build_report(
            db=db, config=config, root=root, db_path=db_path, state_file=state_file, selection=selection,
            state=None, dry_run=True, run_meta=run_meta,
        )
    if state_file is not None and state_file.exists() and not fresh:
        state = _load_state(state_file, db_path=db_path, root=root, config=config)
    else:
        state = _new_state(db_path=db_path, root=root, config=config, clock=clock)
    known = {int(item) for item in state.get("known_candidate_ids", [])}
    known.update(candidate.file_index_id for candidate in candidates)
    state["known_candidate_ids"] = sorted(known)
    selection["resumed"] = sum(1 for candidate in selected if str(candidate.file_index_id) in state["items"])
    state["updated_at"] = clock()
    _save_state(state_file, state)
    run_meta = _execute_batches(
        db, config, selected, state=state, state_path=state_file, batch_size=batch_size,
        min_interval_seconds=min_interval_seconds, ocr=ocr, stop_event=stop_event,
        clock=clock, monotonic=monotonic, sleep=sleep,
    )
    state["updated_at"] = clock()
    _save_state(state_file, state)
    return _build_report(
        db=db, config=config, root=root, db_path=db_path, state_file=state_file, selection=selection,
        state=state, dry_run=False, run_meta=run_meta,
    )
