"""设置页韧性辅助：逐 Tab 隔离构建 + 配置加载降级（2026-12-01）。

从 `_settings.py` 拆出（G-010 警告档文件不允许增长）；`SettingsHandler` 只保留两处
薄调用，失败时的占位页/日志细节集中在本模块，便于单测与后续扩展。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QLabel, QStackedWidget, QVBoxLayout, QWidget

from ....i18n import _
from ...theme_tokens import qss_color

logger = logging.getLogger(__name__)


def make_error_page(message: str) -> QWidget:
    """生成可读的 Tab 占位页（构建失败时替代原页面，不阻断设置对话框）。"""
    page = QWidget()
    layout = QVBoxLayout(page)
    label = QLabel(message)
    label.setWordWrap(True)
    # 占位页是错误态：用语义 dangerText 令牌（随主题切换，禁止写死红值）
    # 注意：本模块与 `_settings.py` 同属设置页边界，取色走 `theme_tokens` 而非手写 QSS
    label.setStyleSheet(qss_color("dangerText"))
    layout.addWidget(label)
    layout.addStretch()
    return page


def build_pages_safely(
    handler: object,
    stack: QStackedWidget,
    builders: Iterable[Callable[[], None]],
) -> None:
    """逐 Tab 构建；单个失败用占位页替代，并回滚该 builder 已注册的半成品页。"""
    for builder in builders:
        before = len(handler._pages)  # type: ignore[attr-defined]
        try:
            builder()
        except Exception as exc:  # noqa: BLE001 - UI 边界：隔离单个 Tab，保住其余设置
            logger.exception("构建设置页失败: %s", getattr(builder, "__name__", builder))  # i18n-allow: 内部运维日志
            del handler._pages[before:]  # type: ignore[attr-defined]
            del handler._page_names[before:]  # type: ignore[attr-defined]
            handler._add_page(  # type: ignore[attr-defined]
                _("settings_tab_error_name"),
                make_error_page(_("settings_tab_build_failed").format(err=str(exc))),
            )
    for page in handler._pages:  # type: ignore[attr-defined]
        stack.addWidget(page)


def load_configs_safely(io_handler: object, handler: object) -> None:
    """配置加载降级：失败写 traceback 到 `_last_load_error`，不阻断设置页打开。"""
    try:
        io_handler.load_all_configs()  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 - 配置读取失败不应阻断设置页打开
        logger.exception("加载设置失败")  # i18n-allow: 内部运维日志
        handler._last_load_error = str(exc)  # type: ignore[attr-defined]
    else:
        handler._last_load_error = ""  # type: ignore[attr-defined]
