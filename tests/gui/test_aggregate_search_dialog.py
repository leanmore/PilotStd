# tests/gui/test_aggregate_search_dialog.py
"""B2：Win 聚合搜索窗口 GUI 测试（fake AggregationService，不联网）。

锁定与 Web `/aggregate` 的颗粒度对齐：
  - 输入形态徽标 + normalized_query 回显；
  - 合并结果表七列（标准号/名称/状态/置信度/来源站/可下载能力/排序理由）；
  - 站点明细（ok/命中数/耗时/失败分类/脱敏错误）；
  - 空结果三态差异文案（未收录 / 全站失败 + 失败原因 / 无可用站点）；
  - 部分站点失败提示；配置关闭时不发起搜索；
  - 预填输入自动检索（B1 名称引导闭环的落点）；
  - 关闭窗口时停线程（迟到结果丢弃，不崩）。
"""

from __future__ import annotations

import threading
import time

import pytest

pytest.importorskip("PyQt6")

from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.query.aggregation_input import build_stats  # noqa: E402
from pilotstd.query.aggregation_models import (  # noqa: E402
    AggregateItem,
    AggregateResult,
    SiteOutcome,
)
from pilotstd.ui.pages.aggregate_search import AggregateSearchDialog  # noqa: E402


@pytest.fixture(autouse=True)
def _auto_handle_qt_dialogs():
    """覆盖 conftest 的自动弹窗关窗器：本模块需要窗口保持可见以断言内部控件状态。"""
    yield


def _item(number: str, **kwargs) -> AggregateItem:
    """构造一条聚合结果（默认 exact + 单站）。"""
    return AggregateItem(
        standard_number=number,
        standard_name=kwargs.pop("standard_name", "标准化导则"),
        status=kwargs.pop("status", "现行"),
        status_key=kwargs.pop("status_key", "active"),
        confidence=kwargs.pop("confidence", "exact"),
        sources=list(kwargs.pop("sources", ["std_gov"])),
        rank_score=kwargs.pop("rank_score", 0.91),
        rank_reason=kwargs.pop("rank_reason", "active/1sites/downloadable"),
        **kwargs,
    )


def _result(
    items,
    outcomes,
    *,
    reason: str = "",
    query_kind: str = "number",
    normalized_query: str = "GB/T 1-2020",
    elapsed_ms: int = 321,
) -> AggregateResult:
    """按共享口径构造 AggregateResult（stats 用 `build_stats`，与 Core 同源）。"""
    return AggregateResult(
        query="GB/T 1-2020",
        enabled=True,
        items=list(items),
        sites=list(outcomes),
        elapsed_ms=elapsed_ms,
        stats=build_stats(list(outcomes), len(items), [], []),
        query_kind=query_kind,
        normalized_query=normalized_query,
        reason=reason,
    )


def _ok_site(name: str = "std_gov", count: int = 2, elapsed_ms: int = 120) -> SiteOutcome:
    """成功的站点结果。"""
    return SiteOutcome(site=name, ok=True, elapsed_ms=elapsed_ms, count=count)


def _failed_site(name: str = "ahbz", kind: str = "timeout") -> SiteOutcome:
    """失败的站点结果（带失败分类与脱敏消息）。"""
    return SiteOutcome(
        site=name,
        ok=False,
        elapsed_ms=8000,
        error="timeout",
        error_kind=kind,
        detail="ReadTimeout: 8s",
    )


class FakeService:
    """聚合服务替身：可配置 enabled/结果/异常/延迟，并记录调用。"""

    def __init__(self, result=None, *, enabled: bool = True, error=None) -> None:
        """记录替身行为。"""
        self.enabled = enabled
        self.result = result
        self.error = error
        self.calls: list[tuple[str, object]] = []
        self.entered = threading.Event()

    def search(self, query: str, max_sites: int | None = None):
        """返回预设结果（或按预设抛错）。"""
        self.calls.append((query, max_sites))
        self.entered.set()
        if self.error is not None:
            raise self.error
        return self.result


