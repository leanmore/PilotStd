"""WG-11 公告管理第三页签：本机概览四卡+来源/解析状态+声明条数对账覆盖。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QTableWidgetItem, QVBoxLayout, QWidget

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_table import BaseTable


class AnnouncementStatsPanel(QWidget):
    """只读统计/对账；刷新只重查本机库，无缓存、无抓取、无自动修复。"""

    # 构造只读四卡与对账表，打开即刷新，不启动抓取或修复。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        layout = QVBoxLayout(self)
        cards = QHBoxLayout()
        self.cards: dict[str, QLabel] = {}
        for key in ("total_announcements", "total_records", "matched_records", "today_new_records"):
            label = QLabel("")
            self.cards[key] = label
            cards.addWidget(label)
        layout.addLayout(cards)
        self.distribution = QLabel("")
        self.distribution.setWordWrap(True)
        layout.addWidget(self.distribution)
        self.coverage = QLabel("")
        self.coverage.setWordWrap(True)
        layout.addWidget(self.coverage)
        self.btn_refresh = BaseButton(_("announcement_stats.refresh"), kind="ghost")
        layout.addWidget(self.btn_refresh)
        # 对账表只读列出不一致组，零差异不会隐藏未检查覆盖提示。
        self.table = BaseTable(0, 5)
        self.table.setHorizontalHeaderLabels(
            [
                _("announcement_stats.col_source"),
                _("announcement_stats.col_no"),
                _("announcement_stats.col_declared"),
                _("announcement_stats.col_actual"),
                _("announcement_stats.col_diff"),
            ]
        )
        vertical = self.table.verticalHeader()
        if vertical is not None:
            vertical.setVisible(False)
        self.table.setSelectionBehavior(BaseTable.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(BaseTable.SelectionMode.SingleSelection)
        self.table.setEditTriggers(BaseTable.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.btn_refresh.clicked.connect(self.refresh)
        self.refresh()

    # 刷新概览与对账；读取异常向上抛给对话框，不把失败显示成零。
    def refresh(self) -> None:
        """刷新概览四卡/分布/对账覆盖和差异行；读取失败原样抛出由对话框显示错误。"""
        # 四卡与来源分布取同一份本机概览，避免多次查询产生口径漂移。
        overview = self._mgr.local_announcement_overview()
        for key, label in self.cards.items():
            label.setText(_("announcement_stats.card_" + key).format(n=overview[key]))
        sources = overview.get("by_source", {})
        statuses = overview.get("by_parse_status", {})
        source_text = " | ".join(
            f"{name}: {sources.get(key, {}).get('announcements', 0)}/{sources.get(key, {}).get('standards', 0)}"
            for name, key in [("GB", "announcement_gb"), ("HB", "announcement_hb"), ("DB", "announcement_db")]
        )
        self.distribution.setText(
            _("announcement_stats.distribution").format(
                sources=source_text,
                completed=statuses.get("completed", 0),
                pending=statuses.get("pending", 0),
                failed=statuses.get("failed", 0),
                updated=format_datetime(overview.get("latest_updated_at", "")) or "-",
            )
        )
        reconciliation = self._mgr.local_announcement_reconcile()
        self.coverage.setText(
            _("announcement_stats.coverage").format(
                checked=reconciliation["checked_groups"],
                unchecked=reconciliation["unchecked_groups"],
                mismatch=reconciliation["total"],
            )
        )
        # 差异行沿用既有声明实际口径，只读展示不提供自动修复。
        rows = reconciliation["items"]
        self.table.setRowCount(len(rows))
        for r, item in enumerate(rows):
            values = [
                item.get("source_site", ""),
                item.get("announce_no", ""),
                item.get("declared", ""),
                item.get("actual", ""),
                item.get("diff", ""),
            ]
            for c, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(r, c, cell)
