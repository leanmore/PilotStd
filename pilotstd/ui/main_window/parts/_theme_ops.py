"""Extracted theme/language methods for MainWindow."""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

from PyQt6.QtCore import QLibraryInfo, QTranslator
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from ....core.frozen import is_frozen
from ....i18n import _
from ...date_cells import refresh_business_date_cells

logger = logging.getLogger("pilotstd.ui")


# ── 图标加载 ──


def _apply_icon(self) -> None:
    """根据当前 icon_theme 设置加载对应的 .ico 文件作为窗口图标。"""
    theme = self._config.get("appearance.icon_theme", "default")
    if is_frozen():
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "desktop")
    if theme == "default":
        ico = os.path.join(base, "icon.ico")
    else:
        ico = os.path.join(base, "assets", "icons", f"{theme}.ico")
    if os.path.exists(ico):
        self.setWindowIcon(QIcon(ico))


# ── 主题应用 ──


def _apply_theme(self) -> None:
    """根据当前 theme 配置应用 QSS 样式表，并让已打开的 DS 控件跟随主题。"""
    from ...core.handlers.settings_io_flow_engine import THEME_OPTIONS
    from ...theme_state import refresh_open_widgets
    from ...themes import apply_theme

    default_theme = next(iter(THEME_OPTIONS.values()))
    theme = self._config.get("appearance.theme", default_theme)
    apply_theme(QApplication.instance(), theme)
    # BUG-2：全局 QSS 只覆盖非 DS 控件；`Base*` 的控件级 QSS 优先级更高，必须重套，
    # 否则切到暗夜黑后主窗口变深色、按钮/表格/弹窗仍是浅色。
    refresh_open_widgets()


# ──界面框架翻译器加载──


def _load_qt_translator(self) -> None:
    """加载 Qt 内置翻译文件（qtbase_*.qm），实现内建控件汉化。"""
    lang = self._config.get("appearance.language", "zh_CN")
    # 幂等保护：同语言已加载则跳过，避免重复/+全树遍历
    if getattr(self, "_loaded_qt_lang", None) == lang:
        return
    from ....i18n import set_language

    set_language(lang)
    if lang in ("zh_CN", "zh_TW"):
        for attr in ("_qt_translator", "_widgets_translator"):
            old = getattr(self, attr, None)
            if old:
                app = QApplication.instance()
                if app is not None:
                    app.removeTranslator(old)
                setattr(self, attr, None)
        if is_frozen():
            base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
            qt_trans_dir = os.path.join(base, "qt_translations")
        else:
            qt_trans_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        for qm_name in (f"qtbase_{lang}.qm", f"qt_{lang}.qm"):
            qt_qm = os.path.join(qt_trans_dir, qm_name)
            if os.path.exists(qt_qm):
                translator = QTranslator(self)
                if translator.load(qt_qm):
                    app = QApplication.instance()
                    if app is not None:
                        app.installTranslator(translator)
                    if qm_name.startswith("qtbase"):
                        self._qt_translator = translator
                    else:
                        self._widgets_translator = translator
                    logger.info("Qt 翻译已加载: %s", qt_qm)
                else:
                    logger.warning("Qt 翻译加载失败: %s", qt_qm)
    else:
        for attr in ("_qt_translator", "_widgets_translator"):
            old = getattr(self, attr, None)
            if old:
                app = QApplication.instance()
                if app is not None:
                    app.removeTranslator(old)
                setattr(self, attr, None)
    self._loaded_qt_lang = lang


# ── 语言切换入口 ──


def _apply_language(self) -> None:
    """加载 Qt 翻译并刷新所有 UI 文本；同步通知构建语言（GOV-09）。"""
    self._load_qt_translator()
    self._retranslate_ui()
    _sync_notification_build_language(self)


