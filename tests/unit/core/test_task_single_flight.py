# tests/unit/core/test_task_single_flight.py
"""周期任务进程级单飞锁（`pilotstd/core/task_single_flight.py`）单元契约。

覆盖：按 task_name 粒度互斥 / 不同任务互不阻塞 / 非重入（同线程二次获取失败）/
异常路径释放 / 只读观测 `is_running` / 误用（未获取就释放、空任务名）放大失败。
"""

from __future__ import annotations

import threading

import pytest

from pilotstd.core import task_single_flight as single_flight


@pytest.fixture(autouse=True)
def _clean_registry():
    """每个用例前后清空锁注册表，避免用例间共享锁对象互相污染。"""
    single_flight.reset()
    yield
    single_flight.reset()


def test_acquire_release_roundtrip() -> None:
    assert single_flight.is_running("unit_task") is False
    assert single_flight.acquire("unit_task") is True
    assert single_flight.is_running("unit_task") is True
    single_flight.release("unit_task")
    assert single_flight.is_running("unit_task") is False


def test_same_thread_second_acquire_fails() -> None:
    """锁**不重入**：同线程二次获取也返回 False（单飞语义，不因调用线程相同而放行）。"""
    assert single_flight.acquire("unit_task") is True
    try:
        assert single_flight.acquire("unit_task") is False
    finally:
        single_flight.release("unit_task")


def test_different_tasks_do_not_block_each_other() -> None:
    """锁粒度=task_name：A 被占用不影响 B。"""
    assert single_flight.acquire("task_a") is True
    try:
        assert single_flight.acquire("task_b") is True
        single_flight.release("task_b")
        assert single_flight.is_running("task_a") is True
        assert single_flight.is_running("task_b") is False
    finally:
        single_flight.release("task_a")


def test_concurrent_acquire_only_one_wins() -> None:
    """多线程同时抢同一任务：**恰好 1 个**成功（进程级单飞的核心断言）。"""
    barrier = threading.Barrier(8)
    winners: list[int] = []
    lock = threading.Lock()

    def _worker(index: int) -> None:
        barrier.wait(5)
        if single_flight.acquire("race_task"):
            with lock:
                winners.append(index)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
        assert not thread.is_alive()

    assert len(winners) == 1, f"应恰好一个赢家，实际 {winners}"
    single_flight.release("race_task")
    assert single_flight.is_running("race_task") is False


def test_acquire_after_owner_released_from_other_thread() -> None:
    """允许跨线程释放（手动触发「请求线程 acquire → 后台线程 release」的交接语义）。"""
    acquired = threading.Event()
    released = threading.Event()

    def _owner() -> None:
        assert single_flight.acquire("handover_task") is True
        acquired.set()
        released.wait(5)

    def _worker() -> None:
        acquired.wait(5)
        single_flight.release("handover_task")

    owner = threading.Thread(target=_owner)
    worker = threading.Thread(target=_worker)
    owner.start()
    worker.start()
    owner.join(5)
    worker.join(5)

    assert single_flight.is_running("handover_task") is False
    assert single_flight.acquire("handover_task") is True
    single_flight.release("handover_task")


def test_single_flight_context_manager_releases_on_exception() -> None:
    with pytest.raises(RuntimeError):
        with single_flight.single_flight("ctx_task") as acquired:
            assert acquired is True
            raise RuntimeError("boom")
    assert single_flight.is_running("ctx_task") is False


def test_single_flight_context_reports_busy() -> None:
    assert single_flight.acquire("ctx_task") is True
    try:
        with single_flight.single_flight("ctx_task") as acquired:
            assert acquired is False
    finally:
        single_flight.release("ctx_task")
    assert single_flight.is_running("ctx_task") is False


def test_release_without_acquire_raises() -> None:
    """未获取就释放属调用方错误：显式抛异常，不静默。"""
    with pytest.raises(RuntimeError):
        single_flight.release("never_acquired")
    assert single_flight.acquire("never_acquired") is True
    single_flight.release("never_acquired")
    with pytest.raises(RuntimeError):
        single_flight.release("never_acquired")


def test_empty_task_name_rejected() -> None:
    with pytest.raises(ValueError):
        single_flight.acquire("   ")
    with pytest.raises(ValueError):
        single_flight.is_running("")
