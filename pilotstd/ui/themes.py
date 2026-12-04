# 模块：项目//脚本
"""四套主题样式表 + 标题栏深色/浅色自适应（Win 全局 QSS）。

## 配色来源（v0.263.0 起：单一真源）

`themes.py` 的 QSS 配色不再手写：`scripts/gen_win_tokens.py` 从 Web 真相源
（`web/src/config/themes.ts` 四主题 + `web/src/styles/design-tokens.css` 尺度/字体族）
按显式映射生成 `pilotstd/ui/tokens_generated.py` 的 `QSS_COLOR_SCHEMES`（4 主题 × 20 键）
与 `QSS_FONTS`。本模块只保留 QSS 结构模板 + 主题应用逻辑，不得再出现色值/字体族字面量
（`scripts/check_win_visual_literals.py` / G-058 门禁守护）。

## 回滚开关（保留一版）

设环境变量 `PILOTSTD_LEGACY_QSS=1` 时，配色改用 v0.262.0 的手写快照
`pilotstd/ui/legacy_qss_colors.json`（视觉回归时无需回退代码）。手工验收与回滚步骤见
`docs/ops/win-visual-regression-rollback.md`；按计划 0.264.0 删除该快照与分支。
"""

import ctypes
import json
import logging
import os
from pathlib import Path
from typing import Any

from .theme_state import THEME_KEY_TO_CONFIG, set_theme
from .tokens_generated import (
    QSS_COLOR_SCHEMES,
    QSS_DARK_THEME_NAMES,
    QSS_FONTS,
)

logger = logging.getLogger(__name__)

#: 回滚开关：置 1 时使用 v0.262.0 手写配色快照（保留一版）
LEGACY_QSS_ENV = "PILOTSTD_LEGACY_QSS"

# ═══════════════════════════════════════════════════════════ 分隔
# 配色方案（由脚本生成，键 = 配置页中文主题名；值 = QSS 模板占位符 → 颜色）
# ═══════════════════════════════════════════════════════════ 分隔
COLOR_SCHEMES: dict[str, dict[str, str]] = {
    config_name: QSS_COLOR_SCHEMES[web_key]
    for web_key, config_name in THEME_KEY_TO_CONFIG.items()
}

# 暗色主题集合（由 themes.ts 的 type 字段生成，再映射回配置中文名）
DARK_THEMES = {THEME_KEY_TO_CONFIG[web_key] for web_key in QSS_DARK_THEME_NAMES}

_LEGACY_PATH = Path(__file__).with_name("legacy_qss_colors.json")


def _load_legacy_schemes() -> dict[str, dict[str, str]]:
    """读取回滚快照（仅在开关打开时调用；文件缺失/损坏 → 回退生成值并留痕）。"""
    try:
        data = json.loads(_LEGACY_PATH.read_text(encoding="utf-8"))
        schemes = data.get("schemes")
    except (OSError, ValueError) as exc:
        logger.warning("回滚配色快照不可用，回退生成配色: %s", exc)  # i18n-allow: 运维诊断日志
        return COLOR_SCHEMES
    if not isinstance(schemes, dict) or not schemes:
        logger.warning("回滚配色快照为空，回退生成配色")  # i18n-allow: 运维诊断日志
        return COLOR_SCHEMES
    # 快照按 Web 主题键存（light/dark/green/blue）→ 映射回配置中文名，与生成配色同键空间
    return {
        THEME_KEY_TO_CONFIG[web_key]: dict(colors)
        for web_key, colors in schemes.items()
        if web_key in THEME_KEY_TO_CONFIG
    }


def active_color_schemes() -> dict[str, dict[str, str]]:
    """当前生效的配色：默认取生成物；`PILOTSTD_LEGACY_QSS=1` 时取手写快照（回滚）。"""
    if os.environ.get(LEGACY_QSS_ENV) == "1":
        return _load_legacy_schemes()
    return COLOR_SCHEMES


