# tests/gui/test_aggregate_local_pdf_i18n_a11y.py
"""P2-03/P2-04/P2-05/P3-07/P3-08：本地命中真实窗口的 i18n/主题/DPI/键盘与 tooltip 证据。

- i18n×主题矩阵：真实 ``AggregateSearchDialog`` + 真实 SQLite（模块级播种 4 份合成 PDF，
  ``index_pdf`` 建真实 lineage/作业/文本索引）+ 真实 ``b_search``；外部聚合用
  ``FakeExternalService`` 仅隔离网络。覆盖空闲/命中/未命中/禁用/超时/通用错误。
- ``QT_SCALE_FACTOR=1.5/2`` 由外部按进程设置后重跑同一矩阵；本文件记录实测 DPR 与布局。
- 证据仅在 ``PILOTSTD_EVIDENCE_RAW_DIR`` 设置时写入 JSONL；片段只记长度，不落正文。
"""

from __future__ import annotations

import hashlib
import os
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QTableWidget  # noqa: E402

from pilotstd.archive_pdf.b_search import SearchTimeoutError  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.core.status import STATUS_EN_KEYS, normalize_status  # noqa: E402
from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.i18n import language  # noqa: E402
from pilotstd.ui import tokens_generated as T  # noqa: E402
from pilotstd.ui.pages import aggregate_local_pdf  # noqa: E402
from pilotstd.ui.pages.aggregate_local_pdf import LocalPdfHitsPanel  # noqa: E402
from pilotstd.ui.pages.aggregate_search import AggregateSearchDialog  # noqa: E402
from pilotstd.ui.theme_state import THEME_KEYS, set_theme  # noqa: E402
from tests.gui.helpers.aggregate_local_pdf_evidence import (  # noqa: E402
    LONG_FILE_NAME,
    LONG_NAMED_FILE_NAME,
    LONG_STD_NAME,
    QUERY,
    SIMPLIFIED_STATUS_RAWS,
    SYNTHETIC_ERROR,
    EvidenceConfig,
    FakeExternalService,
    dialog_snapshot,
    index_document,
    insert_file_index,
    make_pdf,
    ok_external_result,
    raw_key_hits,
    record_checks,
    scale_snapshot,
    tooltip_mismatches,
)

LOCALES = ("zh_CN", "en", "zh_TW")
THEMES = tuple(THEME_KEYS)

#: 模块级 DB 的 6 行命中（行序由 b_search 的稳定排序决定）：
#: 无元数据长文件名 → GB/T 1-2020 三页 → GB/T 12345（长名称/长文件名）→ GB/T 20000（即将实施）。
EXPECTED_TITLES = [
    LONG_FILE_NAME,
    "GB/T 1-2020",
    "GB/T 1-2020",
    "GB/T 1-2020",
    "GB/T 12345-2026",
    "GB/T 20000-2026",
]
EXPECTED_NAMES = ["", "测试标准", "测试标准", "测试标准", LONG_STD_NAME, "即将实施的标准"]
EXPECTED_FILES = [
    "",
    "GB_T_1-2020.pdf",
    "GB_T_1-2020.pdf",
    "GB_T_1-2020.pdf",
    LONG_NAMED_FILE_NAME,
    "GB_T_20000-2026.pdf",
]
EXPECTED_PAGE_NUMBERS = [1, 1, 2, 3, 1, 1]
EXPECTED_STATUS_KEYS = ["active", "active", "active", "active", "withdrawn", "upcoming"]
EXPECTED_COVERAGE = {
    "indexed": 4,
    "total": 4,
    "pages": 6,
    "completed": 4,
    "partial": 0,
    "skipped": 0,
    "failed": 0,
    "pending": 0,
    "processing": 0,
}


@pytest.fixture(autouse=True)
def _auto_handle_qt_dialogs():
    """覆盖 conftest 自动关窗器：矩阵需要真实对话框保持打开以断言状态与布局。"""
    yield


@pytest.fixture(scope="module")
def seeded_library(tmp_path_factory):
    """真实 DB + 4 份合成 PDF（共 6 页，4 个 COMPLETED 作业）；模块级只建一次。"""
    base = tmp_path_factory.mktemp("agg_local_i18n")
    library = base / "library"
    library.mkdir()
    db = Database(str(base / "i18n.db"))

    def _add(file_name: str, pages: int, **meta: Any) -> None:
        path = library / file_name
        make_pdf(path, pages)
        insert_file_index(db, path, **meta)
        index_document(db, path)

    _add("GB_T_1-2020.pdf", 3, logical_code="GB/T", number=1, year=2020, std_name="测试标准", status="现行")
    _add(
        LONG_NAMED_FILE_NAME,
        1,
        logical_code="GB/T",
        number=12345,
        year=2026,
        std_name=LONG_STD_NAME,
        status="废止",
    )
    _add(
        "GB_T_20000-2026.pdf",
        1,
        logical_code="GB/T",
        number=20000,
        year=2026,
        std_name="即将实施的标准",
        status="即将实施",
    )
    _add(LONG_FILE_NAME, 1, status="现行")
    yield {"db": db, "library": library}
    db.close()


# ── 通用辅助 ─────────────────────────────────────────────────────────


def _new_dialog(qtbot, seeded: dict[str, Any], *, cfg: EvidenceConfig | None = None):
    """构造并显示真实对话框；返回 (dialog, cfg, service)。"""
    cfg = cfg or EvidenceConfig(root=str(seeded["library"]))
    service = FakeExternalService(ok_external_result())
    dialog = AggregateSearchDialog(None, manager=SimpleNamespace(db=seeded["db"], cfg=cfg), service=service)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(30)
    return dialog, cfg, service


def _enter_query(qtbot, dialog, query: str) -> None:
    """真实入口：在搜索框输入并按 Enter。"""
    dialog.input.setFocus()
    dialog.input.setText(query)
    qtbot.keyClick(dialog.input, Qt.Key.Key_Return)


def _wait_hits(qtbot, dialog, rows: int = len(EXPECTED_TITLES), timeout: int = 15000) -> None:
    """等待本地命中 + 覆盖率 + 外部结果全部落定（线程均退出）。"""
    panel = dialog.local_panel

    def _done() -> bool:
        return (
            panel.table.rowCount() == rows
            and dialog.result_table.rowCount() == 1
            and panel.coverage_label.isVisible()
            and panel._worker is None
            and not panel._searching
            and dialog._worker is None
            and not dialog._searching
        )

    qtbot.waitUntil(_done, timeout=timeout)


def _wait_local_error(qtbot, dialog, *, marker: str | None = None, timeout: int = 15000) -> None:
    """等待本地错误态 + 外部结果；不依赖错误文案语言（便于定位 i18n 缺陷）。"""
    panel = dialog.local_panel

    def _done() -> bool:
        return (
            panel.btn_retry.isVisible()
            and (marker is None or marker in panel.status_label.text())
            and dialog.result_table.rowCount() == 1
            and panel._worker is None
            and not panel._searching
            and dialog._worker is None
            and not dialog._searching
        )

    qtbot.waitUntil(_done, timeout=timeout)