def _dialog(qtbot, service, *, initial_query: str = "", capability_lookup=None):
    """构造并显示对话框（offscreen），返回实例。"""
    dialog = AggregateSearchDialog(
        None,
        service=service,
        initial_query=initial_query,
        capability_lookup=capability_lookup,
    )
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def _wait_result(qtbot, dialog, timeout: int = 5000) -> None:
    """等待一次搜索落地（结果对象写入 last_result）。"""
    qtbot.waitUntil(lambda: dialog.last_result is not None, timeout=timeout)


def test_result_table_and_site_details(qtbot):
    """正常结果：七列结果表 + 站点明细 + 摘要/形态回显 + 排序理由本地化。"""
    service = FakeService(_result([_item("GB/T 1-2020")], [_ok_site()]))
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)

    table = dialog.result_table
    assert table.rowCount() == 1
    assert table.item(0, 0).text() == "GB/T 1-2020"
    assert table.item(0, 1).text() == "标准化导则"
    assert table.item(0, 2).text() == tr("aggregate_search.status.active")
    assert table.item(0, 3).text() == tr("aggregate_search.confidence.exact")
    assert table.item(0, 4).text() == "std_gov"
    # 排序理由：机器键 → 三语（status/sites/downloadable 三段）
    assert table.item(0, 6).text() == (
        f"{tr('aggregate_search.status.active')} / "
        f"{tr('aggregate_search.rank_reason.sites').format(n=1)} / "
        f"{tr('aggregate_search.rank_reason.downloadable')}"
    )

    assert dialog.site_table.rowCount() == 1
    assert dialog.site_table.item(0, 0).text() == "std_gov"
    assert dialog.site_table.item(0, 1).text() == tr("aggregate_search.site_ok")
    assert dialog.site_table.item(0, 2).text() == "2"
    assert "120" in dialog.site_table.item(0, 3).text()

    assert "命中 1 条" in dialog.status_label.text()
    assert "0 / 0" not in dialog.status_label.text()
    assert "输入形态" in dialog.shape_label.text()
    assert "GB/T 1-2020" in dialog.shape_label.text()
    assert dialog.partial_warning.isVisible() is False
    assert dialog.state_panel.isVisible() is False


def test_capability_column_uses_lookup(qtbot):
    """可下载能力列：优先用注入的批量查询器（downloadable + download_type + hcno）。"""

    class Capability:
        downloadable = True
        download_type = "full_text"
        requires_hcno = True

    service = FakeService(_result([_item("GB/T 1-2020")], [_ok_site()]))
    dialog = _dialog(
        qtbot,
        service,
        capability_lookup=lambda numbers, sources: {"GB/T 1-2020": Capability()},
    )
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    text = dialog.result_table.item(0, 5).text()
    assert tr("aggregate_search.capability.full_text") in text
    assert tr("aggregate_search.capability.requires_hcno") in text


def test_missing_capability_shows_placeholder(qtbot):
    """能力服务降级（查询器返回空）显示占位符，不谎报「不支持」。"""
    service = FakeService(_result([_item("GB/T 1-2020")], [_ok_site()]))
    dialog = _dialog(qtbot, service, capability_lookup=lambda numbers, sources: {})
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert dialog.result_table.item(0, 5).text() == "-"


def test_empty_not_found_any(qtbot):
    """空结果 not_found_any：文案是「未找到匹配标准」，不是「站点异常」。"""
    service = FakeService(
        _result([], [_ok_site(count=0)], reason="not_found_any", query_kind="keyword",
                normalized_query="压力容器")
    )
    dialog = _dialog(qtbot, service)
    dialog.input.setText("压力容器")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert dialog.state_panel.isVisible() is True
    assert dialog.state_title.text() == tr("aggregate_search.empty")
    assert dialog.state_detail.text() == ""
    assert dialog.result_table.rowCount() == 0


def test_empty_all_sites_failed_lists_reasons(qtbot):
    """空结果 all_sites_failed：标题区分「站点异常」，明细逐站给失败分类与脱敏错误。"""
    service = FakeService(
        _result([], [_failed_site("ahbz", "timeout"), _failed_site("dbba", "exception")],
                reason="all_sites_failed")
    )
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert dialog.state_title.text() == tr("aggregate_search.empty_all_failed")
    detail = dialog.state_detail.text()
    assert "ahbz" in detail
    assert "dbba" in detail
    assert tr("aggregate_search.error_kind.timeout") in detail
    # 站点明细表也逐站可见
    assert dialog.site_table.rowCount() == 2
    assert dialog.site_table.item(0, 1).text() == tr("aggregate_search.site_unavailable")


