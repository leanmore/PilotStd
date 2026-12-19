# tests/gui/test_query_four_kinds_ui.py
"""B1：Win 查询四分类 UI 消费的 GUI 回归（mock manager 返回 4 类结果）。

锁定：
  - 工作表格「工作状态」按共享四分类展示（命中/未收录/未识别/站点失败），站点失败不再
    被折叠进「待确认」；
  - 新增「输入形态」列 + 原始输入/失败原因/名称搜索引导 tooltip；
  - 查询汇总弹窗顶部展示四类计数、站点失败单列原因、未识别单列名称搜索引导 + B2 占位说明。
"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QLabel, QListWidget  # noqa: E402

from pilotstd.core.query_input import (  # noqa: E402
    KIND_MIXED,
    KIND_NAME_ONLY,
    KIND_NUMBER,
)
from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.models import ParsedStdInfo  # noqa: E402
from pilotstd.query.models import (  # noqa: E402
    RESULT_KIND_MATCHED,
    RESULT_KIND_NOT_FOUND,
    RESULT_KIND_SITE_FAILED,
    RESULT_KIND_UNRECOGNIZED,
    BatchQueryStats,
    QueryResult,
)
from pilotstd.query.result_meta import GUIDANCE_KEY  # noqa: E402
from pilotstd.ui.table_constants import COL_INPUT_KIND  # noqa: E402
from pilotstd.ui.widgets.base_button import BaseButton  # noqa: E402
from pilotstd.ui.workers._common import RowUpdate  # noqa: E402


def _parsed(index: int) -> ParsedStdInfo:
    """构造第 index 条已扫描标准（编号仅用于行对齐）。"""
    return ParsedStdInfo(
        raw_filename=f"GB/T {index}-2020.pdf",
        logical_code="GB/T",
        number=index,
        year=2020,
        std_name="",
    )


def _four_results() -> list[QueryResult]:
    """四类结果各一条（显式 result_kind，模拟共享层已分类的结果）。"""
    return [
        QueryResult(
            standard_number="GB/T 1-2020",
            standard_name="标准化导则",
            status="现行",
            source_site="mock_site",
            result_kind=RESULT_KIND_MATCHED,
            input_kind=KIND_NUMBER,
            raw_input="GB/T 1-2020",
        ),
        QueryResult(
            standard_number="GB/T 2-2020",
            error_message="未找到该标准",
            source_site="mock_site",
            result_kind=RESULT_KIND_NOT_FOUND,
            input_kind=KIND_MIXED,
            raw_input="标准化导则 2-2020",
        ),
        QueryResult(
            standard_number="气瓶安全技术规程",
            error_message="",
            source_site="mock_site",
            result_kind=RESULT_KIND_UNRECOGNIZED,
            input_kind=KIND_NAME_ONLY,
            raw_input="气瓶安全技术规程",
            guidance=tr(GUIDANCE_KEY),
        ),
        QueryResult(
            standard_number="GB/T 3-2020",
            error_message="连接超时",
            source_site="ahbz",
            result_kind=RESULT_KIND_SITE_FAILED,
            input_kind=KIND_NUMBER,
            raw_input="GB/T 3-2020",
        ),
    ]


def _prepare_rows(window, count: int) -> None:
    """清空表格并写入 count 条已扫描行（与真实扫描→查询前的状态一致）。"""
    window._parsed_results.clear()
    window._clear_table()
    for index in range(1, count + 1):
        parsed = _parsed(index)
        window._parsed_results.append(parsed)
        window._add_table_row(RowUpdate(seq=index, parsed=parsed, work_status="已扫描", total=count))


def _install_fake_query_stream(window, monkeypatch, results: list[QueryResult]) -> None:
    """把门面 query_stream 换成"逐条回调四类结果"的替身（不联网、不走真实引擎）。"""
    stats = BatchQueryStats.from_results(results)

    def fake_query_stream(
        parsed_list,
        on_progress=None,
        on_result=None,
        site=None,
        force_refresh=False,
        context=None,
    ):
        total = len(parsed_list)
        for index, result in enumerate(results):
            if on_progress is not None:
                on_progress(index + 1, total)
            if on_result is not None:
                on_result(index, result)
        return results, stats

    monkeypatch.setattr(window._mgr, "query_stream", fake_query_stream)


def test_worker_result_ready_writes_four_kind_status(window, qtbot, monkeypatch):
    """mock manager 返回 4 类结果 → 表格工作状态/输入形态列/tooltip 全部落地。"""
    results = _four_results()
    _prepare_rows(window, len(results))
    _install_fake_query_stream(window, monkeypatch, results)

    window._on_query()
    worker = window._core.query._query_worker
    assert worker is not None, "on_query 应创建 QueryWorker"
    qtbot.waitUntil(lambda: not worker.isRunning(), timeout=10000)

    table = window.work_table
    expected_status_texts = ["已查询(mock_site)", "未收录", "未识别", "站点失败"]

    def _ready() -> bool:
        # 占位“查询中.../已扫描”也是非空文本，只有四行都到期望终态才说明结果已写回表格。
        cells = [table.item(row, 1) for row in range(len(results))]
        texts = [cell.text() if cell is not None else "" for cell in cells]
        return texts == expected_status_texts

    qtbot.waitUntil(_ready, timeout=5000)

    status_texts = [table.item(row, 1).text() for row in range(len(results))]
    assert status_texts == expected_status_texts

    input_kinds = [table.item(row, COL_INPUT_KIND).text() for row in range(len(results))]
    assert input_kinds == ["编号", "名称+编号", "纯名称", "编号"]

    # 原始输入 tooltip 挂在「工作状态」「输入形态」两列
    matched_tip = table.item(0, 1).toolTip()
    assert "分类：成功" in matched_tip
    assert "原始输入：GB/T 1-2020" in matched_tip
    assert table.item(0, COL_INPUT_KIND).toolTip() == matched_tip
    # 站点失败行 tooltip 带原因
    assert "连接超时" in table.item(3, 1).toolTip()
    # 未识别行 tooltip 带名称搜索引导
    assert "聚合页按名称搜索" in table.item(2, 1).toolTip()


def test_summary_panel_lists_counts_failures_and_guidance(window, qtbot, monkeypatch):
    """查询汇总：四类计数 + 站点失败原因单列 + 未识别「按名称搜索」入口（B2 闭环）。"""
    results = _four_results()
    _prepare_rows(window, len(results))
    _install_fake_query_stream(window, monkeypatch, results)

    window._on_query()
    worker = window._core.query._query_worker
    assert worker is not None
    qtbot.waitUntil(lambda: not worker.isRunning(), timeout=10000)

    summary = window._core.query._summary
    qtbot.waitUntil(lambda: len(summary._results) == len(results), timeout=5000)

    result_summary = summary.build_result_summary()
    assert result_summary.stats.found == 1
    assert result_summary.stats.not_found == 1
    assert result_summary.stats.unrecognized == 1
    assert result_summary.stats.failed == 1
    # B2：名称入口按钮点击后交给宿主回调（测试替身，避免真的打开模态窗口）
    opened: list[str] = []
    monkeypatch.setattr(
        summary, "_open_aggregate_cb", lambda raw: opened.append(raw), raising=False
    )

    dlg = summary.build_summary_dialog(summary.build_buckets(), len(results), False, result_summary)
    try:
        counts = dlg.findChild(QLabel, "queryResultKindCounts")
        assert counts is not None
        assert "成功 1" in counts.text()
        assert "站点失败 1" in counts.text()

        failed_list = dlg.findChild(QListWidget, "queryFailedList")
        assert failed_list is not None and failed_list.count() == 1
        assert "GB/T 3-2020" in failed_list.item(0).text()
        assert "连接超时" in failed_list.item(0).text()

        unrecognized_list = dlg.findChild(QListWidget, "queryUnrecognizedList")
        assert unrecognized_list is not None and unrecognized_list.count() == 1
        assert "气瓶安全技术规程" in unrecognized_list.item(0).text()
        assert "聚合页按名称搜索" in unrecognized_list.item(0).text()

        # B1 的「后续版本提供」占位已被真实按钮替换
        assert dlg.findChild(QLabel, "queryGuidancePlaceholder") is None
        name_button = dlg.findChild(BaseButton, "queryNameSearchButton0")
        assert name_button is not None
        assert name_button.text() == tr("query.result.summary.name_search_button")
        name_button.click()
        assert opened == ["气瓶安全技术规程"]
    finally:
        dlg.deleteLater()
