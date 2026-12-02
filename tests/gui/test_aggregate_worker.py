# tests/gui/test_aggregate_worker.py
"""B2：聚合搜索 QThread worker 测试。

锁定：
  - UI 线程零网络：`search()` 在子线程执行，结果/异常各只发一次信号；
  - 取消语义：停止后结果丢弃、不再发射业务信号（关窗不崩的底层保证）；
  - 异常被格式化为 UI 可读文本（不裸抛异常对象）。
"""

from __future__ import annotations

import inspect
import threading
import time

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QThread  # noqa: E402

from pilotstd.ui.workers.aggregate import AggregateWorker  # noqa: E402


class FakeService:
    """聚合服务替身：可配置返回值/异常/延迟，并记录调用线程。"""

    def __init__(self, result=None, error=None, delay: float = 0.0) -> None:
        """记录替身行为（默认成功返回 given result）。"""
        self.result = result
        self.error = error
        self.delay = delay
        self.calls: list[tuple[str, object]] = []
        self.thread_names: list[str] = []
        self.entered = threading.Event()
        self.release = threading.Event()
        self.block = False

    def search(self, query: str, max_sites: int | None = None):
        """同步返回预设结果；block=True 时阻塞到 release（测试取消用）。"""
        self.calls.append((query, max_sites))
        self.thread_names.append(threading.current_thread().name)
        self.entered.set()
        if self.block:
            self.release.wait(5)
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.result


def test_run_emits_result_from_worker_thread(qtbot):
    """成功路径：结果信号带回对象，且 `search()` 确实不在测试（UI）线程执行。"""
    sentinel = object()
    service = FakeService(result=sentinel)
    worker = AggregateWorker(service, "GB/T 1-2020")
    with qtbot.waitSignal(worker.result_ready, timeout=5000) as blocker:
        worker.start()
    assert blocker.args == [sentinel]
    assert service.calls == [("GB/T 1-2020", None)]
    # 反例保护：若 search 在调用线程执行就失去"UI 线程零网络"意义
    assert service.thread_names and service.thread_names[0] != threading.current_thread().name
    worker.wait(3000)


def test_run_emits_error_text_without_raising(qtbot):
    """异常路径：转换为 error 文本信号，线程本身不把异常抛给进程。"""
    service = FakeService(error=RuntimeError("boom"))
    worker = AggregateWorker(service, "GB/T 1-2020")
    with qtbot.waitSignal(worker.error, timeout=5000) as blocker:
        worker.start()
    assert "boom" in blocker.args[0]
    worker.wait(3000)


def test_stop_discards_result_without_emitting(qtbot):
    """取消路径：停止后结果到达 → 丢弃、不发 result_ready/error。"""
    service = FakeService(result=object())
    service.block = True
    worker = AggregateWorker(service, "压力容器")
    emitted: list[object] = []
    errors: list[str] = []
    worker.result_ready.connect(emitted.append)
    worker.error.connect(errors.append)
    worker.start()
    assert service.entered.wait(3000), "worker 应进入 search()"
    worker.stop()
    service.release.set()
    qtbot.waitUntil(worker.isFinished, timeout=5000)
    assert emitted == []
    assert errors == []


def test_stop_before_error_does_not_emit(qtbot):
    """取消后即使 search 抛错也不发射 error（窗口已关闭/取消，无接收方）。"""
    service = FakeService(error=RuntimeError("late"))
    service.block = True
    worker = AggregateWorker(service, "x")
    errors: list[str] = []
    worker.error.connect(errors.append)
    worker.start()
    assert service.entered.wait(3000)
    worker.stop()
    service.release.set()
    qtbot.waitUntil(worker.isFinished, timeout=5000)
    assert errors == []


def test_worker_is_qthread_and_requires_service():
    """类型契约：worker 是 QThread 子类，构造即绑定服务与查询。"""
    assert inspect.isclass(AggregateWorker)
    assert issubclass(AggregateWorker, QThread)
    worker = AggregateWorker(FakeService(result=None), "abc", max_sites=3)
    assert worker._max_sites == 3
    assert worker._query == "abc"
