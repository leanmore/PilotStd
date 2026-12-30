"""归档 PDF 队列 lease：领取写入、续期、到期回收与收口 fencing。

约定（M4）：worker 领取（创建 attempt）时写 `lease_owner` 与 `lease_expires_at`
（1800s）；执行期间每 600s 续期一次；worker 启动时回收已过期 lease 的
`PROCESSING` 尝试（旧尝试记 `lease_expired`，作业重置 `PENDING` 并计入一次重试；
次数耗尽则最终 `FAILED`）；无 lease 的历史记录不自动接管。`finalize_run` 通过
`assert_attempt_active` 做 fencing，旧尝试不得覆盖新尝试。所有策略常量在代码中，
不改 schema/配置键。
"""

from __future__ import annotations

import contextvars
import logging
import os
import socket
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterator

from pilotstd.core.time_utils import iso_now

from .b_config import B_PIPELINE_VERSION
from .b_retry import MAX_ATTEMPTS, parse_iso_timestamp
from .state import (
    FAILED,
    INDEX_STATE_FAILED,
    NA,
    NOT_INDEXED,
    PENDING,
    PROCESSING,
    RETRYABLE,
)

logger = logging.getLogger(__name__)

# 生产默认 lease 时长与续期间隔；测试可通过参数注入缩短，生产保持 1800/600 秒。
DEFAULT_LEASE_TTL_SECONDS = 1800
# 默认 600 秒续租一次，给长 OCR 留余量，避免 lease 过早过期被接管。
DEFAULT_RENEW_INTERVAL_SECONDS = 600
LEASE_EXPIRED_CODE = "lease_expired"

# 当前执行上下文的 lease 持有者；worker 领取前设置，直接调用 index_pdf 时回退默认标识。
_current_owner: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "archive_pdf_lease_owner", default=None
)
# 与持有者同范围传递的 lease 时长；仅用于测试缩短 TTL，生产保持默认。
_current_ttl: contextvars.ContextVar[int | None] = contextvars.ContextVar("archive_pdf_lease_ttl", default=None)


class AttemptFencedError(RuntimeError):
    """收口/续期时发现尝试已不是当前 `PROCESSING` 尝试（被接管/已终态）。"""


def current_lease_owner() -> str | None:
    """当前上下文的 lease 持有者标识；无则返回 `None`。"""
    return _current_owner.get()


def current_lease_ttl() -> int | None:
    """当前上下文显式指定的 lease 时长；未指定返回 `None`（由调用方取默认值）。"""
    return _current_ttl.get()


def set_current_lease_owner(owner: str | None) -> contextvars.Token[str | None]:
    """设置当前上下文 lease 持有者（测试/调用方显式指定时使用）。"""
    return _current_owner.set(owner)


def reset_current_lease_owner(token: contextvars.Token[str | None]) -> None:
    """恢复当前上下文 lease 持有者。"""
    _current_owner.reset(token)


@contextmanager
def lease_owner_scope(owner: str | None, *, ttl_seconds: int | None = None) -> Iterator[None]:
    """在 `with` 块内把本次领取的持有者与可选 lease 时长传给 `start_run`/`begin_attempt`。"""
    token = _current_owner.set(owner)
    ttl_token = _current_ttl.set(ttl_seconds)
    try:
        yield
    finally:
        _current_owner.reset(token)
        _current_ttl.reset(ttl_token)


def default_lease_owner() -> str:
    """缺省持有者：主机名+进程号+线程号（直接调用 `index_pdf` 时使用）。"""
    return f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident()}"


def new_lease_owner() -> str:
    """为一次 worker 领取生成持有者标识。"""
    return f"b-worker:{default_lease_owner()}:{uuid.uuid4().hex[:8]}"


def lease_deadline_iso(now: str, ttl_seconds: int | None = None) -> str:
    """按当前时间与租期计算到期时间（ISO 8601，秒级）。"""
    ttl = DEFAULT_LEASE_TTL_SECONDS if ttl_seconds is None else int(ttl_seconds)
    base = parse_iso_timestamp(now) or datetime.now(timezone.utc).astimezone()
    return (base + timedelta(seconds=ttl)).isoformat(timespec="seconds")


