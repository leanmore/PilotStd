# tests/unit/platform/test_network_state.py
"""B0.6 网络三态服务（`pilotstd/platform/network_state.py`）状态机单测。

覆盖设计 §二 的转移矩阵：
- 系统断网立即 `offline`；探测恢复先 `degraded(recovering)`、连续成功达阈值才回 `online`；
- 仅站点失败 → `degraded(partial)`；站点连续成功达阈值 → `online`；
- 站点失败 TTL 衰减；手动重试清空失败集合；订阅/取消订阅；
- 探测源可注入（Linux CI offscreen 不碰真实网络）；Qt 不可用时回退 socket 探测。
"""

from __future__ import annotations

import pytest

from pilotstd.platform import network_state as ns


class _FakeProbe:
    """可切换在线/离线的探测替身。"""

    def __init__(self, online: bool = True) -> None:
        self.online = online
        self.calls = 0

    def probe(self) -> bool:
        """返回预设状态并计数。"""
        self.calls += 1
        return self.online


class _FakeClock:
    """可推进时钟（TTL 测试用）。"""

    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        """返回当前假时间。"""
        return self.now

    def advance(self, seconds: float) -> None:
        """推进假时间。"""
        self.now += seconds


@pytest.fixture
def clock() -> _FakeClock:
    """固定起点假时钟。"""
    return _FakeClock()


@pytest.fixture
def probe() -> _FakeProbe:
    """默认在线探测替身。"""
    return _FakeProbe()


def _service(probe: _FakeProbe, clock: _FakeClock, **kwargs: object) -> ns.NetworkStateService:
    """构造注入替身的状态服务。"""
    return ns.NetworkStateService(probe=probe, clock=clock, **kwargs)


