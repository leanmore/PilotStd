# tests/unit/ui/test_retry_drain.py
"""B0.6 Win retry drain（`pilotstd/ui/runtime/retry_drain.py`）单测。

用 fake timer（不依赖 Qt 事件循环）验证：
- 启动即在线：登记周期 60s + 延迟首个 tick；离线：tick 直接跳过（不发网络请求）；
- 网络恢复触发补一次 drain；引擎未就绪/异常不影响定时器；
- stop 幂等并取消订阅；start 幂等。
"""

from __future__ import annotations

from typing import Any, Callable

import pytest

# 本测试依赖 PyQt6（retry_drain 基于 QTimer）；test-backend 作业不安装 GUI 依赖，
# 必须在导入被测模块之前 importorskip，否则 CI 在 collection 阶段 ImportError（exit 2）。
pytest.importorskip("PyQt6", reason="后端测试作业不含 GUI 依赖（PyQt6）")

from pilotstd.platform.network_state import NetworkSnapshot, NetworkState
from pilotstd.ui.runtime.retry_drain import (
    ONLINE_TRIGGER_DELAY_MS,
    RETRY_DRAIN_INTERVAL_MS,
    STARTUP_FIRST_TICK_DELAY_MS,
    RetryDrain,
)


class FakeTimer:
    """实现 `DrainTimer` 协议的假定时器：只登记回调，由测试手动触发。"""

    def __init__(self) -> None:
        self.periodic: tuple[int, Callable[[], None]] | None = None
        self.oneshots: list[tuple[int, Callable[[], None]]] = []
        self.stopped = False

    def start_periodic(self, msec: int, callback: Callable[[], None]) -> None:
        """登记周期回调。"""
        self.periodic = (msec, callback)
        self.stopped = False

    def start_once(self, msec: int, callback: Callable[[], None]) -> None:
        """登记一次性回调。"""
        self.oneshots.append((msec, callback))

    def stop(self) -> None:
        """标记停止。"""
        self.stopped = True


class FakeNetworkState:
    """可切换状态的网络服务替身（带订阅）。"""

    def __init__(self, state: NetworkState = NetworkState.ONLINE) -> None:
        self.snapshot_value = NetworkSnapshot(state=state)
        self.subscribers: list[Callable[[NetworkSnapshot], None]] = []

    def snapshot(self) -> NetworkSnapshot:
        """返回当前快照。"""
        return self.snapshot_value

    def subscribe(self, callback: Callable[[NetworkSnapshot], None]) -> Callable[[], None]:
        """登记订阅并返回取消函数。"""
        self.subscribers.append(callback)

        def _unsubscribe() -> None:
            if callback in self.subscribers:
                self.subscribers.remove(callback)

        return _unsubscribe

    def emit(self, state: NetworkState) -> None:
        """模拟状态变化广播。"""
        self.snapshot_value = NetworkSnapshot(state=state)
        for callback in list(self.subscribers):
            callback(self.snapshot_value)


class FakeEngine:
    """记录 retry_pending 调用次数的下载引擎替身。"""

    def __init__(self, count: int = 2, error: Exception | None = None) -> None:
        self.count = count
        self.error = error
        self.calls = 0

    def retry_pending(self) -> int:
        """返回预设条数或抛预设异常。"""
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.count


class _Factory:
    """记录创建出的 timer，便于测试手动触发。"""

    def __init__(self, timer: FakeTimer) -> None:
        self.timer = timer
        self.created = 0

    def __call__(self) -> FakeTimer:
        self.created += 1
        return self.timer


def _drain(engine: Any, network: FakeNetworkState) -> tuple[RetryDrain, FakeTimer]:
    """构造启动好的 drain 与 fake timer。"""
    timer = FakeTimer()
    factory = _Factory(timer)
    drain = RetryDrain(
        network_state=network,
        engine_provider=lambda: engine,
        timer_factory=factory,
    )
    drain.start()
    return drain, timer


