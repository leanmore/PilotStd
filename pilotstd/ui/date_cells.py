"""Win 业务日期单元格：显示本地化 + 原始值保留（GOV-10）。

业务日期（公布/实施日期、公告发布日期）来自源数据，可能是 ISO 日期、仅年份或
中文文本。显示期只对可解析的 ISO 日期按当前语言格式化，解析失败保留原文；
单元格 `UserRole` 保存原始值，导出、项目保存与语言切换重绘都以它为唯一来源，
避免把本地化显示文本写进 CSV/TXT/项目文件。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import Qt

from ..i18n.datetime_format import format_date
from .table_constants import WORK_DATE_COLS

__all__ = [
    "apply_result_cell",
    "business_date_raw",
    "create_business_date_item",
    "refresh_business_date_cells",
    "set_business_date_cell",
]


def set_business_date_cell(item: Any, raw: Any) -> None:
    """写入业务日期单元格：显示格式化文本，UserRole 保留 raw 原值。"""
    raw_text = "" if raw is None else str(raw)
    item.setData(Qt.ItemDataRole.UserRole, raw_text)
    item.setText(format_date(raw_text))


def business_date_raw(item: Any) -> str | None:
    """读业务日期单元格 UserRole 原始值；未标记时返回 None（调用方回退显示文本）。"""
    # UserRole 仅由业务日期 helper 写入；未标记的列返回 None，让调用方保留原显示文本。
    if item is None:
        return None
    raw = item.data(Qt.ItemDataRole.UserRole)
    return raw if isinstance(raw, str) else None


def create_business_date_item(raw: Any) -> Any:
    """新建业务日期单元格（工作台行初始化/项目恢复共用）。"""
    from PyQt6.QtWidgets import QTableWidgetItem

    item = QTableWidgetItem()
    set_business_date_cell(item, raw)
    return item


def refresh_business_date_cells(table: Any, columns: tuple[int, ...] = WORK_DATE_COLS) -> None:
    """语言切换后按 UserRole 原始值重排业务日期列；未标记的单元格保持不动。"""
    for r in range(table.rowCount()):
        for c in columns:
            item = table.item(r, c)
            if item is None:
                continue
            raw = business_date_raw(item)
            # 只重排已写 raw 的业务日期格；其他列/未标记格保持原样，避免误改普通文本。
            if raw is not None:
                item.setText(format_date(raw))


def apply_result_cell(item: Any, col: int, text: str) -> None:
    """写查询结果单元格：日期列本地化并保留 raw，其余列直接写文本。"""
    # 日期列存 raw + 本地化显示；其余列沿用原行为直接写文本，保持映射一致。
    if col in WORK_DATE_COLS:
        set_business_date_cell(item, text)
    else:
        item.setText(str(text))
