# 模块：项目//核心/处理器/_脚本
"""AnnounceUIHandler — 公告检查 UI 状态管理，替代 AnnounceMixin。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from PyQt6 import sip as _sip

# .()检查++对象存活，防御异步回调中已析构的竞态
from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
)

if TYPE_CHECKING:
    from ....core.config import ConfigManager

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ....i18n import _
from ...date_inputs import apply_date_input_display
from ...qt_lifecycle import stop_worker_gracefully
from ...runtime.announcement_auto import (
    announcement_run_active,
    end_announcement_run,
    try_begin_announcement_run,
)
from ...workers import AnnounceWorker
from .announce_flow_engine import AnnounceFlowEngine

logger = logging.getLogger(__name__)


class AnnounceUIHandler:
    """公告检查 UI 状态管理。

    职责：
      - 前置条件检查（Web 缓存互斥）
      - 构建进度对话框 + 后台 Worker 管理
      - 结果展示与失败记录落盘

    注入依赖：
      - mgr: 业务门面
      - config: 配置管理器
      - parent_widget: 对话框父窗口（QWidget）
      - pause_event: 暂停事件
    """

    def __init__(
        self,
        mgr: Any,
        config: ConfigManager,
        parent_widget: Any,
        pause_event: Any = None,
    ) -> None:
        self._mgr = mgr
        self._config = config
        self._parent = parent_widget
        self._pause_event = pause_event
        # 实例（壳，在__中创建）
        self._ann_worker: AnnounceWorker | None = None
        # 对话框控件
        self._ann_progress_label: QLabel | None = None
        self._ann_progress_bar: QProgressBar | None = None
        self._ann_start_date: QDateEdit | None = None
        self._engine = AnnounceFlowEngine()

    # ── 公开方法 ─────────────────────────────────────────────

    def on_check_announcements(self) -> None:
        """手动检查标准公告更新（工具菜单触发）。"""
        if self._offline_skipped():
            return
        if not self.check_guard():
            return
        worker = self.run_dialog()
        if worker is None:
            return
        self.show_result(worker)

    def _offline_skipped(self) -> bool:
        """B0.6：离线时跳过公告抓取并提示（离线不发起网络写入，延后到恢复后）。"""
        from ....platform.network_state import get_network_state
        from ....platform.offline_policy import Action, Decision, decide

        decision, _reason = decide(Action.ANNOUNCE, get_network_state().snapshot())
        if decision is not Decision.QUEUE:
            return False
        QMessageBox.information(self._parent, _("title_hint"), _("network.offline.announce_skip"))
        return True

    def stop_workers(self) -> None:
        """停止正在运行的公告 Worker（先断信号再协作式停止，严禁 terminate）。

        注意 `finished_signal` 连着模态进度对话框的 `dlg.accept`：断开后对话框
        不再自动关闭，但本方法只在取消/关窗路径调用，对话框随后由调用方关闭。
        """
        w = self._ann_worker
        if w is None:
            return
        stop_worker_gracefully(
            w,
            signals=(w.progress, w.finished_signal, w.error),
        )

    # ── 内部方法 ─────────────────────────────────────────────

    def _parse_announcement(self, raw: dict[str, Any]) -> dict[str, Any]:
        """委托 AnnounceFlowEngine 标准化原始公告数据。"""
        return self._engine.parse_announcement(raw)

    def _filter_by_status(self, items: list[dict[str, Any]], status: str) -> list[dict[str, Any]]:
        """委托 AnnounceFlowEngine 按状态过滤公告。"""
        return self._engine.filter_by_status(items, status)

    def check_guard(self) -> bool:
        """前置检查：A 本地公告开关打开才允许采集；B Web 开关完全独立不互斥。"""
        # A 关只禁止本机采集，不受 B Web 开关影响，避免把两个功能开关重新做成互斥。
        if not self._config.get("announcement.enabled", False):
            QMessageBox.information(
                self._parent,
                _("toolbar_announce"),
                _("announcement_disabled"),
            )
            return False
        if announcement_run_active():
            QMessageBox.information(self._parent, _("toolbar_announce"), _("announcement_fetch_busy"))
            return False
        return True

    def run_dialog(self) -> AnnounceWorker | None:
        """构建进度对话框 + 启动后台公告检查 Worker + 模态执行。返回 Worker。"""
        # 拿不到手动/后台共享租约就提示忙碌并返回，避免两个采集 worker 并发。
        if not try_begin_announcement_run():
            QMessageBox.information(self._parent, _("toolbar_announce"), _("announcement_fetch_busy"))
            return None
        dlg = BaseDialog(self._parent)
        dlg.setWindowTitle(_("announcement_check"))
        dlg.setMinimumWidth(450)
        layout = QVBoxLayout(dlg)
        enabled = self._config.get("announcement.enabled", False)
        if enabled:
            self._ann_progress_label = QLabel(_("announcement_checking"))
        else:
            self._ann_progress_label = QLabel(_("announcement_disabled"))
        layout.addWidget(self._ann_progress_label)

        date_layout = QHBoxLayout()
        date_layout.addWidget(QLabel(_("start_date")))
        self._ann_start_date = QDateEdit()
        self._ann_start_date.setCalendarPopup(True)
        apply_date_input_display(self._ann_start_date)
        min_date = QDate(1900, 1, 1)
        self._ann_start_date.setMinimumDate(min_date)
        self._ann_start_date.setSpecialValueText(_("announcement_since_unlimited"))
        configured = str(self._config.get("announcement.since_date", "") or "")
        parsed_date = QDate.fromString(configured, "yyyy-MM-dd") if configured else min_date
        self._ann_start_date.setDate(parsed_date if parsed_date.isValid() else min_date)
        date_layout.addWidget(self._ann_start_date)
        date_layout.addStretch()
        layout.addLayout(date_layout)

        self._ann_progress_bar = QProgressBar()
        layout.addWidget(self._ann_progress_bar)
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        cancel_btn = BaseButton(_("btn_cancel"), kind="ghost")
        btn_layout.addWidget(cancel_btn)
        layout.addLayout(btn_layout)

        chosen = self._ann_start_date.date()
        since_date = "" if chosen == min_date else chosen.toString("yyyy-MM-dd")
        try:
            self._ann_worker = AnnounceWorker(
                self._mgr, since_date=since_date, pause_event=self._pause_event, parent=self._parent
            )
            self._ann_worker.progress.connect(self._on_progress)
            self._ann_worker.finished_signal.connect(dlg.accept)
            self._ann_worker.finished_signal.connect(end_announcement_run)
            self._ann_worker.error.connect(self._on_worker_error)
            cancel_btn.clicked.connect(self._ann_worker.stop)
            self._ann_worker.start()
        except Exception:
            end_announcement_run()
            raise
        dlg.exec()
        return self._ann_worker

    def _on_worker_error(self, msg: str) -> None:
        """Worker 异常时弹出本地通知。"""
        from ....platform.notify import NotifyService

        NotifyService.get().show(_("notify.worker_error"), f"announce: {msg}", duration=5000)

    def show_result(self, worker: AnnounceWorker) -> None:
        """弹窗展示公告检查结果。"""
        if worker._stopped:
            QMessageBox.information(self._parent, _("announcement_check"), _("announcement_cancelled"))
        elif worker._error and not worker._matched:
            QMessageBox.warning(self._parent, _("announcement_check"), worker._error)
        else:
            failures = getattr(worker, "_failures", [])
            fail_msg = ""
            if failures:
                # B1：失败明细已由 `announce_stream` 写入 fetch_failures（含 reason_code），
                # 不再写 data/announce_failures.json 旁路；弹窗只给条数 + 原因标签。
                codes = sorted({str(f.get("reason_code") or "unknown") for f in failures})
                labels = ", ".join(_("announce_reason_" + code) for code in codes)
                fail_msg = _("announcement_failures").format(count=len(failures))
                if labels:
                    fail_msg += " " + labels
            QMessageBox.information(
                self._parent,
                _("announcement_check"),
                _("announcement_complete").format(total=worker._total, matched=worker._matched) + fail_msg,
            )
            from ....platform.notify import NotifyService

            if worker._matched > 0:
                NotifyService.get().show(
                    _("announcement_complete_toast"),
                    _("announcement_complete_detail").format(total=worker._total, matched=worker._matched),
                )

    def _on_progress(self, current: int, total: int, matched: int) -> None:
        """更新公告检查进度——防御 Widget 已销毁的竞态条件。
        sip.isdeleted 检查 C++ 对象是否已析构，比 try/except RuntimeError 更精确。
        """
        if self._ann_progress_bar is not None and not _sip.isdeleted(self._ann_progress_bar):
            self._ann_progress_bar.setMaximum(total)
            self._ann_progress_bar.setValue(current)
        if self._ann_progress_label is not None and not _sip.isdeleted(self._ann_progress_label):
            self._ann_progress_label.setText(
                _("announcement_progress").format(current=current, total=total, matched=matched)
            )
