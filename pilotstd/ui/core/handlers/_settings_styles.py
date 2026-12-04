"""设置页内联样式（语义令牌取色，从 `_settings.py` 抽出）。

从 `_settings.py` 拆出（G-010 警告档 433 有效行不允许增长）：设置页里几处提示/通知徽标的
内联 QSS 过去写死色值（#888 / #666 / #856404 + #fff3cd），既不随主题切换，也与 Web 语义色
漂移。这里统一改为 `theme_tokens` 的语义令牌（文字色 *Text 变体、底色 *Bg），
`_settings.py` 只调用本模块的三个构造函数。
"""

from __future__ import annotations

from ...theme_tokens import qss_badge, qss_foreground


def note_qss() -> str:
    """存储页说明文字（次要层级，9pt）。"""
    return qss_foreground("textSecondary", "font-size: 9pt;")


def hint_qss() -> str:
    """通知页说明文字（次要层级，11px）。"""
    return qss_foreground("textSecondary", "font-size: 11px;")


def pause_badge_qss() -> str:
    """通知暂停状态徽标（warn 语义：深橙文字 + 琥珀底）。"""
    return qss_badge("warnText", "warningBg") + " padding: 6px 10px; border-radius: 4px;"
