# 模块：项目/界面/页面/聚合搜索
"""Win 端聚合搜索窗口（B2，0.253.0）。

## 定位

与 Web ``/aggregate`` 同能力、同颗粒度：一次输入跨站并行检索、合并去重、按
置信度/站点权重排序；展示输入形态、规范化查询、逐条状态/置信度/来源站/可下载能力/
排序理由、逐站明细（命中数/耗时/失败分类）、空结果三态归因与「部分站点失败」提示。

## 复用边界（禁止重写 Core）

- 检索/合并/排序/归因：全部来自 ``pilotstd.query.aggregation.AggregationService``；
- 输入形态提示：共享 ``detect_query_input``（与 Web ``detectQueryKind`` 同语义）；
- 站点明细字段：共享 ``aggregation_input.site_detail``；
- 能力判定：共享 ``download.capability_service``（工厂注入，测试可替身）。

本文件只做 Qt 控件、线程桥接与「机器键 → 三语」调用（转换在
``aggregate_search_semantics``，零 Qt 可单测）。

## 线程与取消

``AggregateWorker`` 在线程内跑 ``search()``；UI 线程零网络。搜索中可点「取消」
（协作式：结果到达后丢弃）；窗口关闭同样先断信号再等线程（``stop_worker_gracefully``），
保证关窗后迟到信号不碰已析构控件。
"""

from __future__ import annotations

import logging
from typing import Any

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pilotstd.i18n import _ as tr
from pilotstd.query.aggregation_input import detect_query_input

from ...platform.aggregate_factory import configured_max_sites
from ..qt_lifecycle import stop_worker_gracefully
from ..widgets.base_button import BaseButton
from ..widgets.base_dialog import BaseDialog, build_title_row
from ..widgets.base_input import BaseInput
from ..widgets.base_table import BaseTable
from ..workers.aggregate import STOP_WAIT_MS, AggregateWorker
from . import aggregate_search_render as render
from . import aggregate_search_semantics as sem
from .aggregate_local_pdf import LocalPdfHitsPanel

logger = logging.getLogger(__name__)

# 搜索中状态刷新间隔（毫秒）：只刷新「已耗时 Ns」标签，不做任何网络
_ELAPSED_TICK_MS = 200