def _eq(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def _true(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)


def _col(table: dict[str, Any], col: int) -> list[str]:
    return [row[col]["text"] for row in table["rows"]]


def _snapshot_tooltip_problems(table: dict[str, Any], snippet_col: int = 4) -> list[str]:
    """快照层面的 tooltip 一致性检查（片段列只检查长度/是否一致，不读正文）。"""
    problems: list[str] = []
    for row_index, row in enumerate(table["rows"]):
        for col, cell in enumerate(row):
            if col == snippet_col:
                if cell["text_empty"]:
                    problems.append(f"r{row_index}c{col}:empty_snippet")
                elif not cell["tooltip_equals_text"]:
                    problems.append(f"r{row_index}c{col}:tooltip_len={cell['tooltip_len']},len={cell['len']}")
            elif cell["empty"]:
                if cell["tooltip"]:
                    problems.append(f"r{row_index}c{col}:empty_cell_has_tooltip")
            elif not cell["tooltip_equals_text"]:
                problems.append(f"r{row_index}c{col}:tooltip!=text")
    return problems


def _snippet_has_query(table: QTableWidget, row: int, query: str) -> None:
    item = table.item(row, 4)
    text = item.text() if item is not None else ""
    if not text or query not in text:
        raise AssertionError(f"snippet row {row}: len={len(text)} query_present={query in text}")


def _layout_snapshot(dialog: Any) -> dict[str, Any]:
    """布局/截断快照：关键控件几何、列宽、表头、字体与文本超出列宽的行数。"""
    dialog.ensurePolished()
    QApplication.processEvents()
    panel = dialog.local_panel
    table = panel.table

    def _rel(widget: Any) -> dict[str, Any]:
        pos = widget.mapTo(dialog, QPoint(0, 0))
        hint = widget.sizeHint()
        return {
            "x": pos.x(),
            "y": pos.y(),
            "width": widget.width(),
            "height": widget.height(),
            "right": pos.x() + widget.width(),
            "bottom": pos.y() + widget.height(),
            "size_hint": [hint.width(), hint.height()],
        }

    widgets = {
        "input": dialog.input,
        "btn_search": dialog.btn_search,
        "tabs": dialog.tabs,
        "btn_close": dialog.btn_close,
        "local_title": panel.title_label,
        "local_count": panel.count_label,
        "local_scope": panel.scope_label,
        "local_coverage": panel.coverage_label,
        "local_status": panel.status_label,
        "local_hint": panel.hint_label,
        "local_table": table,
        "btn_refresh": panel.btn_refresh,
        "btn_open": panel.btn_open,
    }
    columns: list[dict[str, Any]] = []
    for col in range(table.columnCount()):
        truncated = 0
        for row in range(table.rowCount()):
            item = table.item(row, col)
            text = item.text() if item is not None else ""
            if text and table.fontMetrics().horizontalAdvance(text) > table.columnWidth(col):
                truncated += 1
        header = table.horizontalHeaderItem(col)
        columns.append(
            {
                "column": col,
                "header": header.text() if header is not None else "",
                "width": table.columnWidth(col),
                "truncated_rows": truncated,
            }
        )
    font = table.font()
    return {
        "dialog": {
            "width": dialog.width(),
            "height": dialog.height(),
            "size_hint": [dialog.sizeHint().width(), dialog.sizeHint().height()],
        },
        "widgets": {name: _rel(widget) for name, widget in widgets.items() if widget.isVisible()},
        "table": {
            "viewport_width": table.viewport().width(),
            "column_widths": [col["width"] for col in columns],
            "columns": columns,
            "horizontal_scroll_max": table.horizontalScrollBar().maximum(),
            "vertical_scroll_max": table.verticalScrollBar().maximum(),
            "font_point_size": font.pointSizeF(),
            "font_pixel_size": font.pixelSize(),
            "row_count": table.rowCount(),
        },
    }


def _layout_problems(layout: dict[str, Any], width: int, height: int) -> list[str]:
    """可见关键控件必须落在对话框内（容忍 2px 边距/边框）。"""
    problems: list[str] = []
    for name, geo in layout["widgets"].items():
        if geo["width"] <= 0 or geo["height"] <= 0:
            problems.append(f"{name}:non_positive_size")
        if geo["x"] < -2 or geo["y"] < -2 or geo["right"] > width + 2 or geo["bottom"] > height + 2:
            problems.append(f"{name}:outside_dialog({geo['x']},{geo['y']},{geo['right']},{geo['bottom']})")
    table = layout["table"]
    if table["viewport_width"] <= 0 or table["row_count"] != len(EXPECTED_TITLES):
        problems.append(f"table:viewport={table['viewport_width']},rows={table['row_count']}")
    if any(width_value <= 0 for width_value in table["column_widths"]):
        problems.append(f"table:zero_column_widths={table['column_widths']}")
    return problems


# ── P2-03：i18n × 主题 × DPI 矩阵 ────────────────────────────────────


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("locale", LOCALES)
def test_i18n_theme_matrix(qtbot, seeded_library, monkeypatch, locale, theme) -> None:
    """真实对话框三语 × 四主题：空闲/命中/空/禁用/超时/错误全状态文案、tooltip、布局。"""
    set_theme(theme)
    with language(locale):
        dialog, cfg, service = _new_dialog(qtbot, seeded_library)
        panel = dialog.local_panel
        raw_issues: list[dict[str, str]] = []

        # 空闲态：切到本地页签，使本地面板控件真正可见。
        dialog.tabs.setCurrentIndex(1)
        qtbot.wait(30)
        idle = dialog_snapshot(dialog)
        idle_layout = _layout_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)

        # 命中态（真实 b_search：6 行，含 3 页 PDF / 长名称 / 长文件名 / 无元数据回退）。
        _enter_query(qtbot, dialog, QUERY)
        _wait_hits(qtbot, dialog)
        hits = dialog_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)
        layout = _layout_snapshot(dialog)
        scale = scale_snapshot(dialog)
        style = {
            "local_table_qss_sha1": hashlib.sha1(panel.table.styleSheet().encode("utf-8")).hexdigest(),
            "btn_search_qss_sha1": hashlib.sha1(dialog.btn_search.styleSheet().encode("utf-8")).hexdigest(),
            "btn_open_qss_sha1": hashlib.sha1(panel.btn_open.styleSheet().encode("utf-8")).hexdigest(),
        }

        # 空结果（本地未命中；外部仍返回 1 条，不互阻）。
        _enter_query(qtbot, dialog, "zzzz-no-such-keyword-zzzz")
        _wait_hits(qtbot, dialog, rows=0)
        empty = dialog_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)

        # 配置禁用：本地 0 命中且不启动 worker；外部结果继续。
        cfg.enabled = False
        _enter_query(qtbot, dialog, QUERY)

        def _disabled_done() -> bool:
            return (
                panel.status_label.text() == tr("aggregate_search.local.disabled")
                and dialog.result_table.rowCount() == 1
                and panel._worker is None
                and dialog._worker is None
                and not dialog._searching
            )

        qtbot.waitUntil(_disabled_done, timeout=15000)
        disabled = dialog_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)

        # 超时：真实 SearchTimeoutError；worker 内文案须继承当前语言（P2-03 修复回归）。
        cfg.enabled = True

        def _timeout(*_args, **_kwargs):
            raise SearchTimeoutError("timeout")

        monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _timeout)
        _enter_query(qtbot, dialog, QUERY)
        _wait_local_error(qtbot, dialog)
        timeout = dialog_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)

        # 通用错误：RuntimeError → 本地错误态 + 重试；外部不受影响。
        def _boom(*_args, **_kwargs):
            raise RuntimeError(SYNTHETIC_ERROR)

        monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _boom)
        _enter_query(qtbot, dialog, QUERY)
        _wait_local_error(qtbot, dialog, marker=SYNTHETIC_ERROR)
        error = dialog_snapshot(dialog)
        raw_issues += raw_key_hits(dialog)
        qtbot.wait(20)

        expected_timeout_text = tr("aggregate_search.local.search_failed_detail").format(
            error=tr("aggregate_search.local.timeout")
        )
        expected_error_text = tr("aggregate_search.local.search_failed_detail").format(error=SYNTHETIC_ERROR)
        expected_coverage = tr("aggregate_search.local.coverage_summary").format(**EXPECTED_COVERAGE)
        expected_summary = tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20)
        expected_headers = [
            tr("aggregate_search.local.column_title"),
            tr("aggregate_search.local.column_name"),
            tr("aggregate_search.local.column_status"),
            tr("aggregate_search.local.column_page"),
            tr("aggregate_search.local.column_snippet"),
            tr("aggregate_search.local.column_file"),
        ]
        expected_pages = [tr("aggregate_search.local.page").format(n=n) for n in EXPECTED_PAGE_NUMBERS]
        expected_pages_123 = {tr("aggregate_search.local.page").format(n=n) for n in (1, 2, 3)}
        expected_statuses = [tr(f"aggregate_search.status.{key}") for key in EXPECTED_STATUS_KEYS]
        expected_active = tr("aggregate_search.status.active")
        table = hits["local"]["table"]

        def _check_status_not_simplified() -> None:
            if locale == "en":
                bad = [cell for cell in expected_statuses if cell in SIMPLIFIED_STATUS_RAWS]
                bad += [cell for cell in _col(table, 2) if cell in SIMPLIFIED_STATUS_RAWS]
            elif locale == "zh_TW":
                zh_cn_only = {"现行", "即将实施", "已废止", "作废", "过期", "待确认"}
                bad = [cell for cell in _col(table, 2) if cell in zh_cn_only]
            else:
                bad = []
            if bad:
                raise AssertionError(f"status cells still contain simplified/raw values: {bad}")

        def _check_tooltips() -> None:
            problems = _snapshot_tooltip_problems(table)
            if problems:
                raise AssertionError(f"tooltip problems: {problems[:8]}")
            _eq(table["rows"][0][0]["text"], LONG_FILE_NAME, "no-metadata title fallback")
            _eq(table["rows"][0][0]["tooltip"], LONG_FILE_NAME, "no-metadata title tooltip")
            _eq(table["rows"][0][1]["empty"], True, "no-metadata name column empty")
            _eq(table["rows"][0][5]["empty"], True, "no-metadata file column deduped")
            _eq(table["rows"][4][1]["text"], LONG_STD_NAME, "long name full value")
            _eq(table["rows"][4][1]["tooltip"], LONG_STD_NAME, "long name full tooltip")
            _eq(table["rows"][4][5]["text"], LONG_NAMED_FILE_NAME, "long file full value")
            _eq(table["rows"][4][5]["tooltip"], LONG_NAMED_FILE_NAME, "long file full tooltip")
            _eq(table["rows"][4][2]["tooltip"], expected_statuses[4], "status tooltip")
            _eq(table["rows"][4][3]["tooltip"], expected_pages[4], "page tooltip")
            if any(row[4]["len"] <= 0 for row in table["rows"]):
                raise AssertionError("snippet column unexpectedly empty")

        def _check_layout() -> None:
            problems = _layout_problems(layout, dialog.width(), dialog.height())
            if problems:
                raise AssertionError(f"layout problems: {problems[:8]}")
            by_col = {col["column"]: col for col in layout["table"]["columns"]}
            if by_col[0]["truncated_rows"] < 1 or by_col[1]["truncated_rows"] < 1 or by_col[5]["truncated_rows"] < 1:
                raise AssertionError(
                    "expected long title/name/file to exceed column width for truncation evidence: "
                    f"{ {k: by_col[k]['truncated_rows'] for k in (0, 1, 5)} }"
                )

        def _check_dpi() -> None:
            env_scale = os.environ.get("QT_SCALE_FACTOR", "").strip()
            if env_scale:
                _true(
                    scale["device_pixel_ratio"] >= float(env_scale) - 1e-6,
                    f"devicePixelRatio {scale['device_pixel_ratio']} < QT_SCALE_FACTOR {env_scale}",
                )
            _true(scale["device_pixel_ratio"] >= 1.0, "devicePixelRatio < 1.0")

        def _check_theme() -> None:
            _eq(hits["theme"]["dialog"], theme, "dialog theme")
            _eq(hits["theme"]["local_table"], theme, "local table theme")
            _eq(hits["theme"]["result_table"], theme, "result table theme")
            _eq(hits["theme"]["site_table"], theme, "site table theme")
            _eq(hits["theme"]["btn_search"], theme, "search button theme")
            _eq(hits["theme"]["local_buttons"]["open"], theme, "open button theme")
            _true(T.color(theme, "surface") in panel.table.styleSheet(), "local table QSS lacks theme surface token")
            _true(
                T.color(theme, "primaryFill") in dialog.btn_search.styleSheet(),
                "search button QSS lacks theme primaryFill token",
            )
            _true(
                T.color(theme, "surface") in panel.btn_open.styleSheet(),
                "open button QSS lacks theme surface token",
            )

        def _check_raw_keys() -> None:
            if raw_issues:
                raise AssertionError(f"raw i18n keys visible: {raw_issues[:8]}")

        checks = [
            (
                "两主标签为外部/本地查询结果，外部结果内为结果列表/站点信息二级页签",
                lambda: (
                    _eq(
                        idle["tabs"]["main"],
                        [tr("aggregate_search.view_external"), tr("aggregate_search.view_local")],
                        "main tabs",
                    ),
                    _eq(
                        idle["tabs"]["external_sub"],
                        [tr("aggregate_search.view_results"), tr("aggregate_search.view_sites")],
                        "external sub tabs",
                    ),
                    _eq(idle["tabs"]["main_count"], 2, "main tab count"),
                    _eq(idle["tabs"]["external_sub_count"], 2, "external sub tab count"),
                ),
            ),
            (
                "窗口标题/搜索占位/搜索/取消/关闭/本地按钮文案已本地化",
                lambda: (
                    _eq(idle["window_title"], tr("aggregate_search.title"), "window title"),
                    _eq(idle["search"]["placeholder"], tr("aggregate_search.placeholder"), "input placeholder"),
                    _eq(idle["search"]["btn_search"]["text"], tr("aggregate_search.search"), "search button"),
                    _eq(idle["search"]["btn_cancel"]["text"], tr("aggregate_search.cancel"), "cancel button"),
                    _eq(idle["footer"]["btn_close"]["text"], tr("btn_close"), "close button"),
                    _eq(idle["local"]["buttons"]["retry"]["text"], tr("aggregate_search.local.retry"), "retry text"),
                    _eq(idle["local"]["buttons"]["refresh"]["text"], tr("aggregate_search.local.refresh"), "refresh"),
                    _eq(idle["local"]["buttons"]["open"]["text"], tr("aggregate_search.local.open"), "open text"),
                    _eq(
                        idle["local"]["buttons"]["cancel_local"]["text"],
                        tr("aggregate_search.local.cancel"),
                        "cancel local text",
                    ),
                ),
            ),
            (
                "本地标题/覆盖范围提示/打开按钮 tooltip 已本地化",
                lambda: (
                    _eq(hits["local"]["title"]["text"], tr("aggregate_search.local.title"), "local title"),
                    _eq(hits["local"]["scope_hint"]["text"], tr("aggregate_search.local.scope_hint"), "scope hint"),
                    _eq(
                        hits["local"]["buttons"]["open"]["tooltip"],
                        tr("aggregate_search.local.open_tooltip"),
                        "open tooltip",
                    ),
                ),
            ),
            (
                "可访问名称/描述已本地化（输入框、本地表、结果表、站点表、外部二级页签）",
                lambda: (
                    _eq(hits["accessible"]["input_name"], tr("aggregate_search.title"), "input accessible name"),
                    _eq(
                        hits["accessible"]["input_description"],
                        tr("aggregate_search.placeholder"),
                        "input accessible description",
                    ),
                    _eq(
                        hits["accessible"]["local_table"],
                        tr("aggregate_search.local.title"),
                        "local table accessible name",
                    ),
                    _eq(
                        hits["accessible"]["result_table"],
                        tr("aggregate_search.view_results"),
                        "result table accessible name",
                    ),
                    _eq(
                        hits["accessible"]["site_table"],
                        tr("aggregate_search.view_sites"),
                        "site table accessible name",
                    ),
                    _eq(
                        hits["accessible"]["external_tabs"],
                        tr("aggregate_search.view_external"),
                        "external tabs accessible name",
                    ),
                ),
            ),
            (
                "空闲态：本地提示已本地化、打开禁用、重试隐藏、无命中且无覆盖率",
                lambda: (
                    _eq(idle["local"]["status"]["text"], tr("aggregate_search.local.idle"), "idle status"),
                    _eq(idle["local"]["buttons"]["open"]["enabled"], False, "idle open disabled"),
                    _eq(idle["local"]["buttons"]["retry"]["visible"], False, "idle retry hidden"),
                    _eq(idle["local"]["table"]["row_count"], 0, "idle rows"),
                    _eq(idle["local"]["coverage"]["visible"], False, "idle coverage hidden"),
                    _eq(idle["local"]["count"]["text"], "", "idle count empty"),
                    _eq(idle["local"]["scope_hint"]["visible"], True, "scope hint visible"),
                ),
            ),
            (
                "命中态：六列表头/计数/提示/打开按钮已本地化且行数为 6",
                lambda: (
                    _eq(hits["local"]["table"]["columns"], expected_headers, "local headers"),
                    _eq(hits["local"]["table"]["row_count"], len(EXPECTED_TITLES), "hit rows"),
                    _eq(hits["local"]["count"]["text"], tr("aggregate_search.local.count").format(n=6), "count"),
                    _eq(hits["local"]["hint"]["text"], tr("aggregate_search.local.hint"), "hit hint"),
                    _eq(hits["local"]["buttons"]["open"]["visible"], True, "open visible"),
                    _eq(hits["local"]["buttons"]["open"]["enabled"], True, "open enabled"),
                    _eq(hits["local"]["buttons"]["refresh"]["enabled"], True, "refresh enabled"),
                    _eq(hits["local"]["buttons"]["retry"]["visible"], False, "retry hidden"),
                ),
            ),
            (
                "命中态：标题/名称/文件名回退、长值与列去重符合预期",
                lambda: (
                    _eq(_col(table, 0), EXPECTED_TITLES, "titles"),
                    _eq(_col(table, 1), EXPECTED_NAMES, "names"),
                    _eq(_col(table, 5), EXPECTED_FILES, "files"),
                ),
            ),
            (
                "命中态：页码列为三语页码（1/2/3 不同页）",
                lambda: (
                    _eq(_col(table, 3), expected_pages, "page texts"),
                    _true(
                        expected_pages_123.issubset(set(_col(table, 3))),
                        "pages 1/2/3 not all present",
                    ),
                ),
            ),
            (
                "命中态：状态列按 STATUS_EN_KEYS 本地化，en/zh_TW 不出现简体原文",
                lambda: (
                    _eq(_col(table, 2), expected_statuses, "status texts"),
                    _check_status_not_simplified(),
                ),
            ),
            (
                "命中态：所有非空单元格 tooltip 为完整值（含状态/页码/片段），空单元格无 tooltip",
                _check_tooltips,
            ),
            (
                "命中态：覆盖率标签已本地化且计数与真实 DB 一致（4/4 份、6 页、4 完成）",
                lambda: (
                    _eq(hits["local"]["coverage"]["visible"], True, "coverage visible"),
                    _eq(hits["local"]["coverage"]["text"], expected_coverage, "coverage text"),
                ),
            ),
            (
                "命中态：外部结果/站点明细正常，摘要已本地化，不阻断本地",
                lambda: (
                    _eq(hits["external"]["result_table"]["row_count"], 1, "external result rows"),
                    _eq(hits["external"]["site_table"]["row_count"], 1, "external site rows"),
                    _eq(_col(hits["external"]["result_table"], 2), [expected_active], "external status localized"),
                    _eq(hits["external"]["status"]["text"], expected_summary, "external summary"),
                    _eq(hits["external"]["state"]["visible"], False, "external state panel hidden"),
                    _eq(hits["external"]["partial_warning"]["visible"], False, "partial warning hidden"),
                ),
            ),
            (
                "空结果态：本地未命中文案/计数/0 行/打开禁用，覆盖率仍显示，外部不受影响",
                lambda: (
                    _eq(empty["local"]["status"]["text"], tr("aggregate_search.local.empty"), "empty status"),
                    _eq(empty["local"]["table"]["row_count"], 0, "empty rows"),
                    _eq(
                        empty["local"]["count"]["text"],
                        tr("aggregate_search.local.count").format(n=0),
                        "empty count",
                    ),
                    _eq(empty["local"]["buttons"]["open"]["enabled"], False, "empty open disabled"),
                    _eq(empty["local"]["buttons"]["retry"]["visible"], False, "empty retry hidden"),
                    _eq(empty["local"]["coverage"]["visible"], True, "empty coverage visible"),
                    _eq(empty["local"]["coverage"]["text"], expected_coverage, "empty coverage text"),
                    _eq(empty["local"]["hint"]["text"], "", "empty hint cleared"),
                    _eq(empty["external"]["result_table"]["row_count"], 1, "empty external rows"),
                    _eq(empty["external"]["status"]["text"], expected_summary, "empty external summary"),
                ),
            ),
            (
                "禁用态：本地禁用文案/0 命中/打开禁用/重试隐藏/覆盖率隐藏；外部结果不被阻断",
                lambda: (
                    _eq(
                        disabled["local"]["status"]["text"],
                        tr("aggregate_search.local.disabled"),
                        "disabled status",
                    ),
                    _eq(disabled["local"]["table"]["row_count"], 0, "disabled rows"),
                    _eq(disabled["local"]["count"]["text"], "", "disabled count empty"),
                    _eq(disabled["local"]["buttons"]["open"]["enabled"], False, "disabled open disabled"),
                    _eq(disabled["local"]["buttons"]["retry"]["visible"], False, "disabled retry hidden"),
                    _eq(disabled["local"]["coverage"]["visible"], False, "disabled coverage hidden"),
                    _eq(disabled["local"]["worker_active"], False, "disabled no local worker"),
                    _eq(disabled["external"]["result_table"]["row_count"], 1, "disabled external rows"),
                    _eq(disabled["external"]["status"]["text"], expected_summary, "disabled external summary"),
                    _eq(disabled["search"]["btn_search"]["enabled"], True, "search button re-enabled"),
                ),
            ),
            (
                "超时态：重试可见可用、表清空、打开禁用、外部不受影响",
                lambda: (
                    _eq(timeout["local"]["buttons"]["retry"]["visible"], True, "timeout retry visible"),
                    _eq(timeout["local"]["buttons"]["retry"]["enabled"], True, "timeout retry enabled"),
                    _eq(timeout["local"]["table"]["row_count"], 0, "timeout rows"),
                    _eq(timeout["local"]["buttons"]["open"]["enabled"], False, "timeout open disabled"),
                    _eq(timeout["local"]["coverage"]["visible"], False, "timeout coverage hidden"),
                    _eq(timeout["external"]["result_table"]["row_count"], 1, "timeout external rows"),
                    _eq(timeout["external"]["status"]["text"], expected_summary, "timeout external summary"),
                ),
            ),
            (
                "超时态：状态文案与当前语言一致（worker 超时详情不得回落 zh_CN）",
                lambda: (
                    _eq(timeout["local"]["status"]["text"], expected_timeout_text, "timeout status"),
                    _true(
                        locale == "zh_CN" or "本地正文检索超时" not in timeout["local"]["status"]["text"],
                        "timeout status contains simplified zh_CN detail",
                    ),
                ),
            ),
            (
                "通用错误态：错误文案/重试可见可用/表清空/外部不受影响",
                lambda: (
                    _eq(error["local"]["status"]["text"], expected_error_text, "error status"),
                    _eq(error["local"]["buttons"]["retry"]["visible"], True, "error retry visible"),
                    _eq(error["local"]["buttons"]["retry"]["enabled"], True, "error retry enabled"),
                    _eq(error["local"]["table"]["row_count"], 0, "error rows"),
                    _eq(error["local"]["buttons"]["open"]["enabled"], False, "error open disabled"),
                    _eq(error["local"]["coverage"]["visible"], False, "error coverage hidden"),
                    _eq(error["external"]["result_table"]["row_count"], 1, "error external rows"),
                    _eq(error["external"]["status"]["text"], expected_summary, "error external summary"),
                ),
            ),
            ("所有可见文本/tooltip/可访问名不含 i18n 原始 key", _check_raw_keys),
            (
                "四主题已套用到对话框/表格/按钮（theme_name + 令牌 QSS；不评估视觉对比度）",
                _check_theme,
            ),
            (
                "布局：关键控件在 900x620 对话框内、列宽非零、长文本确实超出列宽（tooltip 兜底）",
                _check_layout,
            ),
            (
                "DPI：devicePixelRatio 实测并 >= QT_SCALE_FACTOR（如设置）",
                _check_dpi,
            ),
        ]

        base = {
            "combo_id": f"{locale}|{theme}|scale={os.environ.get('QT_SCALE_FACTOR', '1')}",
            "locale": locale,
            "theme": theme,
            "query": QUERY,
            "scale": scale,
            "style_fingerprints": style,
            "layout": layout,
            "idle_layout": idle_layout,
            "states": {
                "idle": idle,
                "hits": hits,
                "empty": empty,
                "disabled": disabled,
                "timeout": timeout,
                "error": error,
            },
            "raw_key_hits": raw_issues,
            "snippet_policy": "snippet texts are recorded as length only; full text is never stored in evidence",
        }
        record_checks("i18n-matrix", base, checks)


