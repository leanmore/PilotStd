"""B3 待确认消费 lane：待确认列表面板与对话框消费共享计算字段的 GUI 测试。

覆盖：
- 共享 manager 行的宽松字段读取（字典/对象；计算字段暂缺时降级）；
- 名称兜底、来源未知、本地已有/文件缺失标记；
- 过滤、分页（811 行只渲染当前页，测量渲染耗时）、刷新重新拉取；
- 对话框只在查询成功时按既有逻辑核销，「本地已有」行不会被批量核销。
"""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("PyQt6")

from pilotstd.i18n import _
from pilotstd.ui.pending_list_panel import (
    BADGE_FILE_MISSING,
    BADGE_IN_LOCAL_INDEX,
    BADGE_SOURCE_UNKNOWN,
    FILTER_ALL,
    FILTER_FILE_MISSING,
    FILTER_IN_LOCAL_INDEX,
    PendingListPanel,
    badge_texts,
    badges,
    display_name,
    filter_rows,
    flags_text,
    in_local_index,
    name_text,
    normalize_rows,
    page_count,
    page_slice,
    reason_key,
    source_known,
    source_text,
    standard_number,
)

# ═══════════════════════════════════════════════════════════════ 分隔
# 纯逻辑
# ═══════════════════════════════════════════════════════════════


def _row(**overrides) -> dict:
    base = {
        "standard_number": "GB/T 1-2020",
        "standard_name": "标准化导则",
        "source_site": "ahbz",
        "status": "pending",
    }
    base.update(overrides)
    return base


def test_field_reads_dict_and_object_rows() -> None:
    """同一套读取逻辑兼容字典行（数据库）与对象行（视图模型）。"""
    dict_row = _row()
    obj_row = SimpleNamespace(**dict_row)
    assert standard_number(dict_row) == standard_number(obj_row) == "GB/T 1-2020"
    assert display_name(dict_row) == display_name(obj_row) == "标准化导则"


def test_missing_computed_fields_degrade_not_crash() -> None:
    """0.255 计算字段暂缺：不算「本地已有」、来源已知性未知、原因键空。"""
    row = _row()
    assert in_local_index(row) is None
    assert source_known(row) is None
    assert reason_key(row) == ""
    assert badges(row) == []
    # 来源已知性未知时按来源原值展示（有站点名就不报未知）
    assert source_text(row) == "ahbz"


def test_name_fallback_three_language_key() -> None:
    """名称空时统一显示「（名称未获取）」；manager 名称优先，其次 std_name/found_name。"""
    assert name_text(_row()) == "标准化导则"
    assert name_text(_row(standard_name="", std_name="备选名")) == "备选名"
    assert name_text(_row(standard_name="", found_name="查询名")) == "查询名"
    assert name_text(_row(standard_name="", std_name="", found_name="")) == _("name_not_available")
    assert _("name_not_available").strip() != ""


def test_source_unknown_from_shared_flag() -> None:
    """source_known=false → 「未知来源」；显式 true 时按来源站点原样显示。"""
    assert source_text(_row(source_known=False)) == _("pending_badge_source_unknown")
    assert source_text(_row(source_known=True)) == "ahbz"
    assert source_text(_row(source_site="")) == _("pending_badge_source_unknown")
    assert BADGE_SOURCE_UNKNOWN in badges(_row(source_known=False))


def test_badges_for_local_index_and_file_missing() -> None:
    """in_local_index=true → 本地已有；reason_key=file_missing → 文件缺失（顺序固定）。"""
    row = _row(in_local_index=True, reason_key="file_missing", source_known=False)
    assert badges(row) == [BADGE_IN_LOCAL_INDEX, BADGE_FILE_MISSING, BADGE_SOURCE_UNKNOWN]
    texts = badge_texts(row)
    assert texts == [
        _("pending_badge_in_local_index"),
        _("pending_badge_file_missing"),
        _("pending_badge_source_unknown"),
    ]
    assert " · ".join(texts) == flags_text(row)


def test_reason_key_falls_back_to_legacy_reason() -> None:
    """新字段 reason_key 缺失时回退既有 reason 列（file_missing 仍识别）。"""
    assert reason_key(_row(reason="file_missing")) == "file_missing"
    assert BADGE_FILE_MISSING in badges(_row(reason="file_missing"))


def test_filter_rows_by_badge() -> None:
    """过滤：全部 / 本地已有 / 文件缺失。"""
    rows = [
        _row(standard_number="A", in_local_index=True),
        _row(standard_number="B", reason_key="file_missing"),
        _row(standard_number="C"),
    ]
    assert len(filter_rows(rows, FILTER_ALL)) == 3
    assert [standard_number(r) for r in filter_rows(rows, FILTER_IN_LOCAL_INDEX)] == ["A"]
    assert [standard_number(r) for r in filter_rows(rows, FILTER_FILE_MISSING)] == ["B"]
    assert len(filter_rows(rows, "unknown_filter")) == 3


