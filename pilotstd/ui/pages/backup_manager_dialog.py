"""WG-08 Win受管备份/恢复页：列出受管与旧根提示、手动快照、预检和确认后恢复回调。"""

from __future__ import annotations

import json
from typing import Any, Callable, cast

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QTableWidgetItem, QTextEdit, QVBoxLayout

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.manager.backup_admin import create_managed_backup, list_managed_backups
from pilotstd.manager.backup_restore_preflight import preflight
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_table import BaseTable


# 备份清单只读纯文本，文件名不按富文本解释。
def _cell(text: Any) -> QTableWidgetItem:
    """备份清单只读纯文本单元，文件名不按富文本解释。"""
    item = QTableWidgetItem(str(text if text is not None else ""))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    return item


class BackupManagerDialog(BaseDialog):
    """只管理受管目录；恢复实际执行由MainWindow回调先停worker/关连接再调用恢复内核。"""

    # on_restore仅由已确认的受管项触发；旧根备份无法进入该分支。
    # 构造只读清单与恢复回调；实际恢复由主窗口先停worker/关连接再执行。
    def __init__(self, mgr: Any, parent: Any = None, on_restore: Callable[[str], bool] | None = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._on_restore = on_restore
        self._rows: list[dict[str, Any]] = []
        self._report: dict[str, Any] | None = None
        self._db_path = str(getattr(mgr.db, "_db_path", ""))
        self.setWindowTitle(_("backup.title"))
        self.resize(1000, 680)
        layout = QVBoxLayout(self)
        self.summary = QLabel(_("backup.dir_note").format(path=self._db_path))
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.table = BaseTable(0, 4)
        self.table.setHorizontalHeaderLabels(
            [
                _("backup.col_name"),
                _("backup.col_time"),
                _("backup.col_size"),
                _("backup.col_state"),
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
        buttons = QHBoxLayout()
        self.btn_refresh = BaseButton(_("backup.refresh"), kind="ghost")
        self.btn_create = BaseButton(_("backup.create_manual"), kind="ghost")
        self.btn_preflight = BaseButton(_("backup.preflight"), kind="ghost")
        self.btn_restore = BaseButton(_("backup.restore"), kind="ghost")
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        for button in (self.btn_refresh, self.btn_create, self.btn_preflight, self.btn_restore, self.btn_close):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.btn_refresh.clicked.connect(self.refresh)
        self.btn_create.clicked.connect(self.create_backup)
        self.btn_preflight.clicked.connect(self.run_preflight)
        self.btn_restore.clicked.connect(self._restore)
        self.btn_close.clicked.connect(self.reject)
        self.btn_preflight.setEnabled(False)
        self.btn_restore.setEnabled(False)
        self.refresh()

    # 未选中项返回空，不猜测恢复目标。
    def _selected(self) -> dict[str, Any] | None:
        """返回当前选中的备份清单项；未选择返回空，不猜测恢复目标。"""
        model = self.table.selectionModel()
        rows = model.selectedRows() if model is not None else []
        # 未选中项返回空，避免猜测恢复目标导致误恢复。
        if not rows:
            return None
        row = rows[0].row()
        return self._rows[row] if 0 <= row < len(self._rows) else None

    # 刷新清空上次预检，避免清单变化后沿用旧报告误恢复。
    def refresh(self) -> None:
        """只读刷新受管目录项与旧根只读提示；清空上次预检防止目标切换后复用。"""
        self._rows = list_managed_backups(self._db_path)
        self._report = None
        self.btn_restore.setEnabled(False)
        self.table.setRowCount(len(self._rows))
        for row, item in enumerate(self._rows):
            state = _("backup.state_restorable") if item.get("restorable") else _("backup.state_legacy")
            # created_at 来自 os.stat mtime，按本地 naive 时间写入；显示格式交给当前语言。
            values = [item["name"], format_datetime(item.get("created_at", "")), str(item.get("size", 0)), state]
            for column, value in enumerate(values):
                self.table.setItem(row, column, _cell(value))
        self.detail.clear()
        self.btn_preflight.setEnabled(False)

    # 旧根项明确标注不可恢复且禁用预检，受管项才可继续。
    def _on_selected(self) -> None:
        """选择项后清预检并只对受管项启用预检；旧根始终不可恢复。"""
        self._report = None
        self.btn_restore.setEnabled(False)
        item = self._selected()
        self.btn_preflight.setEnabled(bool(item and item.get("restorable")))
        if item and not item.get("restorable"):
            self.detail.setPlainText(_("backup.legacy_not_restorable_detail"))

    # 手动快照写入受管目录，失败弹错不伪报成功。
    def create_backup(self) -> None:
        """在<data>/backups新建手动快照并刷新；失败弹错不伪报成功。"""
        try:
            path = create_managed_backup(self._mgr.db, prefix="pilotstd_manual_")
        # 新建失败必须弹错并保留原清单，不能把失败伪报成成功。
        except Exception as exc:
            QMessageBox.warning(self, _("backup.title"), _("backup.create_failed").format(error=str(exc)))
            return
        self.refresh()
        self.detail.setPlainText(_("backup.created").format(path=path))

    # 只读预检受管项并展示报告；仅预检通过后才启用恢复。
    def run_preflight(self) -> dict[str, Any] | None:
        """只读预检选中受管备份并展示报告；只有ok后才启用恢复按钮。"""
        item = self._selected()
        # 未选受管项不执行预检，旧根项永远不能进入恢复流程。
        if not item or not item.get("restorable"):
            return None
        report = preflight(self._db_path, str(item["name"]))
        self._report = report
        self.detail.setPlainText(json.dumps(report, ensure_ascii=False, indent=2, default=str))
        self.btn_restore.setEnabled(bool(report.get("ok")))
        return cast("dict[str, Any]", report)

    # 只在受管项预检通过且用户确认后回调，旧根永远进不了恢复分支。
    def _restore(self) -> None:
        """仅在受管项预检通过且用户确认后回调；回调负责停worker/关连接/强制重启。"""
        item = self._selected()
        # 仅受管项且报告通过才允许确认，防止绕过预检或误恢复旧根。
        if not item or not item.get("restorable") or not self._report or not self._report.get("ok"):
            return
        name = str(item["name"])
        # 确认前校验报告绑定同一备份名，避免切换目标后沿用旧报告。
        if self._report.get("backup_name") != name:
            return
        answer = QMessageBox.question(self, _("backup.restore_confirm_title"), _("backup.restore_confirm_text"))
        # 用户未明确确认则不回调恢复，避免误触破坏性操作。
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self._on_restore is not None:
            self._on_restore(name)
