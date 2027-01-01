"""Win 公告管理面（WG-01..04）：本机列表/详情/收藏/解析重解析/失败明细。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from pilotstd.i18n import _
from pilotstd.i18n.datetime_format import format_datetime
from pilotstd.ui.date_cells import set_business_date_cell
from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect
from pilotstd.ui.widgets.base_table import BaseTable

# 公告列表「发布日期」列下标（GOV-10 约定）：与列表 vals 列顺序一致；显示本地化，UserRole 保留 raw。
_LIST_DATE_COL = 1


# 只读纯文本单元，公告数据不被当作富文本解释。
def _cell(text: Any, column: int | None = None) -> QTableWidgetItem:
    """只读表格单元统一文本；公告发布日期列按当前语言显示并存 raw（GOV-10）。"""
    item = QTableWidgetItem(str(text if text is not None else ""))
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if column == _LIST_DATE_COL:
        set_business_date_cell(item, text)
    return item


# 统一只读单选表格，列宽可调并隐藏无关纵表头。
def _table(headers: list[str]) -> QTableWidget:
    """统一只读选择行表格；列宽可拖动，隐藏纵表头节省宽度。"""
    table = BaseTable(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
    table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
    table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
    vertical = table.verticalHeader()
    if vertical is not None:
        vertical.setVisible(False)
    header = table.horizontalHeader()
    assert header is not None
    header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
    header.setStretchLastSection(True)
    return table


def _selected_rows(table: QTableWidget) -> list[int]:
    """收窄Qt可选信号模型；无选择模型时返回空列表而不是崩溃。"""
    model = table.selectionModel()
    return [index.row() for index in model.selectedRows()] if model is not None else []


def _cell_text(table: QTableWidget, row: int, column: int) -> str:
    """统一读取只读单元文本；缺失单元按空串，不让界面崩溃。"""
    item = table.item(row, column)
    return item.text() if item is not None else ""


class AnnouncementCenterDialog(BaseDialog):
    """非自动动作的本地公告管理；打开只查本地库，所有网络解析/重解析在后台worker。"""

    # 构造只读本地库并立即刷新，不自动触发任何抓取或解析。
    def __init__(self, mgr: Any, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._worker: Any = None
        self._detail: dict[str, Any] | None = None
        self.setWindowTitle(_("announcement.center_title"))
        self.resize(1180, 760)
        root = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.keyword = BaseInput()
        self.keyword.setPlaceholderText(_("announcement.filter_keyword"))
        self.source = BaseSelect()
        for text, value in [
            (_("announcement.filter_all_sources"), ""),
            ("GB", "announcement_gb"),
            ("HB", "announcement_hb"),
            ("DB", "announcement_db"),
        ]:
            self.source.addItem(text, value)
        self.status = BaseSelect()
        for key, value in [
            ("announcement.filter_all_status", ""),
            ("announcement.status_pending", "pending"),
            ("announcement.status_completed", "completed"),
            ("announcement.status_failed", "failed"),
        ]:
            self.status.addItem(_(key), value)
        self.favorite_only = QCheckBox(_("announcement.favorite_only"))
        btn_refresh = BaseButton(_("announcement.refresh"), kind="ghost")
        for widget in (self.keyword, self.source, self.status, self.favorite_only, btn_refresh):
            filters.addWidget(widget)
        root.addLayout(filters)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_announcement_tab()
        self._build_failure_tab()
        from .announcement_stats_panel import AnnouncementStatsPanel

        self.stats_panel = AnnouncementStatsPanel(mgr)
        self.tabs.addTab(self.stats_panel, _("announcement_stats.tab"))
        self.footer_status = QLabel("")
        root.addWidget(self.footer_status)
        close = BaseButton(_("btn_close"), kind="ghost")
        close.clicked.connect(self.reject)
        root.addWidget(close)
        btn_refresh.clicked.connect(self.refresh_all)
        self.keyword.returnPressed.connect(self.refresh_list)
        self.source.currentIndexChanged.connect(self.refresh_list)
        self.status.currentIndexChanged.connect(self.refresh_list)
        self.favorite_only.toggled.connect(self.refresh_list)
        self.refresh_all()

    # 公告页上方列表下方详情，标准收藏按选中记录动作。
    def _build_announcement_tab(self) -> None:
        """上表公告头，下区详情+标准记录；选择行后才显示动作，避免误操作别条。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        split = QSplitter(Qt.Orientation.Vertical)
        self.list_table = _table(
            [
                _("announcement.col_favorite"),
                _("announcement.col_date"),
                _("announcement.col_no"),
                _("announcement.col_title"),
                _("announcement.col_source"),
                _("announcement.col_records"),
                _("announcement.col_status"),
            ]
        )
        self.list_table.itemSelectionChanged.connect(self._on_select_announcement)
        split.addWidget(self.list_table)
        detail = QWidget()
        dl = QVBoxLayout(detail)
        self.detail_label = QLabel(_("announcement.select_hint"))
        self.detail_label.setWordWrap(True)
        dl.addWidget(self.detail_label)
        self.raw_text = QTextEdit()
        self.raw_text.setReadOnly(True)
        self.raw_text.setMaximumHeight(92)
        dl.addWidget(self.raw_text)
        self.record_table = _table(
            [
                _("announcement.col_standard"),
                _("announcement.col_name"),
                _("announcement.col_record_status"),
                _("announcement.col_parser"),
                _("announcement.col_favorite"),
            ]
        )
        self.record_table.itemSelectionChanged.connect(self._on_select_record)
        dl.addWidget(self.record_table)
        actions = QHBoxLayout()
        self.btn_favorite = BaseButton(_("announcement.favorite_add"), kind="ghost")
        self.btn_reparse = BaseButton(_("announcement.reparse_source"), kind="ghost")
        for btn in (self.btn_favorite, self.btn_reparse):
            btn.setEnabled(False)
            actions.addWidget(btn)
        dl.addLayout(actions)
        split.addWidget(detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        layout.addWidget(split)
        self.tabs.addTab(page, _("announcement.tab_list"))
        self.btn_favorite.clicked.connect(self._toggle_favorite)
        self.btn_reparse.clicked.connect(lambda: self._start_action("reparse"))

    # 失败页只读本地失败表，筛选变化仅重查，不自动重试。
    def _build_failure_tab(self) -> None:
        """抓取/附件解析失败全局明细；只按现有字段筛选，不虚构公告关联。"""
        page = QWidget()
        layout = QVBoxLayout(page)
        top = QHBoxLayout()
        self.fail_unresolved = QCheckBox(_("announcement.failures_unresolved_only"))
        self.fail_unresolved.setChecked(True)
        self.fail_type = BaseSelect()
        self.fail_type.addItem(_("announcement.failures_all_types"), "")
        self.fail_type.addItem(_("announcement.failures_fetch"), "scheduled")
        self.fail_type.addItem(_("announcement.failures_parse"), "attachment_parse")
        btn_refresh = BaseButton(_("announcement.refresh"), kind="ghost")
        for widget in (self.fail_unresolved, self.fail_type, btn_refresh):
            top.addWidget(widget)
        layout.addLayout(top)
        self.failure_table = _table(
            [
                _("announcement.failures_time"),
                _("announcement.failures_source"),
                _("announcement.failures_type"),
                _("announcement.failures_reason"),
                _("announcement.failures_message"),
                _("announcement.failures_retry"),
                _("announcement.failures_resolved"),
            ]
        )
        layout.addWidget(self.failure_table, 1)
        self.btn_resolve = BaseButton(_("announcement.failures_resolve"), kind="ghost")
        layout.addWidget(self.btn_resolve)
        self.tabs.addTab(page, _("announcement.tab_failures"))
        self.fail_unresolved.toggled.connect(self.refresh_failures)
        self.fail_type.currentIndexChanged.connect(self.refresh_failures)
        btn_refresh.clicked.connect(self.refresh_failures)
        self.btn_resolve.clicked.connect(self._resolve_selected)
        self.failure_table.itemSelectionChanged.connect(self._on_failure_selected)

    # 统一刷新列表与失败角标，只读数据源不改变公告状态。
    def refresh_all(self) -> None:
        """刷新本地列表/失败页并更新未解决角标；不触发抓取或解析。"""
        self.refresh_list()
        self.refresh_failures()
        # 公告统计/对账第三tab与列表/失败页同源只读刷新；显式刷新避免展示旧快照。
        if hasattr(self, "stats_panel"):
            self.stats_panel.refresh()

    # 公告头列表按筛选只读本机库，显示有效状态与本机收藏数。
    def refresh_list(self) -> None:
        """按筛选只读本机 announcements/announcement_record；保持选中公告时同步详情。"""
        self._detail = None
        self._reset_detail()
        data = self._mgr.list_local_announcements(
            keyword=self.keyword.text(),
            source_site=str(self.source.currentData() or ""),
            status=str(self.status.currentData() or ""),
            favorite_only=self.favorite_only.isChecked(),
        )
        rows = data["items"]
        self.list_table.setRowCount(len(rows))
        for r, item in enumerate(rows):
            vals = [
                "★" + str(item.get("favorite_count", 0)) if item.get("favorite_count") else "",
                item.get("publish_date", ""),
                item.get("announce_no", ""),
                item.get("title", ""),
                item.get("source_site", ""),
                str(item.get("record_count", 0)),
                _("announcement.status_" + item["effective_status"]),
            ]
            for c, value in enumerate(vals):
                self.list_table.setItem(r, c, _cell(value, c))
        self.footer_status.setText(_("announcement.count").format(total=data["total"]))

    # 切换公告前清空旧详情和动作，避免继续操作上一条公告。
    def _reset_detail(self) -> None:
        """清空上一公告详情与动作，避免列表刷新后按钮仍操作旧身份。"""
        self.detail_label.setText(_("announcement.select_hint"))
        self.raw_text.clear()
        self.record_table.setRowCount(0)
        for btn in (self.btn_favorite, self.btn_reparse):
            btn.setEnabled(False)

    # 列表选择按来源与公告号共同定位，不凭裸公告号猜来源。
    def _on_select_announcement(self) -> None:
        """按选中行 source+announce_no 读取本地详情；同号多来源不靠裸公告号取数。"""
        indexes = _selected_rows(self.list_table)
        # 未选中公告不加载详情，避免凭旧选择展示错公告。
        if not indexes:
            return
        row = indexes[0]
        source = _cell_text(self.list_table, row, 4)
        no = _cell_text(self.list_table, row, 2)
        self.load_detail(no, source)

    # 详情展示标准明细；关闭本机采集时仍可看已存数据但禁用联网动作。
    def load_detail(self, announce_no: str, source_site: str) -> None:
        """加载详情并填充标准明细/收藏状态；解析动作遵守A开关且运行中disabled。"""
        detail = self._mgr.get_local_announcement(announce_no, source_site)
        # 详情查不到时清空旧详情和按钮，不继续操作已不存在的公告。
        if not detail:
            self._detail = None
            self._reset_detail()
            return
        self._detail = detail
        self.detail_label.setText(
            f"{detail['announce_no']} | {detail['source_site']} | "
            f"{_('announcement.status_' + str(detail['effective_status']))} | "
            f"{_('announcement.col_records')}: {detail['record_count']} | {detail.get('title', '')}"
        )
        raw = str(detail.get("raw_data") or "")
        # 原文只展示有界摘要，超长内容截断避免界面被灌满。
        self.raw_text.setPlainText(raw[:1400] + ("…" if len(raw) > 1400 else ""))
        records = detail["records"]
        self.record_table.setRowCount(len(records))
        for r, record in enumerate(records):
            vals = [
                record.get("standard_number", ""),
                record.get("std_name", ""),
                record.get("status", ""),
                record.get("parser_engine", ""),
                "★" if record.get("favorite") else "",
            ]
            for c, value in enumerate(vals):
                self.record_table.setItem(r, c, _cell(value))
        local_enabled = bool(self._mgr.get_announcement_source_state().get("local_enabled", True))
        running = self._worker is not None and self._worker.isRunning()
        self.btn_reparse.setEnabled(local_enabled and not running)
        self._on_select_record()

    # 返回当前选中标准行，没有选择时不执行收藏。
    def _selected_record(self) -> dict[str, Any] | None:
        """返回详情中选中的标准行；未选中时 None（收藏按钮不作用到头行）。"""
        # 没有选中标准行不执行收藏，收藏身份必须是具体标准号。
        if not self._detail:
            return None
        indexes = _selected_rows(self.record_table)
        # 没有选择记录返回空，不让收藏按钮作用到公告头。
        if not indexes:
            return None
        idx = indexes[0]
        records = self._detail.get("records", [])
        return records[idx] if 0 <= idx < len(records) else None

    # 空标准号禁用收藏，有效号按已收藏状态切换按钮文案。
    def _on_select_record(self) -> None:
        """只有非空标准号才启用收藏；空号明确禁用，不用伪造key。"""
        record = self._selected_record()
        valid = record is not None and bool(str(record.get("standard_number") or "").strip())
        self.btn_favorite.setEnabled(valid)
        if record:
            self.btn_favorite.setText(
                _("announcement.favorite_remove") if record.get("favorite") else _("announcement.favorite_add")
            )

    # 收藏切换只写本机收藏表，随后刷新列表和当前详情。
    def _toggle_favorite(self) -> None:
        """收藏/取消按标准号幂等并刷新本机列表；无跨端同步。"""
        record = self._selected_record()
        # 收藏切换必须同时有当前详情和有效标准行，否则不写库。
        if not record or not self._detail:
            return
        detail = self._detail
        number = str(record["standard_number"])
        if record.get("favorite"):
            self._mgr.remove_local_favorite(number)
        else:
            self._mgr.add_local_favorite(number)
        self.refresh_list()
        self.load_detail(detail["announce_no"], detail["source_site"])

    # 解析与重解析交给后台线程，同一时刻只允许一个公告写入任务。
    def _start_action(self, action: str) -> None:
        """启动解析/重解析 worker 并锁动作按钮；单飞失败只提示不并发写公告。"""
        # 后台任务已在运行或未选公告时不再启动，保证单公告单飞。
        if not self._detail or (self._worker is not None and self._worker.isRunning()):
            return
        from pilotstd.ui.runtime.announcement_management_worker import AnnouncementTaskWorker

        worker = AnnouncementTaskWorker(
            self._mgr, action, self._detail["announce_no"], self._detail["source_site"], self
        )
        self._worker = worker
        worker.done_signal.connect(self._on_action_done)
        worker.failed_signal.connect(self._on_action_failed)
        worker.busy_occurred.connect(self._on_action_busy)
        worker.finished.connect(self._on_worker_finished)
        self.btn_reparse.setEnabled(False)
        self.footer_status.setText(_("announcement.action_running"))
        worker.start()

    # 后台终态后重查本地详情与失败表，不依赖内存猜测成功。
    def _on_action_done(self, result: dict[str, Any]) -> None:
        """后台终态：仅刷新读侧；失败由内核保留旧记录并写fetch_failures。"""
        detail = self._detail
        if detail:
            self.load_detail(detail["announce_no"], detail["source_site"])
        self.refresh_failures()
        status = str(result.get("status", ""))
        self.footer_status.setText(_("announcement.action_done").format(status=status))

    # 后台异常如实显示摘要，不伪报成功也不删除旧记录。
    def _on_action_failed(self, message: str) -> None:
        """worker异常可读回报，不伪报成功；原因为主界面内部错误摘要。"""
        self.footer_status.setText(_("announcement.action_failed").format(error=message))

    # 其他公告任务持锁时仅提示本次跳过，不并发执行。
    def _on_action_busy(self) -> None:
        """已有抓取/其他公告任务持锁：说明正在运行，本次不并发。"""
        self.footer_status.setText(_("announcement.action_busy"))

    # 线程真正结束后才释放引用与恢复按钮，避免销毁仍在运行的线程。
    def _on_worker_finished(self) -> None:
        """QThread已真正结束才丢引用并恢复可用按钮，防止Qt销毁运行中线程。"""
        self._worker = None
        if self._detail:
            self.load_detail(self._detail["announce_no"], self._detail["source_site"])

    # 失败明细按任务类型和未解决筛选分页，保留原因码与错误原文。
    def refresh_failures(self) -> None:
        """读本机fetch_failures分页；更新未解决角标并保持/清除选择。"""
        data = self._mgr.list_announcement_failures(
            task_type=str(self.fail_type.currentData() or ""),
            unresolved_only=self.fail_unresolved.isChecked(),
            page_size=200,
        )
        rows = data["items"]
        self.failure_table.setRowCount(len(rows))
        for r, item in enumerate(rows):
            vals = [
                # fetch_failures.created_at 由 SQLite CURRENT_TIMESTAMP 写入，无偏移时按 UTC 解释。
                format_datetime(item.get("created_at", ""), assume_utc=True),
                item.get("source_site", ""),
                item.get("task_type", ""),
                item.get("reason_code", ""),
                str(item.get("error_message", "")).replace("\n", "↵"),
                str(item.get("retry_count", 0)),
                _("announcement.failures_resolved") if item.get("resolved") else _("announcement.failures_unresolved"),
            ]
            for c, value in enumerate(vals):
                self.failure_table.setItem(r, c, _cell(value))
        self.tabs.setTabText(1, _("announcement.tab_failures_n").format(n=data["unresolved"]))
        self.btn_resolve.setEnabled(False)

    # 只有选中的未解决行允许人工确认，已解决行不重复操作。
    def _on_failure_selected(self) -> None:
        """只允许标记未解决的选择行；已解决/无选择禁用。"""
        idx = _selected_rows(self.failure_table)
        enabled = False
        if idx:
            row = idx[0]
            enabled = _cell_text(self.failure_table, row, 6) == _("announcement.failures_unresolved")
        self.btn_resolve.setEnabled(enabled)

    # 标记已解决只改已解决列，不重试不删除也不改其他字段。
    def _resolve_selected(self) -> None:
        """人工标记已解决：仅resolved=1；不是重试，不删除、不改message/reason。"""
        idx = _selected_rows(self.failure_table)
        # 未选择失败行不执行人工确认，避免误改其他记录。
        if not idx:
            return
        row = idx[0]
        cell = _cell_text(self.failure_table, row, 0)
        # 可见表只列已选范围，按过滤结果行定位失败标识，避免误把表格行号当数据库标识。
        data = self._mgr.list_announcement_failures(
            task_type=str(self.fail_type.currentData() or ""),
            unresolved_only=self.fail_unresolved.isChecked(),
            page_size=200,
        )
        if cell and row < len(data["items"]):
            self._mgr.resolve_announcement_failure(int(data["items"][row]["id"]))
        self.refresh_failures()
        self.footer_status.setText(_("announcement.failure_resolved_done"))

    # 后台任务运行中拒绝关窗，防止销毁仍在工作的线程。
    def reject(self) -> None:
        """worker运行中禁止关窗，避免销毁运行中QThread；结束后可正常关闭。"""
        # 后台线程仍运行拒绝关窗，防止销毁运行中的线程造成崩溃。
        if self._worker is not None and self._worker.isRunning():
            self.footer_status.setText(_("announcement.action_running"))
            return
        super().reject()