def test_page_slice_and_count() -> None:
    """分页切片：页数至少 1、越界页码自动夹住。"""
    rows = list(range(250))
    assert page_count(0, 100) == 1
    assert page_count(250, 100) == 3
    assert page_slice(rows, 0, 100) == list(range(100))
    assert page_slice(rows, 2, 100) == list(range(200, 250))
    assert page_slice(rows, 99, 100) == list(range(200, 250))
    assert page_slice(rows, -5, 100) == list(range(100))


def test_normalize_rows_drops_invalid_and_non_list() -> None:
    """非列表（异常替身）降级为空；缺标准号的行不参与展示。"""
    assert normalize_rows(None) == []
    assert normalize_rows(MagicMock()) == []
    rows = normalize_rows([_row(), {"standard_name": "无编号"}, _row(standard_number="B")])
    assert [standard_number(r) for r in rows] == ["GB/T 1-2020", "B"]


# ═══════════════════════════════════════════════════════════════ 分隔
# 面板
# ═══════════════════════════════════════════════════════════════


def _many_rows(count: int) -> list[dict]:
    return [
        _row(
            standard_number=f"GB/T {i}-2020",
            standard_name=f"标准{i}",
            in_local_index=(i % 3 == 0),
            reason_key=("file_missing" if i % 5 == 0 else ""),
            source_known=(i % 7 != 0),
        )
        for i in range(count)
    ]


def test_panel_renders_only_current_page(qtbot) -> None:
    """811 行只构建当前页（100 行）控件，并测量渲染耗时。"""
    rows = _many_rows(811)
    started = time.perf_counter()
    panel = PendingListPanel(lambda: rows)
    qtbot.addWidget(panel)
    elapsed = time.perf_counter() - started

    assert panel.page_size == 100
    assert len(panel.rows) == 811
    assert len(panel.visible_rows) == 811
    assert panel._table.rowCount() == 100  # 只建当前页
    assert panel._table.columnCount() == 4
    assert elapsed < 2.0, f"811 行首页渲染耗时 {elapsed:.3f}s 超过 2s"
    assert "811" in panel._count_label.text()
    assert _("pending_page_info").format(page=1, pages=9) == panel._page_label.text()


def test_panel_filter_and_pagination(qtbot) -> None:
    """过滤按标记生效并回到第一页；翻页只换当前页内容。"""
    rows = _many_rows(250)
    panel = PendingListPanel(lambda: rows)
    qtbot.addWidget(panel)

    # 未过滤时 250 行 = 3 页，翻页在有效范围内移动
    panel._go_page(1)
    assert panel.page == 1
    panel._go_page(99)
    assert panel.page == 2
    assert panel._next_btn.isEnabled() is False

    index = panel._filter_combo.findData(FILTER_IN_LOCAL_INDEX)
    panel._filter_combo.setCurrentIndex(index)
    expected_local = [r for r in rows if r.get("in_local_index")]
    assert panel.visible_rows == expected_local
    assert panel.page == 0
    assert panel._table.rowCount() == min(100, len(expected_local))


def test_panel_refresh_refetches_and_resets_page(qtbot) -> None:
    """刷新按钮重新拉取数据（不重开对话框）并回到第一页。"""
    state = {"rows": _many_rows(120), "calls": 0}

    def fetch() -> list[dict]:
        state["calls"] += 1
        return state["rows"]

    panel = PendingListPanel(fetch)
    qtbot.addWidget(panel)
    assert state["calls"] == 1
    panel._go_page(1)
    assert panel.page == 1

    state["rows"] = _many_rows(5)
    panel._refresh_btn.click()
    assert state["calls"] == 2
    assert panel.page == 0
    assert len(panel.rows) == 5
    assert panel._table.rowCount() == 5


def test_panel_fetch_error_degrades_to_empty(qtbot) -> None:
    """拉取异常按空列表降级，不把异常抛给 UI 线程。"""

    def boom() -> list[dict]:
        raise RuntimeError("db down")

    panel = PendingListPanel(boom)
    qtbot.addWidget(panel)
    assert panel.rows == []
    assert panel._table.rowCount() == 0


# ═══════════════════════════════════════════════════════════════ 分隔
# 对话框集成
# ═══════════════════════════════════════════════════════════════


