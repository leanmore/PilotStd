# tests/gui/test_e2e_announce.py
"""E2E 测试 — AnnounceUIHandler.check_guard 核心路径。"""

from __future__ import annotations

import pytest


@pytest.mark.e2e
def test_check_guard_returns_true_when_enabled(window, qtbot):
    """check_guard: A 本机公告开启即可继续，B Web 开关不参与互斥。

    B 同时开启也必须返回 True，双开关是独立功能开关。
    """
    window._config.set("announcement.enabled", True)
    window._config.set("query.use_announcement_match", True)
    handler = window._core.announce
    assert handler.check_guard() is True


@pytest.mark.e2e
def test_check_guard_returns_false_when_disabled(window, qtbot):
    """check_guard: A 本机关闭 → 弹窗 + 返回 False。

    即使 B Web 开关开启，关闭的 A 也不得抓取或使用本机公告。
    """
    window._config.set("announcement.enabled", False)
    window._config.set("query.use_announcement_match", True)
    handler = window._core.announce
    # QMessageBox.information 已被 conftest monkeypatch 为返回 Ok
    result = handler.check_guard()
    assert result is False
