# tests/gui/test_network_banner.py
"""B0.6 桌面端网络底座接线（三态横幅 / 状态栏 / 离线下载排队）。

验收点（设计 §四/§七）：
- online 无横幅；degraded 黄条列失败站点与原因；offline 红条「离线模式（只读）」；
- 状态栏永久标签随三态变化；
- 横幅「重试」→ 调 `retry_all()`；
- offline 点击下载 → 任务进本地排队表（不启动下载 Worker），网络恢复后可继续。
"""

from __future__ import annotations

from typing import Any

from pilotstd.i18n import _
from pilotstd.models import ParsedStdInfo
from pilotstd.platform.network_state import NetworkSnapshot, NetworkState
from pilotstd.platform.offline_queue import OfflineDownloadQueue


class _FakeService:
    """可控网络服务替身（快照/重试调用记录）。"""

    def __init__(self, snapshot: NetworkSnapshot) -> None:
        self._snapshot = snapshot
        self.retry_calls = 0

    def snapshot(self) -> NetworkSnapshot:
        """返回预设快照。"""
        return self._snapshot

    def retry_all(self) -> NetworkSnapshot:
        """记录重试调用并返回在线快照。"""
        self.retry_calls += 1
        self._snapshot = NetworkSnapshot(state=NetworkState.ONLINE)
        return self._snapshot


def _degraded_snapshot() -> NetworkSnapshot:
    """带失败站点与原因的降级快照。"""
    return NetworkSnapshot(
        state=NetworkState.DEGRADED,
        reason="partial",
        failed_sites=("std_gov",),
        failed_reasons=(("std_gov", "timeout"),),
    )


def _parsed(number: int = 1) -> ParsedStdInfo:
    """最小可排队任务。"""
    return ParsedStdInfo(
        raw_filename=f"GB {number}-2020.pdf",
        logical_code="GB",
        number=number,
        year=2020,
        source_name=f"GB {number}-2020.pdf",
    )


def test_degraded_banner_lists_failed_sites(window) -> None:
    """degraded：黄色横幅显示失败站点与原因，状态栏同步。"""
    window._apply_network_snapshot(_degraded_snapshot())
    assert window._network_banner.isVisible() is True
    message = window._network_banner.message
    assert "std_gov" in message
    assert network_reason_text("timeout") in message
    assert window._network_status_label.text() == _("network.state.degraded")


def test_offline_banner_read_only(window) -> None:
    """offline：红色横幅显示只读提示。"""
    window._apply_network_snapshot(NetworkSnapshot(state=NetworkState.OFFLINE, reason="system_offline"))
    assert window._network_banner.isVisible() is True
    assert window._network_banner.message == _("network.banner.offline")
    assert window._network_status_label.text() == _("network.state.offline")
    assert window._network_banner.retry_button.isVisible() is True


def test_online_hides_banner(window, tmp_path) -> None:
    """online：横幅消失（无横幅 = 正常），离线排队表为空时不启动下载。"""
    # 避免恢复路径触碰真实 data 目录的排队文件
    window._core.download._offline._offline_queue_instance = OfflineDownloadQueue(path=str(tmp_path / "q.json"))
    window._apply_network_snapshot(NetworkSnapshot(state=NetworkState.OFFLINE, reason="system_offline"))
    assert window._network_banner.isVisible() is True
    window._apply_network_snapshot(NetworkSnapshot(state=NetworkState.ONLINE))
    assert window._network_banner.isVisible() is False
    assert window._network_status_label.text() == _("network.state.online")


def test_retry_button_calls_retry_all(window) -> None:
    """横幅「重试」按钮触发服务 retry_all()（并回到在线）。"""
    fake = _FakeService(_degraded_snapshot())
    window._network_state = fake
    window._apply_network_snapshot(_degraded_snapshot())
    window._network_banner.retry_button.click()
    assert fake.retry_calls == 1
    assert window._network_banner.isVisible() is False