# ── P2-04：状态映射（真实 statuses，三语）────────────────────────────


STATUS_INPUTS: list[tuple[str, str | None]] = [
    ("现行", "active"),
    ("即将实施", "upcoming"),
    ("废止", "withdrawn"),
    ("已废止", "withdrawn"),
    ("未生效", "upcoming"),
    ("被代替", "superseded"),
    ("作废", "voided"),
    ("过期", "expired"),
    ("待确认", "pending"),
    ("未知", "unknown"),
    ("", "unknown"),
    ("自定义状态", None),
    ("active", "active"),
    ("upcoming", "upcoming"),
    ("withdrawn", "withdrawn"),
    ("superseded", "superseded"),
    ("voided", "voided"),
    ("expired", "expired"),
    ("pending", "pending"),
    ("unknown", "unknown"),
]


@pytest.mark.parametrize("locale", LOCALES)
def test_p2_04_status_column_mapping(qtbot, locale) -> None:
    """raw_status_text 与本地状态列：20 个真实/历史/英文/未知输入 × zh_CN/en/zh_TW。"""
    hits = [
        {"lineage_id": f"lin-{index}", "status": raw, "file_name": f"{index}.pdf"}
        for index, (raw, _key) in enumerate(STATUS_INPUTS)
    ]
    panel = LocalPdfHitsPanel(None, search_fn=lambda _query: hits, open_fn=lambda _lineage: True)
    qtbot.addWidget(panel)
    panel.show()
    mappings: list[dict[str, Any]] = []
    with language(locale):
        from pilotstd.ui.pages.aggregate_search_semantics import raw_status_text

        panel.start("x")
        qtbot.waitUntil(lambda: panel.table.rowCount() == len(hits), timeout=5000)
        for index, (raw, key) in enumerate(STATUS_INPUTS):
            expected = tr(f"aggregate_search.status.{key}") if key else raw
            if raw == "":
                expected = tr("aggregate_search.status.unknown")
            cell = panel.table.item(index, 2).text()
            pure = raw_status_text(raw)
            mappings.append(
                {
                    "input": raw,
                    "normalized": normalize_status(raw),
                    "status_en_key": key,
                    "expected": expected,
                    "ui_cell": cell,
                    "raw_status_text": pure,
                    "passed": cell == expected and pure == expected,
                }
            )
    panel.stop()
    panel.close()

    def _all_cells() -> None:
        bad = [item for item in mappings if not item["passed"]]
        if bad:
            raise AssertionError(
                "status mapping mismatches (input/expected/cell): "
                + "; ".join(f"{item['input']!r}->{item['ui_cell']!r} expected {item['expected']!r}" for item in bad[:6])
            )

    def _no_simplified_in_en() -> None:
        if locale != "en":
            return
        bad = [
            item
            for item in mappings
            if item["ui_cell"] in SIMPLIFIED_STATUS_RAWS and item["input"] not in ("", "自定义状态")
        ]
        if bad:
            raise AssertionError(f"en status cells contain simplified raw values: {[item['ui_cell'] for item in bad]}")

    def _english_keys_mapped() -> None:
        by_input = {item["input"]: item for item in mappings}
        for key in sorted(set(STATUS_EN_KEYS.values())):
            if key in by_input and by_input[key]["ui_cell"] != by_input[key]["expected"]:
                raise AssertionError(f"english input {key!r} not mapped: {by_input[key]['ui_cell']!r}")

    checks = [
        ("raw_status_text 与真实本地状态列对全部输入均符合三语词典", _all_cells),
        ("en 下状态列不出现简体原文（仅数据输入为空/未知时回显原值）", _no_simplified_in_en),
        ("英文状态键输入幂等映射回同一状态文案", _english_keys_mapped),
    ]
    record_checks(
        "p2-04-status-localization",
        {
            "locale": locale,
            "panel": "LocalPdfHitsPanel (real Qt widget, search_fn-injected hits; UI rendering path is real)",
            "inputs": len(STATUS_INPUTS),
            "mappings": mappings,
            "status_en_keys": dict(STATUS_EN_KEYS),
        },
        checks,
        id_key="id",
    )