def test_empty_no_candidate_sites(qtbot):
    """候选站点为 0：与「未收录」区分（配置/适配器问题）。"""
    service = FakeService(_result([], [], reason="not_found_any"))
    dialog = _dialog(qtbot, service)
    dialog.input.setText("压力容器")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert dialog.state_title.text() == tr("aggregate_search.empty_no_sites")


def test_partial_sites_failed_warning_with_items(qtbot):
    """有命中但有站点失败：结果照常展示 + 顶部「部分站点失败」提示。"""
    service = FakeService(
        _result([_item("GB/T 1-2020")], [_ok_site(), _failed_site()],
                reason="partial_sites_failed")
    )
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert dialog.result_table.rowCount() == 1
    assert dialog.partial_warning.isVisible() is True
    assert dialog.partial_warning.text() == tr("aggregate_search.partial_failed")


def test_disabled_service_never_searches(qtbot):
    """配置关闭（enabled=False）：入口级短路，零网络/零服务调用，显示禁用说明。"""
    service = FakeService(_result([], []), enabled=False)
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    assert service.calls == []
    assert dialog.state_title.text() == tr("aggregate_search.disabled_title")
    assert dialog.result_table.rowCount() == 0


def test_initial_query_prefills_and_autosearches(qtbot):
    """B1 名称引导闭环：预填原文 → 窗口显示后自动检索该原文。"""
    service = FakeService(
        _result([], [], reason="not_found_any", query_kind="keyword",
                normalized_query="气瓶安全技术规程")
    )
    dialog = _dialog(qtbot, service, initial_query="气瓶安全技术规程")
    _wait_result(qtbot, dialog)
    assert dialog.input.text() == "气瓶安全技术规程"
    assert service.calls and service.calls[0][0] == "气瓶安全技术规程"


def test_search_error_shows_state_not_crash(qtbot):
    """服务异常：转成可见失败状态（不崩、不裸抛）。"""
    service = FakeService(error=RuntimeError("network down"))
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    qtbot.waitUntil(
        lambda: dialog.state_title.text() == tr("aggregate_search.search_failed"),
        timeout=5000,
    )
    assert "network down" in dialog.state_detail.text()


def test_close_while_searching_does_not_crash(qtbot):
    """搜索中关窗：停线程、迟到结果丢弃，不抛异常也不访问已析构控件。"""
    service = FakeService(_result([_item("GB/T 1-2020")], [_ok_site()]))

    original_search = service.search

    def slow_search(query, max_sites=None):
        """放慢 0.05s 以制造「搜索中关窗」窗口。"""
        service.entered.set()
        time.sleep(0.05)
        return original_search(query, max_sites)

    service.search = slow_search  # type: ignore[method-assign]
    dialog = _dialog(qtbot, service)
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    assert service.entered.wait(3000)
    dialog.close()
    assert dialog._worker is None
    assert dialog.input.isEnabled() is True


def test_empty_input_does_not_start_search(qtbot):
    """空输入不发起检索（避免无意义网络请求）。"""
    service = FakeService(_result([], []))
    dialog = _dialog(qtbot, service)
    dialog.input.setText("   ")
    dialog.start_search()
    assert service.calls == []


def test_max_sites_passed_from_config(qtbot):
    """候选站点上限从配置读（query.aggregate.max_sites）并传给服务调用。"""
    from types import SimpleNamespace

    config = SimpleNamespace(get=lambda key, default=None: 4 if key.endswith("max_sites") else default)
    service = FakeService(_result([_item("GB/T 1-2020")], [_ok_site()]))
    dialog = AggregateSearchDialog(None, service=service, config=config)
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.input.setText("GB/T 1-2020")
    dialog.start_search()
    _wait_result(qtbot, dialog)
    assert service.calls[0][1] == 4
