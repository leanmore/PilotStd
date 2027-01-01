# 模块：项目//核心/处理器/_查询脚本
"""QueryUIHandler — 查询 UI 状态管理（Core + Pending）。

重构后 __init__ 从 30+ 参数收敛为 13 个（1 聚合接口 + 12 独立参数）。
内部通过 self._deps.{table,dialog,task,worker_factory} 访问依赖。
纯逻辑委托给 self._engine（QueryFlowEngine）。
"""

from __future__ import annotations

import csv
import logging
from typing import TYPE_CHECKING, Any, Callable

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QFileDialog,
    QLabel,
    QMessageBox,
)

if TYPE_CHECKING:
    from ....core.config import ConfigManager

from pilotstd.core.status import Status

from ....core import network_errors
from ....i18n import _ as tr
from ....models import ParsedStdInfo
from ....platform.offline_policy import Action, Decision, decide
from ....query.models import RESULT_KIND_MATCHED, RESULT_KIND_SITE_FAILED
from ...date_cells import apply_result_cell
from ...pending_query_dialog import PendingQueryDialog
from ...qt_lifecycle import is_qt_alive, stop_worker_gracefully
from ...table_constants import COL_INPUT_KIND
from ...theme_tokens import qss_foreground
from ...widgets.base_dialog import BaseDialog
from ..event_bus import EventBus
from ._query_summary import QuerySummaryHandler
from .protocols import IQueryDependencies, QueryCallbacks
from .query_flow_engine import QueryFlowEngine
from .query_result_semantics import build_cell_tooltip, result_kind

logger = logging.getLogger(__name__)


