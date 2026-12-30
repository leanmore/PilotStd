# 模块：项目/界面/页面/聚合搜索页签
"""聚合搜索窗口的页签构建（2026-12-29，P3-02 信息架构调整）。

主标签只区分“外部查询结果 / 本地查询结果”；站点信息是外部查询的诊断信息，
作为“外部查询结果”主标签内的二级页签（结果列表 / 站点信息），不再与两类结果
同级。本模块只做 Qt 控件构建，检索/排序/归因仍由既有 Core 与渲染层负责。
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PyQt6.QtWidgets import QHeaderView, QTabWidget, QVBoxLayout, QWidget

from pilotstd.i18n import _ as tr

from ..widgets.base_table import BaseTable
from . import aggregate_search_render as render


def build_sites_tab(dialog: Any) -> QWidget:
    """构建外部查询的“站点信息”二级页签（每站状态/命中数/耗时/错误）。"""
    page = QWidget()
    layout = QVBoxLayout(page)
    dialog.site_table = BaseTable(0, 6)
    dialog.site_table.setObjectName("aggregateSiteTable")
    dialog.site_table.setAccessibleName(tr("aggregate_search.view_sites"))
    dialog.site_table.setHorizontalHeaderLabels(
        [
            tr("aggregate_search.column_site"),
            tr("aggregate_search.column_site_ok"),
            tr("aggregate_search.column_site_count"),
            tr("aggregate_search.column_site_elapsed"),
            tr("aggregate_search.column_site_error_kind"),
            tr("aggregate_search.column_site_error"),
        ]
    )
    header = dialog.site_table.horizontalHeader()
    if header is not None:
        header.setSectionResizeMode(render.SITE_ERROR, QHeaderView.ResizeMode.Stretch)
    layout.addWidget(dialog.site_table, 1)
    return page


def build_external_tab(dialog: Any, *, results_tab: Callable[[], QWidget]) -> QWidget:
    """构建“外部查询结果”主标签：内嵌结果列表/站点信息两个二级页签。"""
    page = QWidget()
    layout = QVBoxLayout(page)
    dialog.external_tabs = QTabWidget()
    dialog.external_tabs.setObjectName("aggregateExternalTabs")
    dialog.external_tabs.setAccessibleName(tr("aggregate_search.view_external"))
    dialog.external_tabs.addTab(results_tab(), tr("aggregate_search.view_results"))
    dialog.external_tabs.addTab(build_sites_tab(dialog), tr("aggregate_search.view_sites"))
    layout.addWidget(dialog.external_tabs, 1)
    return page


__all__ = ["build_external_tab", "build_sites_tab"]
