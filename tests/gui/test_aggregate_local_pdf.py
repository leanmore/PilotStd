# tests/gui/test_aggregate_local_pdf.py
"""Win 聚合搜索本地正文命中/打开本地 PDF：面板、路径校验与对话框集成测试。

覆盖：
- 真实 Database + 真实 index_pdf 文本索引 → 面板命中/六列/计数/覆盖提示/无路径泄漏；
- 打开本地 PDF 的 ACTIVE/允许根/PDF/存在校验与 opener 注入；
- 空/失败/禁用/不可用/缺字段回退/取消/关闭；
- 与外部聚合解耦（外部失败/禁用仍显示本地；本地失败不阻断外部）；
- 默认 search_settings 的 enabled/limit/snippet_chars 传入。
"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

from pilotstd.archive_pdf.b_channel import index_pdf  # noqa: E402
from pilotstd.archive_pdf.b_search import LocalPdfHit  # noqa: E402
from pilotstd.archive_pdf.b_search_metrics import load_metrics, metrics_path  # noqa: E402
from pilotstd.archive_pdf.b_settings import config_from_settings  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.i18n import language  # noqa: E402
from pilotstd.query.aggregation_input import build_stats  # noqa: E402
from pilotstd.query.aggregation_models import AggregateItem, AggregateResult, SiteOutcome  # noqa: E402
from pilotstd.ui.pages import aggregate_local_pdf  # noqa: E402
from pilotstd.ui.pages.aggregate_local_pdf import (  # noqa: E402
    LocalPdfHitsPanel,
    open_local_pdf,
    resolve_local_pdf_path,
)
from pilotstd.ui.pages.aggregate_search import AggregateSearchDialog  # noqa: E402

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
QUERY = "Article 1"


@pytest.fixture(autouse=True)
def _auto_handle_qt_dialogs():
    """覆盖 conftest 自动关窗器：本模块需窗口保持可见以断言内部控件与线程状态。"""
    yield


class _Cfg:
    """最小配置桩：本地检索参数 + 库根；未列出的键回退 default。"""

    def __init__(self, *, enabled: bool = True, limit: int = 20, snippet: int = 120, root: str = "") -> None:
        self._enabled = enabled
        self._limit = limit
        self._snippet = snippet
        self._root = root

    def get(self, key: str, default: object = None) -> object:
        values = {
            "archive_pdf.search.enabled": self._enabled,
            "archive_pdf.search.limit": self._limit,
            "archive_pdf.search.snippet_chars": self._snippet,
            "storage.root_dir": self._root,
        }
        return values.get(key, default)


class _FakeService:
    """外部聚合替身：返回预设结果或抛错/禁用；不联网。"""

    def __init__(self, result=None, *, enabled: bool = True, error=None) -> None:
        self.enabled = enabled
        self.result = result
        self.error = error
        self.calls: list[str] = []

    def search(self, query: str, max_sites=None):
        self.calls.append(query)
        if self.error is not None:
            raise self.error
        return self.result


def _ok_result() -> AggregateResult:
    """最小外部聚合结果（1 条命中、1 个成功站点）。"""
    item = AggregateItem(
        standard_number="GB/T 1-2020",
        standard_name="标准化导则",
        status="现行",
        status_key="active",
        confidence="exact",
        sources=["std_gov"],
        rank_score=0.9,
        rank_reason="active/1sites",
    )
    outcome = SiteOutcome(site="std_gov", ok=True, elapsed_ms=10, count=1)
    return AggregateResult(
        query="Article 1",
        enabled=True,
        items=[item],
        sites=[outcome],
        elapsed_ms=20,
        stats=build_stats([outcome], 1, [], []),
        query_kind="keyword",
        normalized_query="Article 1",
        reason="",
    )


def _seed(tmp_path, monkeypatch):
    """真实 DB + 允许根内 PDF + 真实 B 文本索引；返回 (db, library, source, result)。"""
    library = tmp_path / "library"
    library.mkdir()
    db = Database(str(tmp_path / "agg-local.db"))
    source = library / "S08.pdf"
    source.write_bytes(TEXT_FIXTURE.read_bytes())
    db.execute(
        "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (str(source), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-28T00:00:00+08:00"),
    )
    result = index_pdf(db, source, config_from_settings(None))
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    return db, library, source, result


def _panel(qtbot, *, search_fn=None, open_fn=None, manager=None):
    """构造并显示面板（offscreen），返回实例。"""
    panel = LocalPdfHitsPanel(None, manager=manager, search_fn=search_fn, open_fn=open_fn)
    qtbot.addWidget(panel)
    panel.show()
    return panel


def test_panel_real_db_renders_hits_and_scope_hint(qtbot, tmp_path, monkeypatch) -> None:
    """真实 DB 检索：六列/计数/覆盖提示/无路径泄漏/首行选中/打开按钮可用。"""
    db, library, source, _result = _seed(tmp_path, monkeypatch)
    try:
        cfg = _Cfg(root=str(library))
        panel = _panel(qtbot, manager=SimpleNamespace(db=db, cfg=cfg))
        assert panel.status_label.text() == tr("aggregate_search.local.idle")
        assert panel.scope_label.text() == tr("aggregate_search.local.scope_hint")
        assert panel.btn_open.isEnabled() is False
        panel.start(QUERY)
        qtbot.waitUntil(lambda: panel.table.rowCount() > 0, timeout=5000)

        assert panel.scope_label.isVisible() is True
        assert panel.count_label.text() == tr("aggregate_search.local.count").format(n=panel.table.rowCount())
        assert panel.btn_open.isEnabled() is True
        assert panel.table.currentRow() == 0
        assert panel.table.item(0, 0).text() == "GB/T 1-2020"
        assert panel.table.item(0, 1).text() == "测试标准"
        assert panel.table.item(0, 2).text() == "现行"
        assert panel.table.item(0, 3).text() == tr("aggregate_search.local.page").format(n=1)
        assert QUERY in panel.table.item(0, 4).text()
        assert panel.table.item(0, 5).text() == "S08.pdf"
        cells = [panel.table.item(0, col).text() for col in range(panel.table.columnCount())]
        assert all(str(library) not in cell for cell in cells)
        assert all(str(source) not in cell for cell in cells)
        qtbot.waitUntil(lambda: panel.coverage_label.isVisible(), timeout=5000)
        coverage_text = panel.coverage_label.text()
        assert "1/1" in coverage_text and "B 作业" in coverage_text
        assert tr("aggregate_search.local.coverage_summary").split("{")[0] in coverage_text
    finally:
        db.close()


def test_open_local_pdf_validates_active_allowed_root_and_pdf(qtbot, tmp_path, monkeypatch) -> None:
    """打开校验：ACTIVE/允许根/PDF/存在；越界或非法统一 False 且不调用 opener。"""
    db, library, source, result = _seed(tmp_path, monkeypatch)
    try:
        cfg = _Cfg(root=str(library))
        calls: list[str] = []
        opener = lambda path: calls.append(path) or True  # noqa: E731

        assert resolve_local_pdf_path(db, result.lineage_id, cfg) == str(source.resolve())
        assert open_local_pdf(db, result.lineage_id, cfg, opener=opener) is True
        assert calls == [str(source.resolve())]

        outside = tmp_path / "outside.pdf"
        outside.write_bytes(TEXT_FIXTURE.read_bytes())
        db.execute(
            "UPDATE archive_pdf_lineage SET current_path=? WHERE lineage_id=?",
            (str(outside), result.lineage_id),
        )
        assert resolve_local_pdf_path(db, result.lineage_id, cfg) is None
        assert open_local_pdf(db, result.lineage_id, cfg, opener=opener) is False
        assert calls == [str(source.resolve())]

        db.execute("UPDATE archive_pdf_lineage SET current_path=? WHERE lineage_id=?", (str(source), result.lineage_id))
        db.execute("UPDATE archive_pdf_lineage SET file_status='MISSING' WHERE lineage_id=?", (result.lineage_id,))
        assert open_local_pdf(db, result.lineage_id, cfg, opener=opener) is False
        db.execute("UPDATE archive_pdf_lineage SET file_status='ACTIVE' WHERE lineage_id=?", (result.lineage_id,))
        db.execute(
            "UPDATE archive_pdf_lineage SET current_path=? WHERE lineage_id=?",
            (str(library / "gone.pdf"), result.lineage_id),
        )
        assert open_local_pdf(db, result.lineage_id, cfg, opener=opener) is False
        assert open_local_pdf(db, "0" * 26, cfg, opener=opener) is False
        assert len(calls) == 1
    finally:
        db.close()


def test_panel_empty_error_missing_fields_and_open_failure(qtbot) -> None:
    """空/失败/缺字段回退/打开失败：状态可见、不崩、不谎报成功。"""
    hits = [{"lineage_id": "lin-1", "file_name": "fallback.pdf"}]
    opened: list[str] = []
    panel = _panel(qtbot, search_fn=lambda _q: hits, open_fn=lambda lineage: opened.append(lineage) or False)
    panel.start("x")
    qtbot.waitUntil(lambda: panel.table.rowCount() == 1, timeout=5000)
    assert panel.table.item(0, 0).text() == "fallback.pdf"
    assert panel.table.item(0, 1).text() == ""
    assert panel.table.item(0, 3).text() == tr("aggregate_search.local.page").format(n=1)
    assert panel.table.item(0, 5).text() == ""
    panel.btn_open.click()
    assert opened == ["lin-1"]
    assert tr("aggregate_search.local.open_failed") in panel.status_label.text()
    assert panel.scope_label.text() == tr("aggregate_search.local.scope_hint")

    empty = _panel(qtbot, search_fn=lambda _q: [])
    empty.start("x")
    qtbot.waitUntil(lambda: empty.status_label.text() == tr("aggregate_search.local.empty"), timeout=5000)
    assert empty.table.rowCount() == 0 and empty.btn_open.isEnabled() is False
    assert empty.count_label.text() == tr("aggregate_search.local.count").format(n=0)

    def boom(_q):
        raise RuntimeError("db unreadable")

    failed = _panel(qtbot, search_fn=boom)
    failed.start("x")
    qtbot.waitUntil(lambda: "db unreadable" in failed.status_label.text(), timeout=5000)
    assert failed.table.rowCount() == 0 and failed.btn_open.isEnabled() is False
    assert tr("aggregate_search.local.search_failed_detail").split("{")[0] in failed.status_label.text()


def test_panel_disabled_unavailable_and_default_settings(qtbot, monkeypatch) -> None:
    """配置禁用/无 DB 的可见状态；默认检索传入 search_settings 的 limit/snippet。"""
    disabled_cfg = _Cfg(enabled=False)
    disabled = _panel(qtbot, manager=SimpleNamespace(db=object(), cfg=disabled_cfg))
    disabled.start("x")
    assert disabled.status_label.text() == tr("aggregate_search.local.disabled")
    assert disabled.table.rowCount() == 0 and disabled._worker is None

    unavailable = _panel(qtbot, manager=None)
    unavailable.start("x")
    assert unavailable.status_label.text() == tr("aggregate_search.local.unavailable")

    seen: list[tuple[object, str, int, int]] = []

    def fake_search(db, query, *, limit, snippet_chars, **_kwargs):
        seen.append((db, query, limit, snippet_chars))
        return [LocalPdfHit("lin-9", "GB/T 9-2020", "透传", "现行", 2, "片段", "nine.pdf")]

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", fake_search)
    cfg = _Cfg(limit=7, snippet=66)
    db_marker = object()
    panel = _panel(qtbot, manager=SimpleNamespace(db=db_marker, cfg=cfg))
    panel.start("设置透传")
    qtbot.waitUntil(lambda: panel.table.rowCount() == 1, timeout=5000)
    assert seen == [(db_marker, "设置透传", 7, 66)]


def test_panel_selection_double_click_and_default_open(qtbot, tmp_path, monkeypatch) -> None:
    """按钮/双击按行打开；默认打开回调按 lineage_id 调 open_local_pdf（可注入观察）。"""
    hits = [
        {"lineage_id": "lin-a", "standard_number": "GB/T 1-2020", "file_name": "a.pdf", "page_no": 1},
        {"lineage_id": "lin-b", "standard_number": "GB/T 2-2020", "file_name": "b.pdf", "page_no": 2},
    ]
    opened: list[str] = []
    panel = _panel(qtbot, search_fn=lambda _q: hits, open_fn=lambda lineage: opened.append(lineage) or True)
    panel.start("x")
    qtbot.waitUntil(lambda: panel.table.rowCount() == 2, timeout=5000)
    panel.table.selectRow(1)
    panel.btn_open.click()
    panel.table.cellDoubleClicked.emit(0, 0)
    assert opened == ["lin-b", "lin-a"]

    calls: list[tuple[object, str, object]] = []

    def fake_open(db, lineage_id, config):
        calls.append((db, lineage_id, config))
        return True

    monkeypatch.setattr(aggregate_local_pdf, "open_local_pdf", fake_open)
    db_marker, cfg = object(), _Cfg(root=str(tmp_path))
    default_panel = _panel(qtbot, search_fn=lambda _q: hits, manager=SimpleNamespace(db=db_marker, cfg=cfg))
    default_panel.start("x")
    qtbot.waitUntil(lambda: default_panel.table.rowCount() == 2, timeout=5000)
    default_panel.btn_open.click()
    assert calls == [(db_marker, "lin-a", cfg)]


def test_panel_stop_discards_late_result(qtbot) -> None:
    """取消/关闭：运行中停止后显示已取消，迟到命中不落表。"""
    panel = _panel(
        qtbot,
        search_fn=lambda _q: time.sleep(0.15) or [{"lineage_id": "lin-late"}],
        open_fn=lambda _l: True,
    )
    panel.start("x")
    panel.stop()
    time.sleep(0.25)
    assert panel.table.rowCount() == 0
    assert panel.status_label.text() == tr("aggregate_search.local.cancelled")
    assert panel._worker is None


def test_panel_independent_cancel_button(qtbot) -> None:
    """P2-08：外部搜索无关时本地检索也有独立取消入口；取消后迟到结果丢弃。"""
    panel = _panel(
        qtbot,
        search_fn=lambda _q: time.sleep(0.25) or [{"lineage_id": "lin-late"}],
        open_fn=lambda _l: True,
    )
    panel.start("x")
    assert panel.btn_cancel_local.isVisible() is True
    assert panel.btn_refresh.isEnabled() is False
    panel.btn_cancel_local.click()
    assert panel.status_label.text() == tr("aggregate_search.local.cancelled")
    assert panel.table.rowCount() == 0
    assert panel.btn_cancel_local.isVisible() is False


def test_panel_timeout_shows_retryable_error(qtbot, monkeypatch) -> None:
    """P2-08：默认检索超时转可见错误并显示重试入口，不影响外部结果。"""
    from pilotstd.archive_pdf.b_search import SearchTimeoutError

    def timeout_search(*_args, **_kwargs):
        raise SearchTimeoutError("timeout")

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", timeout_search)
    panel = _panel(qtbot, manager=SimpleNamespace(db=object(), cfg=_Cfg()))
    panel.start("x")
    qtbot.waitUntil(lambda: panel.btn_retry.isVisible(), timeout=5000)
    assert tr("aggregate_search.local.timeout") in panel.status_label.text()
    assert panel.btn_refresh.isEnabled() is True


def test_i18n_labels_accessible_names_and_themes(qtbot, tmp_path, monkeypatch) -> None:
    """P2-03：三语标签/无障碍名称；四主题下构造本地/外部面板无异常且控件跟随主题。"""
    db, library, _source, _result = _seed(tmp_path, monkeypatch)
    try:
        manager = SimpleNamespace(db=db, cfg=_Cfg(root=str(library)))
        for locale in ("en", "zh_TW"):
            with language(locale):
                dialog = AggregateSearchDialog(None, manager=manager, service=_FakeService(_ok_result()))
                qtbot.addWidget(dialog)
                dialog.show()
                assert dialog.tabs.tabText(0) == tr("aggregate_search.view_external")
                assert dialog.tabs.tabText(1) == tr("aggregate_search.view_local")
                assert dialog.local_panel.title_label.text() == tr("aggregate_search.local.title")
                assert dialog.input.accessibleName() == tr("aggregate_search.title")
                assert dialog.local_panel.table.accessibleName() == tr("aggregate_search.local.title")
                assert dialog.result_table.accessibleName() == tr("aggregate_search.view_results")
                dialog.close()
        from pilotstd.ui.theme_state import THEME_KEYS, set_theme

        for theme in THEME_KEYS:
            set_theme(theme)
            dialog = AggregateSearchDialog(None, manager=manager, service=_FakeService(_ok_result()))
            qtbot.addWidget(dialog)
            dialog.show()
            assert dialog.local_panel.table.theme_name == theme
            dialog.close()
    finally:
        db.close()


def test_dialog_local_hits_survive_external_error_and_disabled(qtbot, tmp_path, monkeypatch) -> None:
    """对话框集成：外部失败/禁用时本地命中仍显示；关窗停本地线程。"""
    db, library, _source, _result = _seed(tmp_path, monkeypatch)
    try:
        cfg = _Cfg(root=str(library))
        manager = SimpleNamespace(db=db, cfg=cfg)
        for service in (
            _FakeService(error=RuntimeError("network down")),
            _FakeService(enabled=False),
        ):
            dialog = AggregateSearchDialog(None, manager=manager, service=service)
            qtbot.addWidget(dialog)
            dialog.show()
            dialog.input.setText(QUERY)
            dialog.start_search()
            qtbot.waitUntil(lambda: dialog.local_panel.table.rowCount() > 0, timeout=5000)
            assert dialog.local_panel.table.item(0, 0).text() == "GB/T 1-2020"
            dialog.close()
            assert dialog.local_panel._worker is None
    finally:
        db.close()


def test_dialog_local_failure_does_not_block_external(qtbot, tmp_path, monkeypatch) -> None:
    """本地检索失败只显示在本地分区；外部结果表与站点明细照常。"""
    db, library, _source, _result = _seed(tmp_path, monkeypatch)
    try:
        cfg = _Cfg(root=str(library))
        manager = SimpleNamespace(db=db, cfg=cfg)
        dialog = AggregateSearchDialog(None, manager=manager, service=_FakeService(_ok_result()))
        qtbot.addWidget(dialog)
        dialog.show()
        # 让本地检索在真实 DB 上抛出可见错误；外部仍返回预设结果。
        def local_boom(*_args, **_kwargs):
            raise RuntimeError("local boom")

        monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", local_boom)
        dialog.input.setText(QUERY)
        dialog.start_search()
        qtbot.waitUntil(lambda: "local boom" in dialog.local_panel.status_label.text(), timeout=5000)
        assert dialog.local_panel.table.rowCount() == 0
        assert dialog.result_table.rowCount() == 1
        assert dialog.site_table.rowCount() == 1
        dialog.close()
    finally:
        db.close()


def test_info_architecture_two_main_tabs_and_site_info_subtab(qtbot, tmp_path, monkeypatch) -> None:
    """P3-02：主标签只分外部/本地查询结果；站点信息是外部结果内的二级页签。"""
    db, library, _source, _result = _seed(tmp_path, monkeypatch)
    try:
        cfg = _Cfg(root=str(library))
        manager = SimpleNamespace(db=db, cfg=cfg)
        dialog = AggregateSearchDialog(None, manager=manager, service=_FakeService(_ok_result()))
        qtbot.addWidget(dialog)
        dialog.show()
        assert dialog.tabs.count() == 2
        assert dialog.tabs.tabText(0) == tr("aggregate_search.view_external")
        assert dialog.tabs.tabText(1) == tr("aggregate_search.view_local")
        assert dialog.external_tabs.count() == 2
        assert dialog.external_tabs.tabText(0) == tr("aggregate_search.view_results")
        assert dialog.external_tabs.tabText(1) == tr("aggregate_search.view_sites")
        assert dialog.tabs.widget(0).isAncestorOf(dialog.site_table) is True

        dialog.input.setText(QUERY)
        dialog.start_search()
        qtbot.waitUntil(lambda: dialog.local_panel.table.rowCount() > 0, timeout=5000)
        assert dialog.result_table.rowCount() == 1
        assert dialog.site_table.rowCount() == 1
        dialog.external_tabs.setCurrentIndex(1)
        assert dialog.external_tabs.currentWidget().isAncestorOf(dialog.site_table) is True
        dialog.close()
    finally:
        db.close()


def test_panel_retry_after_error_and_refresh_without_reopen(qtbot) -> None:
    """P3-07/P2-09：失败可重试；命中后可刷新看到新索引，不需重开窗口。"""
    calls: list[str] = []

    def search(query: str):
        calls.append(query)
        if len(calls) == 1:
            raise RuntimeError("db busy")
        if len(calls) == 2:
            return [{"lineage_id": "lin-a", "file_name": "a.pdf"}]
        return [
            {"lineage_id": "lin-a", "file_name": "a.pdf"},
            {"lineage_id": "lin-b", "file_name": "b.pdf"},
        ]

    panel = _panel(qtbot, search_fn=search, open_fn=lambda _l: True)
    panel.start("x")
    qtbot.waitUntil(lambda: panel.btn_retry.isVisible(), timeout=5000)
    assert panel.btn_retry.isEnabled() is True
    assert panel.table.rowCount() == 0
    panel.btn_retry.click()
    qtbot.waitUntil(lambda: panel.table.rowCount() == 1, timeout=5000)
    assert panel.btn_retry.isVisible() is False
    assert calls == ["x", "x"]
    panel.btn_refresh.click()
    qtbot.waitUntil(lambda: panel.table.rowCount() == 2, timeout=5000)
    assert calls == ["x", "x", "x"]
    assert panel.table.item(1, 0).text() == "b.pdf"


def test_panel_status_localized_and_tooltips_cover_truncated_columns(qtbot) -> None:
    """P2-04/P3-08：状态按三语显示；名称/文件名截断时可从 tooltip 读取完整值。"""
    hits = [
        {
            "lineage_id": "lin-z",
            "standard_number": "GB/T 9999-2026",
            "standard_name": "非常长的标准名称用于验证截断列仍可读取完整值",
            "status": "现行",
            "file_name": "一个很长很长的归档文件名称用于验证tooltip.pdf",
            "page_no": 2,
        }
    ]
    panel = _panel(qtbot, search_fn=lambda _q: hits, open_fn=lambda _l: True)
    with language("en"):
        panel.start("x")
        qtbot.waitUntil(lambda: panel.table.rowCount() == 1, timeout=5000)
        assert panel.table.item(0, 2).text() == "Active"
        assert panel.table.item(0, 1).toolTip() == hits[0]["standard_name"]
        assert panel.table.item(0, 5).toolTip() == hits[0]["file_name"]


def test_panel_timeout_detail_localized_in_worker_thread(qtbot, monkeypatch) -> None:
    """P2-03/P3-07：worker 线程超时详情继承 UI 语言，en/zh_TW 不再回落 zh_CN。"""
    from pilotstd.archive_pdf.b_search import SearchTimeoutError

    def timeout_search(*_args, **_kwargs):
        raise SearchTimeoutError("timeout")

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", timeout_search)
    for locale in ("en", "zh_TW"):
        with language(locale):
            panel = _panel(qtbot, manager=SimpleNamespace(db=object(), cfg=_Cfg()))
            panel.start("x")
            qtbot.waitUntil(lambda: panel.btn_retry.isVisible(), timeout=5000)
            expected = tr("aggregate_search.local.timeout")
            assert expected in panel.status_label.text()
            if locale == "en":
                assert "本地正文检索超时" not in panel.status_label.text()
            panel.stop()


def test_panel_default_search_records_win_metric_without_raw_query(qtbot, tmp_path, monkeypatch) -> None:
    """Win 真实默认检索路径记录 source=win 的脱敏指标；不含查询原文/片段/路径。"""
    db, library, _source, _result = _seed(tmp_path, monkeypatch)
    try:
        panel = _panel(qtbot, manager=SimpleNamespace(db=db, cfg=_Cfg(root=str(library))))
        panel.start(QUERY)
        qtbot.waitUntil(lambda: panel.table.rowCount() == 1, timeout=5000)
        log = load_metrics()
        assert log.file_present is True and len(log.records) == 1
        record = log.records[0]
        assert record["source"] == "win" and record["outcome"] == "ok"
        assert record["query_chars"] == 9 and record["term_lengths"] == [7, 1]
        assert record["is_single_char"] is False and record["is_short_word"] is True
        assert record["matched_pages"] >= 1 and record["returned_hits"] == 1
        assert str(tmp_path) in str(metrics_path()), "测试指标路径应隔离在临时目录"
        raw = metrics_path().read_text(encoding="utf-8")
        for sensitive in ("Article", "sample.pdf", "S08.pdf", str(tmp_path)):
            assert sensitive not in raw
    finally:
        db.close()