# ── P3-08：tooltip 覆盖（真实 DB 命中 + 长名称/文件名）────────────────


def test_p3_08_tooltips(qtbot, seeded_library) -> None:
    """本地表所有非空单元格 tooltip=完整值；长名称/文件名/标题在列宽不足时仍完整可读。"""
    with language("zh_CN"):
        dialog, _cfg, _service = _new_dialog(qtbot, seeded_library)
        dialog.tabs.setCurrentIndex(1)
        _enter_query(qtbot, dialog, QUERY)
        _wait_hits(qtbot, dialog)
        table = dialog.local_panel.table
        headers = [table.horizontalHeaderItem(col).text() for col in range(table.columnCount())]
        columns_out: list[dict[str, Any]] = []
        for col in range(table.columnCount()):
            non_empty = 0
            empty = 0
            with_tooltip = 0
            mismatch = 0
            non_empty_without_tooltip = 0
            truncated = 0
            for row in range(table.rowCount()):
                item = table.item(row, col)
                text = item.text() if item is not None else ""
                tip = item.toolTip() if item is not None else ""
                if text:
                    non_empty += 1
                    if tip == text and tip:
                        with_tooltip += 1
                    else:
                        mismatch += 1
                    if not tip:
                        non_empty_without_tooltip += 1
                    if table.fontMetrics().horizontalAdvance(text) > table.columnWidth(col):
                        truncated += 1
                else:
                    empty += 1
            columns_out.append(
                {
                    "column": col,
                    "header": headers[col],
                    "non_empty_cells": non_empty,
                    "empty_cells": empty,
                    "non_empty_with_full_tooltip": with_tooltip,
                    "non_empty_without_tooltip": non_empty_without_tooltip,
                    "tooltip_mismatch": mismatch,
                    "truncated_cells": truncated,
                    "snippet_text_recorded": False,
                }
            )
        rows_out: list[dict[str, Any]] = []
        for row in range(table.rowCount()):
            cells: list[dict[str, Any]] = []
            for col in range(table.columnCount()):
                item = table.item(row, col)
                text = item.text() if item is not None else ""
                tip = item.toolTip() if item is not None else ""
                exceeds = bool(text) and table.fontMetrics().horizontalAdvance(text) > table.columnWidth(col)
                cell: dict[str, Any] = {
                    "column": col,
                    "header": headers[col],
                    "text_len": len(text),
                    "tooltip_len": len(tip),
                    "tooltip_equals_text": tip == text,
                    "non_empty": bool(text),
                    "exceeds_column_width": exceeds,
                }
                if col != 4:
                    cell["text"] = text
                    cell["tooltip"] = tip
                else:
                    cell["snippet_text_recorded"] = False
                cells.append(cell)
            rows_out.append({"row": row, "cells": cells})

        title_long = table.item(0, 0)
        name_long = table.item(4, 1)
        file_long = table.item(4, 5)
        problems = tooltip_mismatches(table, snippet_cols=(4,))

        def _all_non_empty_have_full_tooltip() -> None:
            if problems:
                raise AssertionError(f"tooltip problems: {problems[:8]}")
            bad_cols = [col for col in columns_out if col["non_empty_without_tooltip"] or col["tooltip_mismatch"]]
            if bad_cols:
                raise AssertionError(f"columns with tooltip gaps: {[(c['column'], c['header']) for c in bad_cols]}")
            empty_bad = [
                row["row"]
                for row in rows_out
                for cell in row["cells"]
                if not cell["non_empty"] and cell["tooltip_len"]
            ]
            if empty_bad:
                raise AssertionError(f"empty cells with tooltip: rows {empty_bad}")

        def _long_values_full() -> None:
            _eq(title_long.text(), LONG_FILE_NAME, "long title text")
            _eq(title_long.toolTip(), LONG_FILE_NAME, "long title tooltip")
            _eq(name_long.text(), LONG_STD_NAME, "long name text")
            _eq(name_long.toolTip(), LONG_STD_NAME, "long name tooltip")
            _eq(file_long.text(), LONG_NAMED_FILE_NAME, "long file text")
            _eq(file_long.toolTip(), LONG_NAMED_FILE_NAME, "long file tooltip")
            _true(
                table.fontMetrics().horizontalAdvance(name_long.text()) > table.columnWidth(1),
                "long name is not wider than its column (no truncation scenario)",
            )
            _true(
                table.fontMetrics().horizontalAdvance(file_long.text()) > table.columnWidth(5),
                "long file is not wider than its column (no truncation scenario)",
            )
            _true(
                table.fontMetrics().horizontalAdvance(title_long.text()) > table.columnWidth(0),
                "long title is not wider than its column (no truncation scenario)",
            )

        def _status_page_snippet_tooltips() -> None:
            for row in range(table.rowCount()):
                for col in (2, 3, 4):
                    item = table.item(row, col)
                    if item is not None and item.text() and item.toolTip() != item.text():
                        raise AssertionError(f"r{row}c{col} missing full tooltip (len={len(item.text())})")

        record_checks(
            "p3-08-tooltips",
            {
                "entry": "AggregateSearchDialog -> LocalPdfHitsPanel (real DB + index_pdf + b_search, 6 rows)",
                "columns": columns_out,
                "rows": rows_out,
                "long_samples": {
                    "title": {"row": 0, "column": 0, "length": len(LONG_FILE_NAME)},
                    "name": {"row": 4, "column": 1, "length": len(LONG_STD_NAME)},
                    "file": {"row": 4, "column": 5, "length": len(LONG_NAMED_FILE_NAME)},
                },
                "snippet_policy": "snippet column 4 text is never stored; only lengths/tooltip equality",
            },
            [
                ("所有非空单元格 tooltip 等于完整值；空单元格无 tooltip", _all_non_empty_have_full_tooltip),
                ("长标题/名称/文件名：文本与 tooltip 均为完整值，且确实超出列宽", _long_values_full),
                ("状态/页码/片段列 tooltip 完整（片段只校验长度一致性）", _status_page_snippet_tooltips),
            ],
        )
        dialog.close()


