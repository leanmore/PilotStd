"""归档 PDF B 队列的后台 worker（进程内单例守护线程）。

只负责轮询/消费 PENDING 作业；入队由归档钩子完成，执行由 index_pdf 完成。Web 与
Win 在应用启动时调用 start_queue_worker；测试/CLI 可直接调用 drain_pending_jobs。
"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from .b_queue import drain_pending_jobs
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
) -> None:
    """轮询消费；空队列时等待 poll_interval，异常后继续而不是让线程退出。"""
    while not stop.is_set():
        try:
            summary = drain_pending_jobs(db, limit=batch_size, ocr=ocr, clock=clock)
            if summary.errors:
                # i18n-allow: 内部日志
                logger.warning("archive_pdf worker 本轮有未收口作业: %s", ",".join(summary.errors))
        except Exception:
            # 数据库短暂不可用/异常不能杀死后台消费线程；记录后按轮询间隔继续，避免任务永久停摆。
            # i18n-allow: 内部日志
            logger.exception("archive_pdf worker 轮询异常")
        stop.wait(max(0.5, poll_interval))


def start_queue_worker(
    db: Any,
    cfg: Any = None,
    *,
    poll_interval: float | None = None,
    batch_size: int | None = None,
    ocr: Any = None,
    clock: Callable[[], str] | None = None,
) -> bool:
    """启动进程内单例 worker；已运行/队列或 worker 被配置关闭时返回 False。"""
    global _thread, _stop
    settings = queue_settings(cfg)
    if not settings.enabled or not settings.worker_enabled:
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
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


def queue_worker_running() -> bool:
    """worker 是否正在运行（启动/健康检查/测试断言用）。"""
    thread = _thread
    return bool(thread is not None and thread.is_alive())
