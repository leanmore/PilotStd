"""Win 日期输入控件（QDateEdit）显示格式与日历 locale（GOV-11）。

显示格式从当前语言的 `datetime.date` 模板推导（zh: yyyy/MM/dd、en: MM/dd/yyyy），
与业务日期显示保持一致；日历弹窗显式设置 QLocale，避免随操作系统 locale 漂移。
存储值始终使用 ISO `yyyy-MM-dd`：读写继续用 `QDate.fromString`/`toString` 固定格式，
不随应用语言改变。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QLocale

from ..i18n import _, get_language, language

__all__ = [
    "ISO_DATE_FORMAT",
    "apply_date_input_display",
    "display_format",
    "locale_for_language",
]

# 存储/提交格式固定 ISO；语言只影响显示格式，避免配置值随 UI 语言漂移。
ISO_DATE_FORMAT = "yyyy-MM-dd"

# 应用语言 → 显式 QLocale；不读系统 locale，保证日历月份/星期跟随应用语言。
_LOCALE_BY_LANG: dict[str, tuple[QLocale.Language, QLocale.Country]] = {
    "zh_CN": (QLocale.Language.Chinese, QLocale.Country.China),
    "zh_TW": (QLocale.Language.Chinese, QLocale.Country.Taiwan),
    "en": (QLocale.Language.English, QLocale.Country.UnitedStates),
}


def display_format(lang: str | None = None) -> str:
    """返回 QDateEdit 显示格式：从当前/指定语言的 `datetime.date` 模板推导。"""
    if lang is None:  # 未指定语言时读当前上下文，避免调用方重复解析当前语言
        template = _("datetime.date")
    else:
        with language(lang):
            template = _("datetime.date")
    # 只替换日期模板占位；语言→格式不另写第二份映射，保持与显示层一致。
    return template.replace("{y}", "yyyy").replace("{m}", "MM").replace("{d}", "dd")


def locale_for_language(lang: str | None = None) -> QLocale:
    """按当前/指定应用语言返回显式 QLocale；未知语言回退 zh_CN，不跟随系统 locale。"""
    code = lang if lang is not None else get_language()
    language_enum, country_enum = _LOCALE_BY_LANG.get(code, _LOCALE_BY_LANG["zh_CN"])
    return QLocale(language_enum, country_enum)


def apply_date_input_display(widget: Any, lang: str | None = None) -> None:
    """设置 QDateEdit 显示格式与日历 locale；不改日期值，读写仍用 ISO `yyyy-MM-dd`。"""
    locale = locale_for_language(lang)
    widget.setDisplayFormat(display_format(lang))
    widget.setLocale(locale)
    # 日历弹窗是独立控件，也显式设 locale，避免弹窗月份/星期随系统语言而非应用语言。
    calendar = widget.calendarWidget()
    if calendar is not None:
        calendar.setLocale(locale)