# ── 键盘/焦点/双击：真实窗口可操作性（屏幕阅读器未测试，见 README）────────


def _focus_sequence(qtbot, dialog, start: Any, steps: int = 50) -> list[Any]:
    """从 ``start`` 起真实发送 Tab，返回焦点控件序列（不 dedupe）。"""
    dialog.activateWindow()
    start.setFocus()
    qtbot.wait(30)
    widgets: list[Any] = []
    for _ in range(steps):
        current = QApplication.focusWidget()
        if current is None:
            break
        widgets.append(current)
        QTest.keyClick(current, Qt.Key.Key_Tab)
        qtbot.wait(8)
    return widgets


def _focus_roles(seq: list[Any], dialog: Any) -> list[str]:
    """把焦点控件序列映射为角色名（未知控件用类名:objectName）。"""
    panel = dialog.local_panel
    mapping = {
        id(dialog.input): "input",
        id(dialog.btn_search): "search_button",
        id(dialog.btn_cancel): "cancel_button",
        id(dialog.result_table): "result_table",
        id(dialog.site_table): "site_table",
        id(dialog.tabs.tabBar()): "main_tabbar",
        id(dialog.external_tabs.tabBar()): "external_sub_tabbar",
        id(panel.table): "local_table",
        id(panel.btn_retry): "retry_button",
        id(panel.btn_cancel_local): "cancel_local_button",
        id(panel.btn_refresh): "refresh_button",
        id(panel.btn_open): "open_button",
        id(dialog.btn_close): "close_button",
    }
    roles: list[str] = []
    for widget in seq:
        role = mapping.get(id(widget))
        roles.append(role if role is not None else f"{type(widget).__name__}:{widget.objectName()}")
    return roles


