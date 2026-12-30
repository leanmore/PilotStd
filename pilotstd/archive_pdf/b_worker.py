"""归档 PDF B 队列的后台 worker（进程内单例守护线程）。

只负责轮询/消费 PENDING 与到期重试作业；入队由归档钩子完成，执行由 index_pdf
完成。Web 与 Win 在应用启动时调用 start_queue_worker；测试/CLI 可直接调用
drain_pending_jobs。M4 起：启动时回收过期 lease；消费时传递终态通知回调与
lease/心跳参数；关闭时 stop_queue_worker 幂等停止并等待。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from pilotstd.core.time_utils import iso_now

from .b_lease import (
    DEFAULT_RENEW_INTERVAL_SECONDS,
    recover_expired_leases,
)
from .b_queue import drain_pending_jobs
from .b_retry import MAX_ATTEMPTS
from .b_settings import queue_settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop: threading.Event | None = None


def _loop(
    db: Any,
    stop: threading.Event,
    poll_interval: float,
    batch_size: int,
    ocr: Any,
    clock: Callable[[], str] | None,
    notifier: Callable[[str, dict[str, Any]], None] | None,
    retry_now: Callable[[], str] | None,
    lease_ttl_seconds: int | None,
    lease_renew_interval_seconds: float | None,
) -> None:
    """轮询消费；空队列时等待 poll_interval，异常后继续而不是让线程退出。"""
    while not stop.is_set():
        try:
            summary = drain_pending_jobs(
                db,
                limit=batch_size,
                ocr=ocr,
                clock=clock,
                notifier=notifier,
                retry_now=retry_now,
                lease_ttl_seconds=lease_ttl_seconds,
                lease_renew_interval_seconds=lease_renew_interval_seconds,
            )
            if summary.errors:
                # i18n-allow: 内部日志
                logger.warning("archive_pdf worker 本轮有未收口作业: %s", ",".join(summary.errors))
            if summary.fenced_job_ids:
                # i18n-allow: 内部日志
                logger.warning("archive_pdf worker 本轮忽略已失效尝试: %s", ",".join(summary.fenced_job_ids))
        except Exception:
            # 数据库短暂不可用/异常不能杀死后台消费线程；记录后按轮询间隔继续，避免任务永久停摆。
            # i18n-allow: 内部日志
            logger.exception("archive_pdf worker 轮询异常")
        stop.wait(max(0.05, poll_interval))


def _run_startup_recovery(
    db: Any,
    *,
    notifier: Callable[[str, dict[str, Any]], None] | None,
    retry_now: Callable[[], str] | None,
    clock: Callable[[], str] | None,
) -> None:
    """worker 启动时回收过期 lease；异常只告警，不阻断 worker 启动。"""
    try:
        summary = recover_expired_leases(
            db,
            now_fn=retry_now or clock or iso_now,
            notifier=notifier,
            max_attempts=MAX_ATTEMPTS,
        )
        if summary.get("reclaimed_pending") or summary.get("final_failed") or summary.get("errors"):
            # i18n-allow: 内部日志
            logger.info(
                "archive_pdf 启动 lease 回收: pending=%d final=%d notified=%d "  # i18n-allow: 内部日志
                "unleased=%d invalid=%d errors=%d",
                len(summary.get("reclaimed_pending", [])),
                len(summary.get("final_failed", [])),
                len(summary.get("notified", [])),
                len(summary.get("unleased_processing", [])),
                len(summary.get("invalid_lease", [])),
                len(summary.get("errors", [])),
            )
    # 启动期 lease 回收失败只告警，不阻断 worker 启动，避免归档队列停摆。
    except Exception:
        # i18n-allow: 内部日志
        logger.warning("archive_pdf 启动 lease 回收失败（worker 仍启动）", exc_info=True)


def start_queue_worker(
    db: Any,
    cfg: Any = None,
    *,
    poll_interval: float | None = None,
    batch_size: int | None = None,
    ocr: Any = None,
    clock: Callable[[], str] | None = None,
    notifier: Callable[[str, dict[str, Any]], None] | None = None,
    retry_now: Callable[[], str] | None = None,
    lease_ttl_seconds: int | None = None,
    lease_renew_interval_seconds: float | None = None,
    recover_expired: bool = True,
) -> bool:
    """启动进程内单例 worker；已运行/队列或 worker 被配置关闭时返回 False。"""
    global _thread, _stop
    settings = queue_settings(cfg)
    # 队列或 worker 关闭时直接返回 False，避免后台线程空转。
    if not settings.enabled or not settings.worker_enabled:
        return False
    with _lock:
        # 已有存活线程则不复建，保证单例，避免重复消费同一作业。
        if _thread is not None and _thread.is_alive():
            return False
        if recover_expired:
            _run_startup_recovery(db, notifier=notifier, retry_now=retry_now, clock=clock)
        stop = threading.Event()
        thread = threading.Thread(
            target=_loop,
            args=(
                db,
                stop,
                poll_interval if poll_interval is not None else settings.poll_interval_seconds,
                batch_size if batch_size is not None else settings.batch_size,
                ocr,
                clock,
                notifier,
                retry_now,
                lease_ttl_seconds,
                lease_renew_interval_seconds
                if lease_renew_interval_seconds is not None
                else DEFAULT_RENEW_INTERVAL_SECONDS,
            ),
            daemon=True,
            name="archive-pdf-b-worker",
        )
        _stop = stop
        _thread = thread
        thread.start()
    # i18n-allow: 内部日志
    logger.info("archive_pdf worker 已启动: poll=%.1fs batch=%d", settings.poll_interval_seconds, settings.batch_size)
    return True


def stop_queue_worker(timeout: float = 5.0) -> None:
    """停止并等待 worker；应用关闭/测试清理用，幂等。"""
    global _thread, _stop
    with _lock:
        stop = _stop
        thread = _thread
        _stop = None
        _thread = None
    if stop is not None:
        stop.set()
    if thread is not None and thread.is_alive():
        thread.join(timeout=timeout)
        if thread.is_alive():
            # i18n-allow: 内部日志
            logger.warning("archive_pdf worker 在 %.1fs 内未退出（守护线程；等待中的 lease 由下次启动回收）", timeout)


def queue_worker_running() -> bool:
    """worker 是否正在运行（启动/健康检查/测试断言用）。"""
    thread = _thread
    return bool(thread is not None and thread.is_alive())
