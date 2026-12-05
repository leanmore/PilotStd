# 模块：项目//工作者/_脚本
# 共享工具函数、常量、数据类—从工作者脚本拆分
# 分隔
# 所有共用的批量处理常量、进度工具和日志处理器。

import logging
import time as _time
from dataclasses import dataclass
from typing import Any

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QApplication, QTextEdit

from pilotstd.core.logger import _TagFormatter

from ...models import ParsedStdInfo

logger = logging.getLogger(__name__)

# 批量处理常量
_WORKER_BATCH_SIZE = 50
_WORKER_FLUSH_INTERVAL = 0.5
_ANNOUNCEMENT_BATCH_SIZE = 20

# 暂停等待切片：既保证"暂停中收到停止能退出"，又不空转 CPU（技术债 #`17a`）
_PAUSE_SLICE_S = 0.2


# ── 可中断原语（技术债 #`17a`）────────────────────────────────────────────
# 背景：停止信号原先只让回调"闭嘴"（`if self._stopped: return`），底层
# `manager.*_stream()` 循环并不知道要停，仍会跑完全部条目 → `stop_worker_gracefully`
# 5 秒超时 → 只能保活（#`17b` 已接受的代价）。这里把"闭嘴"升级为"在检查点抛异常终止流"。


class WorkerAborted(BaseException):
    """协作式中断：worker 收到停止请求后，用它在下一个检查点终止底层流。

    刻意继承 `BaseException`（与 `KeyboardInterrupt`、`SystemExit` 同类）：
    服务层存在"单条失败就继续跑"的兜底写法——例 `manager/facade/_organize.py:106-123`
    把 `on_result` 包在 `try/except Exception` 内，若本异常继承 `Exception`，它会被吞掉、
    底层流继续跑完，中断即失效。控制流异常不应被通用兜底捕获。
    """


def check_stop(worker: Any) -> None:
    """中断检查点：`stop()` 或 `requestInterruption()` 已置位时抛出 WorkerAborted。

    必须在"每个处理单元"处调用（回调或循环体），使底层 `*_stream` 以单条粒度退出；
    只 `return` 不会终止底层循环，线程会一直跑到流自然结束。
    """
    if getattr(worker, "_stopped", False) or worker.isInterruptionRequested():
        raise WorkerAborted()


def wait_pause_or_abort(pause_event: Any, worker: Any) -> None:
    """可中断的暂停等待：每 `_PAUSE_SLICE_S` 秒检查一次停止请求。

    原实现是无超时 `pause_event.wait()`：用户在暂停状态下取消/关窗时该 wait
    永不返回，线程必然走超时保活路径。
    """
    if pause_event is None:
        return
    while not pause_event.wait(_PAUSE_SLICE_S):
        check_stop(worker)


# ── 进度计算 ──


def _pct(cur: int, total: int) -> int:
    """cur/total → 0-100 百分比。零除返回0。所有Worker共用。"""
    return int(cur / total * 100) if total > 0 else 0


def _should_log_progress(last_log: float, interval: float = 15.0) -> bool:
    """距上次日志输出已超过 interval 秒时返回 True。"""
    return _time.monotonic() - last_log >= interval


def _log_progress(logr: Any, label: str, current: int, total: int, t_start: float) -> None:
    """输出阶段性进度日志（供各 Worker 在循环中调用）。"""
    elapsed = _time.monotonic() - t_start
    pct_val = int(current / total * 100) if total > 0 else 0
    # i18n-allow: 进度日志格式（非 UI 文案）
    logr.info("%s: %d/%d (%d%%) 已耗时 %.0f秒", label, current, total, pct_val, elapsed)


# ──：表格行更新数据类──


@dataclass
class RowUpdate:
    """工作表格行更新数据，替代 _add_table_row 的十参数签名。"""

    seq: int
    parsed: ParsedStdInfo
    work_status: str = ""
    effect_status: str = ""
    implement_date: str = ""
    std_name_override: str = ""
    responsible_dept: str = ""
    publish_date: str = ""
    is_adopted: bool = False
    total: int = 0


# ──：日志→重定向──


