# 模块：项目/界面/页面/聚合搜索渲染
"""聚合搜索结果的控件渲染（Win B2，0.253.0；纯展示，零检索逻辑）。

从 ``aggregate_search.py`` 拆出（G-010 规模控制）：本模块只把 Core 的
``AggregateResult`` 填进已建好的表格/状态面板，不做任何分类、排序或网络调用；
「机器键 → 三语」仍委托 ``aggregate_search_semantics``。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtWidgets import QFrame, QLabel, QTableWidgetItem

from pilotstd.i18n import _ as tr

from . import aggregate_search_semantics as sem

# 合并结果表列索引（与对话框的列定义同源常量；渲染层不重复定义列语义）
COL_NUMBER, COL_NAME, COL_STATUS, COL_CONFIDENCE = range(4)
COL_SOURCES, COL_CAPABILITY, COL_RANK = range(4, 7)
# 站点明细表列索引
SITE_NAME, SITE_OK, SITE_COUNT, SITE_ELAPSED, SITE_KIND, SITE_ERROR = range(6)


def fill_result_table(table: Any, items: list[Any], capabilities: dict[str, Any]) -> None:
    """填充合并结果表：标准号/名称/状态/置信度/来源站/可下载能力/排序理由。"""
    table.setRowCount(0)
    table.setRowCount(len(items))
    for row, item in enumerate(items):
        number = str(getattr(item, "standard_number", "") or "")
        table.setItem(row, COL_NUMBER, QTableWidgetItem(number))
        table.setItem(
            row, COL_NAME, QTableWidgetItem(str(getattr(item, "standard_name", "") or ""))
        )
        table.setItem(row, COL_STATUS, QTableWidgetItem(sem.status_text(item)))
        table.setItem(row, COL_CONFIDENCE, QTableWidgetItem(sem.confidence_text(item)))
        sources = "、".join(str(site) for site in getattr(item, "sources", []) or [])
        table.setItem(row, COL_SOURCES, QTableWidgetItem(sources))
        table.setItem(
            row, COL_CAPABILITY, QTableWidgetItem(sem.capability_text(capabilities.get(number)))
        )
        rank = sem.rank_reason_text(str(getattr(item, "rank_reason", "") or ""))
        rank_item = QTableWidgetItem(rank)
        score = float(getattr(item, "rank_score", 0.0) or 0.0)
        # 排序分只进 tooltip（与 Web title 提示一致，不抢主视觉）
        if score:
            score_text = tr("aggregate_search.rank_reason.score").format(score=f"{score:.2f}")
            rank_item.setToolTip(f"{rank} {score_text}".strip())
        else:
            rank_item.setToolTip(rank)
        table.setItem(row, COL_RANK, rank_item)


def fill_site_table(site_table: Any, rows: list[dict[str, Any]]) -> None:
    """填充站点明细表：每站 ok/命中数/耗时/失败分类/脱敏错误。"""
    site_table.setRowCount(0)
    site_table.setRowCount(len(rows))
    for row, detail in enumerate(rows):
        ok = bool(detail.get("ok", False))
        site_table.setItem(row, SITE_NAME, QTableWidgetItem(str(detail.get("site", "") or "")))
        site_table.setItem(
            row,
            SITE_OK,
            QTableWidgetItem(
                tr("aggregate_search.site_ok") if ok else tr("aggregate_search.site_unavailable")
            ),
        )
        site_table.setItem(row, SITE_COUNT, QTableWidgetItem(str(int(detail.get("count", 0) or 0))))
        site_table.setItem(
            row,
            SITE_ELAPSED,
            QTableWidgetItem(
                tr("aggregate_search.site_elapsed").format(ms=int(detail.get("elapsed_ms", 0) or 0))
            ),
        )
        site_table.setItem(
            row,
            SITE_KIND,
            QTableWidgetItem(sem.error_kind_text(str(detail.get("error_kind", "") or ""))),
        )
        site_table.setItem(row, SITE_ERROR, QTableWidgetItem(str(detail.get("error", "") or "")))


def show_state(
    panel: QFrame,
    title_label: QLabel,
    hint_label: QLabel,
    detail_label: QLabel,
    table: Any,
    title: str,
    hint: str,
    detail: str,
) -> None:
    """显示/隐藏差异状态面板（空结果三态、禁用、装配失败共用；有内容时隐藏结果表）。"""
    visible = bool(title or hint or detail)
    panel.setVisible(visible)
    title_label.setVisible(bool(title))
    hint_label.setVisible(bool(hint))
    detail_label.setVisible(bool(detail))
    title_label.setText(title)
    hint_label.setText(hint)
    detail_label.setText(detail)
    table.setVisible(not visible)
