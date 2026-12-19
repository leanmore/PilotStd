"""WIN-ANN Win 本地公告后台采集：启动一次 + 每小时，单飞，退出/关闭开关即停。"""

from __future__ import annotations

import logging
import threading
from typing import Any, Callable

from PyQt6.QtCore import QTimer

from ..qt_lifecycle import stop_worker_gracefully
from ..workers import AnnounceWorker

logger = logging.getLogger(__name__)
ANNOUNCEMENT_AUTO_INTERVAL_MS = 3600 * 1000  # 仅固定每小时周期，避免把采集频率与界面交互绑定。
# 进程内租约由手动对话框与后台共享；只防并发，不保存跨进程任务状态。
_RUN_LOCK = threading.Lock()


def try_begin_announcement_run() -> bool:
    """手动/后台共享的非阻塞单飞租约；任一已在跑时另一路径直接跳过。"""
    return _RUN_LOCK.acquire(blocking=False)


def end_announcement_run() -> None:
    """释放单飞租约；只有持有者调用，重复释放由锁自身忽略。"""
    try:
        _RUN_LOCK.release()
    except RuntimeError as exc:  # 重复释放仅告警不抛出，避免退出清理二次调用打断关窗流程。
        logger.warning("announcement single-flight lease release ignored: %s", exc)


def announcement_run_active() -> bool:
    """供 UI 判断后台采集是否占用单飞租约。"""
    return _RUN_LOCK.locked()


class AnnouncementAutoCollector:
    """只负责调度本地公告采集；不参与 Web/本机查询选源，也不改下载/查询流程。"""

    def __init__(
        self,
        mgr: Any,
        config: Any,
        parent: Any = None,
        *,
        interval_ms: int = ANNOUNCEMENT_AUTO_INTERVAL_MS,
        timer_factory: Callable[[], Any] | None = None,
        worker_factory: Callable[..., Any] | None = None,
        on_changed: Callable[[], None] | None = None,
    ) -> None:
        self._mgr = mgr
        self._config = config
        self._parent = parent
        self._interval_ms = int(interval_ms)
        self._timer_factory = timer_factory or self._default_timer
        self._worker_factory = worker_factory or (
            lambda m, since_date, parent, backfill=False: AnnounceWorker(
                m, since_date=since_date, parent=parent, backfill=backfill
            )
        )
        self._on_changed = on_changed
        self._timer: Any = None
        self._worker: Any = None
        self._stopped = False
        # None=普通增量；字符串（包括空串不限）表示设置改早后排队的一次回填。
        self._backfill_pending: str | None = None

    def _default_timer(self) -> Any:
        timer = QTimer(self._parent)
        timer.setInterval(self._interval_ms)
        timer.timeout.connect(self._tick)
        return timer

    @property
    def running(self) -> bool:
        """周期调度是否已启动且未停止。"""
        return self._timer is not None and not self._stopped

    def start(self) -> None:
        """启动时立即检查一次并启动每小时周期；开关关闭时只挂定时器不抓取。"""
        # 已有定时器时不重建，保证 start 幂等，避免多周期并发触发。
        if self._timer is not None:
            return
        self._stopped = False
        self._timer = self._timer_factory()
        if hasattr(self._timer, "setInterval") and not hasattr(self._timer, "isActive"):
            self._timer.setInterval(self._interval_ms)
        self._timer.start(self._interval_ms)
        self._tick()

    def _tick(self) -> None:
        """周期触发：A 关闭/已有采集/未就绪时跳过；真正有待抓才占租约。"""
        # 已停止/未就绪/本采集器已有 worker 都跳过，避免退出后抢跑或同路径重入。
        if self._stopped or self._mgr is None or self._worker is not None:
            return
        if not bool(self._config.get("announcement.enabled", False)):  # 仅 A 开才抓；A 关不产生网络。
            return
        if not try_begin_announcement_run():
            # 手动或其他后台正在采集：跳过本周期，不排队、不并发。
            logger.info("announcement auto: another fetch is running, skip this tick")
            return
        try:
            backfill = self._backfill_pending is not None
            since = self._backfill_pending if backfill else str(self._config.get("announcement.since_date", "") or "")
            self._backfill_pending = None
            worker = self._worker_factory(self._mgr, since, self._parent, backfill=backfill)
            worker.finished_signal.connect(self._on_worker_finished)
            worker.error.connect(self._on_worker_error)
            self._worker = worker
            worker.start()
        except Exception:
            end_announcement_run()
            self._worker = None
            logger.exception("announcement auto: failed to start worker")
            raise

    def _on_worker_error(self, msg: str) -> None:
        """后台抓取错误只记日志，不抢前台弹窗；正常终态仍由 finished 收口。"""
        logger.warning("announcement auto fetch error: %s", msg)

    def request_backfill(self, since: str) -> None:
        """设置改早时排一次按新日期越过检查点的幂等回填；正在采集则留到本周期结束。"""
        self._backfill_pending = str(since or "")
        if self._worker is None and self.running:
            self._tick()

    def _on_worker_finished(self) -> None:
        """只释放本采集器持有的租约并清空引用，下一周期可再次启动。"""
        if self._worker is None:
            return
        self._worker = None
        end_announcement_run()
        if self._on_changed is not None:
            self._on_changed()

    def stop(self) -> None:
        """退出或关闭 A：停周期并协作式停止在跑 worker，等待结束后不留后台抓取。"""
        self._stopped = True
        if self._timer is not None:
            self._timer.stop()
            self._timer = None
        worker = self._worker
        if worker is not None:
            # 退出/关闭 A：先置停止标志再协作等待，避免留下仍在跑的后台抓取。
            worker.stop()
            try:
                if hasattr(worker, "isRunning"):
                    stop_worker_gracefully(
                        worker,
                        signals=(worker.progress, worker.finished_signal, worker.error),
                        timeout_ms=5000,
                    )
            finally:
                if self._worker is worker:
                    self._worker = None
                    end_announcement_run()
