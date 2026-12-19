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
