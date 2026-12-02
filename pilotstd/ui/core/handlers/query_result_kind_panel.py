# 模块：项目/界面/核心/处理器/查询结果分类面板
"""查询结果四分类汇总面板（Qt 控件，Win B1 建立 / B2 补名称入口闭环）。

只负责把 `query_result_semantics` 产出的**文案**放进 `QFrame`：
四类计数、站点失败明细（含原因）、未识别明细（含名称搜索引导与「按名称搜索」按钮）。
分类与计数一律由语义层/共享层决定，本模块不做任何判定。

B2 变更（0.253.0）：未识别行从「后续版本提供」占位升级为**可点击入口**——
每个未识别条目一个「按名称搜索」按钮，点击把该条 `raw_input` 交给宿主回调
（MainWindow 打开聚合搜索窗口并预填）。回调缺失时（无宿主的独立使用/旧路径）
保留占位说明，不提供假按钮。
"""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtWidgets import QFrame, QLabel, QListWidget, QVBoxLayout, QWidget

from pilotstd.i18n import _ as tr

from ...widgets.base_button import BaseButton
from .query_result_semantics import (
    QueryResultSummary,
    build_counts_text,
    failure_lines,
    guidance_lines,
    guidance_placeholder,
    raw_input_text,
)

# QListWidget 高度上限（与汇总弹窗既有分栏列表保持一致，避免单类明细撑爆弹窗）
_LIST_MAX_HEIGHT = 120
# 分区标题最小上边距（纯布局常量，不涉及 G-055 视觉令牌）
_SECTION_SPACING = 4
# 未识别条目最多渲染的入口按钮数（再多只保留覆盖式引导，避免弹窗被按钮撑爆）
_MAX_NAME_SEARCH_BUTTONS = 5


def build_result_kind_panel(
    summary: QueryResultSummary,
    parent: QWidget | None = None,
    on_name_search: Callable[[str], None] | None = None,
) -> QFrame:
    """构建四分类汇总面板：计数行 + 站点失败明细 + 未识别名称搜索入口。

    Args:
        summary: 语义层汇总（计数/明细均由共享四分类口径得出）。
        parent: 可选父控件。
        on_name_search: 「按名称搜索」回调（入参为该条 `raw_input`）；None 时只给占位说明。
    """
    frame = QFrame(parent)
    frame.setObjectName("queryResultKindPanel")
    frame.setFrameStyle(QFrame.Shape.StyledPanel)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(8, 6, 8, 6)
    layout.setSpacing(_SECTION_SPACING)

    title = QLabel(tr("query.result.summary.title"))
    title.setObjectName("queryResultKindTitle")
    font = title.font()
    font.setBold(True)
    title.setFont(font)
    layout.addWidget(title)

    counts = QLabel(build_counts_text(summary))
    counts.setObjectName("queryResultKindCounts")
    layout.addWidget(counts)

    if summary.failed:
        layout.addWidget(
            _section_label(
                "queryResultFailedHeading",
                tr("query.result.summary.failed_heading").format(count=len(summary.failed)),
            )
        )
        failed_list = _build_list("queryFailedList", failure_lines(summary))
        layout.addWidget(failed_list)

    if summary.unrecognized:
        layout.addWidget(
            _section_label(
                "queryResultUnrecognizedHeading",
                tr("query.result.summary.unrecognized_heading").format(
                    count=len(summary.unrecognized)
                ),
            )
        )
        guidance_list = _build_list("queryUnrecognizedList", guidance_lines(summary))
        layout.addWidget(guidance_list)
        layout.addWidget(_build_name_search_row(summary, on_name_search, frame))

    return frame


def _build_name_search_row(
    summary: QueryResultSummary,
    on_name_search: Callable[[str], None] | None,
    parent: QWidget,
) -> QWidget:
    """构建未识别的「按名称搜索」入口行：逐条按钮（B2 闭环）或占位说明。"""
    row = QWidget(parent)
    row.setObjectName("queryNameSearchRow")
    layout = QVBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(_SECTION_SPACING)
    if on_name_search is None:
        note = QLabel(guidance_placeholder())
        note.setObjectName("queryGuidancePlaceholder")
        note.setWordWrap(True)
        layout.addWidget(note)
        return row
    for index, result in enumerate(summary.unrecognized[:_MAX_NAME_SEARCH_BUTTONS]):
        raw = raw_input_text(result) or str(getattr(result, "standard_number", "") or "")
        if not raw:
            continue
        button = BaseButton(tr("query.result.summary.name_search_button"), kind="secondary", size="s")
        button.setObjectName(f"queryNameSearchButton{index}")
        button.setToolTip(raw)
        button.clicked.connect(lambda _checked=False, text=raw: on_name_search(text))
        layout.addWidget(button)
    return row


def _section_label(object_name: str, text: str) -> QLabel:
    """构建分区小标题（文案由语义层给出，本函数只做样式）。"""
    label = QLabel(text)
    label.setObjectName(object_name)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    return label


def _build_list(object_name: str, lines: list[str]) -> QListWidget:
    """构建只读明细列表（高度受限，行数由语义层给定）。"""
    widget = QListWidget()
    widget.setObjectName(object_name)
    widget.setEditTriggers(QListWidget.EditTrigger.NoEditTriggers)
    widget.setMaximumHeight(_LIST_MAX_HEIGHT)
    for line in lines:
        widget.addItem(line)
    return widget
