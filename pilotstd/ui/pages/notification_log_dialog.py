"""WG-05 Win 本机通知日志：只读查看通知/托盘投递尝试，不按账号过滤。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QSplitter, QTableWidgetItem, QTextEdit, QVBoxLayout

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_input import BaseSelect
from pilotstd.ui.widgets.base_table import BaseTable


# 表格只读纯文本，错误标题按原文展示而不解释富文本。
def _cell(text: Any) -> QTableWidgetItem:
    """日志表格只读纯文本，错误消息和标题不按富文本解释。"""
    item = QTableWidgetItem(str(text if text is not None else ""))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class NotificationLogDialog(BaseDialog):
    """工具菜单通知日志页；默认读本机全库，无账号语义不展示用户归属。"""

    # 不按用户过滤：Win 无账号，日志需要包含 user_id=0 的系统事件。
    # 构造只读日志页与筛选项，打开时读取本机全库，不按账号过滤。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._rows: list[dict[str, Any]] = []
        self.setWindowTitle(_("notification_log.title"))
        self.resize(1100, 720)
        layout = QVBoxLayout(self)
        top = QHBoxLayout()
        self.channel = BaseSelect()
        for key, value in [
            ("notification_log.all_channels", ""),
            ("notification_log.desktop", "desktop"),
            ("notification_log.none", "none"),
        ]:
            self.channel.addItem(_(key), value)
        self.status = BaseSelect()
        for key, value in [
            ("notification_log.all_status", ""),
            ("notification_log.status_success", "success"),
            ("notification_log.status_failed", "failed"),
            ("notification_log.status_skipped", "skipped"),
        ]:
            self.status.addItem(_(key), value)
        self.summary = QLabel("")
        self.btn_refresh = BaseButton(_("notification_log.refresh"), kind="ghost")
        for widget in (self.channel, self.status, self.summary, self.btn_refresh):
            top.addWidget(widget)
        layout.addLayout(top)
        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = BaseTable(0, 7)
        self.table.setHorizontalHeaderLabels(
            [
                _("notification_log.col_time"),
                _("notification_log.col_channel"),
                _("notification_log.col_event"),
                _("notification_log.col_status"),
                _("notification_log.col_title"),
                _("notification_log.col_error"),
                _("notification_log.col_level"),
            ]
        )
        vertical = self.table.verticalHeader()
        if vertical is not None:
            vertical.setVisible(False)
        self.table.setSelectionBehavior(BaseTable.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(BaseTable.SelectionMode.SingleSelection)
        self.table.setEditTriggers(BaseTable.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_selected)
        splitter.addWidget(self.table)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        layout.addWidget(self.btn_close)
        self.btn_refresh.clicked.connect(self.refresh)
        self.channel.currentIndexChanged.connect(self.refresh)
        self.status.currentIndexChanged.connect(self.refresh)
        self.btn_close.clicked.connect(self.reject)
        self.refresh()

    # 读通知服务全库日志并显示实际投递尝试，不修改已读/清理数据。
    def refresh(self) -> None:
        """读通知管理器日志（不传 user_id）；只展示投递尝试，关闭通知仅skipped。"""
        ops = self._mgr.notification_mgr.ops
        data = ops.get_logs(
            page=1,
            size=200,
            channel=str(self.channel.currentData() or "") or None,
            status=str(self.status.currentData() or "") or None,
            user_id=None,
            include_system=True,
        )
        self._rows = [dict(row) for row in data.get("items", [])]
        self.table.setRowCount(len(self._rows))
        for r, item in enumerate(self._rows):
            values = [
                format_datetime(item.get("sent_at", "")),
                item.get("channel", ""),
                item.get("event_type", ""),
                item.get("status", ""),
                item.get("title", ""),
                item.get("error_msg", ""),
                item.get("level", ""),
            ]
            for c, value in enumerate(values):
                self.table.setItem(r, c, _cell(value))
        self.summary.setText(_("notification_log.count").format(total=data.get("total", 0)))
        self.detail.clear()

    # 选中行只回看正文/错误/原因码，不读取诊断敏感扩展字段。
    def _on_selected(self) -> None:
        """选中日志显示正文/错误/原因码；无选择时清空，不读取诊断敏感扩展字段。"""
        model = self.table.selectionModel()
        rows = model.selectedRows() if model is not None else []
        # 未选中任何日志时清空详情，避免继续展示上一条正文造成误读。
        if not rows:
            self.detail.clear()
            return
        row = rows[0].row()
        # 刷新后旧选择行可能越界，越界直接忽略以避免读取不存在的日志记录。
        if not (0 <= row < len(self._rows)):
            return
        item = self._rows[row]
        self.detail.setPlainText(
            f"{item.get('title', '')}\n\n{item.get('body', '')}\n\n"
            f"{_('notification_log.col_error')}: {item.get('error_msg', '')}\n"
            f"{_('notification_log.reason_code')}: {item.get('reason_code', '')}"
        )
