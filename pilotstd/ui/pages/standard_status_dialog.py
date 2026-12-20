"""WG-07 Win 标准状态统计：复用 standard_service 的 file_index.status 四卡口径，只读。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QTableWidgetItem, QVBoxLayout

from pilotstd.core.status import Status
from pilotstd.i18n import _
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect
from pilotstd.ui.widgets.base_table import BaseTable


# 四桶映射集中一处，防止界面另行推导未知数量造成与接口口径漂移。
def four_status_counts(stats: dict[str, Any]) -> dict[str, int]:
    """与Web API同口径四桶互斥：现行/已废止/即将实施/未知；不从validity状态簿统计。"""
    # 服务层状态桶键是中文业务值；即将实施另列，故未知桶要减去它才是展示四卡互斥值。
    by_status = stats.get("by_status", {})
    upcoming = int(stats.get("upcoming", 0) or 0)
    unknown_bucket = int(by_status.get(Status.UNKNOWN.value, 0) or 0)
    return {
        "active": int(by_status.get(Status.ACTIVE.value, 0) or 0),
        "inactive": int(by_status.get(Status.WITHDRAWN_NORMALIZED.value, 0) or 0),
        "upcoming": upcoming,
        "unknown": max(unknown_bucket - upcoming, 0),
    }


class StandardStatusDialog(BaseDialog):
    """工具菜单标准状态页；只读 file_index 统计与列表，不触发时效检查。"""

    # 构造只读统计和筛选控件，打开时直接读取文件索引，不启动任何后台检查。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._page = 1
        self._page_size = 50
        self.setWindowTitle(_("standard_status.title"))
        self.resize(980, 650)
        layout = QVBoxLayout(self)
        cards = QHBoxLayout()
        self.cards: dict[str, QLabel] = {}
        for key in ("active", "inactive", "upcoming", "unknown"):
            label = QLabel("")
            self.cards[key] = label
            cards.addWidget(label)
        layout.addLayout(cards)
        filters = QHBoxLayout()
        self.keyword = BaseInput()
        self.keyword.setPlaceholderText(_("standard_status.search_hint"))
        self.status_filter = BaseSelect()
        for key, value in [
            ("standard_status.filter_all", ""),
            ("standard_status.status_active", "active"),
            ("standard_status.status_inactive", "inactive"),
            ("standard_status.status_upcoming", "upcoming"),
            ("standard_status.status_unknown", "unknown"),
        ]:
            self.status_filter.addItem(_(key), value)
        self.btn_search = BaseButton(_("standard_status.refresh"), kind="ghost")
        filters.addWidget(self.keyword)
        filters.addWidget(self.status_filter)
        filters.addWidget(self.btn_search)
        layout.addLayout(filters)
        self.table = BaseTable(0, 4)
        self.table.setHorizontalHeaderLabels(
            [
                _("standard_status.col_number"),
                _("standard_status.col_name"),
                _("standard_status.col_status"),
                _("standard_status.col_checked"),
            ]
        )
        vertical = self.table.verticalHeader()
        if vertical is not None:
            vertical.setVisible(False)
        self.table.setSelectionBehavior(BaseTable.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(BaseTable.SelectionMode.SingleSelection)
        self.table.setEditTriggers(BaseTable.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        footer = QHBoxLayout()
        self.btn_prev = BaseButton(_("standard_status.prev"), kind="ghost")
        self.btn_next = BaseButton(_("standard_status.next"), kind="ghost")
        self.btn_close = BaseButton(_("btn_close"), kind="ghost")
        footer.addWidget(self.btn_prev)
        footer.addWidget(self.btn_next)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)
        self.btn_search.clicked.connect(self._search)
        self.btn_prev.clicked.connect(lambda: self._turn(-1))
        self.btn_next.clicked.connect(lambda: self._turn(1))
        self.btn_close.clicked.connect(self.reject)
        self.refresh()

    # 每次刷新重新读服务层统计和分页；条件变化由搜索入口重置页码。
    def refresh(self) -> None:
        """读 standard_service 统计与分页列表；不读取 standard_validity 做四卡口径。"""
        service = self._mgr.standard_service
        counts = four_status_counts(service.get_stats())
        for key, value in counts.items():
            self.cards[key].setText(_("standard_status.card_" + key).format(n=value))
        wanted = str(self.status_filter.currentData() or "")
        keyword = self.keyword.text().strip()
        data = service.get_list(page=self._page, size=self._page_size, filters={"status": wanted, "keyword": keyword})
        rows = data.get("items", [])
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            vals = [
                row.get("standard_number", ""),
                row.get("std_name", ""),
                row.get("status", ""),
                str(row.get("last_checked_at") or "-"),
            ]
            for c, cell_value in enumerate(vals):
                item = QTableWidgetItem(str(cell_value))
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, item)
        total = int(data.get("total", 0) or 0)
        self.btn_prev.setEnabled(self._page > 1)
        self.btn_next.setEnabled(self._page * self._page_size < total)
        self.setWindowTitle(_("standard_status.title_with_total").format(total=total))

    # 搜索只回到第一页再查询，避免保留旧页码导致过滤结果空白。
    def _search(self) -> None:
        """条件变化回到第一页，防止旧页码超过新过滤结果范围。"""
        self._page = 1
        self.refresh()

    # 翻页只改变页码，不修改标准记录或触发时效检查。
    def _turn(self, delta: int) -> None:
        """翻页只移动页码并重读，不修改任何标准状态。"""
        self._page = max(1, self._page + delta)
        self.refresh()