def _sync_notification_build_language(self) -> None:
    """把当前 UI 语言显式交给通知管理器，使 worker/定时器线程构建的通知也用 UI 语言（GOV-09）。"""
    # 不能读 self._mgr：它是延迟属性，UI 启动早期会触发 manager 初始化（_progress_pipeline 尚未创建）。
    peek = getattr(self, "_manager_if_ready", None)
    mgr = peek() if callable(peek) else None
    notification_mgr = getattr(mgr, "notification_mgr", None) if mgr is not None else None
    setter = getattr(notification_mgr, "set_build_language", None)
    # 管理器未就绪（启动早期/测试替身）时跳过，避免在无通知管理器时抛错；管理器创建后 _wire_tray_event_sink 会再同步。
    if callable(setter):
        setter(self._config.get("appearance.language", "zh_CN"))


# ──用户界面文本刷新──


def _retranslate_ui(self) -> None:
    """遍历所有可见 UI 控件，重新设置当前语言的文本。"""
    if not getattr(self, "_ui_translatable", False):
        return
    self.setWindowTitle(_("app.title"))
    self.file_tree.setHeaderLabel(_("file_nav"))
    self.btn_select.setText(_("toolbar_import"))
    self.btn_select.setToolTip(_("menu.tip.import_folder_to_project"))
    self.btn_query.setText(_("toolbar_query"))
    self.btn_query.setToolTip(_("toolbar.tip.query"))
    self.btn_download.setText(_("toolbar_download"))
    self.btn_download.setToolTip(_("toolbar.tip.download"))
    self.btn_normalize.setText(_("toolbar_normalize"))
    self.btn_normalize.setToolTip(_("toolbar.tip.normalize"))
    self.btn_save.setText(_("toolbar_save"))
    self.btn_save.setToolTip(_("toolbar.tip.save"))
    self.btn_auto.setText(_("toolbar_auto"))
    self.btn_auto.setToolTip(_("toolbar.tip.auto"))
    self.btn_announce.setText(_("toolbar_announce"))
    self.btn_announce.setToolTip(_("toolbar.tip.announce"))
    self.btn_aggregate.setText(_("toolbar_aggregate"))
    self.btn_aggregate.setToolTip(_("toolbar_aggregate_tooltip"))
    if self._paused:
        self.btn_pause.setText(_("toolbar_continue"))
    else:
        self.btn_pause.setText(_("toolbar_pause"))
    self.btn_pause.setToolTip(_("toolbar.tip.pause_resume"))
    self.btn_cancel.setText(_("toolbar_cancel"))
    self.btn_cancel.setToolTip(_("toolbar.tip.cancel"))
    _relayout_toolbar(self.toolbar)
    self.status_bar.showMessage(_("ready"))
    if hasattr(self, "_log_label"):
        self._log_label.setText(_("work_log"))
    self._retranslate_file_tree()
    mb = self.menuBar()
    mb.clear()
    self._setup_menu()
    cols = [
        _("col_seq"),
        _("col_work_status"),
        _("col_std_number"),
        _("col_std_name"),
        _("col_effect_status"),
        _("col_replaces"),
        _("col_publish_date"),
        _("col_impl_date"),
        _("col_responsible_dept"),
        _("col_adopted"),
        _("col_input_kind"),
    ]
    self.work_table.setHorizontalHeaderLabels(cols)
    self._fit_header_widths()
    # GOV-10：按单元格 UserRole 原始值重排业务日期列，避免切语言后残留旧语言格式。
    refresh_business_date_cells(self.work_table)
    if hasattr(self, "_network_state"):
        self._apply_network_snapshot(self._network_state.snapshot())
    # 公告来源/本机更新时间也在状态栏常驻，切语言后必须一并重绘，避免标签与日期残留旧语言。
    self._refresh_announcement_source_ui()


def _relayout_toolbar(toolbar: Any) -> None:
    """重译后丢弃旧文本的尺寸缓存并重新布局；不重建/隐藏按钮，保证切换语言立即生效。"""
    for action in toolbar.actions():
        widget = toolbar.widgetForAction(action)
        if widget is not None:
            widget.updateGeometry()
            widget.adjustSize()
    layout = toolbar.layout()
    if layout is not None:
        layout.invalidate()
        layout.activate()
    toolbar.updateGeometry()
    toolbar.update()