def _first_index(roles: list[str], role: str) -> int:
    return roles.index(role) if role in roles else -1


def _require_order(roles: list[str], ordered: list[str], label: str) -> None:
    indexes = [_first_index(roles, role) for role in ordered]
    if any(index < 0 for index in indexes):
        missing = [role for role, index in zip(ordered, indexes) if index < 0]
        raise AssertionError(f"{label}: missing roles {missing}; sequence={roles[:24]}")
    if indexes != sorted(indexes):
        raise AssertionError(f"{label}: roles not in expected Tab order {ordered}; sequence={roles[:24]}")


def test_a11y_tab_order_reaches_input_buttons_tables(qtbot, seeded_library, monkeypatch) -> None:
    """Tab 焦点可依次到达输入/搜索按钮/页签/结果表/本地表/打开/刷新/重试/关闭。"""
    monkeypatch.setenv("STANDARD_ROOT", str(seeded_library["library"]))
    dialog, _cfg, _service = _new_dialog(qtbot, seeded_library)
    panel = dialog.local_panel
    dialog.tabs.setCurrentIndex(1)
    _enter_query(qtbot, dialog, QUERY)
    _wait_hits(qtbot, dialog)

    # 外部页签（结果表已有 1 行，验证 Tab 能离开表到关闭按钮）。
    dialog.tabs.setCurrentIndex(0)
    dialog.external_tabs.setCurrentIndex(0)
    qtbot.wait(30)
    roles_external = _focus_roles(_focus_sequence(qtbot, dialog, dialog.input), dialog)

    # 本地页签（6 行 × 6 列；BaseTable 已禁用 tabKeyNavigation，Tab 应离开表到按钮）。
    dialog.tabs.setCurrentIndex(1)
    qtbot.wait(30)
    roles_local = _focus_roles(_focus_sequence(qtbot, dialog, dialog.input), dialog)

    def _boom(*_args, **_kwargs):
        raise RuntimeError(SYNTHETIC_ERROR)

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _boom)
    _enter_query(qtbot, dialog, QUERY)
    _wait_local_error(qtbot, dialog, marker=SYNTHETIC_ERROR)
    roles_error = _focus_roles(_focus_sequence(qtbot, dialog, dialog.input), dialog)

    def _external_tab_order() -> None:
        _require_order(
            roles_external,
            [
                "input",
                "search_button",
                "main_tabbar",
                "external_sub_tabbar",
                "result_table",
                "close_button",
            ],
            "external tab",
        )

    def _local_tab_order() -> None:
        _require_order(
            roles_local,
            [
                "input",
                "search_button",
                "main_tabbar",
                "local_table",
                "refresh_button",
                "open_button",
                "close_button",
            ],
            "local tab",
        )
        if "retry_button" in roles_local:
            raise AssertionError("local hits: hidden retry button unexpectedly in focus chain")

    def _error_state_order() -> None:
        _require_order(
            roles_error,
            ["input", "search_button", "local_table", "retry_button", "refresh_button", "close_button"],
            "error state",
        )
        if "open_button" in roles_error:
            raise AssertionError("error state: disabled open button unexpectedly in focus chain")
        if not panel.btn_retry.isVisible() or not panel.btn_retry.isEnabled():
            raise AssertionError("error state: retry button is not visible+enabled")

    record_checks(
        "a11y-keyboard",
        {
            "id": "tab-order",
            "entry": "AggregateSearchDialog (real DB) + real Qt Tab key events; offscreen/CI-safe",
            "tab_sequences": {
                "external_tab": roles_external,
                "local_tab_hits": roles_local,
                "local_tab_error": roles_error,
            },
            "note": "Tab sequence records focusable widgets only; full window text scanned for raw keys in i18n matrix",
        },
        [
            ("外部页签：Tab 可达输入框→搜索按钮→结果表→关闭；页签条可聚焦", _external_tab_order),
            ("本地页签：Tab 可达输入→搜索→本地表→刷新→打开→关闭（隐藏重试不在链中）", _local_tab_order),
            ("错误态：Tab 可达重试按钮、刷新、关闭；禁用打开按钮不在焦点链", _error_state_order),
        ],
    )
    dialog.close()


