# 模块：项目//待确认列表面板脚本
"""待确认列表面板：消费共享 manager 的待确认行（只读展示，不核销）。

设计边界（B3 消费 lane）：
- 数据来源只有 `manager.get_pending_items()`，本模块**不重写**待确认查询/核销逻辑；
- 计算字段（`in_local_index` / `source_known` / `source_site` / `reason_key`）由共享
  lane 追加，本模块一律用「字典取不到再按属性取」的宽松读取，字段暂缺时按未知降级，
  不硬依赖、不抛异常；
- 811 行量级：按页渲染（默认每页 100 行），只构建当前页控件，避免 UI 线程一次性
  建上千个单元格导致卡顿；过滤/翻页都只重建当前页。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..i18n import _
from .widgets.base_button import BaseButton
from .widgets.base_input import BaseSelect
from .widgets.base_table import BaseTable

logger = logging.getLogger(__name__)

# ── 过滤键（与标记键同名，供入口与测试复用）──
FILTER_ALL = "all"
FILTER_IN_LOCAL_INDEX = "in_local_index"
FILTER_FILE_MISSING = "file_missing"

# ── 标记键（语义键；文案在外层映射，避免逻辑层依赖界面语言）──
BADGE_IN_LOCAL_INDEX = "in_local_index"
BADGE_FILE_MISSING = "file_missing"
BADGE_SOURCE_UNKNOWN = "source_unknown"

DEFAULT_PAGE_SIZE = 100

# 标记键 → 三语文案键（集中登记，避免逻辑层写死界面文案）
_BADGE_KEYS: dict[str, str] = {
    BADGE_IN_LOCAL_INDEX: "pending_badge_in_local_index",
    BADGE_FILE_MISSING: "pending_badge_file_missing",
    BADGE_SOURCE_UNKNOWN: "pending_badge_source_unknown",
}

# 过滤键 → 三语文案键
_FILTER_KEYS: dict[str, str] = {
    FILTER_ALL: "pending_filter_all",
    FILTER_IN_LOCAL_INDEX: "pending_filter_in_local_index",
    FILTER_FILE_MISSING: "pending_filter_file_missing",
}


# ═══════════════════════════════════════════════════════════════ 分隔
# 纯逻辑：行字段宽松读取（字典行兼容数据库返回，对象行兼容视图模型）
# ═══════════════════════════════════════════════════════════════


def field_value(row: Any, *names: str, default: Any = None) -> Any:
    """按列名顺序宽松读取一行字段：先字典再属性，取到非空值即返回。"""
    for name in names:
        value: Any = None
        if isinstance(row, dict):
            value = row.get(name)
        else:
            value = getattr(row, name, None)
        if value is not None and value != "":
            return value
    return default


def standard_number(row: Any) -> str:
    """标准号（待确认行主键语义；缺失返回空串）。"""
    return str(field_value(row, "standard_number", "std_number", default="") or "").strip()


def display_name(row: Any) -> str:
    """标准名称：优先共享 manager 提供的名称字段，空时返回空串由界面兜底。"""
    value = field_value(row, "standard_name", "std_name", "found_name", default="")
    return str(value or "").strip()


def name_text(row: Any) -> str:
    """名称展示文案：空名称统一显示「（名称未获取）」而不是空白。"""
    return display_name(row) or _("name_not_available")


def source_site(row: Any) -> str:
    """来源站点原样值（可能是空串）。"""
    return str(field_value(row, "source_site", "site", default="") or "").strip()


def source_known(row: Any) -> bool | None:
    """来源是否已知：`None` 表示共享层暂未提供该计算字段（降级为按来源值判断）。"""
    value = field_value(row, "source_known", default=None)
    return None if value is None else bool(value)


def source_text(row: Any) -> str:
    """来源展示文案：显式未知或来源空，统一显示「未知来源」。"""
    if source_known(row) is False:
        return _("pending_badge_source_unknown")
    site = source_site(row)
    if not site:
        return _("pending_badge_source_unknown")
    return site


def in_local_index(row: Any) -> bool | None:
    """是否已在本地文件索引：字段缺失返回 `None`（未知，不当成「是」）。"""
    value = field_value(row, "in_local_index", default=None)
    return None if value is None else bool(value)


def reason_key(row: Any) -> str:
    """原因机器键：新字段 `reason_key` 优先，回退既有 `reason`（如 `file_missing`）。"""
    return str(field_value(row, "reason_key", "reason", default="") or "").strip()


def badges(row: Any) -> list[str]:
    """行标记语义键列表（顺序固定：本地已有 → 文件缺失 → 未知来源）。"""
    marks: list[str] = []
    if in_local_index(row) is True:
        marks.append(BADGE_IN_LOCAL_INDEX)
    if reason_key(row) == "file_missing":
        marks.append(BADGE_FILE_MISSING)
    if source_known(row) is False:
        marks.append(BADGE_SOURCE_UNKNOWN)
    return marks


def badge_texts(row: Any) -> list[str]:
    """行标记显示文案列表（三语）。"""
    return [_(_BADGE_KEYS[key]) for key in badges(row)]


def flags_text(row: Any) -> str:
    """标记列文本：多标记用中点连接，无标记返回空串。"""
    return " · ".join(badge_texts(row))


def filter_rows(rows: list[Any], filter_key: str) -> list[Any]:
    """按标记过滤：全部 / 本地已有 / 文件缺失；未知过滤键按全部处理。"""
    if filter_key == FILTER_IN_LOCAL_INDEX:
        return [row for row in rows if in_local_index(row) is True]
    if filter_key == FILTER_FILE_MISSING:
        return [row for row in rows if reason_key(row) == "file_missing"]
    return list(rows)


def page_count(total: int, page_size: int) -> int:
    """总页数（至少 1 页，空列表也显示第 1/1 页）。"""
    if page_size <= 0:
        return 1
    return max(1, (total + page_size - 1) // page_size)


def page_slice(rows: list[Any], page: int, page_size: int) -> list[Any]:
    """取当前页切片；页码越界时自动夹到有效范围。"""
    pages = page_count(len(rows), page_size)
    safe_page = min(max(page, 0), pages - 1)
    start = safe_page * page_size
    return rows[start : start + page_size]


def normalize_rows(raw: Any) -> list[Any]:
    """把拉取结果归一为列表；非列表（如接口异常替身）一律当空列表降级。"""
    if not isinstance(raw, (list, tuple)):
        return []
    return [row for row in raw if standard_number(row)]


def detail_tooltip(row: Any) -> str:
    """行悬浮提示：保留机器键/来源原值，便于排查（用户可见但不抢占列宽）。"""
    parts = [_("pending_tooltip_std_number").format(s=standard_number(row))]
    reason = reason_key(row)
    if reason:
        parts.append(_("pending_tooltip_reason").format(s=reason))
    site = source_site(row)
    if site:
        parts.append(_("pending_tooltip_source").format(s=site))
    return "\n".join(parts)


# ═══════════════════════════════════════════════════════════════ 分隔
# 界面：分页表格
# ═══════════════════════════════════════════════════════════════


class PendingListPanel(QWidget):
    """待确认清单面板：数量统计 + 过滤 + 刷新 + 分页表格（只读）。"""

    def __init__(
        self,
        fetch_rows: Callable[[], Any],
        parent: QWidget | None = None,
        page_size: int = DEFAULT_PAGE_SIZE,
    ) -> None:
        """`fetch_rows` 为无参回调，返回共享 manager 的待确认行列表。"""
        super().__init__(parent)
        self._fetch_rows = fetch_rows
        self._page_size = max(1, page_size)
        self._rows: list[Any] = []
        self._visible_rows: list[Any] = []
        self._page = 0
        self._build_ui()
        self.refresh()

    # ── 构建 ──

    def _build_ui(self) -> None:
        """构建统计栏 / 过滤栏 / 表格 / 翻页栏。"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        top = QHBoxLayout()
        self._count_label = QLabel("")
        self._count_label.setObjectName("pending_list_count")
        top.addWidget(self._count_label)
        top.addStretch()
        top.addWidget(QLabel(_("pending_filter_label")))
        self._filter_combo = BaseSelect()
        for key, label_key in _FILTER_KEYS.items():
            self._filter_combo.addItem(_(label_key), key)
        self._filter_combo.currentIndexChanged.connect(self._on_filter_changed)
        top.addWidget(self._filter_combo)
        self._refresh_btn = BaseButton(_("pending_refresh_btn"), kind="secondary")
        self._refresh_btn.clicked.connect(self.refresh)
        top.addWidget(self._refresh_btn)
        layout.addLayout(top)

        # 待确认列表与其它 Win 表格统一走 BaseTable（样式/行高/可访问性由控件承担）；
        # 仍保留 4 列、只读、整行选择与斑马纹语义，避免只换类名丢行为。
        self._table = BaseTable(0, 4)
        self._table.setHorizontalHeaderLabels(
            [_("col_std_number"), _("col_std_name"), _("query_pending_col_source_site"), _("pending_col_flags")]
        )
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setAlternatingRowColors(True)
        header = self._table.horizontalHeader()
        if header is not None:
            header.setStretchLastSection(True)
        layout.addWidget(self._table)

        bottom = QHBoxLayout()
        self._prev_btn = BaseButton(_("pending_prev_page"), kind="ghost")
        self._next_btn = BaseButton(_("pending_next_page"), kind="ghost")
        self._page_label = QLabel("")
        self._prev_btn.clicked.connect(lambda: self._go_page(self._page - 1))
        self._next_btn.clicked.connect(lambda: self._go_page(self._page + 1))
        bottom.addWidget(self._prev_btn)
        bottom.addWidget(self._next_btn)
        bottom.addStretch()
        bottom.addWidget(self._page_label)
        layout.addLayout(bottom)

    # ── 数据 ──

    def refresh(self) -> None:
        """重新拉取待确认行并回到第一页（不重开对话框）。"""
        try:
            raw = self._fetch_rows()
        except Exception as e:  # 读失败只降级为空列表，不阻塞二次查询入口
            # i18n-allow: 内部运维日志
            logger.warning("待确认清单读取失败，按空列表降级: %s", e)
            raw = []
        self._rows = normalize_rows(raw)
        self._page = 0
        self._apply_filter()

    def _on_filter_changed(self, _index: int) -> None:
        """过滤条件变化：回到第一页并按标记重算可见行。"""
        self._page = 0
        self._apply_filter()

    def _apply_filter(self) -> None:
        """应用当前过滤并刷新统计/表格。"""
        self._visible_rows = filter_rows(self._rows, str(self._filter_combo.currentData() or FILTER_ALL))
        self._render_page()

    def _go_page(self, page: int) -> None:
        """翻页（越界自动夹住）。"""
        pages = page_count(len(self._visible_rows), self._page_size)
        self._page = min(max(page, 0), pages - 1)
        self._render_page()

    # ── 渲染 ──

    def _render_page(self) -> None:
        """只渲染当前页：批量关刷新后逐行填 4 列，页大小默认 100。"""
        page_rows = page_slice(self._visible_rows, self._page, self._page_size)
        self._table.setUpdatesEnabled(False)
        try:
            self._table.setRowCount(len(page_rows))
            for row_index, row in enumerate(page_rows):
                cells = [
                    standard_number(row),
                    name_text(row),
                    source_text(row),
                    flags_text(row),
                ]
                tooltip = detail_tooltip(row)
                for col, text in enumerate(cells):
                    item = QTableWidgetItem(text)
                    item.setToolTip(tooltip)
                    self._table.setItem(row_index, col, item)
        finally:
            self._table.setUpdatesEnabled(True)
        pages = page_count(len(self._visible_rows), self._page_size)
        self._count_label.setText(_("pending_list_count").format(total=len(self._rows), shown=len(self._visible_rows)))
        self._page_label.setText(_("pending_page_info").format(page=self._page + 1, pages=pages))
        self._prev_btn.setEnabled(self._page > 0)
        self._next_btn.setEnabled(self._page < pages - 1)

    # ── 只读访问（供对话框/测试） ──

    @property
    def rows(self) -> list[Any]:
        """最近一次拉取的全部待确认行。"""
        return list(self._rows)

    @property
    def visible_rows(self) -> list[Any]:
        """当前过滤后的待确认行。"""
        return list(self._visible_rows)

    @property
    def page(self) -> int:
        """当前页下标（0 起）。"""
        return self._page

    @property
    def page_size(self) -> int:
        """每页行数。"""
        return self._page_size