# ═══════════════════════════════════════════════════════════ 分隔
# 公共模板（结构样式，颜色/字体通过生成令牌注入；不得写死色值与字体族）
# ═══════════════════════════════════════════════════════════ 分隔
COMMON_QSS = """
/* === 全局 === */
QMainWindow {{ background-color: {bg}; }}
QDialog, QWidget {{ background-color: {surface}; color: {text}; font-family: {font_family_base}; font-size: 10pt; }}
/* 消除右下角滚动条交汇处像素方块 */
QAbstractScrollArea::corner {{ background: transparent; }}

/* === 菜单栏 === */
QMenuBar {{ background-color: {surface}; color: {text_bright}; border-bottom: 1px solid {border}; }}
QMenuBar::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {primary_light}, stop:1 {primary});
    color: {primary_text};
    border-radius: 4px;
}}
QMenu {{ background-color: {surface}; color: {text_bright}; border: 1px solid {border}; border-radius: 8px; }}
QMenu::item {{ text-align: left; padding: 8px 24px; border-radius: 4px; margin: 2px 4px; }}
QMenu::item:selected {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {primary_light}, stop:1 {primary});
    color: {primary_text};
}}

/* === 工具栏 === */
QToolBar {{
    background-color: {surface};
    border-bottom: 1px solid {border};
    spacing: 8px;
    padding: 6px 8px;
}}

/* === 按钮（主色） === */
QPushButton {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {primary_light}, stop:1 {primary});
    color: {primary_text};
    border: none;
    padding: 8px 18px;
    border-radius: 6px;
    font-weight: 500;
}}
QPushButton:hover {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {primary}, stop:1 {primary_dark}); }}
QPushButton:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {primary_dark}, stop:1 {primary_darker});
}}
QPushButton:disabled {{ background: {disabled_bg}; color: {disabled_text}; }}

/* === 输入框 === */
QLineEdit {{
    border: 1px solid {border};
    border-radius: 6px;
    padding: 8px 12px;
    background-color: {bg};
    color: {text};
}}
QLineEdit:focus {{ border-color: {primary}; background: {surface}; }}

/* === 文件树 === */
QTreeWidget {{
    background-color: {surface};
    border: 1px solid {border};
    border-radius: 8px;
    color: {text};
    outline: 0;
}}
QTreeWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {gridline}; }}
QTreeWidget::item:selected {{ background: {primary_bg}; color: {primary}; border-radius: 4px; }}
QTreeWidget::item:hover {{ background-color: {hover_bg}; border-radius: 4px; }}

/* === 工作表 === */
QTableWidget {{
    background-color: {bg};
    alternate-background-color: {surface};
    gridline-color: {gridline};
    border: 1px solid {border};
    border-radius: 8px;
    selection-background-color: {primary_bg};
    selection-color: {text_bright};
}}
QHeaderView::section {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {surface}, stop:1 {bg});
    color: {text_dim};
    padding: 10px 8px;
    border: none;
    border-right: 1px solid {border};
    font-weight: 600;
    font-size: 9pt;
    text-transform: uppercase;
    letter-spacing: 0.5px;
}}
QHeaderView::section:hover {{ background: {surface_alt}; }}

/* === 进度条 === */
QProgressBar {{
    border: 1px solid {border};
    border-radius: 6px;
    text-align: center;
    background-color: {surface};
    color: {text_dim};
    font-size: 10pt;
    height: 24px;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {primary_light}, stop:1 {primary});
    border-radius: 5px;
}}

/* === 日志区 === */
QTextEdit {{
    background-color: {log_bg};
    border: 1px solid {border};
    border-radius: 8px;
    color: {text};
    font-family: {font_family_mono};
    font-size: 9pt;
    padding: 8px;
}}

/* === 状态栏 === */
QStatusBar {{ background-color: {surface}; color: {text_dim}; font-size: 10pt; border-top: 1px solid {border}; }}

/* === Splitter === */
QSplitter::handle {{ background-color: {border}; width: 3px; border-radius: 2px; }}

/* === 分组框 === */
QGroupBox {{
    font-weight: bold;
    border: 1px solid {border};
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 18px;
    background: {surface};
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 14px; padding: 0 8px; color: {text_dim}; }}

/* === 滚动条（垂直） === */
QScrollBar:vertical {{ background: {bg}; width: 10px; border-radius: 5px; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 40px; }}
QScrollBar::handle:vertical:hover {{ background: {text_dim}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}

/* === 滚动条（水平） === */
QScrollBar:horizontal {{ background: {bg}; height: 10px; border-radius: 5px; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 40px; }}
QScrollBar::handle:horizontal:hover {{ background: {text_dim}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}

/* === 滚动区右下角交汇区 — 消除深色主题下灰色方块。width/height=0 彻底隐藏 === */
QAbstractScrollArea::corner {{ background: transparent; border: none; width: 0px; height: 0px; }}

/* === 标签页 === */
QTabWidget::pane {{ border: 1px solid {border}; border-radius: 8px; background: {bg}; }}
QTabBar::tab {{
    background: {surface};
    padding: 10px 20px;
    border: 1px solid {border};
    border-bottom: none;
    border-radius: 6px 6px 0 0;
    margin-right: 2px;
}}
QTabBar::tab:selected {{ background: {bg}; color: {primary}; border-bottom: 2px solid {primary}; }}
"""


def generate_qss(theme_name: str) -> str:
    """根据主题名称生成完整 QSS（配色/字体来自生成令牌，结构来自 COMMON_QSS）。"""
    colors = active_color_schemes().get(theme_name)
    if not colors:
        return ""
    return COMMON_QSS.format(**colors, **QSS_FONTS)


def _set_titlebar_dark_mode(hwnd: int, dark: bool) -> None:
    """通过 DWM API 设置 Windows 标题栏深色/浅色模式。"""
    try:
        DWMWA_USE_IMMERSIVE_DARK_MODE = 20
        ctypes.windll.dwmapi.DwmSetWindowAttribute(  # type: ignore[attr-defined]  # windll 仅 Windows 有
            ctypes.wintypes.HWND(hwnd),  # type: ignore[attr-defined]  # wintypes 仅 Windows 有
            ctypes.c_uint(DWMWA_USE_IMMERSIVE_DARK_MODE),
            ctypes.byref(ctypes.c_int(1 if dark else 0)),
            ctypes.sizeof(ctypes.c_int),
        )
    except (AttributeError, OSError) as e:
        # 非 Windows / DWM 不可用：深色标题栏降级为系统默认，但留痕
        logger.debug("DWM dark title bar not applied: %s", e)


def apply_theme(app: Any, theme_name: str) -> None:
    """应用主题样式表 + 标题栏明暗自适应。"""
    # BUG-2：把当前主题同步给进程级状态 —— `Base*` 控件构造时按它取令牌上色；
    # 已打开控件的重套由调用方 `_apply_theme` 调 `refresh_open_widgets()` 完成。
    set_theme(theme_name)
    qss = generate_qss(theme_name)
    if qss:
        app.setStyle("Fusion")  # 强制 Fusion 确保 QMenu/QMessageBox 受 CSS 和翻译控制
        app.setStyleSheet(qss)
    else:
        app.setStyleSheet("")
        app.setStyle("Fusion")

    dark = theme_name in DARK_THEMES
    for widget in app.topLevelWidgets():
        if widget.isWindow() and int(widget.winId()) != 0:
            _set_titlebar_dark_mode(int(widget.winId()), dark)
