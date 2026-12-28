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
import os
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

from pilotstd.archive_pdf.b_search import search_local_pdf_text
from pilotstd.archive_pdf.b_settings import search_settings
from pilotstd.core._self_check import resolve_library_root
from pilotstd.core.path_guard import get_allowed_roots, normalize_path
from pilotstd.i18n import _ as tr

from ..qt_lifecycle import stop_worker_gracefully
from ..widgets.base_button import BaseButton
from ..widgets.base_table import BaseTable
from ..workers.aggregate import LOCAL_STOP_WAIT_MS, LocalPdfSearchWorker

logger = logging.getLogger(__name__)

# 表格列定义（列语义集中在此，渲染/打开按行号取 hits，避免依赖 Qt 列索引魔法数）。
_COL_TITLE, _COL_NAME, _COL_STATUS = 0, 1, 2
_COL_PAGE, _COL_SNIPPET, _COL_FILE = 3, 4, 5
_COLUMN_COUNT = 6
_HIT_KEYS = ("lineage_id", "standard_number", "standard_name", "status", "page_no", "snippet", "file_name")
# 页码缺失/非法时的展示兜底（仅展示；打开动作不依赖页码）。
_PAGE_FALLBACK = 1
# 文件状态字段的 ACTIVE 字面量（与 archive_pdf_lineage.file_status/Web 路由同口径）。
_ACTIVE_FILE_STATUS = "ACTIVE"


def _hit_mapping(hit: Any) -> dict[str, Any]:
    """把命中统一成 dict：支持 LocalPdfHit/to_dict/属性对象；缺字段补空串。"""
    if isinstance(hit, dict):
        raw: dict[str, Any] = hit
    else:
        to_dict = getattr(hit, "to_dict", None)
        if callable(to_dict):
            raw = dict(to_dict() or {})
        else:
            raw = {key: getattr(hit, key, "") for key in _HIT_KEYS}
    mapped = {key: raw.get(key, "") for key in _HIT_KEYS}
    page: int | None = None
    try:
        page = int(mapped["page_no"] or 0)
    except (TypeError, ValueError):
        page = None
    mapped["page_no"] = page if page and page > 0 else _PAGE_FALLBACK
    for key in ("lineage_id", "standard_number", "standard_name", "status", "snippet", "file_name"):
        mapped[key] = str(mapped.get(key) or "")
    return mapped


def _hit_title(hit: dict[str, Any]) -> str:
    """命中标题：标准号优先；无标准号回退文件名，再回退标准名称。"""
    return str(hit.get("standard_number") or hit.get("file_name") or hit.get("standard_name") or "")


def _hit_page_text(hit: dict[str, Any]) -> str:
    """页码展示文案（三语）；仅为展示，不参与打开动作。"""
    return tr("aggregate_search.local.page").format(n=int(hit.get("page_no") or _PAGE_FALLBACK))


def _hit_file_text(hit: dict[str, Any]) -> str:
    """文件名列：标题已是文件名时不重复展示（与 Web 同口径）。"""
    file_name = str(hit.get("file_name") or "")
    return "" if file_name == _hit_title(hit) else file_name


def resolve_local_pdf_path(db: Any, lineage_id: str, config: Any = None) -> str | None:
    """按 lineage_id 解析可打开的本地 PDF 真实路径；不满足校验返回 None。

    校验顺序：DB 可读 → 记录存在且 ``file_status=ACTIVE`` → 当前路径为 ``.pdf`` →
    归一路径落在允许根内 → 文件真实存在。不向调用方返回/记录路径之外的诊断信息，
    避免把库根结构暴露给 UI 或日志。
    """
    if db is None or not str(lineage_id or ""):
        return None
    try:
        row = db.fetchone(
            "SELECT current_path, file_status FROM archive_pdf_lineage WHERE lineage_id=?",
            (str(lineage_id),),
        )
    except Exception:
        # 单条记录查询失败按不可打开处理并留痕；不把 DB 异常暴露到界面。
        logger.warning("local pdf lineage query failed", exc_info=True)
        return None
    if row is None or str(row.get("file_status") or "") != _ACTIVE_FILE_STATUS:
        return None
    path = str(row.get("current_path") or "")
    if not path or not path.lower().endswith(".pdf"):
        return None
    real = normalize_path(path)
    for root in get_allowed_roots(resolve_library_root(config)):
        real_root = normalize_path(root)
        if real == real_root or real.startswith(real_root + os.sep):
            if os.path.isfile(real):
                return real
    return None


def _open_with_desktop(path: str) -> bool:
    """交给系统默认 PDF 查看器；返回是否成功发起打开（不保证查看器内部渲染成功）。"""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices

    return bool(QDesktopServices.openUrl(QUrl.fromLocalFile(path)))