class QueryUIHandler:
    """查询 UI 状态管理（Core + Pending）。"""

    def __init__(
        self,
        deps: IQueryDependencies,
        config: ConfigManager,
        mgr: Any,
        parsed_results: list[ParsedStdInfo],
        run_scan_cb: Callable[[str], None] | None = None,
        status_changed: Callable[[str], None] | None = None,
        progress_changed: Callable[[int], None] | None = None,
        reset_progress: Callable[[], None] | None = None,
        force_finish_progress: Callable[[], None] | None = None,
        suppress_dialogs: Callable[[], bool] | None = None,
        project_mark_dirty: Callable[[], None] | None = None,
        notify_worker_error: Callable[[str, str], None] | None = None,
        on_download_cb: Callable[[], None] | None = None,
        network_state: Any = None,
        open_aggregate_cb: Callable[[str], None] | None = None,
    ) -> None:
        self._deps = deps
        self._config = config
        self._mgr = mgr
        self._network_state = network_state
        self._parsed_results = parsed_results
        self._run_scan_cb = run_scan_cb
        self._status_changed = status_changed
        self._progress_changed = progress_changed
        self._reset_progress = reset_progress
        self._force_finish_progress = force_finish_progress
        self._suppress_dialogs = suppress_dialogs
        self._project_mark_dirty = project_mark_dirty
        self._notify_worker_error = notify_worker_error
        self._on_download_cb = on_download_cb
        # B2：名称引导闭环 → 宿主打开聚合搜索窗口并预填未识别原文
        self._open_aggregate_cb = open_aggregate_cb
        self._query_worker: Any = None
        # 纯逻辑引擎
        self._engine = QueryFlowEngine(config)
        # 汇总弹窗委托
        self._summary = QuerySummaryHandler(
            mgr=mgr,
            parent=deps.table.get_work_table().parentWidget(),
            work_table=deps.table.get_work_table(),
            parsed_results=parsed_results,
            suppress_dialogs=suppress_dialogs,
            register_task=deps.task.register_task,
            project_mark_dirty=project_mark_dirty,
            status_cb=status_changed,
            on_download_cb=on_download_cb,
            export_pending_csv=self.export_pending_csv,
            write_pending_to_db=self.write_pending_to_db,
            open_aggregate_cb=open_aggregate_cb,
        )

    def stop_workers(self) -> None:
        """停止正在运行的查询 Worker（协作式）。

        先断开 worker 的全部业务信号再停线程：取消/关闭后即使还有排队中的
        槽调用，也不会再访问已析构的表格与进度条（CI 曾在此抛 RuntimeError）。
        严禁 terminate：查询线程可能正持有网络响应或写库。
        """
        w = self._query_worker
        if w is None:
            return
        stop_worker_gracefully(
            w,
            signals=(w.result_ready, w.batch_ready, w.progress, w.finished_signal, w.error),
        )

    def _work_table_alive(self) -> bool:
        """工作表格控件是否仍可用（窗口销毁后迟到信号仍可能进入槽函数）。"""
        try:
            wt = self._deps.table.get_work_table()
        except RuntimeError:
            return False
        return is_qt_alive(wt)

    # ── B0.6 网络底座：离线策略 / 站点反馈 ───────────────────

    def _network_snapshot(self) -> Any:
        """读网络快照；未注入状态服务时回退进程级默认实例（桌面端共享一份状态）。"""
        service = self._network_state
        if service is None:
            from ....platform.network_state import get_network_state

            service = get_network_state()
        snapshot_fn = getattr(service, "snapshot", None)
        return snapshot_fn() if callable(snapshot_fn) else None

    def _query_offline_decision(self) -> tuple[Decision, str]:
        """按共享离线策略判定查询动作（缓存关闭时离线直接拒绝，不做无网写入）。"""
        use_cache = bool(self._config.get("query.use_cache", True))
        return decide(Action.QUERY, self._network_snapshot(), has_cache=True, use_cache=use_cache)

    def _report_site_result(self, result: Any) -> None:
        """把逐条查询结果反馈给网络状态服务：站点失败→降级横幅；命中→累计恢复成功。"""
        service = self._network_state
        if service is None:
            return
        notify = getattr(service, "notify_site_result", None)
        if not callable(notify):
            return
        kind = result_kind(result)
        site = str(getattr(result, "source_site", "") or "")
        if kind == RESULT_KIND_MATCHED:
            if site:
                notify(site, True)
            return
        if kind == RESULT_KIND_SITE_FAILED:
            reason = network_errors.classify(text=str(getattr(result, "error_message", "") or ""))
            notify(site or "unknown", False, reason)

    # ═══════════════════════════════════════════════════════════ 分隔
    # 核心查询执行
    # ═══════════════════════════════════════════════════════════ 分隔

    def on_query(self) -> None:
        """查询主入口：离线策略前置判断 → 前置准备 → Worker 创建 → 信号连接。"""
        decision, _reason = self._query_offline_decision()
        if decision is Decision.REJECT:
            # 离线且无可用缓存：明确拒绝（不发起网络读/写），提示联网后重试
            if self._status_changed:
                self._status_changed(tr("network.offline.query_rejected"))
            return
        if decision is Decision.READ_CACHE_ONLY:
            # 离线只读降级：继续走引擎缓存优先链路，结果由 stale 回退兜底（UI 标注）
            if self._status_changed:
                self._status_changed(tr("network.offline.query_read_only"))
        if not self._parsed_results:
            choice = self._deps.dialog.stage_prereq_dialog(tr("title_hint"), tr("msg_scan_prereq"), tr("task_scan"))
            if choice == "run_prereq" and self._run_scan_cb:
                path = self._deps.table.get_selected_path()
                self._run_scan_cb(path)
                return
            if choice == "cancel":
                return

        total = len(self._parsed_results)
        if total > 0:
            plan = self._mgr.plan_batch(total)
            csres_count = sum(c for s, c in plan if s == "csres")
            if csres_count > 0:
                self._mgr.get_quota_info()
                msg = tr("query_quota_msg").format(total)
                if not self._deps.dialog.question_dlg(tr("query_quota_title"), msg):
                    return

        if self._status_changed:
            self._status_changed(tr("work_status_querying"))
        if self._reset_progress:
            self._reset_progress()

        wt = self._deps.table.get_work_table()
        for row in range(wt.rowCount()):
            item = wt.item(row, 1)
            if item:
                item.setText(tr("query_in_progress"))

        def on_progress(current: int) -> None:
            """查询进度回调：更新进度条百分比。"""
            if not self._work_table_alive():
                return
            if self._progress_changed:
                self._progress_changed(current)

        def on_query_finished(_results: Any) -> None:
            """查询完成回调：强制完成进度条 + 发布事件 + 弹出汇总。"""
            if not self._work_table_alive():
                return  # 窗口已销毁：跳过进度条与汇总弹窗，避免访问已删除控件
            if self._force_finish_progress:
                self._force_finish_progress()
            # B1：把逐条结果交给汇总处理器，按共享四分类口径展示计数/失败原因/名称引导
            self._summary.set_query_results(_results or [])
            self._publish_event("query.finished", {"count": len(_results) if _results else 0})
            self.show_query_summary()

        def on_query_error(msg: str) -> None:
            """查询错误回调：更新状态栏 + 记录日志 + 本地通知 + 发布事件。"""
            if self._status_changed:
                self._status_changed(tr("status.query_failed").format(error=msg))
            logger.error("查询线程异常: %s", msg)
            if self._notify_worker_error:
                self._notify_worker_error("query", msg)
            self._publish_event("query.error", {"error": msg})

        callbacks = QueryCallbacks(
            on_result_ready=self.on_query_result_ready,
            on_batch_ready=self.on_query_batch_ready,
            on_progress=on_progress,
            on_finished=on_query_finished,
            on_error=on_query_error,
        )
        # 覆盖 self._query_worker 前必须先停掉旧线程：规范化流程（`_archive.on_normalize`
        # → `_run_query_cb()`）等路径会在上一次查询尚未结束时再次发起查询，旧的 QueryWorker
        # 一旦丢掉引用就会在运行中被析构 → Qt qFatal → 进程 SIGABRT（CI test-gui-coverage
        # 连续两次 134 崩溃的根因）。stop_workers() 是协作式停止（断信号 + `stop` + `wait`，
        # 超时进保活列表），已在别处复用同一实现。
        if self._query_worker is not None:
            self.stop_workers()
        self._query_worker = self._deps.worker_factory.create_query_worker(self._parsed_results, callbacks)
        self._query_worker.start()

    def on_query_result_ready(self, idx: int, result: Any) -> None:
        """实时刷新表格行（由 worker 信号触发）。"""
        if not self._work_table_alive():
            return
        # B0.6：把站点结果反馈给网络状态服务（失败→降级横幅，成功→恢复计数）
        self._report_site_result(result)
        parsed = self._parsed_results[idx]
        source_label = getattr(result, "source_site", "") or Status.UNKNOWN.value

        row = self._deps.table.find_row_by_seq(idx + 1)
        if row < 0:
            return
        wt = self._deps.table.get_work_table()

        # 纯逻辑：构建单元格列表（含四分类工作状态、输入形态列）
        cells = self._engine.build_result_cells(result, parsed, source_label)
        tooltip = build_cell_tooltip(result)
        for col, text in cells:
            item = wt.item(row, col) or None
            if item and text:
                apply_result_cell(item, col, text)
        # 原始输入/失败原因/名称引导悬浮提示挂在「工作状态」「输入形态」两列（B1）
        for col in (1, COL_INPUT_KIND):
            item = wt.item(row, col)
            if item is not None:
                item.setToolTip(tooltip)

        # 纯逻辑：确定状态颜色→负责界面框架着色（引擎返回当前主题语义色 hex）
        status_item = wt.item(row, 4)
        if status_item:
            color_hex = self._engine.determine_status_color(result.status, result.is_downloadable)
            if color_hex and QColor(color_hex).isValid():
                status_item.setForeground(QColor(color_hex))
            elif color_hex:
                logger.warning(  # i18n-allow: 内部诊断日志
                    "状态色令牌非法: status=%s is_downloadable=%s hex=%s",
                    result.status,
                    result.is_downloadable,
                    color_hex,
                )

    def on_query_batch_ready(self, batch: list[Any]) -> None:
        """批量处理查询结果。"""
        if not self._work_table_alive():
            return
        for idx, result in batch:
            self.on_query_result_ready(idx, result)

    # ═══════════════════════════════════════════════════════════ 分隔
    # 待确认管理
    # ═══════════════════════════════════════════════════════════ 分隔

    def export_pending_csv(self, save_status: QLabel | None = None) -> str | None:
        """导出待确认条目为 CSV。返回保存路径，失败返回 None。"""
        rows = self._mgr.get_pending_items()
        if not rows:
            if save_status is not None:
                save_status.setText(tr("msg_no_pending_items"))
                save_status.setStyleSheet(qss_foreground("dangerText", "font-size: 9pt;"))
            return None

        from pilotstd.core.export_utils import generate_export_batch_timestamp, get_export_filename

        ts = generate_export_batch_timestamp()
        path, _ = QFileDialog.getSaveFileName(
            None,
            tr("dialog_save_pending"),
            get_export_filename(tr("export_pending_list"), ts),
            tr("file_filter_csv"),
        )
        if not path:
            return None

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(self._engine.build_pending_csv_headers())
                for row in rows:
                    writer.writerow(self._engine.build_pending_csv_row(row))
            if save_status is not None:
                save_status.setText(
                    tr("status.saved_path").format(path=get_export_filename(tr("export_pending_list"), ts))
                )
                save_status.setStyleSheet(qss_foreground("successText", "font-size: 9pt;"))
            return str(path)
        except OSError as e:
            if save_status is not None:
                save_status.setText(tr("status.save_failed").format(error=e))
                save_status.setStyleSheet(qss_foreground("dangerText", "font-size: 9pt;"))
            return None

    # _归档:此方法未被用户界面调用，实际待确认查询由/_查询_脚本处理
    def on_pending_query(self) -> None:
        """待确认二次查询入口。"""
        try:
            self.do_pending_query()
        except Exception as e:
            logger.exception("待确认查询异常")
            QMessageBox.critical(
                self._deps.table.get_work_table().parentWidget(),
                tr("title_error"),
                tr("error_pending_query_failed").format(error=e),
            )

    def parse_pending_csv(self, path: str) -> tuple[list[ParsedStdInfo], list[str]]:
        """解析待确认 CSV，委托给 QueryFlowEngine。"""
        return self._engine.parse_csv_content(path, self._mgr.parse_standard_number)

    # _归档:此方法未被用户界面调用，实际待确认查询由/_查询_脚本处理
    def do_pending_query(self) -> None:
        """完整的待确认查询流程：打开 CSV → 解析 → PendingQueryDialog → 填充表格。"""
        if self._parsed_results:
            QMessageBox.warning(
                self._deps.table.get_work_table().parentWidget(),
                tr("title_hint"),
                tr("workspace_not_empty"),
            )
            return

        path, _ = QFileDialog.getOpenFileName(
            self._deps.table.get_work_table().parentWidget(),
            tr("dialog_import_pending"),
            "",
            tr("file_filter_csv"),
        )
        if not path:
            return

        parsed_list, failed_names = self.parse_pending_csv(path)
        if not parsed_list:
            QMessageBox.warning(
                self._deps.table.get_work_table().parentWidget(),
                tr("title_hint"),
                tr("csv_no_standards"),
            )
            return

        msg = tr("msg_csv_parse_result").format(count=len(parsed_list))
        if failed_names:
            msg += f"，{tr('msg_csv_unrecognized').format(count=len(failed_names))}:\n"
            msg += "\n".join(failed_names[:5])
            if len(failed_names) > 5:
                msg += tr("common.more_count").format(count=len(failed_names))
        msg += tr("common.confirm_continue")
        if not self._deps.dialog.question_dlg(tr("title_pending_query"), msg):
            if self._status_changed:
                self._status_changed(tr("status_pending_cancelled"))
            return

        dlg = PendingQueryDialog(self._mgr, parsed_list, self._deps.table.get_work_table().parentWidget())
        if dlg.exec() != BaseDialog.DialogCode.Accepted:
            if self._status_changed:
                self._status_changed(tr("status_pending_cancelled"))
            return

        results = dlg.get_results()
        self._mgr._classifier.classify(
            [r for __, r in results],
            parsed_list,
            self._mgr._download_list,
            self._mgr._expire_list,
            self._mgr._pending_list,
        )
        self._mgr._queried_items = parsed_list
        self._deps.table.clear_table()
        self._parsed_results.clear()
        self._parsed_results.extend(parsed_list)

        for i, p in enumerate(self._parsed_results):
            self._deps.table.add_table_row(
                {
                    "seq": self._deps.table.get_work_table().rowCount() + 1,
                    "parsed": p,
                    "work_status": tr("table.work_status.queried"),
                    "total": len(self._parsed_results),
                }
            )

        total = len(self._parsed_results)
        found = sum(1 for p in self._parsed_results if p.found_name)
        if self._status_changed:
            self._status_changed(tr("status.pending_query_complete").format(found=found, total=total))
        self.show_query_summary()

    def write_pending_to_db(self, pending_items: list[Any]) -> None:
        """将待确认项写入 pending_lookup 表。"""
        self._mgr.record_pending(pending_items)

    def resolve_pending_in_db(self, pending_items: list[Any], resolution: str) -> None:
        """标记待确认项为已处理。"""
        self._mgr.resolve_pending(pending_items, resolution)

    # ═══════════════════════════════════════════════════════════ 分隔
    # 委托给
    # ═══════════════════════════════════════════════════════════ 分隔

    def show_query_summary(self) -> None:
        """委托给 QuerySummaryHandler 构建汇总弹窗。"""
        self._summary.show_query_summary()

    # ── 事件发布 ─────────────────────────────────────────────

    @staticmethod
    def _publish_event(event_name: str, data: Any) -> None:
        """封装事件发布，便于统一加日志/监控。"""
        EventBus.instance().publish(event_name, data)
