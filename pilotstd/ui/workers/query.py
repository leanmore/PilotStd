# 项目//工作者/查询脚本—，从工作者脚本拆分
# 分隔
# 后台查询线程：调用业务门面的批量查询方法，通过信号通知用户界面。
import logging
import time as _time
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from ...core.notification.context import NotificationContext
from ..errors import format_ui_error
from ._common import (
    _WORKER_BATCH_SIZE,
    _WORKER_FLUSH_INTERVAL,
    WorkerAborted,
    _log_progress,
    _pct,
    check_stop,
    wait_pause_or_abort,
)

logger = logging.getLogger(__name__)


# ──：查询线程──


class QueryWorker(QThread):
    """后台查询线程 — 调用业务门面的批量查询方法。"""

    progress = pyqtSignal(int)
    result_ready = pyqtSignal(int, object)
    batch_ready = pyqtSignal(list)
    finished_signal = pyqtSignal(list)
    error = pyqtSignal(str)

    def __init__(
        self,
        manager: Any,
        parsed_list: Any,
        pause_event: Any = None,
        site: str | None = None,
        force_refresh: bool = False,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._mgr = manager
        self.parsed_list = parsed_list
        self._pause_event = pause_event
        self._site = site
        self._force_refresh = force_refresh
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> None:
        """在线程中执行流式查询，逐条发射结果并批量发射。
        try/finally 保证任何退出路径都恰好发射一次 finished_signal。
        """
        results: list[Any] = []
        _result_batch: list[Any] = []
        _sent_indices: set[int] = set()
        _t_start = _time.monotonic()
        try:
            _last_log = _t_start
            _last_flush = _t_start

            def on_result(idx: int, result: Any) -> None:
                """单条结果就绪时发射信号 + 累计批次。"""
                nonlocal _result_batch, _last_flush, _sent_indices
                check_stop(self)  # #17a：单条粒度中断检查点（中止底层查询流）
                _result_batch.append((idx, result))
                _sent_indices.add(idx)
                self.result_ready.emit(idx, result)
                now = _time.monotonic()
                if len(_result_batch) >= _WORKER_BATCH_SIZE or now - _last_flush >= _WORKER_FLUSH_INTERVAL:
                    self.batch_ready.emit(_result_batch)
                    _result_batch = []
                    _last_flush = now

            def on_progress(current: int, total: int) -> None:
                """更新查询进度，每 15 秒输出阶段日志。"""
                nonlocal _last_log
                check_stop(self)  # #17a
                wait_pause_or_abort(self._pause_event, self)
                percent = _pct(current, total)
                self.progress.emit(percent)
                now = _time.monotonic()
                if now - _last_log >= 15:
                    _log_progress(logger, "查询", current, total, _t_start)  # i18n-allow: 进度日志标签
                    _last_log = now

            if self._pause_event is not None:
                self._mgr.set_pause_event(self._pause_event)
            results, _stats = self._mgr.query_stream(
                self.parsed_list,
                on_progress=on_progress,
                on_result=on_result,
                site=self._site,
                force_refresh=self._force_refresh,
                # 桌面单用户模式，user_id 固定 1；多用户桌面需从登录态取
                context=NotificationContext(scope="system"),
            )
            # 只有正常跑完且至少有一条结果快照才记录；未收录/站点失败也是结果对象，照记。
            if results:
                try:
                    self._mgr.record_local_query_history(
                        self.parsed_list, results, site=self._site or "", force_refresh=self._force_refresh
                    )
                except Exception:
                    # 历史只是附加能力，落库失败只告警，不能让已完成的查询回报成失败。
                    logger.warning("本机查询历史写入失败", exc_info=True)  # i18n-allow: 内部日志
        except WorkerAborted:
            logger.info("[QueryWorker] 收到停止请求，已在中止点退出")
        except Exception as e:
            self.error.emit(format_ui_error(e))
        finally:
            _elapsed = _time.monotonic() - _t_start
            logger.info("[QueryWorker] elapsed=%.1fs results=%d", _elapsed, len(results))
            if not self._stopped and not self.isInterruptionRequested():
                remaining = [(i, r) for i, r in enumerate(results) if r is not None and i not in _sent_indices]
                if _result_batch:
                    self.batch_ready.emit(_result_batch)
                if remaining:
                    self.batch_ready.emit(remaining)
            self.finished_signal.emit(results)