def test_offline_download_enqueues(window, tmp_path, monkeypatch) -> None:
    """offline 点击下载：任务写入本地排队表，不启动下载 Worker。"""
    handler = window._core.download
    handler._offline._network_state = _FakeService(NetworkSnapshot(state=NetworkState.OFFLINE, reason="system_offline"))
    queue = OfflineDownloadQueue(path=str(tmp_path / "q.json"))
    handler._offline._offline_queue_instance = queue
    monkeypatch.setattr(handler, "prepare_download", lambda: (True, [_parsed(1), _parsed(2)]))
    started: list[Any] = []
    monkeypatch.setattr(handler, "_start_download_worker", lambda items: started.append(items))
    handler.on_download()
    assert started == []
    assert queue.size() == 2
    assert handler.has_offline_queue() is True


def test_resume_offline_queue_starts_download(window, tmp_path, monkeypatch) -> None:
    """网络恢复：drain 排队并交给下载 Worker（恢复条数返回）。"""
    handler = window._core.download
    queue = OfflineDownloadQueue(path=str(tmp_path / "q.json"))
    queue.enqueue([_parsed(1), _parsed(2)])
    handler._offline._offline_queue_instance = queue
    started: list[list[Any]] = []
    monkeypatch.setattr(handler, "_start_download_worker", lambda items: started.append(items))
    assert handler.resume_offline_queue() == 2
    assert [item.number for item in started[0]] == [1, 2]
    assert queue.size() == 0


def network_reason_text(reason: str) -> str:
    """三语原因文案（避免测试写死中文）。"""
    from pilotstd.core import network_errors

    return network_errors.reason_text(reason)


def test_banner_message_is_str(qapp):
    """`message` 属性必须返回 str（CI mypy no-any-return 修复的回归）。"""
    from pilotstd.ui.widgets.network_banner import NetworkBanner

    banner = NetworkBanner()
    banner.show_state("degraded", "部分站点不可用", retry_visible=False)
    assert isinstance(banner.message, str)
    banner.deleteLater()


def test_banner_uses_semantic_tokens_and_follows_theme(qapp):
    """v0.263.0：横幅三态配色来自语义令牌（文字 *Text / 底色 *Bg / 描边基色），随主题切换。

    旧实现写死 #fef3c7/#f59e0b/#92400e/#fee2e2/#ef4444/#7f1d1d，切主题不变且与 Web 漂移。
    """
    from pilotstd.ui import tokens_generated as T
    from pilotstd.ui.theme_state import set_theme
    from pilotstd.ui.widgets.network_banner import NetworkBanner

    banner = NetworkBanner()
    set_theme("light")
    try:
        banner.show_state("degraded", "deg")
        light_qss = banner.styleSheet()
        assert T.color("light", "warnText") in light_qss
        assert T.color("light", "warningBg") in light_qss
        assert T.color("light", "warning") in light_qss
        assert "#fef3c7" not in light_qss, "仍有旧写死琥珀底色"

        set_theme("dark")
        banner.show_state("offline", "off")
        dark_qss = banner.styleSheet()
        assert T.color("dark", "dangerText") in dark_qss
        assert T.color("dark", "dangerBg") in dark_qss
        assert T.color("dark", "surface") not in dark_qss  # 未误把 surface 当横幅色
    finally:
        set_theme("light")
        banner.deleteLater()


def test_banner_unknown_level_has_empty_style(qapp):
    """未知级别不着色（与线上一致：不抛异常、不写死兜底色）。"""
    from pilotstd.ui.widgets.network_banner import NetworkBanner

    banner = NetworkBanner()
    try:
        banner.show_state("weird", "x")
        assert banner.styleSheet() == ""
    finally:
        banner.deleteLater()

def test_first_probe_delay_uses_central_constant() -> None:
    """首探延迟引用 `pilotstd/ui/timing.py` 常量，不再散落魔数（2026-12-04 收口）。"""
    from pilotstd.ui import timing
    from pilotstd.ui.main_window.parts import _network_ops

    assert _network_ops.FIRST_NETWORK_PROBE_DELAY_MS == timing.FIRST_NETWORK_PROBE_DELAY_MS
    assert not hasattr(_network_ops, "_FIRST_PROBE_DELAY_MS")


def test_probe_timer_interval_follows_config(window) -> None:
    """周期探测间隔来自 `network.probe_interval_seconds`（默认 5s）。"""
    from pilotstd.platform.network_probe_config import probe_settings_from_config

    settings = probe_settings_from_config(window._config)
    assert settings.interval_seconds == 5.0
    assert window._network_probe_timer.interval() == int(settings.interval_seconds * 1000)