class TestInitialAndProbe:
    """初始态与系统探测。"""

    def test_initial_online(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """未探测前默认在线（探测失败不阻断业务）。"""
        snapshot = _service(probe, clock).snapshot()
        assert snapshot.state is ns.NetworkState.ONLINE
        assert snapshot.reason == ns.REASON_OK
        assert snapshot.is_online is True

    def test_system_offline_immediately(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """系统探测失败一次即 `offline`（不等抖动阈值）。"""
        probe.online = False
        snapshot = _service(probe, clock).probe_now()
        assert snapshot.state is ns.NetworkState.OFFLINE
        assert snapshot.reason == ns.REASON_SYSTEM_OFFLINE
        assert snapshot.is_offline is True

    def test_recovery_requires_two_successes(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """恢复先 degraded(recovering)，连续成功 2 次才 online。"""
        service = _service(probe, clock)
        probe.online = False
        service.probe_now()
        probe.online = True
        first = service.probe_now()
        assert first.state is ns.NetworkState.DEGRADED
        assert first.reason == ns.REASON_RECOVERING
        second = service.probe_now()
        assert second.state is ns.NetworkState.ONLINE

    def test_probe_restores_after_transient_blip(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """单次探测失败后同次数成功即可恢复（探测正常路径）。"""
        service = _service(probe, clock)
        probe.online = False
        service.probe_now()
        probe.online = True
        service.probe_now()
        assert service.probe_now().state is ns.NetworkState.ONLINE


class TestSiteFeedback:
    """站点失败/成功反馈。"""

    def test_site_failure_degrades(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """仅站点失败（系统在线）→ degraded(partial)，列出站点与原因。"""
        snapshot = _service(probe, clock).notify_site_result("std_gov", False, reason="timeout")
        assert snapshot.state is ns.NetworkState.DEGRADED
        assert snapshot.reason == ns.REASON_PARTIAL
        assert snapshot.failed_sites == ("std_gov",)
        assert dict(snapshot.failed_reasons)["std_gov"] == "timeout"

    def test_site_success_after_threshold_online(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """站点失败清空后需连续成功达阈值才撤销降级。"""
        service = _service(probe, clock)
        service.notify_site_result("std_gov", False, reason="timeout")
        first = service.notify_site_result("std_gov", True)
        assert first.state is ns.NetworkState.DEGRADED
        second = service.notify_site_result("std_gov", True)
        assert second.state is ns.NetworkState.ONLINE
        assert second.failed_sites == ()

    def test_probe_failure_overrides_site_degraded(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """系统断网的优先级高于站点降级：直接 offline。"""
        service = _service(probe, clock)
        service.notify_site_result("std_gov", False, reason="timeout")
        probe.online = False
        snapshot = service.probe_now()
        assert snapshot.state is ns.NetworkState.OFFLINE
        assert snapshot.failed_sites == ("std_gov",)

    def test_empty_site_name_maps_unknown(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """站点名为空时用 unknown 键，避免失败信息被静默丢弃。"""
        snapshot = _service(probe, clock).notify_site_result("", False, reason="connection")
        assert snapshot.failed_sites == (ns.REASON_UNKNOWN,)

    def test_site_failure_ttl_expires(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """站点失败超过 TTL 自动衰减回在线（偶发失败不永久挂横幅）。"""
        service = _service(probe, clock, site_failure_ttl=10.0)
        service.notify_site_result("std_gov", False, reason="timeout")
        clock.advance(11.0)
        assert service.snapshot().state is ns.NetworkState.ONLINE


class TestRetryAndSubscription:
    """手动重试与订阅广播。"""

    def test_retry_all_clears_and_probes(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """手动重试清空站点失败集合并立即探测。"""
        service = _service(probe, clock)
        service.notify_site_result("std_gov", False, reason="timeout")
        calls_before = probe.calls
        snapshot = service.retry_all()
        assert probe.calls == calls_before + 1
        assert snapshot.state is ns.NetworkState.ONLINE
        assert snapshot.failed_sites == ()

    def test_subscribe_broadcast_and_unsubscribe(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """状态变化广播订阅者，取消订阅后不再收到。"""
        service = _service(probe, clock)
        received: list[ns.NetworkSnapshot] = []
        unsubscribe = service.subscribe(received.append)
        probe.online = False
        service.probe_now()
        assert [item.state for item in received] == [ns.NetworkState.OFFLINE]
        unsubscribe()
        probe.online = True
        service.probe_now()
        assert len(received) == 1

    def test_subscriber_exception_does_not_break_service(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """单个订阅者抛错不得影响状态机与其它订阅者。"""
        service = _service(probe, clock)
        received: list[ns.NetworkSnapshot] = []

        def _boom(_snapshot: ns.NetworkSnapshot) -> None:
            raise RuntimeError("ui crashed")

        service.subscribe(_boom)
        service.subscribe(received.append)
        probe.online = False
        assert service.probe_now().state is ns.NetworkState.OFFLINE
        assert received

    def test_report_system_state(self, probe: _FakeProbe, clock: _FakeClock) -> None:
        """外部上报系统状态（如系统事件源）也能驱动三态。"""
        service = _service(probe, clock)
        assert service.report_system_state(False).state is ns.NetworkState.OFFLINE
        service.report_system_state(True)
        assert service.report_system_state(True).state is ns.NetworkState.ONLINE


class TestProbes:
    """探测源实现（可注入，测试环境禁止真实网络）。"""

    def test_socket_probe_any_success(self) -> None:
        """任意目标连通即在线。"""
        closed: list[object] = []

        class _Conn:
            def close(self) -> None:
                closed.append(self)

        def _connect(address: tuple[str, int], timeout: float) -> _Conn:
            if address[0] == "1.1.1.1":
                return _Conn()
            raise OSError("unreachable")

        assert ns.SocketNetworkProbe(connect=_connect).probe() is True
        assert closed

    def test_socket_probe_all_failed(self) -> None:
        """全部目标失败返回离线。"""

        def _connect(_address: tuple[str, int], _timeout: float) -> object:
            raise OSError("down")

        assert ns.SocketNetworkProbe(connect=_connect).probe() is False

    def test_qt_probe_falls_back_when_unavailable(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Qt 探测不可用时回退注入的降级探测源。"""
        fallback = _FakeProbe(online=True)
        qt_probe = ns.QtNetworkProbe(fallback=fallback)
        monkeypatch.setattr(qt_probe, "_ensure_loaded", lambda: False)
        assert qt_probe.probe() is True
        assert fallback.calls == 1

    def test_test_environment_uses_assumed_online(self) -> None:
        """测试环境（PYTEST_RUNNING=1）不发起真实探测，恒在线。"""
        assert isinstance(ns.default_probe(), ns.AssumedOnlineProbe)
        assert ns.default_probe().probe() is True

    def test_singleton_accessor(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """进程级单例可替换/复位（UI 与 handler 共享同一份状态）。"""
        fake = ns.NetworkStateService(probe=_FakeProbe(), clock=_FakeClock())
        monkeypatch.setattr(ns, "_default_service", None)
        assert ns.get_network_state() is ns.get_network_state()
        ns.set_network_state(fake)
        assert ns.get_network_state() is fake
        ns.set_network_state(None)
        assert ns.get_network_state() is not fake

    def test_socket_probe_defaults_match_legacy_hardcoding(self) -> None:
        """默认探测目标/超时与改造前硬编码逐字一致（不配置时行为不变）。"""
        probe = ns.SocketNetworkProbe()
        assert probe._targets == (("223.5.5.5", 443), ("1.1.1.1", 443))
        assert probe._timeout == 1.5

    def test_default_probe_uses_injected_settings(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`default_probe(settings)` 把目标/超时透传给 socket 降级探测。"""
        from pilotstd.platform.network_probe_config import ProbeSettings

        monkeypatch.setattr(ns, "is_test_environment", lambda: False)
        settings = ProbeSettings(targets=(("10.0.0.9", 8443),), timeout_seconds=0.7, interval_seconds=9.0)
        probe = ns.default_probe(settings)
        assert isinstance(probe, ns.QtNetworkProbe)
        fallback = probe._fallback
        assert isinstance(fallback, ns.SocketNetworkProbe)
        assert fallback._targets == (("10.0.0.9", 8443),)
        assert fallback._timeout == 0.7

    def test_service_stores_probe_settings(self) -> None:
        """服务创建时快照探测参数，供 UI 决定周期（interval）与诊断展示。"""
        from pilotstd.platform.network_probe_config import ProbeSettings

        settings = ProbeSettings(targets=(("h", 1),), timeout_seconds=0.5, interval_seconds=8.0)
        service = ns.NetworkStateService(probe=_FakeProbe(), clock=_FakeClock(), probe_settings=settings)
        assert service.probe_settings is settings
        assert service.probe_settings.interval_seconds == 8.0

    def test_singleton_uses_settings_only_on_first_creation(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """`get_network_state(settings)` 只在首次创建生效（后续调用不热替换）。"""
        from pilotstd.platform.network_probe_config import ProbeSettings

        monkeypatch.setattr(ns, "_default_service", None)
        settings = ProbeSettings(targets=(("first", 1),), timeout_seconds=1.0, interval_seconds=7.0)
        service = ns.get_network_state(probe_settings=settings)
        assert service.probe_settings is settings
        # 已有实例时再传不同参数不替换（UI/handler 共享同一份状态）
        other = ProbeSettings(targets=(("second", 2),), interval_seconds=99.0)
        assert ns.get_network_state(probe_settings=other) is service
        assert service.probe_settings.targets == (("first", 1),)
        ns.set_network_state(None)

