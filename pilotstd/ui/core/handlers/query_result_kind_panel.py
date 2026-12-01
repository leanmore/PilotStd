# 模块：项目/界面/核心/处理器/查询结果分类面板
"""查询结果四分类汇总面板（Qt 控件，Win B1，0.250.0）。

只负责把 `query_result_semantics` 产出的**文案**放进 `QFrame`：
四类计数、站点失败明细（含原因）、未识别明细（含名称搜索引导与占位说明）。
分类与计数一律由语义层/共享层决定，本模块不做任何判定。
"""

from __future__ import annotations

from PyQt6.QtWidgets import QFrame, QLabel, QListWidget, QVBoxLayout, QWidget

from pilotstd.i18n import _ as tr

from .query_result_semantics import (
    QueryResultSummary,
    build_counts_text,
    failure_lines,
    guidance_lines,
    guidance_placeholder,
)

# QListWidget 高度上限（与汇总弹窗既有分栏列表保持一致，避免单类明细撑爆弹窗）
_LIST_MAX_HEIGHT = 120
# 分区标题最小上边距（纯布局常量，不涉及 G-055 视觉令牌）
_SECTION_SPACING = 4


def build_result_kind_panel(summary: QueryResultSummary, parent: QWidget | None = None) -> QFrame:
    """构建四分类汇总面板：计数行 + 站点失败明细 + 未识别引导 + B2 占位说明。

    Args:
        summary: 语义层汇总（计数/明细均由共享四分类口径得出）。
        parent: 可选父控件。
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
                tr("query.result.summary.unrecognized_heading").format(count=len(summary.unrecognized)),
            )
        )
        guidance_list = _build_list("queryUnrecognizedList", guidance_lines(summary))
        layout.addWidget(guidance_list)
        note = QLabel(guidance_placeholder())
        note.setObjectName("queryGuidancePlaceholder")
        note.setWordWrap(True)
        layout.addWidget(note)

    return frame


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