class AggregateSearchDialog(BaseDialog):
    """聚合搜索对话框：搜索框 + 合并结果 + 站点明细 + 三态空状态。

    Args:
        parent: 父窗口。
        manager: ``StandardManager``（懒构造真实服务；测试可传替身）。
        config: 配置桩（判断 ``query.aggregate.enabled``）。
        service: 直接注入聚合服务替身（测试用；给了就不再用工厂）。
        initial_query: 预填输入（B1 名称引导闭环：未识别行的原文）。
        capability_lookup: 能力批量查询器（测试替身）；None 时按 manager 懒构造。
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        manager: Any = None,
        config: Any = None,
        service: Any = None,
        initial_query: str = "",
        capability_lookup: Any = None,
    ) -> None:
        super().__init__(parent)
        self._manager = manager
        self._config = config if config is not None else getattr(manager, "cfg", None)
        self._service = service
        self._capability_lookup = capability_lookup
        self._worker: AggregateWorker | None = None
        self._searching = False
        self._elapsed_ms = 0
        self._initial_query = str(initial_query or "").strip()
        self._initial_search_started = False
        self.last_result: Any = None
        self._build_ui()
        self.setWindowTitle(tr("aggregate_search.title"))
        self.resize(900, 620)
        if self._initial_query:
            self.input.setText(self._initial_query)
            self._on_input_changed(self._initial_query)

    # ── 界面构建 ─────────────────────────────────────────────

    def _build_ui(self) -> None:
        """构建标题/搜索行/状态行/结果页签/页脚，并接好信号。"""
        layout = QVBoxLayout(self)
        title_row, _ = build_title_row(tr("aggregate_search.title"), self)
        layout.addWidget(title_row)
        subtitle = QLabel(tr("aggregate_search.subtitle"))
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        search_row = QHBoxLayout()
        self.input = BaseInput()
        self.input.setObjectName("aggregateSearchInput")
        self.input.setPlaceholderText(tr("aggregate_search.placeholder"))
        self.input.returnPressed.connect(self.start_search)
        self.input.textChanged.connect(self._on_input_changed)
        self.btn_search = BaseButton(tr("aggregate_search.search"), kind="primary")
        self.btn_search.setObjectName("aggregateSearchButton")
        self.btn_search.clicked.connect(self.start_search)
        self.btn_cancel = BaseButton(tr("aggregate_search.cancel"), kind="ghost")
        self.btn_cancel.setObjectName("aggregateSearchCancelButton")
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        self.btn_cancel.setVisible(False)
        search_row.addWidget(self.input, 1)
        search_row.addWidget(self.btn_search)
        search_row.addWidget(self.btn_cancel)
        layout.addLayout(search_row)

        self.kind_hint = QLabel("")
        self.kind_hint.setObjectName("aggregateKindHint")
        self.kind_hint.setWordWrap(True)
        layout.addWidget(self.kind_hint)

        status_row = QHBoxLayout()
        self.status_label = QLabel("")
        self.status_label.setObjectName("aggregateStatusLabel")
        self.shape_label = QLabel("")
        self.shape_label.setObjectName("aggregateShapeLabel")
        self.shape_label.setWordWrap(True)
        status_row.addWidget(self.status_label)
        status_row.addStretch(1)
        status_row.addWidget(self.shape_label)
        layout.addLayout(status_row)

        # 「有命中但部分站点失败」提示（Web AggregateSitesStatus 同语义）
        self.partial_warning = QLabel(tr("aggregate_search.partial_failed"))
        self.partial_warning.setObjectName("aggregatePartialWarning")
        self.partial_warning.setWordWrap(True)
        self.partial_warning.setVisible(False)
        layout.addWidget(self.partial_warning)

        self.tabs = QTabWidget()
        self.tabs.setObjectName("aggregateTabs")
        self.tabs.addTab(self._build_results_tab(), tr("aggregate_search.view_results"))
        self.tabs.addTab(self._build_sites_tab(), tr("aggregate_search.view_sites"))
        self.local_panel = LocalPdfHitsPanel(self, manager=self._manager, config=self._config)
        self.tabs.addTab(self.local_panel, tr("aggregate_search.view_local"))
        layout.addWidget(self.tabs, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.btn_close = BaseButton(tr("btn_close"), kind="ghost")
        self.btn_close.clicked.connect(self.reject)
        footer.addWidget(self.btn_close)
        layout.addLayout(footer)

        self._search_timer = QTimer(self)
        self._search_timer.setInterval(_ELAPSED_TICK_MS)
        self._search_timer.timeout.connect(self._on_elapsed_tick)
        self._show_state("", "", "")

    def _build_results_tab(self) -> QWidget:
        """合并结果页签：状态面板 + 七列结果表。"""
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.state_panel = QFrame()
        self.state_panel.setObjectName("aggregateStatePanel")
        state_layout = QVBoxLayout(self.state_panel)
        self.state_title = QLabel("")
        self.state_title.setObjectName("aggregateStateTitle")
        self.state_title.setWordWrap(True)
        self.state_hint = QLabel("")
        self.state_hint.setObjectName("aggregateStateHint")
        self.state_hint.setWordWrap(True)
        self.state_detail = QLabel("")
        self.state_detail.setObjectName("aggregateStateDetail")
        self.state_detail.setWordWrap(True)
        state_layout.addWidget(self.state_title)
        state_layout.addWidget(self.state_hint)
        state_layout.addWidget(self.state_detail)
        page_layout.addWidget(self.state_panel)

        self.result_table = BaseTable(0, 7)
        self.result_table.setObjectName("aggregateResultTable")
        self.result_table.setHorizontalHeaderLabels(
            [
                tr("aggregate_search.column_number"),
                tr("aggregate_search.column_name"),
                tr("aggregate_search.column_status"),
                tr("aggregate_search.column_confidence"),
                tr("aggregate_search.column_sources"),
                tr("aggregate_search.column_capability"),
                tr("aggregate_search.column_rank_reason"),
            ]
        )
        header = self.result_table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(render.COL_NAME, QHeaderView.ResizeMode.Stretch)
            header.setSectionResizeMode(render.COL_RANK, QHeaderView.ResizeMode.Stretch)
        page_layout.addWidget(self.result_table, 1)
        return page

    def _build_sites_tab(self) -> QWidget:
        """站点明细页签：每站 ok/命中数/耗时/失败分类/脱敏错误。"""
        page = QWidget()
        page_layout = QVBoxLayout(page)
        self.site_table = BaseTable(0, 6)
        self.site_table.setObjectName("aggregateSiteTable")
        self.site_table.setHorizontalHeaderLabels(
            [
                tr("aggregate_search.column_site"),
                tr("aggregate_search.column_site_ok"),
                tr("aggregate_search.column_site_count"),
                tr("aggregate_search.column_site_elapsed"),
                tr("aggregate_search.column_site_error_kind"),
                tr("aggregate_search.column_site_error"),
            ]
        )
        header = self.site_table.horizontalHeader()
        if header is not None:
            header.setSectionResizeMode(render.SITE_ERROR, QHeaderView.ResizeMode.Stretch)
        page_layout.addWidget(self.site_table, 1)
        return page

    # ── 输入与状态 ───────────────────────────────────────────

    def _on_input_changed(self, text: str) -> None:
        """输入变化时更新形态提示（共享 ``detect_query_input``；仅提示，权威以响应为准）。"""
        value = str(text or "").strip()
        if not value:
            self.kind_hint.setText("")
            return
        kind = detect_query_input(value).kind
        self.kind_hint.setText(sem.query_kind_text(kind))

    def _set_searching(self, searching: bool) -> None:
        """切换搜索中状态：禁用输入/搜索按钮、显示取消按钮与耗时刷新。"""
        self._searching = searching
        self.input.setEnabled(not searching)
        self.btn_search.setEnabled(not searching)
        self.btn_cancel.setVisible(searching)
        if searching:
            self._elapsed_ms = 0
            self.status_label.setText(tr("aggregate_search.searching"))
            self._search_timer.start()
        else:
            self._search_timer.stop()

    def _on_elapsed_tick(self) -> None:
        """搜索计时刷新（只改标签，不产生网络/磁盘 IO）。"""
        self._elapsed_ms += _ELAPSED_TICK_MS
        seconds = max(1, self._elapsed_ms // 1000)
        self.status_label.setText(
            tr("aggregate_search.searching_elapsed").format(seconds=seconds)
        )

    def _on_cancel_clicked(self) -> None:
        """取消当前搜索：协作式停止线程并提示（迟到结果丢弃）。"""
        self._stop_worker()
        self._set_searching(False)
        self.status_label.setText(tr("aggregate_search.cancelled"))

    # ── 服务/能力构造（懒加载）────────────────────────────────

    def _ensure_service(self) -> Any:
        """懒构造聚合服务；管理器/工厂异常返回 None（窗口显示错误而非崩溃）。"""
        if self._service is not None:
            return self._service
        if self._manager is None:
            return None
        try:
            from ...platform.aggregate_factory import build_aggregation_service

            self._service = build_aggregation_service(self._manager)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001 - 装配失败必须可见但不崩 UI
            logger.exception("aggregate service build failed: %s", exc)
            return None
        return self._service

    def _ensure_capability_lookup(self) -> Any:
        """懒构造「可下载能力」批量查询器；不可用时保持 None（表格显示占位符）。"""
        if self._capability_lookup is not None:
            return self._capability_lookup
        if self._manager is None:
            return None
        try:
            from ...platform.aggregate_factory import build_capability_lookup

            self._capability_lookup = build_capability_lookup(self._manager)  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001 - 能力服务不可用只影响展示
            logger.warning("aggregate capability lookup unavailable: %s", exc)
            return None
        return self._capability_lookup

    # ── 搜索执行 ─────────────────────────────────────────────

    def start_search(self) -> None:
        """发起一次聚合检索（禁用时零网络；网络在 QThread 内执行）。"""
        query = self.input.text().strip()
        if not query or self._searching:
            return
        self.local_panel.start(query)
        service = self._ensure_service()
        if service is None:
            self._show_state(
                tr("aggregate_search.search_failed"),
                tr("aggregate_search.search_failed_hint"),
                "",
            )
            return
        if not sem.is_enabled(service):
            self._show_disabled()
            return
        self._clear_results()
        self._set_searching(True)
        # 候选站点上限从统一配置读（query.aggregate.max_sites）；非法/缺失交给服务默认值
        worker = AggregateWorker(
            service, query, max_sites=configured_max_sites(self._config), parent=self
        )
        self._worker = worker
        worker.result_ready.connect(self._on_result)
        worker.error.connect(self._on_error)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_worker_finished(self) -> None:
        """线程自然结束：释放引用（保活/取消路径下重复调用安全）。"""
        self._worker = None

    def _stop_worker(self) -> None:
        """停止后台线程：先断业务信号再协作式等待（严禁 terminate）。"""
        self.local_panel.stop()
        worker = self._worker
        self._worker = None
        if worker is None:
            return
        stop_worker_gracefully(
            worker,
            signals=(worker.result_ready, worker.error),
            timeout_ms=STOP_WAIT_MS,
        )

    def _on_result(self, result: Any) -> None:
        """收到聚合结果：落状态行/结果表/站点明细/三态空状态。"""
        self._set_searching(False)
        self.last_result = result
        # enabled 缺失时 default=True 按启用渲染；显式 falsy（False/None/0 等）才显示“功能已关闭”空态。
        # 生产 AggregateResult.enabled 是必填 bool，正常路径不会缺字段；这里只是防御性兜底，目的待作者确认。
        if not getattr(result, "enabled", True):
            self._show_disabled()
            return
        self._render_result(result)

    def _on_error(self, message: str) -> None:
        """检索失败：状态行给可见错误（已格式化/脱敏），结果区清空。"""
        self._set_searching(False)
        self._clear_results()
        self.status_label.setText(tr("aggregate_search.search_failed"))
        self._show_state(
            tr("aggregate_search.search_failed"),
            tr("aggregate_search.search_failed_hint"),
            message,
        )

    # ── 渲染 ─────────────────────────────────────────────────

    def _clear_results(self) -> None:
        """清空两张表与状态/提示（不重置输入）。"""
        self.result_table.setRowCount(0)
        self.site_table.setRowCount(0)
        self.partial_warning.setVisible(False)
        self.shape_label.setText("")
        self._show_state("", "", "")

    def _show_state(self, title: str, hint: str, detail: str) -> None:
        """委托渲染层显示/隐藏差异状态面板（空结果三态、禁用、装配失败共用）。"""
        render.show_state(
            self.state_panel,
            self.state_title,
            self.state_hint,
            self.state_detail,
            self.result_table,
            title,
            hint,
            detail,
        )

    def _render_result(self, result: Any) -> None:
        """渲染一次成功响应：摘要、形态、结果表、站点明细、空态/部分失败提示。"""
        rows = sem.site_detail_rows(result)
        render.fill_site_table(self.site_table, rows)
        items = list(getattr(result, "items", []) or [])
        render.fill_result_table(self.result_table, items, self._resolve_capabilities(items))
        self.status_label.setText(sem.summary_text(result))
        self.shape_label.setText(sem.input_shape_text(result))
        self.partial_warning.setVisible(sem.is_partial(getattr(result, "reason", "")))
        if items:
            self._show_state("", "", "")
            return
        stats = getattr(result, "stats", {}) or {}
        title, hint, failures = sem.empty_state(
            str(getattr(result, "reason", "") or ""),
            rows,
            int(stats.get("sites_total", 0) or 0),
        )
        self._show_state(title, hint, "\n".join(failures))

    def _resolve_capabilities(self, items: list[Any]) -> dict[str, Any]:
        """批量解析每条结果的下载能力；查询器缺失/失败返回空映射（显示占位符）。"""
        if not items:
            return {}
        lookup = self._ensure_capability_lookup()
        if lookup is None:
            return {}
        numbers = [str(getattr(item, "standard_number", "") or "") for item in items]
        sources = [
            str((getattr(item, "sources", []) or [""])[0]) if getattr(item, "sources", None) else ""
            for item in items
        ]
        try:
            return dict(lookup(numbers, sources) or {})
        except Exception as exc:  # noqa: BLE001 - 能力展示失败不影响结果主体
            logger.warning("aggregate capability display failed: %s", exc)
            return {}

    def _show_disabled(self) -> None:
        """聚合被配置关闭：内联说明（对齐 Web 409 语义），不发起任何网络请求。"""
        self._clear_results()
        self.status_label.setText(tr("aggregate_search.disabled_title"))
        self._show_state(
            tr("aggregate_search.disabled_title"),
            tr("aggregate_search.disabled_hint"),
            "",
        )

    # ── 生命周期 ─────────────────────────────────────────────

    def showEvent(self, event: Any) -> None:
        """首次显示时若有预填输入则自动检索一次（B1 名称引导闭环）。"""
        super().showEvent(event)
        if self._initial_query and not self._initial_search_started:
            self._initial_search_started = True
            QTimer.singleShot(0, self.start_search)

    def reject(self) -> None:
        """关闭对话框前先停后台线程（避免运行中 QThread 被析构导致进程崩溃）。"""
        self._stop_worker()
        self._set_searching(False)
        super().reject()

    def closeEvent(self, event: Any) -> None:
        """窗口关闭：先停线程再走默认关闭，保证迟到信号不触碰已析构控件。"""
        self._stop_worker()
        self._set_searching(False)
        super().closeEvent(event)


__all__ = ["AggregateSearchDialog"]