@pytest.fixture
def mock_manager() -> MagicMock:
    """带待确认行与站点的最小管理器替身。"""
    mgr = MagicMock()
    mgr.get_query_sites.return_value = ["site_a"]
    mgr.get_site_adapter.return_value = MagicMock(site_label="站点甲")
    mgr.get_site_cooldown.return_value = 0
    mgr.is_requery_exhausted.return_value = False
    mgr.get_requery_count.return_value = 0
    mgr.query_engine.get_adapter.return_value = MagicMock()
    mgr.get_pending_items.return_value = [
        _row(standard_number="GB/T 1-2020", in_local_index=True),
        _row(standard_number="GB/T 2-2020", reason_key="file_missing", source_known=False, source_site=""),
        _row(standard_number="GB/T 3-2020"),
    ]
    return mgr


def test_dialog_consumes_pending_rows(qtbot, mock_manager) -> None:
    """对话框打开即展示共享 pending 行、名称兜底与标记，且不自动核销。"""
    from pilotstd.ui.pending_query_dialog import PendingQueryDialog

    dlg = PendingQueryDialog(mock_manager, [])
    qtbot.addWidget(dlg)
    panel = dlg._pending_panel
    assert len(panel.rows) == 3
    assert "3" in panel._count_label.text()
    # 第一行：本地已有
    assert panel._table.item(0, 3).text() == _("pending_badge_in_local_index")
    # 第二行：文件缺失 + 未知来源
    assert _("pending_badge_file_missing") in panel._table.item(1, 3).text()
    assert panel._table.item(1, 2).text() == _("pending_badge_source_unknown")
    # 名称列非空
    assert panel._table.item(0, 1).text() == "标准化导则"
    mock_manager.resolve_pending.assert_not_called()


def test_dialog_refresh_does_not_resolve_pending(qtbot, mock_manager) -> None:
    """刷新只重拉数据；「本地已有」行不会被自动批量核销。"""
    from pilotstd.ui.pending_query_dialog import PendingQueryDialog

    dlg = PendingQueryDialog(mock_manager, [])
    qtbot.addWidget(dlg)
    dlg._pending_panel.refresh()
    assert mock_manager.get_pending_items.call_count >= 2
    mock_manager.resolve_pending.assert_not_called()


def test_dialog_builds_query_targets_from_pending_rows(qtbot, mock_manager) -> None:
    """未传 CSV 解析列表时，用过滤后的待确认行生成二次查询目标。"""
    from pilotstd.ui.pending_query_dialog import PendingQueryDialog

    def fake_parse(filename: str):
        number = filename.replace(".pdf", "")
        return SimpleNamespace(std_name="", get_full_number=lambda n=number: n)

    mock_manager.parse_standard_number.side_effect = fake_parse
    dlg = PendingQueryDialog(mock_manager, [])
    qtbot.addWidget(dlg)
    targets = dlg._build_parsed_from_pending()
    assert [t.get_full_number() for t in targets] == ["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"]
    assert targets[0].std_name == "标准化导则"


def test_dialog_start_without_targets_warns(qtbot, mock_manager) -> None:
    """无 CSV、且待确认清单为空时，开始查询给出提示而不是空跑。"""
    from PyQt6.QtWidgets import QMessageBox

    from pilotstd.ui.pending_query_dialog import PendingQueryDialog

    mock_manager.get_pending_items.return_value = []
    dlg = PendingQueryDialog(mock_manager, [])
    qtbot.addWidget(dlg)
    with patch.object(QMessageBox, "warning", return_value=QMessageBox.StandardButton.Ok) as warn:
        dlg._on_start()
    warn.assert_called_once()


def test_dialog_query_finished_resolves_only_found(qtbot, mock_manager) -> None:
    """二次查询成功仍按既有逻辑 resolve；未命中的只计重试，不核销。"""
    from PyQt6.QtWidgets import QMessageBox

    from pilotstd.ui.pending_query_dialog import PendingQueryDialog

    dlg = PendingQueryDialog(mock_manager, [])
    qtbot.addWidget(dlg)
    parsed_found = MagicMock()
    parsed_found.get_full_number.return_value = "GB/T 1-2020"
    parsed_miss = MagicMock()
    parsed_miss.get_full_number.return_value = "GB/T 2-2020"
    dlg._parsed_list = [parsed_found, parsed_miss]
    dlg._results = [(0, MagicMock(standard_name="标准化导则")), (1, MagicMock(standard_name=""))]
    mock_manager.increment_requery_count.return_value = 1

    with patch.object(QMessageBox, "information", return_value=QMessageBox.StandardButton.Ok):
        dlg._on_query_finished(None)

    mock_manager.resolve_pending.assert_called_once_with([parsed_found], "confirmed")