def is_lease_expired(lease_expires_at: Any, now: Any) -> bool:
    """lease 是否已过期；空值/非法时间返回 `False`（由调用方区分处理）。"""
    expires = parse_iso_timestamp(lease_expires_at)
    current = parse_iso_timestamp(now)
    if expires is None or current is None:
        return False
    return expires <= current


def assert_attempt_active(conn: Any, job_id: str, attempt_id: str) -> None:
    """收口前 fencing：尝试与作业都必须是当前 `PROCESSING`，否则拒绝写入。"""
    # 必须在收口事务内读取：若 attempt 已终态或非当前尝试，说明旧执行者已被回收接管。
    row = conn.execute(
        "SELECT a.status AS attempt_status, j.status AS job_status, j.last_attempt_id AS last_attempt "
        "FROM archive_pdf_attempt a JOIN archive_pdf_job j ON j.job_id = a.job_id "
        "WHERE a.attempt_id = ? AND j.job_id = ?",
        (attempt_id, job_id),
    ).fetchone()
    if row is None:
        raise AttemptFencedError("attempt_fenced: missing")
    values = dict(row)
    # 只有仍 PROCESSING 且由本 attempt 持有的作业才可续租，避免旧 attempt 续命。
    if (
        str(values.get("attempt_status") or "") != PROCESSING
        or str(values.get("job_status") or "") != PROCESSING
        or str(values.get("last_attempt") or "") != attempt_id
    ):
        raise AttemptFencedError(f"attempt_fenced: {job_id}/{attempt_id}")


class LeaseHeartbeat:
    """执行期间定时续期的后台线程；续期 0 行即标记 fenced 并停止续期。"""

    def __init__(
        self,
        db: Any,
        job_id: str,
        owner: str,
        *,
        interval_seconds: float | None = None,
        ttl_seconds: int | None = None,
        now_fn: Callable[[], str] | None = None,
    ) -> None:
        """保存续期参数；`start()` 后才启动线程，`stop()` 幂等。"""
        self._db = db
        self._job_id = job_id
        self._owner = owner
        self._interval = float(DEFAULT_RENEW_INTERVAL_SECONDS if interval_seconds is None else interval_seconds)
        self._ttl = int(DEFAULT_LEASE_TTL_SECONDS if ttl_seconds is None else ttl_seconds)
        self._now_fn = now_fn or iso_now
        self._stop = threading.Event()
        # 线程由 start() 创建并置为守护线程，避免心跳阻塞进程退出。
        self._thread: threading.Thread | None = None
        self.renewals = 0
        self.fenced = False
        self.errors = 0
        self.last_renewed_at: str | None = None

    def start(self) -> "LeaseHeartbeat":
        """启动守护线程（不阻塞）；返回自身便于链式使用。"""
        thread = threading.Thread(target=self._run, daemon=True, name="archive-pdf-lease-heartbeat")
        self._thread = thread
        thread.start()
        return self

    def _run(self) -> None:
        """等待续期间隔并续期；停止信号/被接管后退出，异常只记日志继续等下一轮。"""
        while not self._stop.wait(max(0.01, self._interval)):
            if self.fenced:
                return
            try:
                self.renew_once()
            except Exception as exc:  # noqa: BLE001 — 续期异常不能让执行线程失败
                self.errors += 1
                logger.warning(
                    "archive_pdf lease 续期异常: job=%s err=%s",  # i18n-allow: 内部日志
                    self._job_id,
                    type(exc).__name__,
                )

    def renew_once(self) -> bool:
        """续期一次；仅当作业/尝试仍是本次 `PROCESSING` 且持有者一致时成功。"""
        job = self._db.fetchone(
            "SELECT last_attempt_id, status FROM archive_pdf_job WHERE job_id=?", (self._job_id,)
        )
        if not job or str(job.get("status") or "") != PROCESSING:
            # 尚未认领（PENDING/旧终态）或已收口：不误判为被接管，等下一轮或由 stop() 结束。
            return False
        attempt_id = str(job.get("last_attempt_id") or "")
        # 没有 last_attempt_id 表示尚未认领，避免把 PENDING 误判为可回收。
        if not attempt_id:
            return False
        deadline = lease_deadline_iso(str(self._now_fn()), self._ttl)
        cursor = self._db.execute(
            "UPDATE archive_pdf_attempt SET lease_expires_at=? "
            "WHERE attempt_id=? AND lease_owner=? AND status='PROCESSING'",
            (deadline, attempt_id, self._owner),
        )
        if int(getattr(cursor, "rowcount", 0) or 0) <= 0:
            self.fenced = True
            # 续期未命中说明 attempt 已终态或被回收接管；标记后停止续期，避免覆盖新持有者。
            logger.warning(
                "archive_pdf lease 续期未命中（已被接管或已终态）: job=%s attempt=%s",  # i18n-allow: 内部日志
                self._job_id,
                attempt_id,
            )
            return False
        self.renewals += 1
        self.last_renewed_at = str(self._now_fn())
        return True

    def stop(self, timeout: float = 2.0) -> None:
        """请求退出并等待线程结束（幂等；线程异常不向上抛）。"""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)


