"""Extracted query signal handling methods for MainWindow."""

from __future__ import annotations

import csv
import logging
from typing import Any

from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import QFileDialog, QMessageBox

from pilotstd.core.status import Status

from ....i18n import _
from ...core.handlers.query_flow_engine import QueryFlowEngine
from ...core.handlers.query_result_semantics import build_cell_tooltip
from ...date_cells import apply_result_cell
from ...pending_query_dialog import PendingQueryDialog
from ...table_constants import COL_INPUT_KIND
from ...widgets.base_dialog import BaseDialog
from ...workers import RowUpdate

logger = logging.getLogger("pilotstd.ui")


# ── 查询结果就绪：更新表格行 ──


def _on_query_result_ready(self, idx: int, result: Any) -> None:
    """查询结果就绪时更新对应行：状态、名称、日期、采标等列，并进行颜色标记。"""
    parsed = self._parsed_results[idx]
    source_label = getattr(result, "source_site", "") or Status.UNKNOWN.value
    row = self._find_row_by_seq(idx + 1)
    if row < 0:
        return
    # 单一映射在 QueryFlowEngine（含四分类工作状态 + 输入形态列，B1）
    cells = QueryFlowEngine.build_result_cells(result, parsed, source_label)
    tooltip = build_cell_tooltip(result)
    for col, text in cells:
        item = self.work_table.item(row, col)
        if item and text:
            apply_result_cell(item, col, text)
        if item is not None and col in (1, COL_INPUT_KIND):
            item.setToolTip(tooltip)
    status_item = self.work_table.item(row, 4)
    if status_item:
        # BUG-3：着色映射单一来源在 QueryFlowEngine（键取 `Status` 枚举，含被代替/过期），
        # 此处不再维护第二份 if/elif 映射（旧实现缺两态且与引擎漂移）。
        color = QueryFlowEngine.determine_status_color(result.status, result.is_downloadable)
        if color:
            status_item.setForeground(QBrush(QColor(color)))
        else:
            # 未知/空状态：清掉上一行遗留的自定义前景色（表格重建复用行时不会自动复位）。
            status_item.setForeground(QBrush())


# ── 待确认查询入口 ──


def _on_pending_query(self) -> None:
    """待确认查询入口：捕获异常并弹出错误提示。"""
    try:
        self._do_pending_query()
    except Exception as e:
        logger.exception("待确认查询异常")
        QMessageBox.critical(self, _("title_error"), _("error_pending_query_failed").format(error=e))


# ── 待确认查询完整流程 ──


def _do_pending_query(self) -> None:
    """完整的待确认查询流程：打开 CSV → 解析 → PendingQueryDialog → 填充表格。"""
    if not self._mgr_ready:
        return
    if self._parsed_results:
        QMessageBox.warning(self, _("title_hint"), _("workspace_not_empty"))
        return
    path, __ = QFileDialog.getOpenFileName(self, _("dialog_import_pending"), "", _("file_filter_csv"))
    if not path:
        return
    parsed_list, failed_names = self._parse_pending_csv(path)
    if not parsed_list:
        QMessageBox.warning(self, _("title_hint"), _("csv_no_standards"))
        return
    msg = _("msg_csv_parse_result").format(count=len(parsed_list))
    if failed_names:
        msg += f"，{_('msg_csv_unrecognized').format(count=len(failed_names))}:\n" + "\n".join(failed_names[:5])
        if len(failed_names) > 5:
            msg += _("common.more_count").format(count=len(failed_names))
    msg += _("common.confirm_continue")
    reply = self._question_dlg(_("title_pending_query"), msg)
    if reply != QMessageBox.StandardButton.Yes:
        self.status_changed.emit(_("status_pending_cancelled"))
        return
    dlg = PendingQueryDialog(self._mgr, parsed_list, self)
    if dlg.exec() != BaseDialog.DialogCode.Accepted:
        self.status_changed.emit(_("status_pending_cancelled"))
        return
    results = dlg.get_results()
    self._mgr._classifier.classify(
        [r for _, r in results], parsed_list, self._mgr._download_list, self._mgr._expire_list, self._mgr._pending_list
    )
    self._mgr._queried_items = parsed_list
    self._clear_table()
    logger.debug("_do_pending_query: 修改前 id=%s", id(self._parsed_results))
    self._parsed_results.clear()
    self._parsed_results.extend(parsed_list)
    logger.debug("_do_pending_query: 修改后 id=%s len=%d", id(self._parsed_results), len(self._parsed_results))
    for i, p in enumerate(self._parsed_results):
        self._add_table_row(
            RowUpdate(
                seq=self.work_table.rowCount() + 1,
                parsed=p,
                work_status=_("table.work_status.queried"),
                total=len(self._parsed_results),
            )
        )
    total = len(self._parsed_results)
    found = sum(1 for p in self._parsed_results if p.found_name)
    self.status_changed.emit(_("status.pending_query_complete").format(found=found, total=total))
    self._show_query_summary()
    self._update_button_states()


# ──解析──


def _parse_pending_csv(self, path: str) -> tuple[list, list[str]]:
    """解析待确认 CSV 文件，跳过标题行。返回 (解析成功列表, 解析失败标准号列表)。"""
    parsed_list: list = []
    failed_names: list[str] = []
    with open(path, "r", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        rows = list(reader)
    if not rows:
        return parsed_list, failed_names
    for i, row in enumerate(rows):
        if i == 0:
            continue
        if not row or not row[0].strip():
            continue
        std_num = row[0].strip()
        try:
            parsed = self._mgr.parse_standard_number(std_num + ".pdf")
        except Exception as e:
            logger.warning("解析标准号失败: %s — %s", std_num, e)
            failed_names.append(std_num)
            continue
        if parsed:
            parsed.std_name = row[1].strip() if len(row) > 1 and row[1].strip() else parsed.std_name
            parsed_list.append(parsed)
        else:
            failed_names.append(std_num)
    return parsed_list, failed_names


# ── 查询汇总通知 ──


def _show_query_summary(self) -> None:
    """查询完成后的汇总通知（转发到 QueryUIHandler）。"""
    if hasattr(self, "_core"):
        self._core.query.show_query_summary()
