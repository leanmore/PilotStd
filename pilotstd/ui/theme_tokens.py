# 模块：项目//主题令牌读取脚本
"""控件级 QSS 的取色入口（Win 端，2026-12-04 / v0.263.0 视觉令牌收口）。

## 为什么需要本模块

全局 QSS 由 `themes.py`（生成配色）负责；但散落在控件/处理器里的**内联** `setStyleSheet`
过去写死色值（如 `color: #e74c3c`），既不随主题切换，也与 Web 语义色漂移。
本模块是这些内联样式的唯一取色入口：按**当前主题**从 `tokens_generated.THEME_COLORS` 取
语义令牌，控件只写语义名（`dangerText` / `warningBg` …），不写 hex。

## 语义约定（不得混用「文字色」与「填充色」，见 ui.md）

- 文字/前景：`text` / `textSecondary` / `textDim` / `textBright` / `textHeading` /
  `successText` / `dangerText` / `infoText` / `warnText` / `primary` —— 对 `surface` ≥ 4.5:1；
- 填充/背景：`successBg` / `dangerBg` / `warningBg` / `infoBg` / `primaryFill` /
  `primaryFillHover` —— 只做底色，不得直接当文字色（对比度不保证）；
- 描边：`border` / `borderLight` / `gridline` / `danger` / `warning` / `info` / `success`
  （语义基色只用于描边/填充，不用于文字）。

## 约束

本模块是 Qt-free 叶子模块：只依赖 `theme_state`（进程级主题）与生成令牌，
供 `core/handlers`（纯逻辑层）安全导入，不引入 PyQt。
"""

from __future__ import annotations

from .tokens_generated import color

__all__ = [
    "token_color",
    "qss_color",
    "qss_foreground",
    "qss_badge",
]


def token_color(token_name: str, theme: str | None = None) -> str:
    """取当前主题（或显式指定主题）的语义色。"""
    if theme is None:
        from .theme_state import current_theme

        theme = current_theme()
    return color(theme, token_name)


def qss_color(token_name: str, theme: str | None = None) -> str:
    """取当前主题语义色的 QSS 片段（`color: #xxxxxx;`）。"""
    return f"color: {token_color(token_name, theme)};"


def qss_foreground(token_name: str, extra: str = "", theme: str | None = None) -> str:
    """前景色 + 可选附加声明（如 `font-size: 9pt;`），避免调用方拼 color 字面量。"""
    base = qss_color(token_name, theme)
    return f"{base} {extra}".strip() if extra else base


def qss_badge(text_token: str, bg_token: str, border_token: str = "", theme: str | None = None) -> str:
    """语义徽标/横幅样式：文字色 + 背景色 +（可选）描边色，全部来自令牌。"""
    parts = [
        qss_color(text_token, theme),
        f"background: {token_color(bg_token, theme)};",
    ]
    if border_token:
        parts.append(f"border: 1px solid {token_color(border_token, theme)};")
    return " ".join(parts)