def _reclaim_one(db: Any, job_id: str, attempt_id: str, now: str, max_attempts: int) -> str:
    """在单事务内回收一个过期 attempt；返回 `pending`/`final_failed`/`skipped`/`error`。"""
    conn = db.connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        attempt_row = conn.execute(
            "SELECT attempt_id, attempt_no, status, lease_owner, lease_expires_at, job_id "
            "FROM archive_pdf_attempt WHERE attempt_id=?",
            (attempt_id,),
        ).fetchone()
        job_row = conn.execute(
            "SELECT job_id, status, last_attempt_id, attempt_count, pipeline_version "
            "FROM archive_pdf_job WHERE job_id=?",
            (job_id,),
        ).fetchone()
        attempt = dict(attempt_row) if attempt_row is not None else None
        job = dict(job_row) if job_row is not None else None
        # 仅回收超时、仍 PROCESSING 且属于当前 attempt 的 lease，避免接管活跃/已收口作业。
        if (
            attempt is None
            or job is None
            or str(attempt.get("status") or "") != PROCESSING
            or str(job.get("status") or "") != PROCESSING
            or str(job.get("last_attempt_id") or "") != attempt_id
            or str(job.get("pipeline_version") or "") != B_PIPELINE_VERSION
            or not is_lease_expired(attempt.get("lease_expires_at"), now)
        ):
            conn.rollback()
            return "skipped"
        used = max(int(job.get("attempt_count") or 0), int(attempt.get("attempt_no") or 0))
        cursor = conn.execute(
            "UPDATE archive_pdf_attempt SET status=?, result_type=?, index_state=?, skip_reason=NULL, "
            "failure_code=?, failure_kind=?, error_detail=?, finished_at=? "
            "WHERE attempt_id=? AND status=?",
            (
                FAILED, NA, INDEX_STATE_FAILED, LEASE_EXPIRED_CODE, RETRYABLE, LEASE_EXPIRED_CODE,
                now, attempt_id, PROCESSING,
            ),
        )
        if int(getattr(cursor, "rowcount", 0) or 0) <= 0:
            conn.rollback()
            return "skipped"
        if used >= max_attempts:
            # 最后一次尝试也过期：记为最终失败（不再自动重试），由调用方通知。
            conn.execute(
                "UPDATE archive_pdf_job SET status=?, result_type=?, index_state=?, skip_reason=NULL, "
                "failure_code=?, failure_kind=?, attempt_count=?, updated_at=?, finished_at=? WHERE job_id=?",
                (FAILED, NA, INDEX_STATE_FAILED, LEASE_EXPIRED_CODE, RETRYABLE, used, now, now, job_id),
            )
            conn.commit()
            return "final_failed"
        # 未耗尽：重置为待处理并把尝试计数加一（计入即将创建的重试尝试），不套失败等待间隔。
        conn.execute(
            "UPDATE archive_pdf_job SET status=?, result_type=NULL, index_state=?, skip_reason=NULL, "
            "failure_code=NULL, failure_kind=NULL, attempt_count=?, updated_at=?, finished_at=NULL WHERE job_id=?",
            (PENDING, NOT_INDEXED, used + 1, now, job_id),
        )
        conn.commit()
        return "pending"
    except Exception:  # noqa: BLE001 — 单条回收失败只记日志，不阻断其他记录/worker 启动
        conn.rollback()
        # 单条失败只记日志：其他过期记录仍需继续回收，worker 启动不被阻断。
        logger.exception(
            "archive_pdf lease 回收失败: job=%s attempt=%s",  # i18n-allow: 内部日志
            job_id,
            attempt_id,
        )
        return "error"
    finally:
        conn.close()