class LogHandler(logging.Handler, QObject):
    """将 logging 输出重定向到 QTextEdit，跨线程安全，批量写入防信号洪峰。"""

    _log_signal = pyqtSignal(str)

    def __init__(self, widget: QTextEdit) -> None:
        logging.Handler.__init__(self)
        QObject.__init__(self)
        self.widget: QTextEdit | None = widget
        self._closed = False
        self.setFormatter(_TagFormatter())
        self._log_signal.connect(self._append_text, Qt.ConnectionType.QueuedConnection)  # type: ignore[call-arg]
        self.setLevel(logging.DEBUG)
        self._buf: list[str] = []
        self._buf_timer = QTimer()
        self._buf_timer.setSingleShot(True)
        self._buf_timer.setInterval(200)
        self._buf_timer.timeout.connect(self._flush)

    def close(self) -> None:
        """在 Qt 对象销毁前关闭处理器，释放 Qt 引用。

        防御 C++ 对象已被 Qt 析构（atexit 期间先于 logging shutdown 触发），
        避免 RuntimeError 淹没 CI 日志。

        NEW-40：必须**停掉批量刷新定时器**。原实现只置 `_closed` / 清 `widget`，
        定时器仍在跑 —— `_flush` 虽已防 `_closed`，但 QTimer 对象与它持有的
        QObject 引用不会释放，且 handler 关闭后仍可能被 timeout 触发一次。
        """
        self._closed = True
        # 先停定时器（在触碰 `self` 的 Qt 状态之前，避免定时器回调与 `close` 竞争）
        try:
            if self._buf_timer is not None:
                self._buf_timer.stop()
                self._buf_timer.timeout.disconnect(self._flush)
        except (RuntimeError, TypeError) as e:
            # 定时器或其 C++ 对象已析构：无需再停，记录后继续清理
            logger.info("stop buf timer failed in close(): %s", e)  # i18n-allow: 内部诊断日志
        try:
            _sip = __import__("PyQt6.sip", fromlist=["isdeleted"])
            if hasattr(_sip, "isdeleted") and _sip.isdeleted(self):
                self.widget = None
                return
        except (AttributeError, ImportError) as e:
            logger.debug("PyQt6.sip unavailable in close(), using fallback: %s", e)
        self.widget = None
        try:
            logging.getLogger().removeHandler(self)
        except Exception as e:
            logger.debug("removeHandler failed in close(): %s", e)

    # ── 批量刷新缓冲区 ──

    def _flush(self) -> None:
        """将缓冲区中的日志批量写入 QTextEdit 并滚动到底部。"""
        if self._closed or not self._buf:
            return
        try:
            w = self.widget
            if w is None:
                self._buf.clear()
                return
            w.append("\n".join(self._buf))
            sb = w.verticalScrollBar()
            if sb is not None:
                sb.setValue(sb.maximum())
        except RuntimeError:
            self._closed = True
            self.widget = None
        self._buf.clear()

    # ── 追加日志到缓冲区 ──

    def _append_text(self, msg: str) -> None:
        """将单条日志追加到缓冲区，触发批量刷新定时器。"""
        if self._closed:
            return
        self._buf.append(msg)
        if not self._buf_timer.isActive():
            self._buf_timer.start()

    # ──.接口──

    def emit(self, record: Any) -> None:
        """logging.Handler 的 emit 接口：格式化日志记录并线程安全地追加。"""
        if self._closed:
            return
        try:
            msg = self.format(record)
            from PyQt6.QtCore import QThread as _QThread

            app = QApplication.instance()
            if app is not None and _QThread.currentThread() == app.thread():
                self._append_text(msg)
            else:
                self._log_signal.emit(msg)
        except RuntimeError:
            self._closed = True
            self.widget = None

    def flush(self) -> None:
        """logging.Handler 的 flush 接口：立即刷新缓冲区。"""
        if self._closed:
            return
        try:
            self._flush()
        except RuntimeError:
            self._closed = True
            self.widget = None


# ── 安全关闭日志 ──


def flush_logs() -> None:
    """在 Qt 销毁前安全关闭 logging，避免 atexit 访问已析构对象。"""
    logging.shutdown()