def open_local_pdf(db: Any, lineage_id: str, config: Any = None, *, opener: Any = None) -> bool:
    """校验并打开本地 PDF；``opener`` 仅供测试注入（默认系统默认查看器）。"""
    real = resolve_local_pdf_path(db, lineage_id, config)
    if real is None:
        return False
    open_fn = opener if opener is not None else _open_with_desktop
    try:
        return bool(open_fn(real))
    except Exception:
        # 系统查看器/ShellExecute 失败只留痕并返回 False，由面板显示可见失败提示。
        logger.warning("local pdf open action failed: lineage=%s", lineage_id, exc_info=True)
        return False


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
        self._worker: LocalPdfSearchWorker | None = None
        self._hits: list[dict[str, Any]] = []
        self._searching = False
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

        self.status_label = QLabel("")
        self.status_label.setObjectName("aggregateLocalStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.table = BaseTable(0, _COLUMN_COUNT)
        self.table.setObjectName("aggregateLocalTable")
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
        self.hint_label = QLabel("")
        self.hint_label.setObjectName("aggregateLocalHint")
        self.hint_label.setWordWrap(True)
        self.btn_open = BaseButton(tr("aggregate_search.local.open"), kind="secondary")
        self.btn_open.setObjectName("aggregateLocalOpenButton")
        self.btn_open.clicked.connect(self._open_selected)
        self.btn_open.setEnabled(False)
        actions.addWidget(self.hint_label, 1)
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
            if not settings.enabled:
                return []
            hits = search_local_pdf_text(
                db, query, limit=settings.limit, snippet_chars=settings.snippet_chars
            )
            return [hit.to_dict() for hit in hits]

        return _search

    def _default_open(self, lineage_id: str) -> bool:
        """默认打开回调：按 lineage_id 校验并调用系统默认 PDF 查看器。"""
        return open_local_pdf(self._db, lineage_id, self._config)

    def _should_show_disabled(self) -> bool:
        """默认检索路径且配置显式关闭时显示禁用；注入替身/配置读取失败按可用处理。"""
        if self._search_fn is None or not self._uses_default_search:
            return False
        try:
            return not search_settings(self._config).enabled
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
        self._update_open_action()

    def _show_idle(self) -> None:
        """初始状态：尚未检索，提示输入关键词（不发起任何 DB/网络动作）。"""
        self.status_label.setText(tr("aggregate_search.local.idle"))
        self._update_open_action()

    def start(self, query: str) -> None:
        """启动一次本地检索：先停旧线程、清空旧命中，再按可用性进入独立线程。"""
        self.stop()
        self._clear_hits()
        text = str(query or "")
        if not text:
            self._show_idle()
            return
        if self._search_fn is None:
            self.status_label.setText(tr("aggregate_search.local.unavailable"))
            return
        if self._should_show_disabled():
            self.status_label.setText(tr("aggregate_search.local.disabled"))
            return
        self._searching = True
        self.status_label.setText(tr("aggregate_search.local.searching"))
        worker = LocalPdfSearchWorker(self._search_fn, text, parent=self)
        self._worker = worker
        worker.result_ready.connect(self._on_result)
        worker.error.connect(self._on_error)
        worker.finished.connect(self._on_worker_finished)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def stop(self) -> None:
        """停止本地线程（取消/关窗共用）；运行中停止后显示已取消，迟到结果丢弃。"""
        worker = self._worker
        self._worker = None
        was_searching = self._searching
        self._searching = False
        if worker is not None:
            stop_worker_gracefully(
                worker,
                signals=(worker.result_ready, worker.error),
                timeout_ms=LOCAL_STOP_WAIT_MS,
            )
        if was_searching:
            self.status_label.setText(tr("aggregate_search.local.cancelled"))
        self._update_open_action()

    def _on_worker_finished(self) -> None:
        """线程自然结束：释放引用（取消/关窗路径下重复调用安全）。"""
        self._worker = None

    def _on_result(self, hits: Any) -> None:
        """收到本地命中：清搜索态、填充表格与计数；失败/空态只在本地分区呈现。"""
        self._searching = False
        self._render_hits(hits)

    def _on_error(self, message: str) -> None:
        """本地检索失败：清空本地命中并显示可见失败，不影响外部结果区。"""
        self._searching = False
        self._clear_hits()
        detail = str(message or "").strip()
        if detail:
            self.status_label.setText(tr("aggregate_search.local.search_failed_detail").format(error=detail))
        else:
            self.status_label.setText(tr("aggregate_search.local.search_failed"))
        self._update_open_action()

    def _render_hits(self, hits: Any) -> None:
        """渲染命中行：标准号/名称/状态/页码/片段/文件名；空列表显示未命中。"""
        raw_hits = list(hits or []) if not isinstance(hits, dict) else [hits]
        self._hits = [_hit_mapping(hit) for hit in raw_hits]
        self.table.setRowCount(len(self._hits))
        for row, hit in enumerate(self._hits):
            values = (
                _hit_title(hit),
                str(hit.get("standard_name") or ""),
                str(hit.get("status") or ""),
                _hit_page_text(hit),
                str(hit.get("snippet") or ""),
                _hit_file_text(hit),
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column in (_COL_TITLE, _COL_SNIPPET):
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

    def _open_selected(self) -> None:
        """打开当前选中行；无有效行时保持按钮禁用（防御性直接返回）。"""
        self._open_row(self.table.currentRow())

    def _on_double_clicked(self, row: int, _column: int) -> None:
        """双击行打开本地 PDF（与按钮同一校验/失败提示路径）。"""
        self._open_row(int(row))

    def _open_row(self, row: int) -> None:
        """按行取 lineage_id 并打开；失败只在本地分区显示可见提示，不改变命中表。"""
        if not (0 <= row < len(self._hits)):
            return
        lineage_id = str(self._hits[row].get("lineage_id") or "")
        try:
            opened = bool(self._open_fn(lineage_id)) if lineage_id else False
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


__all__ = [
    "LocalPdfHitsPanel",
    "open_local_pdf",
    "resolve_local_pdf_path",
]