class TestLifecycle:
    """启动/停止。"""

    def test_start_registers_periodic_and_startup_delay(self) -> None:
        """启动即在线：周期 60s + 延迟首个 tick（不占启动）。"""
        engine = FakeEngine()
        drain, timer = _drain(engine, FakeNetworkState(NetworkState.ONLINE))
        assert timer.periodic is not None
        assert timer.periodic[0] == RETRY_DRAIN_INTERVAL_MS
        assert timer.oneshots and timer.oneshots[0][0] == STARTUP_FIRST_TICK_DELAY_MS
        assert engine.calls == 0
        assert drain.running is True

    def test_start_offline_does_not_schedule_startup_tick(self) -> None:
        """启动即离线：不登记首个 tick（周期 tick 会自行跳过）。"""
        drain, timer = _drain(FakeEngine(), FakeNetworkState(NetworkState.OFFLINE))
        assert timer.periodic is not None
        assert timer.oneshots == []
        assert drain.running is True

    def test_start_idempotent(self) -> None:
        """重复 start 不创建第二个定时器/不重复订阅。"""
        network = FakeNetworkState()
        timer = FakeTimer()
        factory = _Factory(timer)
        drain = RetryDrain(network_state=network, engine_provider=FakeEngine, timer_factory=factory)
        drain.start()
        drain.start()
        assert factory.created == 1
        assert len(network.subscribers) == 1

    def test_stop_unsubscribes_and_stops(self) -> None:
        """stop 后不再消费且取消订阅。"""
        network = FakeNetworkState()
        drain, timer = _drain(FakeEngine(), network)
        drain.stop()
        assert timer.stopped is True
        assert network.subscribers == []
        assert drain.running is False


class TestTicks:
    """周期消费。"""

    def test_online_tick_drains(self) -> None:
        """在线 tick 调 retry_pending 并累计统计。"""
        engine = FakeEngine(count=3)
        drain, timer = _drain(engine, FakeNetworkState(NetworkState.ONLINE))
        assert timer.periodic is not None
        timer.periodic[1]()
        assert engine.calls == 1
        assert drain.ticks == 1
        assert drain.drained == 3

    def test_lifecycle_callbacks_passed_to_retry_pending(self) -> None:
        """OBS-02：有队列时 start 报进行中；finish 收到统计供 UI 写终态。"""
        class _StatusEngine(FakeEngine):
            def retry_pending(self, *, on_start=None, on_finish=None):
                self.calls += 1
                if on_start is not None:
                    on_start(1)
                if on_finish is not None:
                    on_finish("stats-sentinel")
                return 1

        events = []
        timer = FakeTimer()
        drain = RetryDrain(
            network_state=FakeNetworkState(),
            engine_provider=lambda: _StatusEngine(),
            timer_factory=lambda: timer,
            on_start=lambda n: events.append(("start", n)),
            on_finish=lambda stats: events.append(("finish", stats)),
        )
        drain.start()
        assert timer.periodic is not None
        timer.periodic[1]()
        assert events == [("start", 1), ("finish", "stats-sentinel")]
        assert drain.ticks == 1 and drain.drained == 1

    def test_offline_tick_skips(self) -> None:
        """离线 tick 不调用引擎（暂停消费，不发网络请求）。"""
        engine = FakeEngine()
        drain, timer = _drain(engine, FakeNetworkState(NetworkState.OFFLINE))
        assert timer.periodic is not None
        timer.periodic[1]()
        assert engine.calls == 0
        assert drain.ticks == 0

    def test_unknown_snapshot_none_tick_skips(self) -> None:
        """未知（snapshot=None）按 docstring 的未知=不消费：绝不调用 retry_pending。"""
        class _UnknownNetwork(FakeNetworkState):
            def snapshot(self) -> Any:
                return None

        engine = FakeEngine()
        drain, timer = _drain(engine, _UnknownNetwork())
        assert timer.periodic is not None
        timer.periodic[1]()
        assert engine.calls == 0
        assert drain.ticks == 0

    def test_three_network_states_only_online_drains(self) -> None:
        """显式三态矩阵：None/False 不调用；只有 True 调用 retry_pending。"""
        cases = [
            (None, 0),
            (NetworkSnapshot(state=NetworkState.OFFLINE), 0),
            (NetworkSnapshot(state=NetworkState.ONLINE), 1),
        ]
        for snapshot, expected in cases:
            class _StateNetwork(FakeNetworkState):
                def snapshot(self) -> Any:
                    return snapshot

            engine = FakeEngine(count=1)
            drain, timer = _drain(engine, _StateNetwork())
            assert timer.periodic is not None
            timer.periodic[1]()
            assert engine.calls == expected

    def test_engine_not_ready_skips(self) -> None:
        """引擎未就绪时安全跳过。"""
        drain, timer = _drain(None, FakeNetworkState())
        assert timer.periodic is not None
        timer.periodic[1]()
        assert drain.ticks == 0

    def test_engine_error_swallowed(self) -> None:
        """retry_pending 抛异常不得让定时器崩溃（计数不增、不抛出）。"""
        drain, timer = _drain(FakeEngine(error=RuntimeError("db locked")), FakeNetworkState())
        assert timer.periodic is not None
        timer.periodic[1]()
        assert drain.ticks == 0

    def test_reentrancy_guard(self) -> None:
        """重入保护：tick 执行中再次触发不会并发消费。"""

        class _ReentrantEngine(FakeEngine):
            def __init__(self, drain_ref: list[Any]) -> None:
                super().__init__()
                self.drain_ref = drain_ref

            def retry_pending(self) -> int:
                self.calls += 1
                timer = self.drain_ref[1]
                assert timer.periodic is not None
                timer.periodic[1]()  # 模拟同一时刻再次触发
                return 1

        holder: list[Any] = []
        timer = FakeTimer()
        drain = RetryDrain(
            network_state=FakeNetworkState(),
            engine_provider=lambda: _ReentrantEngine(holder),
            timer_factory=lambda: timer,
        )
        holder.extend([drain, timer])
        drain.start()
        assert timer.periodic is not None
        timer.periodic[1]()
        assert drain.ticks == 1