def recover_expired_leases(
    db: Any,
    *,
    now_fn: Callable[[], str] | None = None,
    notifier: Callable[[str, dict[str, Any]], None] | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    """扫描并回收已过期 lease 的 `PROCESSING` 尝试（worker 启动时调用）。

    无 lease（历史数据）不自动接管；lease 时间非法或状态不匹配的记录跳过并留痕。
    仅最终失败触发 `archive_failed` 通知；重置 `PENDING` 不通知。
    """
    now_text = str((now_fn or iso_now)())
    limit = MAX_ATTEMPTS if max_attempts is None else int(max_attempts)
    # 只扫描作业与尝试都在进行中、且 last_attempt_id 指向该尝试的记录；无 lease 的历史数据跳过。
    rows = db.fetchall(
        "SELECT a.attempt_id, a.attempt_no, a.lease_owner, a.lease_expires_at, a.job_id "
        "FROM archive_pdf_attempt a JOIN archive_pdf_job j ON j.job_id = a.job_id "
        "WHERE a.status=? AND j.status=? AND j.last_attempt_id=a.attempt_id AND j.pipeline_version=? "
        "ORDER BY a.started_at, a.attempt_id",
        (PROCESSING, PROCESSING, B_PIPELINE_VERSION),
    )
    summary: dict[str, Any] = {
        "now": now_text,
        "reclaimed_pending": [],
        "final_failed": [],
        "notified": [],
        "unleased_processing": [],
        "invalid_lease": [],
        "not_expired": 0,
        "skipped": [],
        "errors": [],
    }
    for row in rows:
        job_id = str(row.get("job_id") or "")
        attempt_id = str(row.get("attempt_id") or "")
        expires = row.get("lease_expires_at")
        if expires in (None, ""):
            summary["unleased_processing"].append(job_id)
            continue
        if parse_iso_timestamp(expires) is None:
            summary["invalid_lease"].append(job_id)
            continue
        if not is_lease_expired(expires, now_text):
            summary["not_expired"] += 1
            continue
        outcome = _reclaim_one(db, job_id, attempt_id, now_text, limit)
        if outcome == "pending":
            summary["reclaimed_pending"].append(job_id)
        elif outcome == "final_failed":
            summary["final_failed"].append(job_id)
            job = db.fetchone("SELECT * FROM archive_pdf_job WHERE job_id=?", (job_id,))
            if job is not None:
                from .b_notify import notify_terminal_job

                if notify_terminal_job(db, job, notifier):
                    summary["notified"].append(job_id)
        elif outcome == "skipped":
            summary["skipped"].append(job_id)
        else:
            summary["errors"].append(job_id)
    if any(summary[k] for k in ("reclaimed_pending", "final_failed", "unleased_processing", "invalid_lease", "errors")):
        logger.warning(
            "archive_pdf lease 回收: pending=%d final=%d unleased=%d invalid=%d errors=%d",  # i18n-allow: 内部日志
            len(summary["reclaimed_pending"]),
            len(summary["final_failed"]),
            len(summary["unleased_processing"]),
            len(summary["invalid_lease"]),
            len(summary["errors"]),
        )
    return summary
