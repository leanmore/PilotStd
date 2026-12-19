# 模块：项目//_查询_脚本
# 待确认二次查询对话框—从入口_脚本提取
# 分隔
# 提供站点选择、冷却等待、批量查询功能。

import logging
from typing import Any, Optional

from PyQt6.QtCore import QThread, QTimer
from PyQt6.QtWidgets import (
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ..i18n import _
from .pending_list_panel import PendingListPanel, display_name, standard_number
from .qt_lifecycle import stop_worker_gracefully
from .theme_tokens import qss_foreground
from .workers import QueryWorker

logger = logging.getLogger(__name__)


# ──：待确认查询主对话框──


class PendingQueryDialog(BaseDialog):
    """待确认二次查询对话框：选择网站/本地数据库、等待冷却、执行查询。"""

    LOCAL_DB_KEY = "_local_db"  # 本地数据库选项的内部标识

    def __init__(self, manager: Any, parsed_list: Any, parent: Any = None) -> None:
        """manager: StandardManager 实例，用于查询及站点管理。"""
        self._init_fields(manager, parsed_list, parent)

        self.setWindowTitle(_("title_pending_query"))
        self.setMinimumSize(760, 520)
        layout = QVBoxLayout(self)

        layout.addWidget(self._build_info_label())
        layout.addWidget(self._build_pending_panel())
        layout.addWidget(self._build_site_selection_group())

        progress, btn_row, cancel_btn = self._build_progress_and_buttons()
        layout.addWidget(progress)
        layout.addLayout(btn_row)

        self._connect_signals_and_timer(cancel_btn)

        # ── 初始化字段 ──

    def _init_fields(self, manager: Any, parsed_list: Any, parent: Any) -> None:
        """基类构造 + 成员变量初始化。"""
        super().__init__(parent)
        self._mgr = manager
        self._parsed_list = parsed_list
        self._selected_site: str | None = None
        self._results: list[Any] = []
        self._worker: Optional[QThread] = None
        self._countdown_active = False
        self._has_local_db = self._check_local_db_available()

    # ──用户界面构建──

    def _build_info_label(self) -> QLabel:
        """创建信息栏 QLabel。"""
        info = QLabel(_("pq_info_count").format(count=len(self._parsed_list)))
        info.setStyleSheet("font-weight: bold;")
        return info

    def _build_pending_panel(self) -> PendingListPanel:
        """创建待确认清单面板（只读展示 + 过滤 + 刷新 + 分页）。

        数据来自共享 `manager.get_pending_items()`：`in_local_index` / `source_known` /
        `reason_key` 等计算字段由共享 lane 追加，本面板按未知降级，不硬依赖。
        面板只负责展示，**不**对「本地已有」行做批量核销（防误核销）。
        """
        self._pending_panel = PendingListPanel(self._fetch_pending_rows, self)
        return self._pending_panel

    def _fetch_pending_rows(self) -> list[Any]:
        """读取共享待确认行；管理器不支持或读失败时返回空列表（优雅降级）。"""
        getter = getattr(self._mgr, "get_pending_items", None)
        if not callable(getter):
            return []
        try:
            rows = getter()
        except Exception as e:
            logger.warning("待确认清单读取失败，按空列表降级: %s", e)
            return []
        return list(rows) if isinstance(rows, (list, tuple)) else []

    def _build_parsed_from_pending(self) -> list[Any]:
        """解析列表为空时，用当前过滤后的待确认行拼二次查询目标。

        标准号交给共享 `mgr.parse_standard_number` 解析（与 CSV 流程同口径，不重写解析规则）；
        名称优先用 manager 行内名称回填，便于查询结果表显示。
        """
        parsed_list: list[Any] = []
        for row in self._pending_panel.visible_rows:
            number = standard_number(row)
            if not number:
                continue
            try:
                parsed = self._mgr.parse_standard_number(number + ".pdf")
            # 待确认行标准号解析失败只 warning 后 continue：一条脏文件名不能阻断其余待确认行构造二次查询目标。
            # 但这条不会进本次解析列表或查询目标，用户也看不到失败清单，只能查日志后手工处理。
            except Exception as e:
                logger.warning("待确认标准号解析失败: %s — %s", number, e)
                continue
            if not parsed:
                continue
            name = display_name(row)
            if name and not getattr(parsed, "std_name", ""):
                parsed.std_name = name
            parsed_list.append(parsed)
        return parsed_list

    def _build_site_selection_group(self) -> QGroupBox:
        """创建站点单选按钮组（QGroupBox + QGridLayout）。"""
        len(self._mgr.get_query_sites()) + (1 if self._has_local_db else 0)
        gb = QGroupBox(_("pq_source_group"))
        gb_layout = QGridLayout(gb)
        gb_layout.setColumnStretch(0, 1)
        gb_layout.setColumnStretch(1, 1)
        self._radio_group: dict[str, QRadioButton] = {}
        self._cooldown_labels: dict[str, QLabel] = {}

        all_sites = self._mgr.get_query_sites()
        self._build_site_grid(gb_layout, all_sites)
        if self._has_local_db:
            self._build_local_db_option(gb_layout, all_sites)
        return gb

    def _build_site_grid(self, gb_layout: QGridLayout, all_sites: list[str]) -> None:
        """在网格中排列各站点单选按钮。"""
        for i, name in enumerate(all_sites):
            adapter = self._mgr.get_site_adapter(name)
            label = adapter.site_label if adapter else name
            row, col = i // 2, i % 2
            item_layout = QHBoxLayout()
            rb = QRadioButton(label)
            self._radio_group[name] = rb
            cd_label = QLabel("")
            cd_label.setStyleSheet(qss_foreground("textDim", "font-size: 9pt;"))
            self._cooldown_labels[name] = cd_label
            item_layout.addWidget(rb)
            item_layout.addStretch()
            item_layout.addWidget(cd_label)
            gb_layout.addLayout(item_layout, row, col)

    def _build_local_db_option(self, gb_layout: QGridLayout, all_sites: list[str]) -> None:
        """添加本地数据库单选选项。"""
        i = len(all_sites)
        row, col = i // 2, i % 2
        item_layout = QHBoxLayout()
        rb = QRadioButton(_("pq_local_db_label"))
        tip = QLabel(_("pq_cached_label"))
        tip.setStyleSheet(qss_foreground("successText", "font-size: 9pt;"))
        self._radio_group[self.LOCAL_DB_KEY] = rb
        self._cooldown_labels[self.LOCAL_DB_KEY] = QLabel("")
        item_layout.addWidget(rb)
        item_layout.addStretch()
        item_layout.addWidget(tip)
        gb_layout.addLayout(item_layout, row, col)

    def _build_progress_and_buttons(self) -> tuple[QProgressBar, QHBoxLayout, QPushButton]:
        """创建进度条 + 按钮行。返回 (progress, btn_row, cancel_btn)。"""
        self._progress = QProgressBar()
        self._progress.setVisible(False)

        btn_row = QHBoxLayout()
        self._start_btn = BaseButton(_("pq_start_query_btn"), kind="primary")
        cancel_btn = BaseButton(_("btn_cancel"), kind="ghost")
        btn_row.addStretch()
        btn_row.addWidget(self._start_btn)
        btn_row.addWidget(cancel_btn)

        return self._progress, btn_row, cancel_btn

    def _connect_signals_and_timer(self, cancel_btn: QPushButton) -> None:
        """连接按钮信号 + 启动冷却刷新定时器。"""
        self._start_btn.clicked.connect(self._on_start)
        cancel_btn.clicked.connect(self.reject)

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_cooldown)
        self._refresh_timer.start(1000)
        self._refresh_cooldown()

    # ── 生命周期 ──

    def reject(self) -> None:
        """取消对话框：清理 Worker + 定时器后关闭。"""
        self._cleanup()
        super().reject()

    def closeEvent(self, event: Any) -> None:
        """关闭窗口事件：清理后台资源。"""
        self._cleanup()
        super().closeEvent(event)

    def _cleanup(self) -> None:
        """停止定时器和后台 Worker 线程（先断信号再协作式停止，严禁 terminate）。"""
        self._refresh_timer.stop()
        w = self._worker
        if w is None:
            return
        stop_worker_gracefully(
            w,
            signals=(w.result_ready, w.finished_signal, w.error),  # type: ignore[attr-defined]
            timeout_ms=3000,
        )

    # ── 冷却刷新 ──

    def _refresh_cooldown(self) -> None:
        """每秒刷新冷却显示。若所选站点冷却结束则自动发起查询。"""
        all_sites = self._mgr.get_query_sites()
        for name in all_sites:
            remaining = self._mgr.get_site_cooldown(name)
            rb = self._radio_group.get(name)
            cd_label = self._cooldown_labels.get(name)
            if not rb or not cd_label:
                continue
            if remaining > 0:
                mins = int(remaining // 60)
                secs = int(remaining % 60)
                cd_label.setText(_("pq_wait_cooldown_btn").format(min=mins, sec=secs))
                rb.setEnabled(False)
            else:
                cd_label.setText("")
                rb.setEnabled(True)

        # 用户选中了冷却站点 → 冷却结束自动查询
        if self._countdown_active and self._selected_site:
            if self._mgr.get_site_cooldown(self._selected_site) <= 0:
                self._countdown_active = False
                self._start_btn.setEnabled(True)
                self._start_btn.setText(_("pq_start_query_btn"))
                self._do_query()

    # ── 查询流程 ──

    def _on_start(self) -> None:
        """用户点击开始查询。"""
        # 未传入解析列表（DB 待确认消费路径）时，用当前过滤后的待确认行作为查询目标
        if not self._parsed_list:
            self._parsed_list = self._build_parsed_from_pending()
            if not self._parsed_list:
                QMessageBox.warning(self, _("title_hint"), _("pending_list_empty"))
                return
        for name, rb in self._radio_group.items():
            if rb.isChecked():
                self._selected_site = name
                break
        if not self._selected_site:
            QMessageBox.warning(self, _("title_hint"), _("select_site_first"))
            return

        # 检查重试次数限制（每个待确认标准最多自动查询 3 次）
        for parsed in self._parsed_list:
            num = parsed.get_full_number()
            if self._mgr.is_requery_exhausted(num):
                QMessageBox.warning(
                    self,
                    _("title_hint"),
                    _("pending_query.retry_exhausted").format(number=num),
                )
                return
            count = self._mgr.get_requery_count(num)
            if count >= 2:
                reply = QMessageBox.question(
                    self,
                    _("title_hint"),
                    _("pending_query.retry_confirm").format(number=num, count=count),
                )
                if reply != QMessageBox.StandardButton.Yes:
                    return

        # 本地数据库直接查询，无冷却
        if self._selected_site == self.LOCAL_DB_KEY:
            self._do_local_query()
            return

        remaining = self._mgr.get_site_cooldown(self._selected_site)
        if remaining > 0:
            mins = int(remaining // 60)
            secs = int(remaining % 60)
            if remaining > 14400:
                hours = int(remaining // 3600)
                QMessageBox.information(
                    self,
                    _("title_site_cooldown"),
                    _("msg_cool_down_info").format(hours=hours),
                )
            self._countdown_active = True
            self._start_btn.setEnabled(False)
            self._start_btn.setText(_("pq_wait_cooldown_btn").format(min=mins, sec=secs))
            self._refresh_timer.start(1000)
            return

        self._do_query()

    def _do_query(self) -> None:
        """执行查询。"""
        self._start_btn.setEnabled(False)
        self._start_btn.setText(_("pq_querying_btn"))
        self._progress.setVisible(True)
        self._progress.setMaximum(len(self._parsed_list))

        # 禁用站点选择
        for rb in self._radio_group.values():
            rb.setEnabled(False)

        # 验证所选站点适配器存在
        adapter = self._mgr.query_engine.get_adapter(self._selected_site)
        if not adapter:
            QMessageBox.critical(
                self,
                _("title_error"),
                _("pending_query.site_unavailable").format(error=self._selected_site),
            )
            self.reject()
            return

        # 接收参数，由管理器.查询()透传给路由引擎
        self._results = []
        self._worker = QueryWorker(
            self._mgr, self._parsed_list, site=self._selected_site, force_refresh=True, parent=self
        )
        self._worker.result_ready.connect(self._on_single_result)
        self._worker.finished_signal.connect(self._on_query_finished)
        self._worker.error.connect(lambda msg: self._notify_error("query_pending", msg))
        self._worker.start()

    # ── 错误通知 ──

    def _notify_error(self, worker_name: str, error_msg: str) -> None:
        """Worker 异常时发送通知（失败记录日志，不阻塞）。"""
        try:
            if hasattr(self._mgr, "notification_mgr"):
                self._mgr.notification_mgr.send_event("worker_error", {"worker": worker_name, "error": error_msg})
        except Exception as e:
            # i18n-allow: 内部运维日志
            logger.warning("工作线程异常通知发送失败: %s", e)

    # ── 本地数据库查询 ──

    def _check_local_db_available(self) -> bool:
        """检查用户是否已开启公告数据库（设置→网络→标准公告自动更新）。"""
        try:
            from ..core.config import ConfigManager

            cfg = ConfigManager()
            return bool(cfg.get("announcement.enabled", False))
        except Exception as e:
            # 读取失败被当成「未开启」会把用户引向设置页，必须能区分配置故障：
            # i18n-allow: 内部运维日志
            logger.warning("待确认查询公告配置读取失败，按未开启处理: %s", e)
            return False

    def _do_local_query(self) -> None:
        """本地数据库查询（委托 manager）。"""
        self._start_btn.setEnabled(False)
        self._start_btn.setText(_("pq_query_local_btn"))
        self._progress.setVisible(True)
        self._progress.setMaximum(len(self._parsed_list))

        self._results = self._mgr.query_local_cache(self._parsed_list)
        self._progress.setValue(len(self._parsed_list))
        self._on_query_finished(None)

    # ── 查询结果回调 ──

    def _on_single_result(self, idx: int, result: Any) -> None:
        """单条查询结果就绪时更新进度条。"""
        self._results.append((idx, result))
        self._progress.setValue(len(self._results))

    def _on_query_finished(self, _results: Any) -> None:
        """所有查询完成后：统计结果、更新重试计数、弹出摘要。"""
        self._refresh_timer.stop()
        self._start_btn.setText(_("completed"))
        total = len(self._parsed_list)
        found = sum(1 for _, r in self._results if r.standard_name)
        failed = total - found
        # 31:查询成功的条目从待确认列表移除
        confirmed_items = []
        for idx, result in self._results:
            parsed = self._parsed_list[idx]
            num = parsed.get_full_number()
            if result and result.standard_name:
                confirmed_items.append(parsed)
            else:
                new_count = self._mgr.increment_requery_count(num)
                # 同一标准号累计二次查询失败达到 3 次就置为 manual_required、移出 pending 自动循环，之后由用户手动处理；
                # 取 3 次的业务依据待作者确认。
                if new_count >= 3:
                    self._mgr.mark_manual_required(num)

        if confirmed_items:
            self._mgr.resolve_pending(confirmed_items, "confirmed")
        QMessageBox.information(
            self,
            _("title_pending_query_complete"),
            _("msg_pending_query_complete").format(found=found, failed=failed),
        )
        self.accept()

    # ── 获取查询结果 ──

    def get_results(self) -> list[Any]:
        """返回查询结果列表。"""
        return self._results
