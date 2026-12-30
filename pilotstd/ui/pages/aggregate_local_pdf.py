# 模块：项目/界面/页面/聚合搜索本地正文命中
"""Win 聚合搜索窗口的「本地正文命中」独立分区（2026-12-28）。

## 职责边界

- 检索复用 Core 的 ``pilotstd.archive_pdf.b_search.search_local_pdf_text`` 与
  ``b_settings.search_settings``（当前身份/ACTIVE/本机存在文件；不返回路径/PDF 字节/
  整页正文）；本模块**不重写**检索/排序/片段规则。
- 本地检索与外部站点聚合**互不阻塞**：本地在独立 QThread 内只读 SQLite；外部失败/
  禁用/装配失败不清空本地结果，本地失败/空也不影响外部结果表与站点明细。
- 打开本地 PDF：桌面端按 ``lineage_id`` 查 DB + 复用 ``get_allowed_roots``/
  ``normalize_path`` 做 ACTIVE/允许根/PDF/存在校验后，交给系统默认 PDF 查看器；
  **不接受 UI 传入任意路径**，不把路径显示到界面或写入日志。页码仅展示，不保证
  各系统查看器自动跳页。
- 不做快捷键（用户 2026-12-28 确认）、不做应用内 PDF 查看器、不改 schema/接口/配置键。

## 线程与关闭

``LocalPdfSearchWorker`` 在独立 QThread 内执行检索；新搜索先停旧线程；窗口取消/关闭
经 ``AggregateSearchDialog._stop_worker`` 调用本面板 ``stop()``，先断业务信号再协作式
等待，迟到结果丢弃；严禁 ``terminate()``。
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from PyQt6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pilotstd.archive_pdf.b_coverage import local_pdf_coverage
from pilotstd.archive_pdf.b_search import SearchTimeoutError, search_local_pdf_text
from pilotstd.archive_pdf.b_settings import search_settings
from pilotstd.i18n import _ as tr

from ..qt_lifecycle import stop_worker_gracefully
from ..widgets.base_button import BaseButton
from ..widgets.base_table import BaseTable
from ..workers.aggregate import LOCAL_STOP_WAIT_MS, LocalPdfSearchWorker
from . import aggregate_search_semantics as sem
from .aggregate_local_pdf_support import (
    _hit_file_text,
    _hit_mapping,
    _hit_page_text,
    _hit_title,
    open_local_pdf,
    resolve_local_pdf_path,
)

logger = logging.getLogger(__name__)

# 表格列定义（列语义集中在此，渲染/打开按行号取 hits，避免依赖 Qt 列索引魔法数）。
_COL_TITLE, _COL_NAME, _COL_STATUS = 0, 1, 2
_COL_PAGE, _COL_SNIPPET, _COL_FILE = 3, 4, 5
# 列数集中定义，确保表头/行写入一致；仅展示用途，不参与业务判断。
_COLUMN_COUNT = 6
# 本地检索的 UI 查询时限（秒）：与 Web 端点共用同一超时语义；超时显示可重试错误。
LOCAL_SEARCH_TIMEOUT_SECONDS = 10.0
class LocalPdfHitsPanel(QWidget):
    """本地正文命中分区：覆盖提示 + 命中表 + 打开本地 PDF（独立于外部聚合）。"""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        manager: Any = None,
        config: Any = None,
        search_fn: Any = None,
        open_fn: Any = None,
        coverage_fn: Any = None,
    ) -> None:
        """装配面板；``search_fn``/``open_fn`` 可注入替身，默认走真实 DB 与系统查看器。"""
        super().__init__(parent)
        self._manager = manager
        self._config = config if config is not None else getattr(manager, "cfg", None)
        self._db = getattr(manager, "db", None) if manager is not None else None
        # `search_fn is None` 且无 DB 时面板进入「本地检索不可用」，不发任何 DB 请求。
        self._uses_default_search = search_fn is None
        self._search_fn = search_fn if search_fn is not None else self._build_search_fn()
        self._open_fn = open_fn if open_fn is not None else self._default_open
        self._coverage_fn = (
            coverage_fn if coverage_fn is not None else (self._build_coverage_fn() if search_fn is None else None)
        )
        self._worker: LocalPdfSearchWorker | None = None
        self._hits: list[dict[str, Any]] = []
        self._searching = False
        self._last_query = ""
        self._cancel_event = threading.Event()
        self._build_ui()
        self._show_idle()

    # ── 界面构建 ─────────────────────────────────────────────

    def _build_ui(self) -> None:
        """标题/计数、覆盖提示、状态行、六列表格、打开按钮与双击信号。"""
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title_label = QLabel(tr("aggregate_search.local.title"))
        self.title_label.setObjectName("aggregateLocalTitle")
        self.count_label = QLabel("")
        self.count_label.setObjectName("aggregateLocalCount")
        head.addWidget(self.title_label)
        head.addStretch(1)
        head.addWidget(self.count_label)
        layout.addLayout(head)

        # 覆盖范围提示常驻（有命中/0 命中/失败/不可用都显示），避免把「搜不到」当成「没有」。
        self.scope_label = QLabel(tr("aggregate_search.local.scope_hint"))
        self.scope_label.setObjectName("aggregateLocalScopeHint")
        self.scope_label.setWordWrap(True)
        layout.addWidget(self.scope_label)

        self.coverage_label = QLabel("")
        self.coverage_label.setObjectName("aggregateLocalCoverage")
        self.coverage_label.setWordWrap(True)
        self.coverage_label.setVisible(False)
        layout.addWidget(self.coverage_label)

        self.status_label = QLabel("")
        self.status_label.setObjectName("aggregateLocalStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.table = BaseTable(0, _COLUMN_COUNT)
        self.table.setObjectName("aggregateLocalTable")
        self.table.setAccessibleName(tr("aggregate_search.local.title"))
        self.table.setHorizontalHeaderLabels(
            [
                tr("aggregate_search.local.column_title"),
                tr("aggregate_search.local.column_name"),
                tr("aggregate_search.local.column_status"),
                tr("aggregate_search.local.column_page"),
                tr("aggregate_search.local.column_snippet"),
                tr("aggregate_search.local.column_file"),
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.cellDoubleClicked.connect(self._on_double_clicked)
        self.table.itemSelectionChanged.connect(self._update_open_action)
        header = self.table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(_COL_TITLE, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(_COL_NAME, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(_COL_SNIPPET, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(_COL_FILE, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(_COL_STATUS, QHeaderView.ResizeMode.ResizeToContents)
            header.setSectionResizeMode(_COL_PAGE, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)

        actions = QHBoxLayout()
        # 底部动作行：重试/取消/刷新/打开都只操作本地检索或打开动作，不触发外部网络。
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("aggregateLocalHint")
        self.hint_label.setWordWrap(True)
        self.btn_retry = BaseButton(tr("aggregate_search.local.retry"), kind="ghost")
        self.btn_retry.setObjectName("aggregateLocalRetryButton")
        self.btn_retry.clicked.connect(self._retry_local)
        self.btn_retry.setVisible(False)
        self.btn_cancel_local = BaseButton(tr("aggregate_search.local.cancel"), kind="ghost")
        self.btn_cancel_local.setObjectName("aggregateLocalCancelButton")
        self.btn_cancel_local.clicked.connect(self._cancel_local)
        self.btn_cancel_local.setVisible(False)
        self.btn_refresh = BaseButton(tr("aggregate_search.local.refresh"), kind="ghost")
        self.btn_refresh.setObjectName("aggregateLocalRefreshButton")
        self.btn_refresh.clicked.connect(self._refresh_local)
        self.btn_open = BaseButton(tr("aggregate_search.local.open"), kind="secondary")
        self.btn_open.setObjectName("aggregateLocalOpenButton")
        self.btn_open.clicked.connect(self._open_selected)
        self.btn_open.setToolTip(tr("aggregate_search.local.open_tooltip"))
        self.btn_open.setEnabled(False)
        actions.addWidget(self.hint_label, 1)
        actions.addWidget(self.btn_retry)
        actions.addWidget(self.btn_cancel_local)
        actions.addWidget(self.btn_refresh)
        actions.addWidget(self.btn_open)
        layout.addLayout(actions)

    def _build_search_fn(self) -> Any:
        """默认检索回调：只从 manager.db 读当前身份索引；无 DB 返回 None。"""
        if self._db is None:
            return None
        db = self._db
        config = self._config

        def _search(query: str) -> list[dict[str, Any]]:
            """读取检索设置并调用共享本地检索；关闭时返回空列表。"""
            settings = search_settings(config)
            # 本地搜索关闭时直接返回空，避免在 UI 线程发起被禁用的检索。
            if not settings.enabled:
                return []
            try:
                hits = search_local_pdf_text(
                    db,
                    query,
                    limit=settings.limit,
                    snippet_chars=settings.snippet_chars,
                    cancel_event=self._cancel_event,
                    timeout_seconds=LOCAL_SEARCH_TIMEOUT_SECONDS,
                    source="win",
                )
            except SearchTimeoutError:
                raise RuntimeError(tr("aggregate_search.local.timeout")) from None
            return [hit.to_dict() for hit in hits]

        return _search

    def _default_open(self, lineage_id: str) -> bool:
        """默认打开回调：按 lineage_id 校验并调用系统默认 PDF 查看器。"""
        return open_local_pdf(self._db, lineage_id, self._config)

    def _build_coverage_fn(self) -> Any:
        """默认覆盖率回调：只读统计当前身份索引与 B 作业；无 DB 返回 None。"""
        if self._db is None:
            return None

        def _coverage() -> dict[str, Any]:
            """读取覆盖率快照；异常由 worker 捕获并降级，不影响命中。"""
            return local_pdf_coverage(self._db).to_dict()

        return _coverage

    def _should_show_disabled(self) -> bool:
        """默认检索路径且配置显式关闭时显示禁用；注入替身/配置读取失败按可用处理。"""
        # 注入替身/不可用场景不显示禁用态，避免误报配置问题。
        if self._search_fn is None or not self._uses_default_search:
            return False
        try:
            return not search_settings(self._config).enabled
        # 配置读不到时按可用处理，避免把临时配置错误误报为禁用/崩溃。
        except Exception as exc:  # noqa: BLE001 - 配置坏由默认检索线程转成失败状态
            logger.warning("local pdf search settings unreadable: %s", exc)
            return False

    # ── 状态与检索 ───────────────────────────────────────────

    def _clear_hits(self) -> None:
        """清空结果表/命中缓存/计数与打开按钮（保留覆盖范围提示）。"""
        self._hits = []
        self.table.setRowCount(0)
        self.count_label.setText("")
        self.hint_label.setText("")
        self.coverage_label.setText("")
        self.coverage_label.setVisible(False)
        self._update_open_action()

    def _show_idle(self) -> None:
        """初始状态：尚未检索，提示输入关键词（不发起任何 DB/网络动作）。"""
        self.btn_retry.setVisible(False)
        self.status_label.setText(tr("aggregate_search.local.idle"))
        self._update_open_action()

    def start(self, query: str) -> None:
        """启动一次本地检索：先停旧线程、清空旧命中，再按可用性进入独立线程。"""
        self.stop()
        self._clear_hits()
        text = str(query or "")
        self._last_query = text
        self._cancel_event = threading.Event()
        self.btn_retry.setVisible(False)
        # 空查询回到空闲态，避免发起无意义检索或展示旧结果。
        if not text:
            self._show_idle()
            return
        if self._search_fn is None:
            self.status_label.setText(tr("aggregate_search.local.unavailable"))
            return
        if self._should_show_disabled():
            self.status_label.setText(tr("aggregate_search.local.disabled"))
            return
        # 每次检索使用新的取消事件；旧线程已在 stop() 停止，避免旧取消信号串扰新查询。
        self._searching = True
        self.status_label.setText(tr("aggregate_search.local.searching"))
        self.btn_cancel_local.setVisible(True)
        self._update_open_action()
        worker = LocalPdfSearchWorker(
            self._search_fn, text, parent=self, coverage_fn=self._coverage_fn
        )
        self._worker = worker
        worker.result_ready.connect(self._on_result)
        worker.error.connect(self._on_error)
        worker.coverage_ready.connect(self._on_coverage)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def stop(self) -> None:
        """停止本地线程（取消/关窗共用）；运行中停止后显示已取消，迟到结果丢弃。"""
        worker = self._worker
        self._worker = None
        was_searching = self._searching
        self._searching = False
        self._cancel_event.set()
        if worker is not None:
            stop_worker_gracefully(
                worker,
                signals=(worker.result_ready, worker.error, worker.coverage_ready),
                timeout_ms=LOCAL_STOP_WAIT_MS,
            )
        if was_searching:
            self.status_label.setText(tr("aggregate_search.local.cancelled"))
        self.btn_retry.setVisible(False)
        self.btn_cancel_local.setVisible(False)
        self._update_open_action()

    def _on_worker_finished(self) -> None:
        """线程自然结束：释放引用（取消/关窗路径下重复调用安全）。"""
        self._worker = None

    def _on_result(self, hits: Any) -> None:
        """收到本地命中：清搜索态、填充表格与计数；失败/空态只在本地分区呈现。"""
        self._searching = False
        self.btn_retry.setVisible(False)
        self.btn_cancel_local.setVisible(False)
        self._render_hits(hits)

    def _on_error(self, message: str) -> None:
        """本地检索失败：清空本地命中并显示可见失败，不影响外部结果区。"""
        self._searching = False
        self._clear_hits()
        self.btn_retry.setVisible(True)
        self.btn_cancel_local.setVisible(False)
        detail = str(message or "").strip()
        if detail:
            self.status_label.setText(tr("aggregate_search.local.search_failed_detail").format(error=detail))
        else:
            self.status_label.setText(tr("aggregate_search.local.search_failed"))
        self._update_open_action()

    def _on_coverage(self, coverage: Any) -> None:
        """显示覆盖率/B 作业摘要；无数据或异常时隐藏该行、保留静态覆盖提示。"""
        # 覆盖率只是辅助信息：旧后端/查询失败时隐藏该行，不影响本地命中与打开。
        if not isinstance(coverage, dict):
            self.coverage_label.setText("")
            self.coverage_label.setVisible(False)
            return
        raw_jobs = coverage.get("jobs")
        jobs: dict[str, Any] = raw_jobs if isinstance(raw_jobs, dict) else {}
        self.coverage_label.setText(
            tr("aggregate_search.local.coverage_summary").format(
                indexed=int(coverage.get("indexed_active_pdfs") or 0),
                total=int(coverage.get("total_active_pdfs") or 0),
                pages=int(coverage.get("indexed_pages") or 0),
                completed=int(jobs.get("completed") or 0),
                partial=int(jobs.get("partial") or 0),
                skipped=int(jobs.get("skipped") or 0),
                failed=int(jobs.get("failed") or 0),
                pending=int(jobs.get("pending") or 0),
                processing=int(jobs.get("processing") or 0),
            )
        )
        self.coverage_label.setVisible(True)

    def _render_hits(self, hits: Any) -> None:
        """渲染命中行：标准号/名称/状态/页码/片段/文件名；空列表显示未命中。"""
        # 表格只放字段与片段（无路径/整页正文）；所有非空单元格设置 tooltip 以读取截断值。
        raw_hits = list(hits or []) if not isinstance(hits, dict) else [hits]
        self._hits = [_hit_mapping(hit) for hit in raw_hits]
        self.table.setRowCount(len(self._hits))
        for row, hit in enumerate(self._hits):
            values = (
                _hit_title(hit),
                str(hit.get("standard_name") or ""),
                sem.raw_status_text(hit.get("status")),
                _hit_page_text(hit),
                str(hit.get("snippet") or ""),
                _hit_file_text(hit),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if value:
                    item.setToolTip(value)
                self.table.setItem(row, column, item)
        self.count_label.setText(tr("aggregate_search.local.count").format(n=len(self._hits)))
        if self._hits:
            self.hint_label.setText(tr("aggregate_search.local.hint"))
            # 默认选中首行，打开按钮即可用；双击任意行也走同一校验入口。
            self.table.selectRow(0)
            self.status_label.setText("")
        else:
            self.hint_label.setText("")
            self.status_label.setText(tr("aggregate_search.local.empty"))
        self._update_open_action()

    # ── 打开本地 PDF ─────────────────────────────────────────

    def _retry_local(self) -> None:
        """本地检索失败后的重试：使用同一输入重新启动本地检索（不发起外部网络）。"""
        if self._last_query:
            self.start(self._last_query)
        else:
            self._show_idle()

    def _cancel_local(self) -> None:
        """独立取消本地检索（外部搜索已结束时仍可停止本地线程；迟到结果丢弃）。"""
        self.stop()

    def _refresh_local(self) -> None:
        """刷新本地结果：重新读取当前索引（不重开窗口、不发起外部网络）。"""
        if self._last_query:
            self.start(self._last_query)
        else:
            self._show_idle()

    def _open_selected(self) -> None:
        """打开当前选中行；无有效行时保持按钮禁用（防御性直接返回）。"""
        self._open_row(self.table.currentRow())

    def _on_double_clicked(self, row: int, _column: int) -> None:
        """双击行打开本地 PDF（与按钮同一校验/失败提示路径）。"""
        self._open_row(int(row))

    def _open_row(self, row: int) -> None:
        """按行取 lineage_id 并打开；失败只在本地分区显示可见提示，不改变命中表。"""
        # 行号越界直接忽略，避免双击/按钮操作取到不存在的命中。
        if not (0 <= row < len(self._hits)):
            return
        lineage_id = str(self._hits[row].get("lineage_id") or "")
        try:
            opened = bool(self._open_fn(lineage_id)) if lineage_id else False
        # 打开动作异常转可见失败，避免异常冒泡崩掉窗口。
        except Exception as exc:  # noqa: BLE001 - 打开边界：异常转可见失败，不崩窗口
            logger.warning("local pdf open handler failed: err=%s", type(exc).__name__)
            opened = False
        if opened:
            self.status_label.setText(tr("aggregate_search.local.opened"))
        else:
            self.status_label.setText(
                f"{tr('aggregate_search.local.open_failed')}\n{tr('aggregate_search.local.open_failed_hint')}"
            )

    def _update_open_action(self) -> None:
        """打开按钮仅在未检索中且当前行有效时可用（无命中/无选中禁用）。"""
        row = self.table.currentRow()
        self.btn_open.setEnabled((not self._searching) and 0 <= row < len(self._hits))
        self.btn_refresh.setEnabled(not self._searching)
        self.btn_retry.setEnabled(not self._searching)
        self.btn_cancel_local.setEnabled(self._searching)


__all__ = [
    "LocalPdfHitsPanel",
    "open_local_pdf",
    "resolve_local_pdf_path",
]
