"""归档 PDF B 通道持久化：血缘、作业/尝试、逐页结果与文本索引。

每个阶段用独立连接 + `BEGIN IMMEDIATE` 事务：开始阶段登记血缘/作业/尝试，
结束阶段在单事务内写逐页结果、文本索引并收口 attempt/job，避免出现
“作业已完成但页结果/索引缺失”的半套状态。原 PDF 不在本模块读写。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence, cast

from .b_config import B_PIPELINE_VERSION
from .b_extract import PageOutcome
from .ids import build_job_key, new_attempt_id, new_job_id, new_lineage_id
from .state import can_transition_job, is_legal_terminal_combo

# 仅用于类型提示的轻量协议；不直接导入数据库类，保持本包可独立测试。
DbLike = Any


class LineageConflictError(RuntimeError):
    """同一 current_path 的当前内容/大小/旧指纹与已登记当前身份不一致，需先对账。"""


@dataclass(frozen=True)
class StartOutcome:
    """开始阶段结果：reused=True 表示已有作业终态/进行中，没有再建 attempt。"""

    job: dict[str, Any]
    attempt_id: str | None
    attempt_no: int | None
    reused: bool


@dataclass(frozen=True)
class GuardSkipOutcome:
    """guard 跳过结果；job 可能为已有记录（reused=True）。"""

    job: dict[str, Any]
    reused: bool


def _one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    """查询单行并转成 dict；sqlite3.Row 在连接关闭后仍可读，但统一转 dict 更稳。"""
    row = conn.execute(sql, params).fetchone()
    return dict(row) if row is not None else None


def _ensure_lineage(conn: Any, *, path: str, sha256: str, size: int, legacy_hash: str, now: str) -> dict[str, Any]:
    """按 current_path 复用血缘；当前身份不一致时拒绝覆盖，防止把新内容记成旧血缘。"""
    # 路径只是定位器：同一路径若内容/大小/旧指纹已变化，说明发生了 B 之外的文件替换；
    # 必须由对账流程处理，不能把新内容挂到旧血缘上导致旧 job/索引被误复用。
    lineage = _one(conn, "SELECT * FROM archive_pdf_lineage WHERE current_path=?", (path,))
    # 已有同路径血缘时必须核对身份，不一致直接拒绝而不是覆盖旧记录。
    if lineage is not None:
        same = (
            lineage["current_sha256"] == sha256
            and int(lineage["current_size"]) == size
            and lineage["current_legacy_file_hash"] == legacy_hash
        )
        if not same:
            # 当前路径是定位器唯一约束；本通道不替换文件，内容变化必须由对账流程建立新版本，
            # 这里直接拒绝，避免旧 job/索引被新内容误复用。
            # i18n-allow: 内部异常
            raise LineageConflictError("current_path 已登记但当前文件身份不一致")
        return lineage
    lineage_id = new_lineage_id()
    conn.execute(
        "INSERT INTO archive_pdf_lineage (lineage_id, original_sha256, original_size, "
        "original_legacy_file_hash, current_sha256, current_size, current_legacy_file_hash, "
        "current_path, original_path_at_ingest, file_status, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (lineage_id, sha256, size, legacy_hash, sha256, size, legacy_hash, path, path, "ACTIVE", now, now),
    )
    created = _one(conn, "SELECT * FROM archive_pdf_lineage WHERE lineage_id=?", (lineage_id,))
    if created is None:  # 刚插入必存在；显式兜底让类型收窄，不静默继续
        # i18n-allow: 内部异常
        raise RuntimeError("lineage 插入后未读到记录")
    return created


def _select_job(conn: Any, job_id: str) -> dict[str, Any]:
    """读回作业行；作业刚插入/更新必存在，否则说明事务或数据异常。"""
    job = _one(conn, "SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    if job is None:
        # i18n-allow: 内部异常
        raise RuntimeError("job 不存在")
    return job


def _begin_attempt(
    conn: Any, job: dict[str, Any], *, sha256: str, size: int, now: str, batch_id: str
) -> tuple[str, int]:
    """新增 attempt 并把 job 置为 PROCESSING；attempt_no 由既有最大号 +1 生成。"""
    # 从既有尝试最大号加一，而不是依赖作业计数：即使上次收口在中途崩溃，
    # 也不会生成重复 attempt_no 或回退计数。
    row = conn.execute(
        "SELECT COALESCE(MAX(attempt_no), 0) AS n FROM archive_pdf_attempt WHERE job_id=?", (job["job_id"],)
    ).fetchone()
    attempt_no = int(row["n"]) + 1
    attempt_id = new_attempt_id()
    conn.execute(
        "INSERT INTO archive_pdf_attempt (attempt_id, job_id, attempt_no, batch_id, status, "
        "index_state, before_sha256, before_size, target_sha256, target_size, started_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (attempt_id, job["job_id"], attempt_no, batch_id, "PROCESSING", "NOT_INDEXED", sha256, size, sha256, size, now),
    )
    # 本通道不修改原文件，目标身份等于读取前身份；进行中状态要求结果、索引、失败字段清空。
    conn.execute(
        "UPDATE archive_pdf_job SET status='PROCESSING', result_type=NULL, index_state='NOT_INDEXED', "
        "skip_reason=NULL, failure_code=NULL, failure_kind=NULL, attempt_count=?, last_attempt_id=?, "
        "expected_before_sha256=?, expected_before_size=?, target_sha256=?, target_size=?, "
        "updated_at=?, finished_at=NULL WHERE job_id=?",
        (attempt_no, attempt_id, sha256, size, sha256, size, now, job["job_id"]),
    )
    return attempt_id, attempt_no


def start_run(
    db: DbLike,
    *,
    path: str,
    sha256: str,
    size: int,
    legacy_hash: str,
    config: Any,
    now: str,
    batch_id: str,
) -> StartOutcome:
    """事务内登记/复用血缘与作业，并为可运行作业新建 attempt。

    已有 COMPLETED/SKIPPED/PROCESSING 或永久 FAILED 作业直接复用，不重复处理；
    PARTIAL / 可重试 FAILED / 遗留 PENDING 按状态白名单新建 attempt 重跑。
    """
    # 空批次无法追溯来源；拒绝入队/开始，避免写入无法观测的 attempt。
    if not batch_id.strip():
        # i18n-allow: 内部异常
        raise ValueError("batch_id 不能为空")
    conn = db.connect()
    try:
        # 先拿写锁再做读取-判断-写入：同一 job_key 的并发调用串行化，后到者会看到已建作业并按幂等返回。
        conn.execute("BEGIN IMMEDIATE")
        lineage = _ensure_lineage(conn, path=path, sha256=sha256, size=size, legacy_hash=legacy_hash, now=now)
        config_hash = config.snapshot_hash()
        job_key = build_job_key(lineage["lineage_id"], B_PIPELINE_VERSION, config_hash)
        job = _one(conn, "SELECT * FROM archive_pdf_job WHERE job_key=?", (job_key,))
        if job is not None:
            # 已完成/已跳过/进行中/永久失败都不新建尝试；部分成功与可重试失败才进入重跑。
            reused = job["status"] in ("COMPLETED", "SKIPPED", "PROCESSING") or (
                job["status"] == "FAILED" and job["failure_kind"] == "PERMANENT"
            )
            # 状态白名单不允许重跑时直接复用原作业，防止重复 OCR 或复活永久失败。
            if reused or not can_transition_job(job["status"], "PROCESSING", failure_kind=job["failure_kind"]):
                conn.commit()
                return StartOutcome(job, job["last_attempt_id"], job["attempt_count"] or None, True)
            expected_sha = job["expected_before_sha256"]
            expected_size = job["expected_before_size"]
            if expected_sha not in (None, sha256) or expected_size not in (None, size):
                # 同一 job_key（血缘+流水线+配置）却对应不同输入内容，说明登记被污染；
                # 宁可拒绝也不让旧索引被新字节覆盖。
                # i18n-allow: 内部异常
                raise LineageConflictError("job 的 before 身份与当前文件不一致")
            attempt_id, attempt_no = _begin_attempt(conn, job, sha256=sha256, size=size, now=now, batch_id=batch_id)
            conn.commit()
            return StartOutcome(_select_job(conn, job["job_id"]), attempt_id, attempt_no, False)
        job_id = new_job_id()
        # 首次作业以待处理状态落库，随后同事务置为进行中；中途失败不会留下半条作业。
        conn.execute(
            "INSERT INTO archive_pdf_job (job_id, lineage_id, job_key, pipeline_version, config_snapshot_hash, "
            "config_snapshot, status, index_state, attempt_count, expected_before_sha256, expected_before_size, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                lineage["lineage_id"],
                job_key,
                B_PIPELINE_VERSION,
                config_hash,
                config.snapshot_json(),
                "PENDING",
                "NOT_INDEXED",
                0,
                sha256,
                size,
                now,
                now,
            ),
        )
        job = _select_job(conn, job_id)
        attempt_id, attempt_no = _begin_attempt(conn, job, sha256=sha256, size=size, now=now, batch_id=batch_id)
        conn.commit()
        return StartOutcome(_select_job(conn, job_id), attempt_id, attempt_no, False)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_guard_skip(
    db: DbLike,
    *,
    path: str,
    sha256: str,
    size: int,
    legacy_hash: str,
    config: Any,
    now: str,
    finished_at: str,
    skip_reason: str,
) -> GuardSkipOutcome:
    """guard 跳过：只登记血缘与 SKIPPED 作业（无 attempt/page_result/文本索引）。"""
    # 没有跳过原因就无法解释 SKIPPED；不允许写入空原因。
    if not skip_reason.strip():
        # i18n-allow: 内部异常
        raise ValueError("skip_reason 不能为空")
    conn = db.connect()
    try:
        # 拦截跳过没有尝试/页结果：只能靠作业跳过原因与血缘/身份留痕；原文件零改动。
        conn.execute("BEGIN IMMEDIATE")
        lineage = _ensure_lineage(conn, path=path, sha256=sha256, size=size, legacy_hash=legacy_hash, now=now)
        config_hash = config.snapshot_hash()
        job_key = build_job_key(lineage["lineage_id"], B_PIPELINE_VERSION, config_hash)
        existing = _one(conn, "SELECT * FROM archive_pdf_job WHERE job_key=?", (job_key,))
        # 同一 job_key 已存在（可能已完成/失败/在途）时复用，绝不重复登记或覆盖旧状态。
        if existing is not None:
            conn.commit()
            return GuardSkipOutcome(existing, True)
        job_id = new_job_id()
        # 直接落终态 SKIPPED/NA/NOT_NEEDED 并带原因；attempt_count=0 表示从未尝试读取/OCR。
        conn.execute(
            "INSERT INTO archive_pdf_job (job_id, lineage_id, job_key, pipeline_version, config_snapshot_hash, "
            "config_snapshot, status, result_type, index_state, skip_reason, attempt_count, "
            "expected_before_sha256, expected_before_size, created_at, updated_at, finished_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                lineage["lineage_id"],
                job_key,
                B_PIPELINE_VERSION,
                config_hash,
                config.snapshot_json(),
                "SKIPPED",
                "NA",
                "NOT_NEEDED",
                skip_reason,
                0,
                sha256,
                size,
                now,
                finished_at,
                finished_at,
            ),
        )
        conn.commit()
        return GuardSkipOutcome(_select_job(conn, job_id), False)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def enqueue_pending_job(
    db: DbLike,
    *,
    path: str,
    sha256: str,
    size: int,
    legacy_hash: str,
    config: Any,
    now: str,
) -> tuple[dict[str, Any], bool]:
    """登记血缘并创建 PENDING 作业（异步队列）；已有同 job_key 作业直接复用。

    只写血缘/job，不建 attempt，也不做 OCR/文本抽取；归档线程只承担哈希与入队。
    """
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        lineage = _ensure_lineage(conn, path=path, sha256=sha256, size=size, legacy_hash=legacy_hash, now=now)
        config_hash = config.snapshot_hash()
        job_key = build_job_key(lineage["lineage_id"], B_PIPELINE_VERSION, config_hash)
        existing = _one(conn, "SELECT * FROM archive_pdf_job WHERE job_key=?", (job_key,))
        if existing is not None:
            # 同一血缘+流水线+配置的作业已存在（Pending/已完成/失败）：不重复入队，避免重复 OCR。
            conn.commit()
            return existing, False
        job_id = new_job_id()
        conn.execute(
            "INSERT INTO archive_pdf_job (job_id, lineage_id, job_key, pipeline_version, config_snapshot_hash, "
            "config_snapshot, status, index_state, attempt_count, expected_before_sha256, expected_before_size, "
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                job_id,
                lineage["lineage_id"],
                job_key,
                B_PIPELINE_VERSION,
                config_hash,
                config.snapshot_json(),
                "PENDING",
                "NOT_INDEXED",
                0,
                sha256,
                size,
                now,
                now,
            ),
        )
        conn.commit()
        return _select_job(conn, job_id), True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_pending_job_skipped(db: DbLike, job_id: str, *, reason: str, now: str) -> bool:
    """把尚未开始的 PENDING 作业标为 SKIPPED（如源缺失/血缘冲突）；已有 attempt 的作业不在此处理。"""
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        cur = conn.execute(
            "UPDATE archive_pdf_job SET status='SKIPPED', result_type='NA', index_state='NOT_NEEDED', "
            "skip_reason=?, failure_code=NULL, failure_kind=NULL, updated_at=?, finished_at=? "
            "WHERE job_id=? AND status='PENDING'",
            (reason, now, now, job_id),
        )
        changed = int(cur.rowcount or 0) > 0
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _write_page_results(conn: Any, attempt_id: str, outcomes: Sequence[PageOutcome], now: str) -> None:
    """写入本次 attempt 的逐页结果（新 attempt 独立成行，不覆盖旧 attempt 历史）。"""
    # 页结果按尝试保留历史：重试不会抹掉上次失败页的错误码，便于复盘/比较重试效果。
    rows = [
        (
            attempt_id,
            outcome.page_no,
            outcome.page_kind,
            outcome.effective_chars,
            outcome.coverage_ratio,
            outcome.decision,
            outcome.exempt_reason,
            outcome.ocr_attempted_int,
            outcome.ocr_status,
            int(outcome.indexed),
            outcome.error_code,
            now,
        )
        for outcome in outcomes
    ]
    if rows:
        conn.executemany(
            "INSERT INTO archive_pdf_page_result (attempt_id, page_no, page_kind, effective_chars, "
            "coverage_ratio, decision, exempt_reason, ocr_attempted, ocr_status, indexed, error_code, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            rows,
        )


def _upsert_text_index(
    conn: Any, *, lineage_id: str, sha256: str, config: Any, outcomes: Sequence[PageOutcome], now: str
) -> None:
    """逐页 upsert 文本；只写索引文本，不存 PDF 字节，也不写失败/豁免页。"""
    # 版本绑定配置哈希：索引唯一键不含 config_hash，必须靠 index_version 隔离不同阈值/算法。
    index_version = config.index_version()
    config_hash = config.snapshot_hash()
    rows = [
        (lineage_id, sha256, outcome.page_no, outcome.index_text, index_version, config_hash, now)
        for outcome in outcomes
        if outcome.indexed and outcome.index_text
    ]
    if rows:
        conn.executemany(
            "INSERT INTO archive_pdf_text_index (lineage_id, current_sha256, page_no, text, index_version, "
            "config_snapshot_hash, indexed_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(lineage_id, current_sha256, index_version, page_no) DO UPDATE SET "
            "text=excluded.text, config_snapshot_hash=excluded.config_snapshot_hash, indexed_at=excluded.indexed_at",
            rows,
        )


def finalize_run(
    db: DbLike,
    *,
    job_id: str,
    attempt_id: str,
    lineage_id: str,
    sha256: str,
    size: int,
    config: Any,
    now: str,
    outcomes: Sequence[PageOutcome],
    status: str,
    result_type: str,
    index_state: str,
    skip_reason: str | None = None,
    failure_code: str | None = None,
    failure_kind: str | None = None,
    error_detail: str | None = None,
) -> dict[str, Any]:
    """单事务写入页结果/文本索引并收口 attempt 与 job；状态组合不合法直接拒绝。"""
    # 终态组合不在白名单内时写库必被 CHECK 拒绝；提前拒绝并保留原始调用栈。
    if not is_legal_terminal_combo(status, result_type, index_state):
        # i18n-allow: 内部异常
        raise ValueError(f"非法终态组合: {status}/{result_type}/{index_state}")
    conn = db.connect()
    try:
        # 页结果/文本索引/attempt/job 四类写入同事务：任一步失败整体回滚，避免“终态已完成但索引缺失”。
        conn.execute("BEGIN IMMEDIATE")
        _write_page_results(conn, attempt_id, outcomes, now)
        _upsert_text_index(conn, lineage_id=lineage_id, sha256=sha256, config=config, outcomes=outcomes, now=now)
        conn.execute(
            "UPDATE archive_pdf_attempt SET status=?, result_type=?, index_state=?, skip_reason=?, "
            "failure_code=?, failure_kind=?, error_detail=?, finished_at=? WHERE attempt_id=?",
            (status, result_type, index_state, skip_reason, failure_code, failure_kind, error_detail, now, attempt_id),
        )
        conn.execute(
            "UPDATE archive_pdf_job SET status=?, result_type=?, index_state=?, skip_reason=?, failure_code=?, "
            "failure_kind=?, target_sha256=?, target_size=?, updated_at=?, finished_at=? WHERE job_id=?",
            (status, result_type, index_state, skip_reason, failure_code, failure_kind, sha256, size, now, now, job_id),
        )
        conn.commit()
        return _select_job(conn, job_id)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_job(db: DbLike, job_id: str) -> dict[str, Any] | None:
    """按 job_id 读取作业行。"""
    row = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
    return cast("dict[str, Any] | None", row)


def result_counts(db: DbLike, attempt_id: str | None) -> dict[str, int]:
    """汇总最近 attempt 的页级计数（复用已有作业时返回其现有状态）。"""
    # 无尝试（拦截跳过）或尚未产生页结果时返回全零，避免调用方拿空值做计数。
    if attempt_id is None:
        return {"total": 0, "indexed": 0, "ocr": 0, "exempt": 0, "failed": 0}
    row = db.fetchone(
        "SELECT COUNT(*) AS total, COALESCE(SUM(indexed), 0) AS indexed, "
        "COALESCE(SUM(ocr_attempted), 0) AS ocr, "
        "COALESCE(SUM(CASE WHEN decision='EXEMPT' THEN 1 ELSE 0 END), 0) AS exempt, "
        "COALESCE(SUM(CASE WHEN error_code IS NOT NULL THEN 1 ELSE 0 END), 0) AS failed "
        "FROM archive_pdf_page_result WHERE attempt_id=?",
        (attempt_id,),
    )
    if row is None:
        return {"total": 0, "indexed": 0, "ocr": 0, "exempt": 0, "failed": 0}
    return {key: int(row[key]) for key in ("total", "indexed", "ocr", "exempt", "failed")}
