# 模块：项目/界面/工作者/聚合搜索
"""聚合搜索后台线程（Win B2，0.253.0）。

UI 线程零网络：窗口只收集输入与渲染结果，``AggregationService.search()`` 在本
QThread 内执行。并发闸门/单站超时/总预算（默认 12s）由 Core 服务负责，本线程
**不重复实现**，只做「一次查询 → 一次结果」的桥接。

取消语义（协作式，绝不 ``terminate()``）：
- ``stop()`` 置停止标志并 ``requestInterruption()``，但不会打断已进入 Core 的单站
  请求（服务硬预算内自然结束）；
- 结果/异常到达时若已停止 → 丢弃、不再发射任何业务信号，窗口关闭后不会崩；
- 窗口侧用 ``qt_lifecycle.stop_worker_gracefully`` 先断信号再等线程退出。
"""

from __future__ import annotations

import contextvars
import logging
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from ..errors import format_ui_error

logger = logging.getLogger(__name__)

# 停止后仍等待 Core 返回的最长时间（毫秒）：服务总预算 12s，留 1s 余量给线程调度
STOP_WAIT_MS = 13000
# 本地正文检索只查本机 SQLite，正常远快于网络；等待上限只用于关窗/取消时兜底，
# 超时由 qt_lifecycle 转保活等待，绝不强杀线程。
LOCAL_STOP_WAIT_MS = 3000


class AggregateWorker(QThread):
    """执行一次聚合检索的后台线程（不排队；重复搜索由窗口先停旧线程）。"""

    # 结果对象为 Core 的 `AggregateResult`（dataclass，跨线程按值传递）
    result_ready = pyqtSignal(object)
    # UI 可读错误文本（已脱敏/格式化，不裸抛异常对象）
    error = pyqtSignal(str)

    def __init__(
        self,
        service: Any,
        query: str,
        max_sites: int | None = None,
        parent: Any = None,
    ) -> None:
        """记录服务与输入；服务由 Desktop 工厂构造，测试可注入同形替身。"""
        super().__init__(parent)
        self._service = service
        self._query = str(query or "")
        self._max_sites = max_sites
        self._stopped = False
        # P2-03/P3-07：QThread 不继承 ContextVar 语言；在 UI 线程捕获后在线程内执行，
        # 使 worker 中的 tr()/format_ui_error() 与界面语言一致（不再恒为默认 zh_CN）。
        self._context = contextvars.copy_context()

    def stop(self) -> None:
        """协作式取消：置停止标志并请求中断，已发出的 Core 请求由其预算自然结束。"""
        self._stopped = True
        self.requestInterruption()

    def run(self) -> None:
        """在线程内调用 Core 聚合服务；正常/失败/取消三条路径都只发一次信号。"""
        self._context.run(self._run)

    def _run(self) -> None:
        """run() 的上下文内执行体（保留 UI 线程的语言等 ContextVar 值）。"""
        try:
            result = self._service.search(self._query, max_sites=self._max_sites)
        except Exception as exc:  # noqa: BLE001 - 线程边界：异常必须转成 UI 可读文本
            if self._aborted():
                logger.info("AggregateWorker aborted before error: %s", exc)
                return
            logger.warning("aggregate search failed: %s", exc)
            self.error.emit(format_ui_error(exc))
            return
        if self._aborted():
            logger.info("AggregateWorker aborted, discard result")
            return
        self.result_ready.emit(result)

    def _aborted(self) -> bool:
        """是否已请求停止（兼容测试替身没有 interruption 接口的情况）。"""
        if self._stopped:
            return True
        try:
            requested = bool(self.isInterruptionRequested())
        except RuntimeError:  # Qt 对象已析构：按已停止处理
            requested = True
        return requested


class LocalPdfSearchWorker(QThread):
    """执行一次本地正文检索的后台线程（只读 SQLite；不联网、不写库/文件）。"""

    # 命中列表（`list[dict]` 或 `list[LocalPdfHit]`）；跨线程按值传递
    result_ready = pyqtSignal(object)
    # UI 可读错误文本（已脱敏/格式化，不裸抛异常对象）
    error = pyqtSignal(str)
    # 覆盖率/B 作业状态快照（dict 或 None）；辅助信息，失败不阻断命中
    coverage_ready = pyqtSignal(object)

    def __init__(
        self, search_fn: Any, query: str, parent: Any = None, coverage_fn: Any = None
    ) -> None:
        """记录检索回调与输入；回调由面板注入（默认走 `search_local_pdf_text`）。"""
        super().__init__(parent)
        self._search_fn = search_fn
        self._query = str(query or "")
        self._coverage_fn = coverage_fn
        self._stopped = False
        # P2-03/P3-07：捕获 UI 线程语言上下文；超时/错误详情与界面语言一致。
        self._context = contextvars.copy_context()

    def stop(self) -> None:
        """协作式取消：置停止标志并请求中断；SQLite 查询由自身自然返回。"""
        self._stopped = True
        self.requestInterruption()

    def run(self) -> None:
        """在线程内调用本地检索；正常/失败/取消三条路径都只发一次信号。"""
        self._context.run(self._run)

    def _run(self) -> None:
        """run() 的上下文内执行体（保留 UI 线程的语言等 ContextVar 值）。"""
        try:
            hits = self._search_fn(self._query)
        except Exception as exc:  # noqa: BLE001 - 线程边界：异常必须转成 UI 可读文本
            if self._aborted():
                logger.info("LocalPdfSearchWorker aborted before error: %s", exc)
                return
            logger.warning("local pdf search failed: %s", exc)
            self.error.emit(format_ui_error(exc))
            return
        if self._aborted():
            logger.info("LocalPdfSearchWorker aborted, discard result")
            return
        coverage = None
        if self._coverage_fn is not None:
            try:
                coverage = self._coverage_fn()
            except Exception as exc:  # noqa: BLE001 - 覆盖率只是辅助信息，失败不阻断命中
                logger.warning("local pdf coverage failed: %s", exc)
        if self._aborted():
            logger.info("LocalPdfSearchWorker aborted, discard coverage")
            return
        self.result_ready.emit(hits)
        if self._coverage_fn is not None:
            self.coverage_ready.emit(coverage)

    def _aborted(self) -> bool:
        """是否已请求停止（兼容测试替身没有 interruption 接口的情况）。"""
        if self._stopped:
            return True
        try:
            requested = bool(self.isInterruptionRequested())
        except RuntimeError:  # Qt 对象已析构：按已停止处理
            requested = True
        return requested


__all__ = ["AggregateWorker", "LocalPdfSearchWorker", "STOP_WAIT_MS", "LOCAL_STOP_WAIT_MS"]
