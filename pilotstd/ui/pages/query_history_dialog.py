"""WG-06 Win 本机查询历史：只读列表+详情回看，不发起查询、不修改历史。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel, QSplitter, QTableWidgetItem, QTextEdit, QVBoxLayout, QWidget

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_table import BaseTable


def _cell(text: Any) -> QTableWidgetItem:
    """历史表格使用只读纯文本单元，避免用户输入被解释成富文本。"""
    item = QTableWidgetItem(str(text if text is not None else ""))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


def _selected_rows(table: Any) -> list[int]:
    """收窄Qt可选选择模型，没有选择时返回空列表。"""
    model = table.selectionModel()
    return [index.row() for index in model.selectedRows()] if model is not None else []


# 详情按纯文本逐条回看，未收录与站点失败也保留错误原文，不伪装成功。
def format_history_detail(detail: dict[str, Any]) -> str:
    """把一批历史格式化为可读文本；逐条保留未收录/站点失败的错误消息，不伪报成功。"""
    lines = [
        f"{_('query_history.col_time')}: {format_datetime(detail.get('queried_at', ''))}",
        f"{_('query_history.col_site')}: {detail.get('site', '') or '-'}",
        f"{_('query_history.col_inputs')}: {', '.join(str(x) for x in detail.get('inputs', []))}",
        "",
    ]
    results = detail.get("results", [])
    if not results:
        lines.append(_("query_history.empty_results"))
    for idx, item in enumerate(results, 1):
        number = str(item.get("standard_number") or "")
        name = str(item.get("standard_name") or "")
        status = str(item.get("status") or "")
        kind = str(item.get("result_kind") or "")
        error = str(item.get("error_message") or "")
        lines.append(f"{idx}. {number or name or '-'} | {name} | {status} | {kind}")
        if error:
            lines.append(f"   {_('query_history.error')}: {error}")
    return "\n".join(lines)


class QueryHistoryDialog(BaseDialog):
    """工具菜单入口：读取本机历史并离线回看输入与逐条结果。"""

    # 构造只读列表与详情区，打开只读本机库，不触发查询或写入历史。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._rows: list[dict[str, Any]] = []
        self.setWindowTitle(_("query_history.title"))
        self.resize(1050, 700)
        layout = QVBoxLayout(self)
        self.summary = QLabel("")
        layout.addWidget(self.summary)
        splitter = QSplitter(Qt.Orientation.Vertical)
        self.table = BaseTable(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                _("query_history.col_time"),
                _("query_history.col_inputs"),
                _("query_history.col_results"),
                _("query_history.col_site"),
                _("query_history.col_id"),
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
        self.detail.setPlaceholderText(_("query_history.select_hint"))
        splitter.addWidget(self.detail)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)
        buttons = QWidget()
        self.btn_refresh = BaseButton(_("query_history.refresh"), kind="ghost")
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        buttons_layout = QVBoxLayout(buttons)
        buttons_layout.addWidget(self.btn_refresh)
        buttons_layout.addWidget(self.btn_close)
        layout.addWidget(buttons)
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_close.clicked.connect(self.reject)
        self.refresh()

    # 只读刷新最近历史列表，清空旧详情避免误看上一批。
    def refresh(self) -> None:
        """只读刷新本机历史列表；最多200批，列表按最新在前。"""
        data = self._mgr.list_local_query_history(page_size=200)
        self._rows = data["items"]
        self.table.setRowCount(len(self._rows))
        for row, item in enumerate(self._rows):
            inputs = " / ".join(str(x) for x in item.get("inputs", []))
            values = [
                format_datetime(item.get("queried_at", "")),
                inputs,
                item.get("result_count", 0),
                item.get("site", ""),
                item.get("id", ""),
            ]
            for column, value in enumerate(values):
                self.table.setItem(row, column, _cell(value))
        self.summary.setText(_("query_history.count").format(total=data["total"]))
        self.detail.clear()

    # 选中行按历史标识重新读库，数据不存在时显示空而不是崩溃。
    def _on_selected(self) -> None:
        """选择历史批后按标识读取详情快照；已不存在时只清空详情不报错。"""
        selected = _selected_rows(self.table)
        # 没有选中历史行时清空详情，避免继续展示上一批内容造成误读。
        if not selected:
            self.detail.clear()
            return
        row = selected[0]
        # 列表刚刷新时选择行可能越界，越界直接忽略以免读取错误批次。
        if not (0 <= row < len(self._rows)):
            return
        detail = self._mgr.get_local_query_history(int(self._rows[row]["id"]))
        self.detail.setPlainText(format_history_detail(detail) if detail else "")
