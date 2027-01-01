"""Win 日期输入控件显示格式与 locale（GOV-11）。

- 显示格式从当前语言日期模板推导（zh: yyyy/MM/dd、en: MM/dd/yyyy）；
- 日历弹窗显式 QLocale，不随系统 locale 漂移；
- 存储/读取始终 ISO `yyyy-MM-dd`，切换显示语言不改值。
"""

from __future__ import annotations

import os
import shutil
import tempfile

import pytest
from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import QDateEdit

from pilotstd import i18n
from pilotstd.ui.date_inputs import (
    ISO_DATE_FORMAT,
    apply_date_input_display,
    display_format,
    locale_for_language,
)


@pytest.mark.parametrize(
    ("lang", "expected"),
    [("zh_CN", "yyyy/MM/dd"), ("zh_TW", "yyyy/MM/dd"), ("en", "MM/dd/yyyy")],
)
def test_display_format_follows_app_language(lang: str, expected: str) -> None:
    """显示格式由当前语言日期模板推导，不写死 yyyy-MM-dd。"""
    assert display_format(lang) == expected
    with i18n.language(lang):
        assert display_format() == expected


@pytest.mark.parametrize(
    ("lang", "locale_name"),
    [("zh_CN", "zh_CN"), ("zh_TW", "zh_TW"), ("en", "en_US")],
)
def test_locale_is_explicit_per_language(lang: str, locale_name: str) -> None:
    """QLocale 由应用语言显式映射，不跟随系统 locale。"""
    assert locale_for_language(lang).name() == locale_name
    with i18n.language(lang):
        assert locale_for_language().name() == locale_name


def test_locale_falls_back_to_zh_cn_for_unknown_language() -> None:
    """未知语言回退 zh_CN，避免日历 locale 为空/随系统。"""
    assert locale_for_language("xx_XX").name() == "zh_CN"


def test_apply_date_input_display_sets_format_locale_and_keeps_iso_value(qapp) -> None:
    """配置显示格式/日历 locale；日期值仍按 ISO `yyyy-MM-dd` 读写。"""
    edit = QDateEdit()
    edit.setCalendarPopup(True)
    edit.setDate(QDate(2026, 1, 15))

    with i18n.language("en"):
        apply_date_input_display(edit)
        assert edit.displayFormat() == "MM/dd/yyyy"
        assert edit.locale().name() == "en_US"
        calendar = edit.calendarWidget()
        assert calendar is not None and calendar.locale().name() == "en_US"
        # 存储/提交值不随显示格式变化
        assert edit.date().toString(ISO_DATE_FORMAT) == "2026-01-15"

    # 切回中文语言重新应用：显示格式变，值不变；读取仍用固定 ISO 格式
    apply_date_input_display(edit)
    assert edit.displayFormat() == "yyyy/MM/dd"
    assert edit.locale().name() == "zh_CN"
    edit.setDate(QDate.fromString("2026-01-15", ISO_DATE_FORMAT))
    assert edit.date() == QDate(2026, 1, 15)


def test_settings_since_date_input_follows_language_and_saves_iso(qapp) -> None:
    """设置页起始日期控件：en 下显示 MM/dd/yyyy、locale en_US；保存仍写 ISO。"""
    from pilotstd.core.config import ConfigManager
    from pilotstd.ui.pages.settings._core import SettingsPage

    tmp = tempfile.mkdtemp(prefix="pilotstd_gov11_")
    page = None
    try:
        cfg = ConfigManager(filepath=os.path.join(tmp, "config.json"))
        with i18n.language("en"):
            page = SettingsPage(cfg)
            h = page._handler
            h._io.load_all_configs()
            widget = h._announce_since_date
            assert widget is not None
            assert widget.displayFormat() == "MM/dd/yyyy"
            assert widget.locale().name() == "en_US"
            h._announce_since_unlimited_cb.setChecked(False)
            widget.setDate(QDate(2026, 1, 15))
            h._io.save_all_configs()
            assert cfg.get("announcement.since_date") == "2026-01-15"
    finally:
        if page is not None:
            page.close()
            page.deleteLater()
        shutil.rmtree(tmp, ignore_errors=True)


def test_announce_check_start_date_follows_language(window, qtbot, monkeypatch) -> None:
    """公告检查对话框起始日期控件：按应用语言显示格式/locale，读取仍为 ISO。"""
    from pilotstd.ui.core.handlers import _announce as announce_mod

    class _Signal:
        def connect(self, _slot) -> None:
            pass

    class _FakeWorker:
        def __init__(self, *args, **kwargs) -> None:
            self.progress = _Signal()
            self.finished_signal = _Signal()
            self.error = _Signal()

        def start(self) -> None:
            pass

        def stop(self) -> None:
            pass

    monkeypatch.setattr(announce_mod, "AnnounceWorker", _FakeWorker)
    monkeypatch.setattr(announce_mod, "try_begin_announcement_run", lambda: True)
    monkeypatch.setattr(announce_mod, "end_announcement_run", lambda: None)
    monkeypatch.setattr(announce_mod.BaseDialog, "exec", lambda self: 0)
    window._config.set("announcement.since_date", "2026-01-15")
    handler = announce_mod.AnnounceUIHandler(window._mgr, window._config, window)
    with i18n.language("en"):
        handler.run_dialog()
        widget = handler._ann_start_date
        assert widget is not None
        assert widget.displayFormat() == "MM/dd/yyyy"
        assert widget.locale().name() == "en_US"
        assert widget.date().toString(ISO_DATE_FORMAT) == "2026-01-15"
