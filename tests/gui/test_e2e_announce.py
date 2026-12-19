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


# WIN-ANN source UI tests moved from tests/unit/ui (executed by test-gui-unit)
"""WIN-ANN 界面：来源/本机更新时间/Web未配置 三语可见文案（不启动真实窗口）。"""

from types import SimpleNamespace
from unittest.mock import MagicMock

from pilotstd.i18n import language
from pilotstd.ui.main_window.parts._announcement_ops import _refresh_announcement_source_ui


def _obj(state):
    return SimpleNamespace(
        _announcement_source_label=MagicMock(),
        _mgr=SimpleNamespace(get_announcement_source_state=lambda: state),
    )


def test_source_labels_and_local_update_in_three_languages():
    for locale, web_text, local_text, none_text, uncon_text, updated_prefix in [
        ("zh_CN", "公告来源: Web 实时", "公告来源: 本机", "公告来源: 无", "公告来源: Web 未配置", "本机公告更新时间"),
        ("zh_TW", "公告來源: Web 即時", "公告來源: 本機", "公告來源: 無", "公告來源: Web 未設定", "本機公告更新時間"),
        (
            "en",
            "Announcement source: live web",
            "Announcement source: local",
            "Announcement source: none",
            "Announcement source: Web not configured",
            "Local announcements updated",
        ),
    ]:
        with language(locale):
            for source, expected in [("web", web_text), ("local", local_text), ("none", none_text)]:
                obj = _obj({"source": source, "web_unconfigured": False, "local_updated_at": "2026-12-19T10:00:00Z"})
                _refresh_announcement_source_ui(obj)
                text = obj._announcement_source_label.setText.call_args.args[0]
                assert expected in text and updated_prefix in text and "2026-12-19T10:00:00Z" in text
            obj = _obj({"source": "none", "web_unconfigured": True, "local_updated_at": ""})
            _refresh_announcement_source_ui(obj)
            text = obj._announcement_source_label.setText.call_args.args[0]
            assert uncon_text in text
