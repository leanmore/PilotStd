# 模块：项目//当前主题状态脚本
"""当前 UI 主题的进程级状态（Win 端，2026-12-01 Win B0 / BUG-2）。

## 为什么独立成模块

`Base*` 控件（`base_button` / `base_input` / `base_select` / `base_table` / `base_dialog`）
在**构造时**就要按当前主题取令牌上色。主题有两个来源：

1. 启动时 `appearance.theme`（中文名：经典白/暗夜黑/护眼绿/科技蓝）；
2. 运行中「设置 → 外观」关闭后 `themes.apply_theme()` 重新套全局 QSS。

控件不能反向 import `themes.py`（QSS 生成器，会形成 import 环），也不该各自去读配置，
故把「当前主题」收敛到本叶子模块：`themes.apply_theme()` 与 `MainWindow.__init__` 写入，
控件构造时读取。配置中文名 → `tokens_generated` 主题键的映射也只在此处登记一份。

## 与全局 QSS 的关系

v0.263.0 起 `themes.py` 的 `COLOR_SCHEMES` 已由 `scripts/gen_win_tokens.py` 从 Web 主题令牌生成
（`tokens_generated.QSS_COLOR_SCHEMES`，不再手写第二色值源）；本模块仍只负责"控件级主题"：
主题切换时 `refresh_open_widgets()` 把**已打开**的 `Base*` 控件重套一遍样式，避免"窗口变深色、
按钮/表格还是浅色"（BUG-2 的复现现象）。内联样式的取色统一走 `theme_tokens`（Qt-free）。
"""

from __future__ import annotations

from typing import Any

from pilotstd.ui import tokens_generated as T

#: 配置里的中文主题名 → `tokens_generated` 的主题键（唯一映射，勿在别处重复）
CONFIG_TO_THEME_KEY: dict[str, str] = {
    # i18n-allow: 配置契约值（appearance.theme 的取值，非 UI 直出文案；与 defaults.py 同源）
    "经典白": "light",
    # i18n-allow: 配置契约值（appearance.theme 的取值，非 UI 直出文案；与 defaults.py 同源）
    "暗夜黑": "dark",
    # i18n-allow: 配置契约值（appearance.theme 的取值，非 UI 直出文案；与 defaults.py 同源）
    "护眼绿": "green",
    # i18n-allow: 配置契约值（appearance.theme 的取值，非 UI 直出文案；与 defaults.py 同源）
    "科技蓝": "blue",
}

#: 令牌产物支持的主题键（以生成物为准，不在控件里再手写一份白名单）
THEME_KEYS: tuple[str, ...] = tuple(T.THEME_COLORS)

#: 令牌主题键 → 配置中文名（`CONFIG_TO_THEME_KEY` 的逆映射；QSS 配色按配置名分组时用）
THEME_KEY_TO_CONFIG: dict[str, str] = {web: config for config, web in CONFIG_TO_THEME_KEY.items()}

DEFAULT_THEME_KEY = "light"

_current_theme_key = DEFAULT_THEME_KEY


def resolve_theme(theme: str | None) -> str:
    """把「配置中文名 / 令牌主题键 / None」解析为令牌主题键。

    `None` = 跟随当前主题（控件默认参数）；无法识别的值显式抛 `ValueError`，
    不静默回退（否则配色错误无人发现，与 Base* 既有约定一致）。
    """
    if theme is None:
        return _current_theme_key
    if theme in THEME_KEYS:
        return theme
    mapped = CONFIG_TO_THEME_KEY.get(theme)
    if mapped:
        return mapped
    raise ValueError(f"unknown theme: {theme!r}; expected one of {THEME_KEYS}")


def current_theme() -> str:
    """返回当前主题键（未设置过时为 `light`）。"""
    return _current_theme_key


def set_theme(theme: str | None) -> str:
    """设置当前主题并返回主题键。

    `None`/空串/无法识别的配置值一律回退 `light`（启动期配置脏值不能让 UI 起不来）；
    控件显式传非法主题仍由 `resolve_theme()` 抛错，二者语义不同。
    """
    global _current_theme_key
    try:
        key = resolve_theme(theme) if theme else DEFAULT_THEME_KEY
    except ValueError:
        key = DEFAULT_THEME_KEY
    _current_theme_key = key
    return key


def set_theme_from_config(config: Any) -> str:
    """从配置 `appearance.theme` 设置当前主题（启动/测试构造 MainWindow 时调用）。"""
    raw = config.get("appearance.theme", "经典白")  # i18n-allow: 配置默认值（契约值，非 UI 文案）
    return set_theme(raw if isinstance(raw, str) else None)


def refresh_open_widgets(theme: str | None = None) -> int:
    """给已打开的 `Base*` 控件重套当前主题，返回重套数量。

    主题切换后调用（`_apply_theme`）：新控件在构造时已自动跟随，本函数负责**旧控件**。
    这里用 `QApplication.allWidgets()` 而不是"记住所有控件"：Qt 全量控件列表由框架维护，
    不需要额外注册表，也不会漏掉设置对话框里新开的子控件。
    """
    key = set_theme(theme) if theme is not None else current_theme()
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return 0
    # 延迟导入：本模块是控件依赖的叶子模块，模块级 `import` 控件会形成 `import` 环。
    from .widgets.base_button import BaseButton
    from .widgets.base_dialog import BaseDialog
    from .widgets.base_input import BaseInput, BaseSelect
    from .widgets.base_table import BaseTable

    base_types = (BaseButton, BaseInput, BaseSelect, BaseTable, BaseDialog)
    count = 0
    for widget in app.allWidgets():
        if isinstance(widget, base_types):
            widget.set_theme(key)
            count += 1
    return count


__all__ = [
    "CONFIG_TO_THEME_KEY",
    "THEME_KEY_TO_CONFIG",
    "THEME_KEYS",
    "DEFAULT_THEME_KEY",
    "resolve_theme",
    "current_theme",
    "set_theme",
    "set_theme_from_config",
    "refresh_open_widgets",
]