class TestRecovery:
    """网络恢复事件。"""

    def test_online_transition_schedules_drain(self) -> None:
        """恢复在线时补一次延迟 drain（design §四 5s 内消费积压）。"""
        network = FakeNetworkState(NetworkState.OFFLINE)
        drain, timer = _drain(FakeEngine(), network)
        before = len(timer.oneshots)
        network.emit(NetworkState.ONLINE)
        assert len(timer.oneshots) == before + 1
        assert timer.oneshots[-1][0] == ONLINE_TRIGGER_DELAY_MS
        timer.oneshots[-1][1]()
        assert drain.ticks == 1

    def test_offline_transition_no_extra_drain(self) -> None:
        """切到离线不触发额外 drain。"""
        network = FakeNetworkState(NetworkState.ONLINE)
        _drain(FakeEngine(), network)
        oneshots_before = None
        # 重新取 timer：_drain 返回已含；直接断言订阅回调不排一次性任务
        timer = FakeTimer()
        drain = RetryDrain(network_state=network, engine_provider=FakeEngine, timer_factory=lambda: timer)
        drain.start()
        oneshots_before = len(timer.oneshots)
        network.emit(NetworkState.OFFLINE)
        assert len(timer.oneshots) == oneshots_before

    def test_request_drain_before_start_noop(self) -> None:
        """未启动时请求 drain 不抛异常（早于 manager 就绪的调用路径）。"""
        drain = RetryDrain(network_state=FakeNetworkState(), engine_provider=FakeEngine)
        drain.request_drain(0)


@pytest.mark.parametrize("state", [NetworkState.DEGRADED, NetworkState.OFFLINE])
def test_non_online_states_are_paused(state: NetworkState) -> None:
    """非在线态（degraded/offline）一律暂停消费，等真正恢复再补。"""
    engine = FakeEngine()
    drain, timer = _drain(engine, FakeNetworkState(state))
    assert timer.periodic is not None
    timer.periodic[1]()
    assert engine.calls == 0
    assert drain.ticks == 0
