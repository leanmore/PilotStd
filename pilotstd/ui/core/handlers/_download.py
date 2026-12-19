# 模块：项目//核心/处理器/_下载脚本
"""DownloadUIHandler — 下载 UI 状态管理，替代 DownloadMixin。

薄包装层：Worker 管理 + Qt 控件交互。纯逻辑委托给 DownloadFlowEngine。
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING, Any, Callable

from PyQt6.QtWidgets import QFileDialog, QMessageBox, QTableWidget

if TYPE_CHECKING:
    from ....core.config import ConfigManager

from ....core.notification.batch import batch_scope
from ....i18n import _
from ....manager.facade._receipts import (
    DOWNLOAD_FAILED,
    DOWNLOAD_SKIPPED_ADOPTED,
    DOWNLOAD_SKIPPED_EXISTS,
    DOWNLOAD_SUCCESS,
)
from ....platform.offline_policy import Decision
from ...qt_lifecycle import stop_worker_gracefully
from ...workers import DownloadWorker, RowUpdate
from ..event_bus import EventBus
from .download_flow_engine import DownloadFlowEngine
from .download_offline import OfflineDownloadCoordinator

logger = logging.getLogger(__name__)


class DownloadUIHandler:
    """下载 UI 状态管理，替代 DownloadMixin。

    职责：下载前置检查、调用 mgr.download_stream、表格更新、结果弹窗。
    通过显式依赖注入替代多重继承，共享 UI 操作（弹窗/进度）以回调方式注入。
    """

    def __init__(
        self,
        mgr: Any,
        config: ConfigManager,
        pause_event: Any,
        parent_widget: Any,
        work_table: QTableWidget,
        status_callback: Callable[[str], None],
        progress_callback: Callable[[int], None],
        show_stage_dialog: Callable[..., None],
        question_dlg: Callable[..., Any],
        stage_prereq_dialog: Callable[..., str],
        register_task: Callable[..., None],
        project_mark_dirty: Callable[[], None],
        suppress_dialogs: Callable[[], bool],
        add_table_row: Callable[..., None],
        find_row_by_seq: Callable[[int], int],
        network_state: Any = None,
        offline_queue: Any = None,
    ) -> None:
        self._mgr = mgr
        self._config = config
        self._offline = OfflineDownloadCoordinator(
            network_state=network_state,
            offline_queue=offline_queue,
            status_cb=status_callback,
        )
        self._pause_event = pause_event
        self._parent = parent_widget
        self._work_table = work_table
        self._status_cb = status_callback
        self._progress_cb = progress_callback
        self._show_stage_dialog = show_stage_dialog
        self._question_dlg = question_dlg
        self._stage_prereq_dialog = stage_prereq_dialog
        self._register_task = register_task
        self._project_mark_dirty = project_mark_dirty
        self._suppress_dialogs = suppress_dialogs
        self._add_table_row = add_table_row
        self._find_row_by_seq = find_row_by_seq
        self._download_worker: DownloadWorker | None = None
        self._engine = DownloadFlowEngine()

    # ── 公开方法 ─────────────────────────────────────────────

    def on_download(self) -> None:
        """下载处理：离线策略前置（离线排队不发起）→ 前置检查 → 表格准备 → Worker 启动。"""
        decision, _reason = self._offline.decide()
        if decision is Decision.QUEUE:
            ok, download_list = self.prepare_download()
            if not ok:
                return
            self._offline.enqueue([p for p in (download_list or []) if p is not None])
            return
        if decision is Decision.REJECT:
            self._status_cb(_("network.offline.import_rejected"))
            return
        # 第一步：前置检查和准备下载列表
        ok, download_list = self.prepare_download()
        if not ok:
            return
        self._start_download_worker(download_list)

    def _start_download_worker(self, download_list: Any) -> None:
        """按给定任务列表启动下载 Worker（正常下载与离线排队恢复共用）。"""
        to_download = [(i, p) for i, p in enumerate(download_list)]
        total = len(to_download)
        # 筛选发布不满阈值的标准，加入等待队列
        too_new_set = self.filter_too_new_standards(download_list)

        self._status_cb(_("download_in_progress"))
        # 重置表格并预填充下载列表
        self.reset_ui_for_download(download_list, total)

        # 创建下载并连接信号
        self._download_worker = DownloadWorker(
            self._mgr, download_list, pause_event=self._pause_event, parent=self._parent
        )

        def on_worker_progress(pct: int) -> None:
            """更新状态栏文字和进度条。"""
            self._status_cb(_("status.download_progress").format(percent=pct))
            self._progress_cb(pct)

        self._download_worker.progress.connect(on_worker_progress)
        self._download_worker.progress.connect(lambda pct: self._publish_event("download.progress", {"pct": pct}))
        self._download_worker.batch_ready.connect(self.on_download_batch_ready)

        def _on_finished() -> None:
            """下载 worker 结束回调：把「未排队」集合一并交给汇总统计（单列，不并入失败数）。"""
            self.on_download_finished(
                to_download,
                too_new_set,
                total,
                download_list,
                getattr(self, "_skipped_set", set()),
            )

        self._download_worker.finished_signal.connect(_on_finished)
        self._download_worker.finished_signal.connect(
            lambda: self._publish_event("download.finished", {"total": total})
        )
        self._download_worker.error.connect(self.on_download_error)
        self._download_worker.error.connect(lambda msg: self._publish_event("download.error", {"error": msg}))
        self._download_worker.start()

    # ── B0.6 网络底座：离线排队 / 恢复（策略与持久化在 download_offline.py）──

    def has_offline_queue(self) -> bool:
        """离线排队表是否非空（网络恢复时是否需要继续）。"""
        return self._offline.has_queue()

    def resume_offline_queue(self) -> int:
        """网络恢复：取出离线排队任务继续下载，返回恢复任务数（0=无排队）。"""
        items = self._offline.release()
        if not items:
            return 0
        self._start_download_worker(items)
        return len(items)

    def on_import_download(self) -> None:
        """从文件导入标准号列表并直接下载。"""
        # B0.6：离线不发起任何网络写入（导入下载是批量网络动作），明确提示而不是静默失败
        decision, _reason = self._offline.decide()
        if decision is not Decision.ALLOW:
            self._status_cb(_("network.offline.import_rejected"))
            return
        path, _filter = QFileDialog.getOpenFileName(
            self._parent,
            _("dialog_select_file"),
            "",
            _("file_filter_txt") + ";;" + _("file_filter_csv") + ";;" + _("file_filter_std"),
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError as e:
            QMessageBox.warning(self._parent, _("title_import_failed"), str(e))
            return

        # 24:使用共享解析函数（/自动识别+校验+去重）
        from pilotstd.core.download_utils import parse_download_sources

        parsed = parse_download_sources(text=content)
        if parsed["invalid"]:
            logger.warning("无效标准号: %s", ", ".join(parsed["invalid"][:10]))
        if parsed["duplicates"]:
            logger.info("重复标准号: %s", ", ".join(parsed["duplicates"][:10]))

        lines = parsed["valid"]
        if not lines:
            QMessageBox.information(self._parent, _("title_hint"), _("csv_empty"))
            return

        self._status_cb(_("download_in_progress"))
        # 通知聚合 B1 · E1：**一次导入 = 一个批次**——用 batch_scope 包住"查询 + 下载"阶段，
        # 使这两个阶段的通知共用同一个批次键 ⇒ 被聚合器收敛成一条（需求①"一次导入汇总成 1 条"）。
        with batch_scope("imp"):
            _tasks, stats = self._mgr.download_by_numbers(lines)
        self._engine.replace_workspace_with_import_downloads(self, _tasks)
        msg = (
            f"{_('download_results_total').format(stats.total)}\n"
            f"{_('download_results_success').format(stats.success)}\n"
            f"{_('download_results_failed').format(stats.failed)}"
        )
        QMessageBox.information(self._parent, _("download_results_title"), msg)
        self._project_mark_dirty()

    def stop_workers(self) -> None:
        """停止正在运行的下载 Worker（先断信号再协作式停止，严禁 terminate）。"""
        w = self._download_worker
        if w is None:
            return
        stop_worker_gracefully(
            w,
            signals=(w.progress, w.batch_ready, w.finished_signal, w.error),
        )

    def enqueue_download_wait(self, parsed: Any) -> None:
        """将未到下载期的标准写入下载等待队列。"""
        self._mgr.enqueue_download_wait(parsed)

    def check_download_queue(self) -> list[dict[str, Any]] | None:
        """检查下载等待队列，返回到期项（None 表示无到期项）。"""
        due = self._mgr.get_due_downloads()
        return due if due else None

    # ──阶段31:下载增强功能（基于预抽取逻辑）──

    def validate_download_url(self, raw_url: str) -> dict:
        """校验并解析下载URL，返回标准化结果。

        供外部调用或 UI 输入验证使用，委托给 DownloadFlowEngine。
        """
        return self._engine.parse_download_url(raw_url)

    def get_retry_delay(self, attempt: int) -> float:
        """获取指定重试次数的退避延迟秒数。

        供调度器或重试队列使用，替代硬编码延迟。
        """
        return self._engine.calculate_retry_delay(attempt)

    def check_file_size_compliance(self, file_size: int) -> dict:
        """检查文件大小是否符合当前配置的限制。

        可在下载完成回调或预检阶段调用。
        """
        min_size = self._config.get("download.min_file_size", 0)
        max_size = self._config.get("download.max_file_size", None)
        return self._engine.validate_file_size(file_size, min_size, max_size)

    # ── 内部方法 ─────────────────────────────────────────────

    def prepare_download(self) -> tuple[bool, Any]:
        """guard 检查 + 获取 download_list + 前置条件对话框。"""
        download_list = self._mgr.get_stage_queue("download")
        if not download_list:
            choice = self._stage_prereq_dialog(_("title_hint"), _("msg_download_prereq"), _("task_query"))
            if choice in ("run_prereq", "cancel"):
                return False, None
        return True, download_list

    def filter_too_new_standards(self, download_list: list) -> set:
        """筛选发布不满阈值的标准，加入等待队列。

        Engine 负责判断哪些标准过新；Handler 负责入队 + 弹窗。

        Returns:
            `too_new_set`：**已成功入队**的下标（从下载统计中排除）。
            入队失败的下标（无发布日期/格式非法）另存 `self._skipped_set`，由
            `on_download_finished` 单列统计——不并入返回值，保持既有 `set` 契约
            （GUI e2e 用例依赖「空列表 → 空 set」）。
        """
        too_new_set: set = set()
        skipped_set: set = set()
        too_new = self._engine.filter_too_new_standards(download_list)

        too_new_list: list = []
        skipped_list: list = []
        for orig_idx, p in enumerate(download_list):
            if p in too_new:
                # 先入队、成功后才标记「已处理」：入队失败的标准不能被当成已安排。
                if self._mgr.enqueue_download_wait(p):
                    too_new_list.append((orig_idx, p))
                    too_new_set.add(orig_idx)
                else:
                    skipped_list.append((orig_idx, p))
                    skipped_set.add(orig_idx)
        self._skipped_set = skipped_set

        if (too_new_list or skipped_list) and not self._suppress_dialogs():
            lines: list[str] = []
            if too_new_list:
                lines.append(_("msg_new_std_too_new"))
                lines.append("")
                for _idx, p in too_new_list[:10]:
                    num = getattr(p, "found_number", None) or p.get_full_number()
                    lines.append(f"  {num}")
                if len(too_new_list) > 10:
                    lines.append(f"  ... {len(too_new_list)} total")
            if skipped_list:
                if lines:
                    lines.append("")
                # 这些标准没有进队列：若不说，用户会把「暂不可下载」误读成「已排队、到期自动下」。
                skipped_hint = _("download_skipped_bad_date").format(count=len(skipped_list))
                lines.append(skipped_hint)
            QMessageBox.information(self._parent, _("title_new_std_unavailable"), "\n".join(lines))
        return too_new_set

    def reset_ui_for_download(self, download_list: list, total: int) -> None:
        """表格重置 + 预填充下载列表。"""
        self._work_table.setRowCount(0)
        for i, p in enumerate(download_list):
            pending_status = _("table.work_status.pending_download")
            self._add_table_row(RowUpdate(seq=i + 1, parsed=p, work_status=pending_status, total=total))

    def update_download_row(self, idx: int, status: str) -> None:
        """更新单行下载状态。"""
        row = self._find_row_by_seq(idx + 1)
        if row < 0:
            return
        item = self._work_table.item(row, 1)
        if item:
            item.setText(status)

    def on_download_batch_ready(self, batch: list[Any]) -> None:
        """批量更新下载结果到表格。"""
        for idx, status in batch:
            self.update_download_row(idx, status)

    def on_download_finished(
        self,
        to_download: list,
        too_new_set: set,
        total: int,
        download_list: Any = None,
        skipped_set: set | None = None,
    ) -> None:
        """下载完成：按回执三态统计 → 通知 → 汇总弹窗。

        BUG-5：此前只用「已下载」判成功、其余一律进失败明细，且
        `failed = total - 成功 - 过新 - 未排队` 把「文件已存在跳过」和「采标受限」都算失败。
        现在按门面回执（`manager/facade/_receipts.py`）分四类计数：
        成功 / 失败 / 跳过（已存在）/ 跳过（采标），并分别呈现。
        """
        too_new_count = len(too_new_set)
        skipped_set = skipped_set or set()
        counts = self._collect_download_counts(to_download, too_new_set, skipped_set)
        success_count = counts["success"]
        failed_count = counts["failed"]

        self._status_cb(_("status.download_complete").format(success=success_count, total=total))
        self._project_mark_dirty()
        # 任务中心的"跳过"= 总数 - 成功 - 失败，由 TaskInfo 派生（too_new/未排队同属"未下载"）。
        self._register_task(_("task_download"), total, success_count, failed_count)
        self._notify_download_outcome(success_count, failed_count, total)

        if not self._suppress_dialogs():
            self._show_download_summary(
                total=total,
                too_new_count=too_new_count,
                skipped_count=len(skipped_set),
                **counts,
            )

    def _collect_download_counts(self, to_download: list, too_new_set: set, skipped_set: set) -> dict[str, Any]:
        """按回执把每个下载条目分到 成功/失败/跳过（已存在/采标），返回计数与失败明细。"""
        counts: dict[str, Any] = {
            "success": 0,
            "failed": 0,
            "skipped_exists": 0,
            "skipped_adopted": 0,
            "failed_details": [],
        }
        failed_details: list[str] = counts["failed_details"]
        for orig_idx, p in to_download:
            if orig_idx in too_new_set or orig_idx in skipped_set:
                continue
            row = self._find_row_by_seq(orig_idx + 1)
            if row < 0:
                continue
            item = self._work_table.item(row, 1)
            status = item.text() if item else ""
            if status == DOWNLOAD_SUCCESS:
                counts["success"] += 1
            elif status == DOWNLOAD_SKIPPED_EXISTS:
                counts["skipped_exists"] += 1
            elif status == DOWNLOAD_SKIPPED_ADOPTED:
                counts["skipped_adopted"] += 1
            else:
                counts["failed"] += 1
                fname = os.path.basename(
                    getattr(p, "source_path", "") or getattr(p, "raw_filename", "") or p.get_full_number()
                )
                failed_details.append(f"  • {fname} — {status or DOWNLOAD_FAILED}")
        return counts

    @staticmethod
    def _notify_download_outcome(success_count: int, failed_count: int, total: int) -> None:
        """发送本地完成通知（跳过不算失败；按成功/失败比例选通知类型）。"""
        from ....platform.notify import NotifyService

        if success_count > 0 and failed_count == 0:
            NotifyService.get().show(
                _("download_results_title"),
                _("download_toast_all_success").format(count=success_count),
            )
        elif success_count > 0:
            NotifyService.get().show_warning(
                _("download_results_title"),
                _("download_toast_partial").format(success=success_count, failed=failed_count),
            )
        elif failed_count > 0:
            NotifyService.get().show_warning(
                _("download_toast_failed_title"), _("download_toast_all_failed").format(total=total)
            )

    def _show_download_summary(
        self,
        *,
        total: int,
        success: int,
        failed: int,
        skipped_exists: int,
        skipped_adopted: int,
        too_new_count: int,
        skipped_count: int,
        failed_details: list[str],
    ) -> None:
        """汇总弹窗：总数/成功/失败 + 两种跳过分列 + 过新/未排队 + 失败明细。"""
        lines = [
            _("download_summary_total").format(total=total),
            _("download_summary_success").format(count=success),
            _("download_summary_failed").format(count=failed),
        ]
        if skipped_exists > 0:
            lines.append(_("download_summary_skipped_exists").format(count=skipped_exists))
        if skipped_adopted > 0:
            lines.append(_("download_summary_skipped_adopted").format(count=skipped_adopted))
        if too_new_count > 0:
            lines.append(_("download_summary_too_new").format(count=too_new_count))
        if skipped_count > 0:
            lines.append(_("download_skipped_bad_date").format(count=skipped_count))
        if failed_details:
            lines.append("")
            lines.append(_("download_summary_failed_detail"))
            shown = failed_details[:15]
            lines.extend(shown)
            if len(failed_details) > 15:
                lines.append(f"  ... {len(failed_details) - 15} more")
        suffix = _("download_summary_all_failed_hint") if success == 0 and failed > 0 else ""
        self._show_stage_dialog(
            _("download_results_title"),
            "\n".join(lines) + suffix,
            next_action=None,
            next_label="",
        )

    def on_download_error(self, msg: str) -> None:
        """下载错误回调。"""
        self._status_cb(_("status.download_failed").format(error=msg))
        logger.error(msg)
        from ....platform.notify import NotifyService

        NotifyService.get().show(_("notify.download_error"), f"download: {msg}", duration=5000)

    # ── 事件发布 ─────────────────────────────────────────────

    @staticmethod
    def _publish_event(event_name: str, data: Any) -> None:
        """封装事件发布。"""
        EventBus.instance().publish(event_name, data)