def test_a11y_enter_and_search_button_trigger_search(qtbot, seeded_library) -> None:
    """Enter 触发搜索；鼠标点击搜索按钮再次触发；空输入不触发。"""
    dialog, _cfg, service = _new_dialog(qtbot, seeded_library)
    panel = dialog.local_panel
    dialog.tabs.setCurrentIndex(1)
    dialog.input.setFocus()
    dialog.input.setText(QUERY)
    qtbot.keyClick(dialog.input, Qt.Key.Key_Return)
    _wait_hits(qtbot, dialog)
    after_enter = len(service.calls)
    enter_rows = panel.table.rowCount()

    dialog.input.setFocus()
    qtbot.mouseClick(dialog.btn_search, Qt.MouseButton.LeftButton)
    qtbot.waitUntil(
        lambda: len(service.calls) == after_enter + 1
        and panel.table.rowCount() == len(EXPECTED_TITLES)
        and panel.coverage_label.isVisible()
        and panel._worker is None
        and dialog._worker is None
        and not dialog._searching,
        timeout=15000,
    )
    after_click = len(service.calls)
    click_rows = panel.table.rowCount()

    dialog.input.setText("")
    dialog.input.setFocus()
    qtbot.keyClick(dialog.input, Qt.Key.Key_Return)
    qtbot.wait(120)
    empty_enter_calls = len(service.calls)

    def _enter_triggered() -> None:
        _eq(after_enter, 1, "service calls after Enter")
        _eq(enter_rows, len(EXPECTED_TITLES), "local rows after Enter")
        _eq(service.calls[0], QUERY, "query received by external service")

    def _button_triggered() -> None:
        _eq(after_click, after_enter + 1, "service calls after search button click")
        _eq(click_rows, len(EXPECTED_TITLES), "local rows after search button click")

    def _empty_enter_ignored() -> None:
        _eq(empty_enter_calls, after_click, "empty input must not trigger search")

    record_checks(
        "a11y-keyboard",
        {
            "id": "enter-and-search-button",
            "entry": "AggregateSearchDialog: real Qt Return key on input + real mouseClick on search button",
            "service_calls": list(service.calls),
        },
        [
            ("Enter 在输入框触发搜索（外部服务收到查询，本地命中 6 行）", _enter_triggered),
            ("点击搜索按钮再次触发搜索（本地命中 6 行）", _button_triggered),
            ("空输入按 Enter 不触发搜索", _empty_enter_ignored),
        ],
    )
    dialog.close()


