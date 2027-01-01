"""WG-10 Win下载队列独立只读Dialog：全量摘要、状态/关键词筛选、逐条详情；无写按钮。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QTableWidgetItem, QTextEdit, QVBoxLayout

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect
from pilotstd.ui.widgets.base_table import BaseTable


class DownloadQueueDialog(BaseDialog):
    """只读展示task_queue下载行；操作仍由既有下载/任务中心路径负责。"""

    # 构造下载队列只读页，无取消重试删除按钮，操作仍归既有任务入口。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._rows: list[dict[str, Any]] = []
        self.setWindowTitle(_("download_queue.title"))
        self.resize(1220, 760)
        layout = QVBoxLayout(self)
        self.summary = QLabel("")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        filters = QHBoxLayout()
        self.status = BaseSelect()
        self.status.addItem(_("download_queue.all_status"), "")
        for name in (
            "pending",
            "running",
            "retrying",
            "success",
            "failed",
            "skipped",
            "paused",
            "completed",
            "cancelled",
        ):
            self.status.addItem(_("download_queue.status_" + name), name)
        self.keyword = BaseInput()
        self.keyword.setPlaceholderText(_("download_queue.search_hint"))
        self.btn_refresh = BaseButton(_("download_queue.refresh"), kind="ghost")
        for widget in (self.status, self.keyword, self.btn_refresh):
            filters.addWidget(widget)
        layout.addLayout(filters)
        self.table = BaseTable(0, 10)
        self.table.setHorizontalHeaderLabels(
            [
                _("download_queue.col_status"),
                _("download_queue.col_number"),
                _("download_queue.col_name"),
                _("download_queue.col_source"),
                _("download_queue.col_retries"),
                _("download_queue.col_attempts"),
                _("download_queue.col_reason"),
                _("download_queue.col_error"),
                _("download_queue.col_next"),
                _("download_queue.col_updated"),
            ]
        )
        vertical = self.table.verticalHeader()
        if vertical is not None:
            vertical.setVisible(False)
        self.table.setSelectionBehavior(BaseTable.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(BaseTable.SelectionMode.SingleSelection)
        self.table.setEditTriggers(BaseTable.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._on_selected)
        layout.addWidget(self.table, 1)
        self.detail = QTextEdit()
        self.detail.setReadOnly(True)
        layout.addWidget(self.detail, 1)
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        layout.addWidget(self.btn_close)
        self.btn_refresh.clicked.connect(self.refresh)
        self.keyword.returnPressed.connect(self.refresh)
        self.status.currentIndexChanged.connect(self.refresh)
        self.btn_close.clicked.connect(self.reject)
        self.refresh()

    # 摘要始终读全量下载，列表才应用筛选；刷新清空旧详情避免误读。
    def refresh(self) -> None:
        """摘要始终取全量download；筛选只影响列表，不改变摘要计数。"""
        # 摘要先于筛选读取全量下载，筛选后仍保持全量计数。
        summary = self._mgr.download_queue_summary()
        by_status = summary.get("by_status", {})
        parts = " | ".join(
            f"{name}: {count}"
            for name, count in by_status.items()
            if name
            in ("pending", "running", "retrying", "success", "failed", "skipped", "paused", "completed", "cancelled")
        )
        self.summary.setText(
            _("download_queue.summary").format(
                total=summary["total"],
                parts=parts,
                retryable=summary["failed_retryable"],
                bad=summary["bad_payload"],
            )
        )
        data = self._mgr.list_download_queue(
            status=str(self.status.currentData() or ""), keyword=self.keyword.text(), page_size=200
        )
        # 列表只展示筛选结果，逐格使用只读纯文本避免误编辑。
        self._rows = data["items"]
        self.table.setRowCount(len(self._rows))
        for r, item in enumerate(self._rows):
            retries = f"{item['retry_count']}/{item['max_retries']}"
            values = [
                item["status"],
                item["standard_number"],
                item["standard_name"],
                item["source_site"],
                retries,
                str(item["queue_attempts"]),
                item["reason_code"],
                item["error_message"].replace("\n", "↵"),
                format_datetime(item["next_retry_at"]),
                format_datetime(item["updated_at"]),
            ]
            for c, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, cell)
        self.detail.clear()

    # 选中行才显示完整详情，坏负载明确标记，路径只展示不打开。
    def _on_selected(self) -> None:
        """选中行显示完整只读详情；坏负载明确标记，路径只显示不打开。"""
        model = self.table.selectionModel()
        selected = model.selectedRows() if model is not None else []
        # 没有选中任务行时清空旧详情，避免把上一行错误误认为当前任务。
        if not selected:
            self.detail.clear()
            return
        row = selected[0].row()
        # 刷新队列后旧选择行可能越界，越界忽略以防读取错行或越界崩溃。
        if not (0 <= row < len(self._rows)):
            return
        item = self._rows[row]
        # 详情只读展示错误原因与路径，不执行重试或打开文件。
        self.detail.setPlainText(
            f"{item['task_id']} | {item['status']} | {item['standard_number']} {item['standard_name']}\n"
            f"{_('download_queue.col_error')}: {item['error_message'] or item['error_log']}\n"
            f"{_('download_queue.col_reason')}: {item['reason_code']} | retryable={item['retryable']}\n"
            f"{_('download_queue.col_next')}: {format_datetime(item['next_retry_at']) or '-'}\n"
            f"{_('download_queue.saved_path')}: {item['saved_path'] or '-'}\n"
            f"payload_valid={item['payload_valid']}"
        )
