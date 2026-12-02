# tests/test_notification_aggregator_bridge.py
"""V1/V5：Qt 桥从 Core 迁出后的行为契约。

- Core 聚合器不再 import PyQt6（静态判定 + 无 QApplication 也能构造/回调）；
- 未注入调度器时同步直调（CLI/服务端/无头环境可运行）；
- 注入调度器后由宿主决定何时执行（Desktop=QTimer.singleShot 回主线程）；
- `platform/desktop_bridge.py` 的安装与同步回退。
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from pilotstd.core.notification_aggregator import NotificationAggregator

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _restore_aggregator_state():
    """保存/恢复单例状态，避免污染其他通知相关用例。"""
    agg = NotificationAggregator()
    saved = (agg._on_show, agg._post_to_main_thread, agg._paused, agg._paused_until, list(agg._warning_errors))
    yield
    agg._on_show = saved[0]
    agg._post_to_main_thread = saved[1]
    agg._paused = saved[2]
    agg._paused_until = saved[3]
    agg._warning_errors = saved[4]


def _message(level: str = "info") -> SimpleNamespace:
    """构造 `_on_new_flush` 需要的最小消息对象。"""
    return SimpleNamespace(level=level, title="Scan Complete", body="3 files")


class TestNoQtInCore:
    """V1 证据：Core 聚合器不得再出现 PyQt6 import。"""

    def test_module_source_has_no_qt_import(self):
        source = (ROOT / "pilotstd/core/notification_aggregator.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
        assert not any(m == "PyQt6" or m.startswith("PyQt6.") for m in modules)

    def test_constructor_works_without_injected_bridge(self):
        agg = NotificationAggregator()
        assert hasattr(agg, "set_post_to_main_thread")


class TestDispatch:
    """注入点语义。"""

    def test_sync_dispatch_when_no_bridge(self):
        agg = NotificationAggregator()
        agg.set_post_to_main_thread(None)
        shown: list[tuple[str, str, str]] = []
        agg._on_show = lambda title, body, level: shown.append((title, body, level))
        agg._on_new_flush(_message(), [])
        assert len(shown) == 1
        assert shown[0][2] == "info"

    def test_deferred_dispatch_when_bridge_injected(self):
        agg = NotificationAggregator()
        deferred: list = []
        agg.set_post_to_main_thread(deferred.append)
        shown: list[tuple[str, str, str]] = []
        agg._on_show = lambda title, body, level: shown.append((title, body, level))
        agg._on_new_flush(_message(), [])
        assert shown == []  # 尚未在主线程执行
        deferred[0]()
        assert len(shown) == 1


class TestDesktopBridge:
    """platform/desktop_bridge.py 安装与回退。"""

    def test_install_sets_handler_on_fake_aggregator(self):
        from pilotstd.platform.desktop_bridge import install_desktop_bridge

        class _FakeAggregator:
            def __init__(self) -> None:
                self.handler = object()

            def set_post_to_main_thread(self, handler) -> None:
                self.handler = handler

        fake = _FakeAggregator()
        assert install_desktop_bridge(fake) is True
        assert callable(fake.handler)

    def test_install_returns_false_without_hook(self):
        from pilotstd.platform.desktop_bridge import install_desktop_bridge

        assert install_desktop_bridge(object()) is False

    def test_sync_fallback_without_qt_event_loop(self):
        """无 QApplication 时桥必须同步执行，保证无头环境通知不丢。"""
        from pilotstd.platform.desktop_bridge import qt_post_to_main_thread

        try:
            from PyQt6.QtCore import QCoreApplication
        except ImportError:
            called: list[int] = []
            qt_post_to_main_thread(lambda: called.append(1))
            assert called == [1]
            return
        if QCoreApplication.instance() is not None:
            pytest.skip("已有 Qt 事件循环，同步回退分支不适用")
        called = []
        qt_post_to_main_thread(lambda: called.append(1))
        assert called == [1]
