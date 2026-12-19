# 项目//工作者/扫描脚本—，从工作者脚本拆分
# 分隔
# 后台扫描线程：文件遍历+解析在后台执行，主线程只更新用户界面。
import logging
import time as _time
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from ...core.notification.context import NotificationContext
from ..errors import format_ui_error
from ._common import WorkerAborted, _log_progress, check_stop, wait_pause_or_abort

logger = logging.getLogger(__name__)


class ScanWorker(QThread):
    """后台扫描线程：文件遍历+解析在后台执行，主线程只更新 UI。"""

    progress = pyqtSignal(int, int)
    batch_ready = pyqtSignal(list)
    finished_signal = pyqtSignal(int, int)
    error = pyqtSignal(str)

    def __init__(self, mgr: Any, root_path: str, pause_event: Any = None, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._root_path = root_path
        self._pause_event = pause_event
        self._stopped = False
        self.unrecognized: list[str] = []

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> None:
        """在线程中执行流式扫描，节流发射进度信号防止事件队列撑爆。
        try/finally 保证任何退出路径（正常/异常/提前返回）都恰好发射一次 finished_signal。
        """
        parsed_count = 0
        failed_count = 0
        _t_start = _time.monotonic()
        self.unrecognized = []
        try:
            _last_log = _t_start
            _last_signal = _t_start

            def on_batch(batch_rows: Any) -> None:
                """每批解析结果就绪时的回调，发射 batch_ready 信号。"""
                check_stop(self)  # #17a：中止底层流，而不是只跳过本次发射
                self.batch_ready.emit(batch_rows)

            def on_progress(cur: int, total: int) -> None:
                nonlocal _last_log, _last_signal
                check_stop(self)  # #17a：单条粒度中断检查点
                wait_pause_or_abort(self._pause_event, self)
                now = _time.monotonic()
                # 节流：每50个文件/每500/最后一批才发射一次信号，防止事件队列撑爆
                if cur % 50 == 0 or cur == total or now - _last_signal >= 0.5:
                    self.progress.emit(cur, total)
                    _last_signal = now
                if now - _last_log >= 15:
                    _log_progress(logger, "扫描", cur, total, _t_start)  # i18n-allow: 进度日志标签
                    _last_log = now

            def on_failed(failed_files: list[dict[str, str]]) -> None:
                """扫描元数据回传：把 handler 已判定的不可识别路径交给结果页。"""
                self.unrecognized = [
                    str(item.get("path", "")) for item in failed_files if item.get("path")
                ]

            parsed = self._mgr.scan_stream(
                self._root_path,
                on_progress=on_progress,
                on_batch=on_batch,
                on_failed=on_failed,
                # 桌面单用户模式，user_id 固定 1；多用户桌面需从登录态取
                context=NotificationContext(scope="system"),
            )
            parsed_count = len(parsed)
            failed_count = len(self.unrecognized)
        except WorkerAborted:
            logger.info("[ScanWorker] 收到停止请求，已在中止点退出")
        except Exception as e:
            self.error.emit(format_ui_error(e))
            failed_count = 1
        finally:
            _elapsed = _time.monotonic() - _t_start
            logger.info("[ScanWorker] elapsed=%.1fs success=%d failed=%d", _elapsed, parsed_count, failed_count)
            self.finished_signal.emit(parsed_count, failed_count)