def test_a11y_open_button_keyboard_and_double_click(qtbot, seeded_library, monkeypatch) -> None:
    """Tab 到打开按钮后空格键可激活；真实双击命中行也可打开（只替换查看器边界）。"""
    from pilotstd.ui.pages import aggregate_local_pdf_support as support

    library = seeded_library["library"]
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    viewer_calls: list[str] = []
    monkeypatch.setattr(support, "_open_with_desktop", lambda path: viewer_calls.append(path) or True)
    dialog, _cfg, _service = _new_dialog(qtbot, seeded_library)
    panel = dialog.local_panel
    dialog.tabs.setCurrentIndex(1)
    _enter_query(qtbot, dialog, QUERY)
    _wait_hits(qtbot, dialog)

    # 真实 Tab 遍历到「打开本地 PDF」按钮，再用空格键激活（不直接调用 click()）。
    dialog.activateWindow()
    dialog.input.setFocus()
    qtbot.wait(30)
    reached_open = False
    for _ in range(48):
        current = QApplication.focusWidget()
        if current is panel.btn_open:
            reached_open = True
            break
        if current is None:
            break
        QTest.keyClick(current, Qt.Key.Key_Tab)
        qtbot.wait(8)
    focus_on_open = reached_open and QApplication.focusWidget() is panel.btn_open
    if focus_on_open:
        QTest.keyClick(panel.btn_open, Qt.Key.Key_Space)
    qtbot.waitUntil(lambda: len(viewer_calls) >= 1, timeout=5000)
    after_keyboard = len(viewer_calls)
    keyboard_status = panel.status_label.text()
    keyboard_target_ok = (
        after_keyboard == 1
        and viewer_calls[0].endswith(LONG_FILE_NAME)
        and str(viewer_calls[0]).startswith(str(library))
    )

    # 真实鼠标双击第 3 行（GB/T 1-2020 第 2 页）；只替换查看器边界，校验逻辑仍走真实实现。
    table = panel.table
    item = table.item(2, 0)
    table.scrollToItem(item)
    qtbot.wait(30)
    rect = table.visualItemRect(item)
    # 真实双击序列：先按一次选中行，再双击（Qt 视图仅在已有当前索引时发 cellDoubleClicked）。
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    qtbot.wait(20)
    qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    qtbot.waitUntil(lambda: len(viewer_calls) >= 2, timeout=5000)
    after_double_click = len(viewer_calls)
    double_click_status = panel.status_label.text()
    double_click_target_ok = (
        after_double_click == 2
        and viewer_calls[1].endswith("GB_T_1-2020.pdf")
        and str(viewer_calls[1]).startswith(str(library))
    )

    def _keyboard_open() -> None:
        _true(reached_open, "Tab traversal never reached the open button")
        _true(focus_on_open, "open button did not keep focus after Tab traversal")
        _true(keyboard_target_ok, "Space on focused open button did not open the selected PDF via viewer boundary")
        _eq(keyboard_status, tr("aggregate_search.local.opened"), "status after keyboard open")

    def _double_click_open() -> None:
        _true(double_click_target_ok, "double-click on row 2 did not open GB_T_1-2020.pdf")
        _eq(double_click_status, tr("aggregate_search.local.opened"), "status after double click open")

    record_checks(
        "a11y-keyboard",
        {
            "id": "open-button-keyboard-and-double-click",
            "entry": "AggregateSearchDialog (real DB + real open_local_pdf validation); viewer boundary patched",
            "keyboard": {
                "tab_reached_open_button": reached_open,
                "space_activated": after_keyboard == 1,
                "status": keyboard_status,
                "viewer_calls": after_keyboard,
                "target_under_library": keyboard_target_ok,
                "target_ends_with": LONG_FILE_NAME,
            },
            "double_click": {
                "row": 2,
                "status": double_click_status,
                "viewer_calls": after_double_click,
                "target_ends_with": "GB_T_1-2020.pdf",
                "target_under_library": double_click_target_ok,
            },
            "path_policy": "viewer paths not written to evidence; only suffix/under-library booleans",
        },
        [
            ("Tab 可到达打开按钮，空格键激活后调用查看器边界且状态为已请求打开", _keyboard_open),
            ("真实双击命中行可打开（状态已请求打开，目标位于库根内）", _double_click_open),
        ],
    )
    dialog.close()
