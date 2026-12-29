# tests/gui/test_aggregate_local_pdf_states.py
"""P2-07 状态矩阵（真实入口）：空索引/多页/无元数据/作业/禁用/缺文件/越界/超时/错误。

全部用例使用真实 ``AggregateSearchDialog`` + 真实 SQLite（``Database``）+ 真实
``index_pdf``（建 lineage/作业/文本索引）+ 真实 ``b_search``；外部聚合仅用
``FakeExternalService`` 隔离网络。每个状态输出脱敏 UI 快照到 ``state-matrix.json``
（由证据目录脚本聚合）：只记标签/列/行/状态/页码/tooltip/可访问名/按钮可见可用；
**片段列只记长度**；不记临时路径/正文。作业行是**受控合成**（非 p2-06 真实回填）。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt  # noqa: E402

from pilotstd.archive_pdf.b_coverage import local_pdf_coverage  # noqa: E402
from pilotstd.archive_pdf.b_search import SearchTimeoutError  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.i18n import _ as tr  # noqa: E402
from pilotstd.ui.pages import aggregate_local_pdf  # noqa: E402
from pilotstd.ui.pages import aggregate_local_pdf_support as support  # noqa: E402
from pilotstd.ui.pages.aggregate_local_pdf_support import open_local_pdf, resolve_local_pdf_path  # noqa: E402
from pilotstd.ui.pages.aggregate_search import AggregateSearchDialog  # noqa: E402
from tests.gui.helpers.aggregate_local_pdf_evidence import (  # noqa: E402
    LONG_FILE_NAME,
    LONG_NAMED_FILE_NAME,
    LONG_STD_NAME,
    QUERY,
    SYNTHETIC_ERROR,
    EvidenceConfig,
    FakeExternalService,
    dialog_snapshot,
    empty_external_result,
    index_document,
    insert_archive_job,
    insert_file_index,
    make_pdf,
    ok_external_result,
    raw_key_hits,
    record_checks,
    sql_counts,
    tooltip_mismatches,
)


@pytest.fixture(autouse=True)
def _auto_handle_qt_dialogs():
    """覆盖 conftest 自动关窗器：状态矩阵需要真实对话框保持打开。"""
    yield


# ── 通用辅助 ─────────────────────────────────────────────────────────


def _eq(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def _true(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)


def _new_db(tmp_path, name: str) -> Database:
    return Database(str(tmp_path / name))


def _add_doc(
    db: Database,
    library,
    file_name: str,
    *,
    pages: int = 1,
    indexed: bool = True,
    **meta: Any,
) -> tuple[Any, Any]:
    """合成 PDF + 真实 file_index（+ 真实 index_pdf）；返回 (path, BIndexResult|None)。"""
    path = library / file_name
    make_pdf(path, pages)
    insert_file_index(db, path, **meta)
    result = index_document(db, path) if indexed else None
    return path, result


def _new_dialog(qtbot, db: Database, cfg: EvidenceConfig, service: FakeExternalService | None = None):
    service = service if service is not None else FakeExternalService(ok_external_result())
    dialog = AggregateSearchDialog(None, manager=SimpleNamespace(db=db, cfg=cfg), service=service)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(30)
    return dialog, service


def _enter_query(qtbot, dialog: AggregateSearchDialog, query: str = QUERY) -> None:
    dialog.input.setFocus()
    dialog.input.setText(query)
    qtbot.keyClick(dialog.input, Qt.Key.Key_Return)


def _local_tab(qtbot, dialog: AggregateSearchDialog) -> None:
    dialog.tabs.setCurrentIndex(1)
    qtbot.wait(20)


def _wait_hits(qtbot, dialog: AggregateSearchDialog, rows: int = 1, timeout: int = 15000) -> None:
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


def _wait_retry(qtbot, dialog: AggregateSearchDialog, timeout: int = 15000) -> None:
    panel = dialog.local_panel

    def _done() -> bool:
        return (
            panel.btn_retry.isVisible()
            and panel.btn_retry.isEnabled()
            and dialog.result_table.rowCount() == 1
            and panel._worker is None
            and not panel._searching
            and dialog._worker is None
            and not dialog._searching
        )

    qtbot.waitUntil(_done, timeout=timeout)


def _coverage_text(
    *, indexed: int, total: int, pages: int, completed: int, partial: int = 0, skipped: int = 0,
    failed: int = 0, pending: int = 0, processing: int = 0,
) -> str:
    return tr("aggregate_search.local.coverage_summary").format(
        indexed=indexed,
        total=total,
        pages=pages,
        completed=completed,
        partial=partial,
        skipped=skipped,
        failed=failed,
        pending=pending,
        processing=processing,
    )


def _snippet_has_query(table, row: int, query: str = QUERY) -> None:
    item = table.item(row, 4)
    text = item.text() if item is not None else ""
    if not text or query not in text:
        raise AssertionError(f"snippet row {row}: len={len(text)} query_present={query in text}")


# ── a. 空索引（无文档）───────────────────────────────────────────────


def test_state_a_empty_index(qtbot, tmp_path, monkeypatch) -> None:
    """空索引：本地 0 命中/未命中、打开禁用、覆盖率 0/0；外部结果与空占位正常。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-a.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        idle = dialog_snapshot(dialog)

        _enter_query(qtbot, dialog)
        qtbot.waitUntil(
            lambda: panel.status_label.text() == tr("aggregate_search.local.empty")
            and panel.coverage_label.isVisible()
            and dialog.result_table.rowCount() == 1
            and panel._worker is None
            and not panel._searching
            and dialog._worker is None
            and not dialog._searching,
            timeout=15000,
        )
        after_search = dialog_snapshot(dialog)
        raw_after = raw_key_hits(dialog)

        # 外部占位：外部站点正常但无匹配 → 外部空状态面板仍正常显示；本地保持未命中。
        service.result = empty_external_result()
        _enter_query(qtbot, dialog)
        qtbot.waitUntil(
            lambda: dialog.result_table.rowCount() == 0
            and not dialog.state_panel.isHidden()
            and dialog.state_title.text() == tr("aggregate_search.empty")
            and panel.status_label.text() == tr("aggregate_search.local.empty")
            and panel.coverage_label.isVisible()
            and panel._worker is None
            and not panel._searching
            and dialog._worker is None
            and not dialog._searching,
            timeout=15000,
        )
        dialog.tabs.setCurrentIndex(0)  # 外部页签可见以断言空态占位
        qtbot.wait(30)
        after_external_empty = dialog_snapshot(dialog)
        raw_after += raw_key_hits(dialog)
        zero_coverage = _coverage_text(indexed=0, total=0, pages=0, completed=0)
        summary_ok = tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20)

        checks = [
            (
                "空闲态：本地空闲提示、0 行、打开禁用、重试隐藏、覆盖率隐藏、覆盖范围提示可见",
                lambda: (
                    _eq(idle["local"]["status"]["text"], tr("aggregate_search.local.idle"), "idle status"),
                    _eq(idle["local"]["table"]["row_count"], 0, "idle rows"),
                    _eq(idle["local"]["count"]["text"], "", "idle count"),
                    _eq(idle["local"]["buttons"]["open"]["enabled"], False, "idle open disabled"),
                    _eq(idle["local"]["buttons"]["retry"]["visible"], False, "idle retry hidden"),
                    _eq(idle["local"]["coverage"]["visible"], False, "idle coverage hidden"),
                    _eq(idle["local"]["scope_hint"]["visible"], True, "idle scope hint visible"),
                ),
            ),
            (
                "空索引检索：本地未命中文案、0 命中、打开禁用、重试隐藏、计数 0",
                lambda: (
                    _eq(
                        after_search["local"]["status"]["text"],
                        tr("aggregate_search.local.empty"),
                        "empty status",
                    ),
                    _eq(after_search["local"]["table"]["row_count"], 0, "empty rows"),
                    _eq(
                        after_search["local"]["count"]["text"],
                        tr("aggregate_search.local.count").format(n=0),
                        "empty count",
                    ),
                    _eq(after_search["local"]["buttons"]["open"]["enabled"], False, "empty open disabled"),
                    _eq(after_search["local"]["buttons"]["retry"]["visible"], False, "empty retry hidden"),
                    _eq(after_search["local"]["worker_active"], False, "empty no local worker"),
                ),
            ),
            (
                "空索引覆盖率显示 0/0、页 0、B 作业全 0",
                lambda: (
                    _eq(after_search["local"]["coverage"]["visible"], True, "empty coverage visible"),
                    _eq(after_search["local"]["coverage"]["text"], zero_coverage, "empty coverage text"),
                ),
            ),
            (
                "外部结果不被空索引阻断：结果 1 行、站点 1 行、摘要正常、空态面板隐藏",
                lambda: (
                    _eq(after_search["external"]["result_table"]["row_count"], 1, "external result rows"),
                    _eq(after_search["external"]["site_table"]["row_count"], 1, "external site rows"),
                    _eq(after_search["external"]["status"]["text"], summary_ok, "external summary"),
                    _eq(after_search["external"]["state"]["visible"], False, "external state hidden"),
                ),
            ),
            (
                "外部空占位仍正常：站点正常但无匹配 → 空态标题/提示显示，本地仍未命中",
                lambda: (
                    _eq(after_external_empty["external"]["result_table"]["row_count"], 0, "ext empty rows"),
                    _eq(after_external_empty["external"]["state"]["visible"], True, "ext state visible"),
                    _eq(
                        after_external_empty["external"]["state"]["title"],
                        tr("aggregate_search.empty"),
                        "ext empty title",
                    ),
                    _eq(
                        after_external_empty["external"]["state"]["hint"],
                        tr("aggregate_search.empty_hint"),
                        "ext empty hint",
                    ),
                    _eq(
                        after_external_empty["local"]["status"]["text"],
                        tr("aggregate_search.local.empty"),
                        "local still empty",
                    ),
                    _eq(after_external_empty["local"]["table"]["row_count"], 0, "local still 0 rows"),
                ),
            ),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "a-empty-index",
                "title": "空索引（无文档）",
                "expected": "空 DB：本地未命中/0 命中/打开禁用/重试隐藏/覆盖率 0/0；外部结果与外部空占位仍正常",
                "entry": "AggregateSearchDialog（真实空 SQLite + 真实 b_search 默认搜索回调；外部 FakeService）",
                "actual": {
                    "idle": idle,
                    "after_search": after_search,
                    "after_external_empty": after_external_empty,
                    "service_calls": list(service.calls),
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── b. 多页命中（真实 3 页合成 PDF）──────────────────────────────────


def test_state_b_multipage_hits(qtbot, tmp_path, monkeypatch) -> None:
    """3 页合成 PDF 真实索引：搜索命中页 1/2/3，页码列显示不同页；计数/覆盖/打开正确。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-b.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    path, result = _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=3,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="测试标准",
        status="现行",
    )
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=3)
        snap = dialog_snapshot(dialog)
        table = panel.table
        pages_in_db = [
            int(row["page_no"])
            for row in db.fetchall(
                "SELECT page_no FROM archive_pdf_text_index WHERE lineage_id=? ORDER BY page_no",
                (result.lineage_id,),
            )
        ]
        job_statuses = db.fetchall("SELECT status, COUNT(*) AS n FROM archive_pdf_job GROUP BY status")
        raw_after = raw_key_hits(dialog)

        def _page_column() -> None:
            cells = [table.item(row, 3).text() for row in range(table.rowCount())]
            _eq(
                cells,
                [tr("aggregate_search.local.page").format(n=1), tr("aggregate_search.local.page").format(n=2),
                 tr("aggregate_search.local.page").format(n=3)],
                "page cells",
            )
            _eq(pages_in_db, [1, 2, 3], "DB text_index pages")

        def _hit_cells() -> None:
            _eq(table.rowCount(), 3, "rows")
            _eq([table.item(row, 0).text() for row in range(3)], ["GB/T 1-2020"] * 3, "titles")
            _eq([table.item(row, 1).text() for row in range(3)], ["测试标准"] * 3, "names")
            _eq([table.item(row, 2).text() for row in range(3)], ["现行"] * 3, "statuses")
            _eq([table.item(row, 5).text() for row in range(3)], ["GB_T_1-2020.pdf"] * 3, "file names")
            for row in range(3):
                _snippet_has_query(table, row)

        def _count_and_open() -> None:
            _eq(
                panel.count_label.text(),
                tr("aggregate_search.local.count").format(n=3),
                "count label",
            )
            _eq(panel.btn_open.isEnabled(), True, "open enabled")
            _eq(panel.table.currentRow(), 0, "first row selected")
            _eq(snap["local"]["buttons"]["open"]["visible"], True, "open visible")

        def _coverage() -> None:
            _eq(
                panel.coverage_label.text(),
                _coverage_text(indexed=1, total=1, pages=3, completed=1),
                "coverage label",
            )
            _eq(panel.coverage_label.isVisible(), True, "coverage visible")
            _eq(job_statuses, [{"status": "COMPLETED", "n": 1}], "DB job rows")

        def _external_unaffected() -> None:
            _eq(snap["external"]["result_table"]["row_count"], 1, "external rows")
            _eq(snap["external"]["site_table"]["row_count"], 1, "site rows")
            _eq(
                snap["external"]["status"]["text"],
                tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20),
                "external summary",
            )
            _eq(service.calls, [QUERY], "external calls")

        checks = [
            ("3 页合成 PDF 经真实 index_pdf 建 3 条文本索引（页 1/2/3）", _page_column),
            ("命中 3 行：标题/名称/状态/文件名一致，片段包含查询词（只记长度）", _hit_cells),
            ("计数 3 条、首行选中、打开按钮可用且可见", _count_and_open),
            ("覆盖率：1/1 份、3 页、B 作业 COMPLETED=1，与 DB 一致", _coverage),
            ("外部结果仍 1 行/1 站点、摘要正常（互不阻断）", _external_unaffected),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "b-multipage-hits",
                "title": "多页命中：3 页合成 PDF，搜索命中页 1/2/3（不同页码）",
                "expected": "真实 3 页索引 → 3 行命中，页码列分别为第 1/2/3 页；计数 3、打开可用、覆盖率 3 页",
                "entry": "AggregateSearchDialog（真实 DB + 真实 index_pdf(3 页合并 PDF) + 真实 b_search）",
                "actual": {
                    "after_search": snap,
                    "db_text_index_pages": pages_in_db,
                    "db_job_statuses": job_statuses,
                    "lineage_active": bool(result.lineage_id),
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── c. 无元数据 + 超长文件名 + 长名称 ────────────────────────────────


def test_state_c_no_metadata_and_long_values(qtbot, tmp_path, monkeypatch) -> None:
    """无元数据长文件名回退；长名称/文件名/标题完整值与 tooltip；无原始 key、无截断不可读。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-c.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    no_meta_path, _ = _add_doc(db, library, LONG_FILE_NAME, pages=1, status="现行")
    long_path, _ = _add_doc(
        db,
        library,
        LONG_NAMED_FILE_NAME,
        pages=1,
        logical_code="GB/T",
        number=12345,
        year=2026,
        std_name=LONG_STD_NAME,
        status="废止",
    )
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=2)
        snap = dialog_snapshot(dialog)
        table = panel.table
        raw_after = raw_key_hits(dialog)
        tooltip_problems = tooltip_mismatches(table, snippet_cols=(4,))

        def _row_no_meta() -> None:
            _eq(table.rowCount(), 2, "rows")
            _eq(table.item(0, 0).text(), LONG_FILE_NAME, "fallback title")
            _eq(table.item(0, 0).toolTip(), LONG_FILE_NAME, "fallback title tooltip")
            _eq(table.item(0, 1).text(), "", "no-metadata name cell empty")
            _eq(table.item(0, 1).toolTip(), "", "no-metadata name tooltip empty")
            _eq(table.item(0, 2).text(), "现行", "no-metadata status still shown")
            _eq(table.item(0, 2).toolTip(), "现行", "status tooltip")
            _eq(
                table.item(0, 3).text(),
                tr("aggregate_search.local.page").format(n=1),
                "page text",
            )
            _eq(table.item(0, 3).toolTip(), table.item(0, 3).text(), "page tooltip")
            _eq(table.item(0, 5).text(), "", "file column deduped when title is filename")
            _eq(table.item(0, 5).toolTip(), "", "deduped file tooltip empty")
            _snippet_has_query(table, 0)

        def _row_long_metadata() -> None:
            _eq(table.item(1, 0).text(), "GB/T 12345-2026", "standard number title")
            _eq(table.item(1, 1).text(), LONG_STD_NAME, "long name full cell")
            _eq(table.item(1, 1).toolTip(), LONG_STD_NAME, "long name full tooltip")
            _eq(table.item(1, 5).text(), LONG_NAMED_FILE_NAME, "long file full cell")
            _eq(table.item(1, 5).toolTip(), LONG_NAMED_FILE_NAME, "long file full tooltip")
            _eq(table.item(1, 2).text(), "已废止", "raw 废止 → 已废止")
            _eq(table.item(1, 2).toolTip(), "已废止", "status tooltip localized")
            _snippet_has_query(table, 1)

        def _all_tooltips() -> None:
            if tooltip_problems:
                raise AssertionError(f"tooltip problems: {tooltip_problems[:8]}")
            for row in range(table.rowCount()):
                for col in range(table.columnCount()):
                    item = table.item(row, col)
                    if item is None:
                        continue
                    if item.text():
                        _true(item.toolTip() == item.text(), f"r{row}c{col} missing full tooltip")
                    else:
                        _eq(item.toolTip(), "", f"r{row}c{col} empty cell tooltip")

        def _no_truncated_unreadable() -> None:
            for row, text in ((0, LONG_FILE_NAME), (1, LONG_STD_NAME), (1, LONG_NAMED_FILE_NAME)):
                col = 0 if text == LONG_FILE_NAME else (1 if text == LONG_STD_NAME else 5)
                item = table.item(row, col)
                _eq(item.text(), text, f"full text r{row}c{col}")
                _true("…" not in item.text(), f"ellipsis in data r{row}c{col}")
                _eq(item.toolTip(), text, f"full tooltip r{row}c{col}")
                _true(
                    table.fontMetrics().horizontalAdvance(item.text()) > table.columnWidth(col),
                    f"r{row}c{col} is not narrower than its text (truncation not exercised)",
                )

        def _coverage() -> None:
            _eq(
                panel.coverage_label.text(),
                _coverage_text(indexed=2, total=2, pages=2, completed=2),
                "coverage label",
            )

        checks = [
            ("无元数据：标题回退完整长文件名；名称/文件名列为空（去重）且无 tooltip", _row_no_meta),
            ("长名称/长文件名/标准号：单元格与 tooltip 均为完整值；废止→已废止", _row_long_metadata),
            ("所有非空单元格 tooltip=完整值；空单元格无 tooltip（片段只校验长度一致性）", _all_tooltips),
            ("长标题/名称/文件名确实超出列宽但数据不截断、tooltip 完整可读", _no_truncated_unreadable),
            ("真实 DB 覆盖率：2/2 份、2 页、COMPLETED=2", _coverage),
            ("无 i18n 原始 key / 无占位符泄漏", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "c-no-metadata-long-filename",
                "title": "无元数据 + 超长文件名/长名称（tooltip 完整值）",
                "expected": (
                    "标题回退长文件名；名称/文件名空且有去重；长名称/文件名 tooltip 为完整值；"
                    "无 key、无不可读截断"
                ),
                "entry": "AggregateSearchDialog（真实 DB + 真实 index_pdf；file_index 标准号/名称为空 + 超长文件名）",
                "actual": {
                    "after_search": snap,
                    "tooltip_problems": tooltip_problems,
                    "snippet_policy": "snippet column text only as length in snapshot; no body text stored",
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── d. PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 作业（受控合成）─────


def test_state_d_jobs_and_coverage(qtbot, tmp_path, monkeypatch) -> None:
    """受控作业行：覆盖率标签各状态计数与独立 SQL / local_pdf_coverage 一致。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-d.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _path_a, result = _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="已索引样本",
        status="现行",
    )
    # 第二份 PDF 仅有 file_index（未建文本索引）→ 分母 +1、分子不变。
    _add_doc(
        db,
        library,
        "GB_T_2-2020.pdf",
        pages=1,
        indexed=False,
        logical_code="GB/T",
        number=2,
        year=2020,
        std_name="未索引样本",
        status="现行",
    )
    synthetic_job_ids: list[str] = []
    for seq, status in enumerate(("PARTIAL", "FAILED", "PENDING", "PROCESSING", "SKIPPED"), start=1):
        synthetic_job_ids.append(
            insert_archive_job(db, lineage_id=result.lineage_id, seq=seq, status=status)
        )
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=1)
        snap = dialog_snapshot(dialog)
        sql = sql_counts(db)
        coverage = local_pdf_coverage(db).to_dict()
        raw_after = raw_key_hits(dialog)
        expected_jobs = {
            "pending": 1,
            "processing": 1,
            "completed": 1,
            "partial": 1,
            "skipped": 1,
            "failed": 1,
        }
        expected_label = _coverage_text(
            indexed=1,
            total=2,
            pages=1,
            completed=1,
            partial=1,
            skipped=1,
            failed=1,
            pending=1,
            processing=1,
        )

        def _sql_expected() -> None:
            _eq(sql["total_active_pdfs"], 2, "SQL total active PDFs")
            _eq(sql["indexed_active_pdfs"], 1, "SQL indexed active PDFs")
            _eq(sql["unindexed_active_pdfs"], 1, "SQL unindexed active PDFs")
            _eq(sql["indexed_pages"], 1, "SQL indexed pages")
            _eq(sql["jobs"], expected_jobs, "SQL job counts")

        def _coverage_snapshot() -> None:
            for key in ("total_active_pdfs", "indexed_active_pdfs", "unindexed_active_pdfs", "indexed_pages"):
                _eq(coverage[key], sql[key], f"local_pdf_coverage.{key}")
            _eq(coverage["jobs"], expected_jobs, "local_pdf_coverage.jobs")

        def _ui_label() -> None:
            _eq(panel.coverage_label.isVisible(), True, "coverage visible")
            _eq(panel.coverage_label.text(), expected_label, "coverage label")
            _eq(snap["local"]["coverage"]["text"], expected_label, "snapshot coverage text")

        def _hits_unaffected() -> None:
            _eq(panel.table.rowCount(), 1, "hit rows")
            _eq(panel.table.item(0, 0).text(), "GB/T 1-2020", "hit title")
            _eq(panel.btn_open.isEnabled(), True, "open enabled")
            _eq(service.calls, [QUERY], "external calls")
            _eq(snap["external"]["result_table"]["row_count"], 1, "external rows")

        def _jobs_are_synthetic() -> None:
            _eq(len(synthetic_job_ids), 5, "synthetic jobs inserted")
            _true(all(len(job_id) == 26 for job_id in synthetic_job_ids), "job_id length 26")
            _eq(sql["jobs"]["completed"], 1, "only index_pdf COMPLETED job")

        checks = [
            ("独立 SQL：total=2/indexed=1/unindexed=1/pages=1，jobs 各状态=1", _sql_expected),
            ("local_pdf_coverage 快照与 SQL 完全一致（含各作业状态）", _coverage_snapshot),
            ("UI 覆盖率标签计数：完成1/部分1/跳过1/失败1/待处理1/处理中1（与 SQL 一致）", _ui_label),
            ("本地命中/打开/外部结果不受作业状态影响", _hits_unaffected),
            ("作业行确认为受控合成（5 个 26 位 job_id；真实 COMPLETED 仅 1）", _jobs_are_synthetic),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "d-jobs-partial-failed",
                "title": "PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 作业：覆盖率计数",
                "expected": (
                    "受控 DB：2 份 active PDF（1 已索引/1 未索引）、1 页；"
                    "COMPLETED/PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 各 1；标签与 SQL 一致"
                ),
                "entry": "AggregateSearchDialog（真实 DB + 真实 index_pdf COMPLETED + 5 条受控 archive_pdf_job 行）",
                "synthetic_jobs_note": (
                    "作业行由 harness 合成（非 p2-06 真实回填 28 COMPLETED + 2 PARTIAL）；"
                    "真实回填见 p2-06-backfill/p2-06-backfill-report.md §6"
                ),
                "actual": {
                    "after_search": snap,
                    "sql_counts": sql,
                    "coverage_snapshot": coverage,
                    "expected_jobs": expected_jobs,
                    "expected_label": expected_label,
                    "synthetic_job_ids": synthetic_job_ids,
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── e. archive_pdf.search.enabled=false（本地禁用；外部不阻断）──────


def test_state_e_search_disabled(qtbot, tmp_path, monkeypatch) -> None:
    """禁用态：本地禁用文案/0 命中/打开禁用/重试隐藏/不启动 worker；外部结果正常。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-e.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="禁用样本",
        status="现行",
    )
    search_calls = {"n": 0}
    original_search = aggregate_local_pdf.search_local_pdf_text

    def _spy(*args, **kwargs):
        search_calls["n"] += 1
        return original_search(*args, **kwargs)

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _spy)
    cfg = EvidenceConfig(enabled=False, root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        idle = dialog_snapshot(dialog)
        _enter_query(qtbot, dialog)
        qtbot.waitUntil(
            lambda: panel.status_label.text() == tr("aggregate_search.local.disabled")
            and dialog.result_table.rowCount() == 1
            and panel._worker is None
            and dialog._worker is None
            and not dialog._searching,
            timeout=15000,
        )
        qtbot.wait(30)
        snap = dialog_snapshot(dialog)
        raw_after = raw_key_hits(dialog)
        summary_ok = tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20)

        def _idle() -> None:
            _eq(idle["local"]["status"]["text"], tr("aggregate_search.local.idle"), "idle status")
            _eq(idle["local"]["table"]["row_count"], 0, "idle rows")

        def _disabled_local() -> None:
            _eq(
                panel.status_label.text(),
                tr("aggregate_search.local.disabled"),
                "disabled status",
            )
            _eq(panel.table.rowCount(), 0, "disabled rows")
            _eq(panel.count_label.text(), "", "disabled count")
            _eq(panel.btn_open.isEnabled(), False, "disabled open")
            _eq(panel.btn_retry.isVisible(), False, "disabled retry hidden")
            _eq(panel.btn_retry.isEnabled(), True, "retry enabled property while hidden (implementation)")
            _eq(panel.coverage_label.isVisible(), False, "disabled coverage hidden")
            _eq(panel.hint_label.text(), "", "disabled hint empty")
            _eq(panel.scope_label.isVisible(), True, "disabled scope hint visible")
            _eq(panel._worker is None, True, "disabled no local worker")
            _eq(search_calls["n"], 0, "disabled must not call search_local_pdf_text")
            _eq(panel._searching, False, "disabled not searching")
        def _external_unblocked() -> None:
            _eq(service.calls, [QUERY], "external calls")
            _eq(snap["external"]["result_table"]["row_count"], 1, "external result rows")
            _eq(snap["external"]["site_table"]["row_count"], 1, "external site rows")
            _eq(snap["external"]["status"]["text"], summary_ok, "external summary")
            _eq(snap["search"]["btn_search"]["enabled"], True, "search button re-enabled")
            _eq(snap["external"]["state"]["visible"], False, "external state hidden")
        def _coverage_hidden() -> None:
            _eq(snap["local"]["coverage"]["visible"], False, "coverage hidden")
            _eq(snap["local"]["coverage"]["text"], "", "coverage text cleared")
        checks = [
            ("禁用前空闲态正常（未发起任何检索）", _idle),
            ("禁用态：本地禁用文案、0 命中、打开禁用、重试隐藏、覆盖率隐藏、无 worker/未调用检索", _disabled_local),
            ("外部结果不被本地禁用阻断：1 行/1 站点/摘要正常/搜索按钮恢复可用", _external_unblocked),
            ("覆盖率行隐藏且文本清空（不显示旧数据）", _coverage_hidden),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "e-search-disabled",
                "title": "archive_pdf.search.enabled=false：本地禁用态；外部不被阻断",
                "expected": "禁用文案/0 命中/打开禁用/重试隐藏/覆盖率隐藏/不启动 worker、不调用检索；外部结果仍正常",
                "entry": (
                    "AggregateSearchDialog（真实 DB 与已索引 PDF，但 cfg archive_pdf.search.enabled=false；"
                    "真实 b_search 未被调用）"
                ),
                "actual": {
                    "idle": idle,
                    "after_search": snap,
                    "local_search_calls": search_calls["n"],
                    "service_calls": list(service.calls),
                    "retry_enabled_while_hidden": snap["local"]["buttons"]["retry"]["enabled"],
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── f. 缺失文件：先命中后删除 PDF，打开失败 ─────────────────────────


def test_state_f_missing_file_open(qtbot, tmp_path, monkeypatch) -> None:
    """先有命中，删除临时 PDF 后点击打开：可见失败、不调查看器、不崩、命中表保留。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-f.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    source, result = _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="缺失样本",
        status="现行",
    )
    viewer_calls: list[str] = []
    monkeypatch.setattr(support, "_open_with_desktop", lambda path: viewer_calls.append(path) or True)
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=1)
        before = dialog_snapshot(dialog)
        _eq(before["local"]["table"]["row_count"], 1, "hit before deleting file")
        _eq(panel.btn_open.isEnabled(), True, "open enabled before deleting file")

        source.unlink()
        _eq(source.exists(), False, "temp PDF removed")
        resolved = resolve_local_pdf_path(db, result.lineage_id, cfg)
        direct_open = open_local_pdf(db, result.lineage_id, cfg, opener=lambda p: viewer_calls.append(p) or True)
        qtbot.mouseClick(panel.btn_open, Qt.MouseButton.LeftButton)
        qtbot.wait(30)
        after = dialog_snapshot(dialog)
        raw_after = raw_key_hits(dialog)
        expected_status = (
            f"{tr('aggregate_search.local.open_failed')}\n{tr('aggregate_search.local.open_failed_hint')}"
        )

        def _validation() -> None:
            _eq(resolved, None, "resolve_local_pdf_path after file removal")
            _eq(direct_open, False, "open_local_pdf after file removal")
            _eq(viewer_calls, [], "viewer boundary must not be called")
        def _visible_failure() -> None:
            _eq(panel.status_label.text(), expected_status, "open failure status")
            _eq(panel.status_label.isVisible(), True, "status visible")
            _true(tr("aggregate_search.local.open_failed") in panel.status_label.text(), "open_failed text")
            _true(tr("aggregate_search.local.open_failed_hint") in panel.status_label.text(), "open_failed_hint text")
            _eq(panel.btn_open.isEnabled(), True, "open remains enabled for retry after failure")
        def _no_crash_state() -> None:
            _eq(dialog.isVisible(), True, "dialog still visible")
            _eq(panel.table.rowCount(), 1, "hit row retained")
            _eq(panel.table.item(0, 0).text(), "GB/T 1-2020", "hit title retained")
            _eq(panel.table.item(0, 2).text(), "现行", "status retained")
            _eq(panel.table.item(0, 5).text(), "GB_T_1-2020.pdf", "filename retained")
            _eq(panel.count_label.text(), tr("aggregate_search.local.count").format(n=1), "count retained")
            _eq(service.calls, [QUERY], "external calls unchanged")
            _eq(after["external"]["result_table"]["row_count"], 1, "external rows unchanged")
        def _no_viewer() -> None:
            _eq(viewer_calls, [], "viewer calls after UI click")
            _eq(after["local"]["worker_active"], False, "open must not start search worker")
        checks = [
            ("删除后真实校验：resolve=None、open_local_pdf=False、查看器边界未调用", _validation),
            ("点击打开后可见失败提示（open_failed + open_failed_hint）；打开按钮仍可用于重试", _visible_failure),
            ("不崩溃、命中表/计数/状态保留；外部结果不变", _no_crash_state),
            ("UI 打开失败后查看器调用数仍为 0，未启动本地检索 worker", _no_viewer),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "f-missing-file-open",
                "title": "缺失文件：先有命中，删除临时 PDF 后打开失败",
                "expected": "删除文件后打开 → 本地可见失败提示（两行文案）、不调用系统查看器、不崩溃、表保留",
                "entry": (
                    "AggregateSearchDialog（真实 DB + 真实 index_pdf + 真实 b_search；"
                    "仅查看器边界被替换为记录桩）"
                ),
                "actual": {
                    "before_open": before,
                    "after_open": after,
                    "temp_pdf_exists_after": source.exists(),
                    "viewer_calls": len(viewer_calls),
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── g. 越界路径：DB current_path 指向库根之外 ────────────────────────


def test_state_g_out_of_root_open(qtbot, tmp_path, monkeypatch) -> None:
    """DB 当前路径指向库根之外（文件真实存在）→ 打开被拒绝、可见失败、不调查看器。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-g.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _source, result = _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="越界样本",
        status="现行",
    )
    outside = tmp_path / "outside" / "outside.pdf"
    make_pdf(outside, 1)
    db.execute(
        "UPDATE archive_pdf_lineage SET current_path=? WHERE lineage_id=?",
        (str(outside), result.lineage_id),
    )
    viewer_calls: list[str] = []
    monkeypatch.setattr(support, "_open_with_desktop", lambda path: viewer_calls.append(path) or True)
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=1)
        before = dialog_snapshot(dialog)
        resolved = resolve_local_pdf_path(db, result.lineage_id, cfg)
        direct_open = open_local_pdf(db, result.lineage_id, cfg, opener=lambda p: viewer_calls.append(p) or True)
        qtbot.mouseClick(panel.btn_open, Qt.MouseButton.LeftButton)
        qtbot.wait(30)
        after = dialog_snapshot(dialog)
        raw_after = raw_key_hits(dialog)
        expected_status = (
            f"{tr('aggregate_search.local.open_failed')}\n{tr('aggregate_search.local.open_failed_hint')}"
        )

        def _outside_real() -> None:
            _eq(outside.is_file(), True, "outside PDF exists")
            _eq(str(outside).startswith(str(library)), False, "outside PDF is under library root")
            _eq(resolved, None, "resolve_local_pdf_path must reject out-of-root path")
            _eq(direct_open, False, "open_local_pdf must reject out-of-root path")
        def _visible_failure() -> None:
            _eq(panel.status_label.text(), expected_status, "out-of-root failure status")
            _true(tr("aggregate_search.local.open_failed") in panel.status_label.text(), "open_failed text")
            _eq(panel.status_label.isVisible(), True, "status visible")
        def _no_viewer_no_crash() -> None:
            _eq(viewer_calls, [], "viewer boundary must not be called for out-of-root path")
            _eq(panel.table.rowCount(), 1, "row retained")
            _eq(dialog.isVisible(), True, "dialog alive")
            _eq(panel.count_label.text(), tr("aggregate_search.local.count").format(n=1), "count retained")
            _eq(after["external"]["result_table"]["row_count"], 1, "external unaffected")
            _eq(after["local"]["worker_active"], False, "no worker from open")
        checks = [
            ("越界样本真实存在且不在库根内；真实校验 resolve=None、open_local_pdf=False", _outside_real),
            ("点击打开后可见失败提示（open_failed + open_failed_hint）", _visible_failure),
            ("查看器未被调用、表/计数保留、窗口未崩、外部结果不变", _no_viewer_no_crash),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "g-out-of-root-open",
                "title": "越界路径：DB current_path 指向库根之外",
                "expected": "库外文件存在但不在允许根 → 打开被拒绝、可见失败提示、不调用系统查看器、不崩溃",
                "entry": (
                    "AggregateSearchDialog（真实 DB；lineage.current_path 指向库根外真实 PDF；"
                    "b_search 真实命中；查看器边界打桩）"
                ),
                "actual": {
                    "before_open": before,
                    "after_open": after,
                    "outside_pdf_exists": outside.is_file(),
                    "outside_under_library": str(outside).startswith(str(library)),
                    "viewer_calls": len(viewer_calls),
                    "raw_key_hits": raw_after,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── h. 超时：SearchTimeoutError → 重试 → 成功 ────────────────────────


def test_state_h_timeout_and_retry(qtbot, tmp_path, monkeypatch) -> None:
    """使真实检索回调首次抛 SearchTimeoutError：超时文案 + 重试可见可用；点击重试成功。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-h.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="超时样本",
        status="现行",
    )
    original_search = aggregate_local_pdf.search_local_pdf_text
    calls = {"n": 0}

    def _flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise SearchTimeoutError("timeout")
        return original_search(*args, **kwargs)

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _flaky)
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_retry(qtbot, dialog)
        timeout_snap = dialog_snapshot(dialog)
        expected_timeout = tr("aggregate_search.local.search_failed_detail").format(
            error=tr("aggregate_search.local.timeout")
        )
        summary_ok = tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20)
        raw_timeout = raw_key_hits(dialog)
        timeout_status = panel.status_label.text()
        timeout_retry_visible = panel.btn_retry.isVisible()
        timeout_retry_enabled = panel.btn_retry.isEnabled()
        timeout_rows = panel.table.rowCount()
        timeout_open_enabled = panel.btn_open.isEnabled()
        timeout_coverage_visible = panel.coverage_label.isVisible()
        timeout_search_calls = calls["n"]

        def _timeout_ui() -> None:
            _eq(timeout_status, expected_timeout, "timeout status")
            _true(tr("aggregate_search.local.timeout") in timeout_status, "timeout text present")
            _eq(timeout_retry_visible, True, "retry visible")
            _eq(timeout_retry_enabled, True, "retry enabled")
            _eq(timeout_rows, 0, "timeout rows")
            _eq(timeout_open_enabled, False, "timeout open disabled")
            _eq(timeout_coverage_visible, False, "timeout coverage hidden")
            _eq(timeout_search_calls, 1, "first search attempted")

        def _external_unblocked() -> None:
            _eq(service.calls, [QUERY], "external calls after timeout")
            _eq(timeout_snap["external"]["result_table"]["row_count"], 1, "external rows")
            _eq(timeout_snap["external"]["status"]["text"], summary_ok, "external summary")
            _eq(timeout_snap["external"]["site_table"]["row_count"], 1, "external site rows")

        # 点击重试：本地成功；不触发外部网络（service.calls 仍 1）。
        qtbot.mouseClick(panel.btn_retry, Qt.MouseButton.LeftButton)
        _wait_hits(qtbot, dialog, rows=1)
        retry_snap = dialog_snapshot(dialog)
        raw_retry = raw_key_hits(dialog)

        def _retry_success() -> None:
            _eq(calls["n"], 2, "retry called search again")
            _eq(service.calls, [QUERY], "retry must not re-trigger external search")
            _eq(panel.table.rowCount(), 1, "retry hit rows")
            _eq(panel.table.item(0, 0).text(), "GB/T 1-2020", "retry hit title")
            _eq(panel.status_label.text(), "", "status cleared on hits")
            _eq(panel.btn_retry.isVisible(), False, "retry hidden after success")
            _eq(panel.btn_open.isEnabled(), True, "open enabled after retry")
            _eq(panel.coverage_label.isVisible(), True, "coverage visible after retry")
            _eq(retry_snap["external"]["result_table"]["row_count"], 1, "external rows after retry")

        checks = [
            (
                "超时态：状态为 search_failed_detail + 本地化 timeout 文案；"
                "重试可见可用；表清空/打开禁用/覆盖率隐藏",
                _timeout_ui,
            ),
            ("超时不影响外部：外部 1 行/1 站点/摘要正常", _external_unblocked),
            ("点击重试成功：再次调用检索、命中 1 行、状态清空、重试隐藏、打开可用、覆盖率恢复", _retry_success),
            ("重试只重跑本地，不再次触发外部搜索", lambda: _eq(service.calls, [QUERY], "service calls")),
            (
                "无 i18n 原始 key 可见",
                lambda: (_eq(raw_timeout, [], "raw keys timeout"), _eq(raw_retry, [], "raw keys retry")),
            ),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "h-timeout-retry",
                "title": "超时：SearchTimeoutError → 超时错误 + 重试按钮；点击重试成功",
                "expected": (
                    "首次检索抛 SearchTimeoutError → 超时文案 + 重试可见可用 + 0 行/打开禁用/覆盖率隐藏；"
                    "重试成功显示命中且不重复触发外部"
                ),
                "entry": (
                    "AggregateSearchDialog（真实 DB + 真实 b_search，仅将 search_local_pdf_text "
                    "包装为首次抛超时、之后委托真实实现）"
                ),
                "actual": {
                    "after_timeout": timeout_snap,
                    "after_retry": retry_snap,
                    "local_search_calls": calls["n"],
                    "service_calls": list(service.calls),
                    "raw_key_hits": raw_timeout + raw_retry,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── i. 通用检索失败 → 错误文案 + 重试；外部不受影响 ──────────────────


def test_state_i_generic_error_and_retry(qtbot, tmp_path, monkeypatch) -> None:
    """使真实检索回调首次抛 RuntimeError：错误文案 + 重试可见可用；外部不受影响；重试成功。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "state-i.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="错误样本",
        status="现行",
    )
    original_search = aggregate_local_pdf.search_local_pdf_text
    calls = {"n": 0}

    def _flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError(SYNTHETIC_ERROR)
        return original_search(*args, **kwargs)

    monkeypatch.setattr(aggregate_local_pdf, "search_local_pdf_text", _flaky)
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_retry(qtbot, dialog)
        error_snap = dialog_snapshot(dialog)
        expected_error = tr("aggregate_search.local.search_failed_detail").format(error=SYNTHETIC_ERROR)
        summary_ok = tr("aggregate_search.summary").format(items=1, ok=1, total=1, ms=20)
        raw_error = raw_key_hits(dialog)
        error_status = panel.status_label.text()
        error_retry_visible = panel.btn_retry.isVisible()
        error_retry_enabled = panel.btn_retry.isEnabled()
        error_rows = panel.table.rowCount()
        error_open_enabled = panel.btn_open.isEnabled()
        error_coverage_visible = panel.coverage_label.isVisible()
        error_search_calls = calls["n"]

        def _error_ui() -> None:
            _eq(error_status, expected_error, "error status")
            _true(SYNTHETIC_ERROR in error_status, "error detail present")
            _eq(error_retry_visible, True, "retry visible")
            _eq(error_retry_enabled, True, "retry enabled")
            _eq(error_rows, 0, "error rows")
            _eq(error_open_enabled, False, "error open disabled")
            _eq(error_coverage_visible, False, "error coverage hidden")
            _eq(error_search_calls, 1, "first search attempted")

        def _external_unblocked() -> None:
            _eq(service.calls, [QUERY], "external calls after error")
            _eq(error_snap["external"]["result_table"]["row_count"], 1, "external rows")
            _eq(error_snap["external"]["site_table"]["row_count"], 1, "external site rows")
            _eq(error_snap["external"]["status"]["text"], summary_ok, "external summary")
            _eq(error_snap["external"]["state"]["visible"], False, "external state hidden")

        qtbot.mouseClick(panel.btn_retry, Qt.MouseButton.LeftButton)
        _wait_hits(qtbot, dialog, rows=1)
        retry_snap = dialog_snapshot(dialog)
        raw_retry = raw_key_hits(dialog)

        def _retry_success() -> None:
            _eq(calls["n"], 2, "retry called search again")
            _eq(service.calls, [QUERY], "retry must not re-trigger external search")
            _eq(panel.table.rowCount(), 1, "retry hit rows")
            _eq(panel.table.item(0, 0).text(), "GB/T 1-2020", "retry hit title")
            _eq(panel.status_label.text(), "", "status cleared on hits")
            _eq(panel.btn_retry.isVisible(), False, "retry hidden after success")
            _eq(panel.btn_open.isEnabled(), True, "open enabled after retry")
            _eq(panel.coverage_label.isVisible(), True, "coverage visible after retry")
            _eq(retry_snap["external"]["result_table"]["row_count"], 1, "external rows after retry")

        checks = [
            (
                "通用错误态：状态为 search_failed_detail + 原始错误文本；"
                "重试可见可用；表清空/打开禁用/覆盖率隐藏",
                _error_ui,
            ),
            ("本地失败不影响外部：外部 1 行/1 站点/摘要正常，空态面板不显示", _external_unblocked),
            ("点击重试成功：再次调用检索、命中 1 行、状态清空、重试隐藏、打开可用、覆盖率恢复", _retry_success),
            ("重试只重跑本地，不再次触发外部搜索", lambda: _eq(service.calls, [QUERY], "service calls")),
            (
                "无 i18n 原始 key 可见",
                lambda: (_eq(raw_error, [], "raw keys error"), _eq(raw_retry, [], "raw keys retry")),
            ),
        ]
        record_checks(
            "state-matrix",
            {
                "state_id": "i-generic-error-retry",
                "title": "通用检索失败：RuntimeError → 错误文案 + 重试；外部不受影响",
                "expected": (
                    "首次检索抛 RuntimeError → search_failed_detail 接错误文本 + 重试可见可用；"
                    "外部结果仍 1 行/1 站点；重试成功"
                ),
                "entry": (
                    "AggregateSearchDialog（真实 DB + 真实 b_search，仅将 search_local_pdf_text "
                    "包装为首次抛 RuntimeError、之后委托真实实现）"
                ),
                "actual": {
                    "after_error": error_snap,
                    "after_retry": retry_snap,
                    "local_search_calls": calls["n"],
                    "service_calls": list(service.calls),
                    "raw_key_hits": raw_error + raw_retry,
                },
            },
            checks,
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── P2-05：覆盖率标签 vs 独立 SQL（含非 PDF/非 active 过滤与全部作业状态）──


def test_p2_05_coverage_label_matches_sql(qtbot, tmp_path, monkeypatch) -> None:
    """真实 DB：2 份已索引 + 1 份未索引 active PDF + 非 PDF + missing；作业六状态；UI 标签与 SQL 一致。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "p2-05.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _p1, result1 = _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=2,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="覆盖率已索引一",
        status="现行",
    )
    _add_doc(
        db,
        library,
        "GB_T_2-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=2,
        year=2020,
        std_name="覆盖率已索引二",
        status="现行",
    )
    _add_doc(
        db,
        library,
        "GB_T_3-2020.pdf",
        pages=1,
        indexed=False,
        logical_code="GB/T",
        number=3,
        year=2020,
        std_name="覆盖率未索引",
        status="现行",
    )
    docx_path = library / "manual.docx"
    docx_path.write_text("synthetic non-pdf", encoding="utf-8")
    insert_file_index(db, docx_path, logical_code="GB/T", number=4, year=2020, std_name="非 PDF", status="现行")
    _add_doc(
        db,
        library,
        "GB_T_5-2020.pdf",
        pages=1,
        indexed=False,
        file_status="missing",
        logical_code="GB/T",
        number=5,
        year=2020,
        std_name="missing 文件",
        status="现行",
    )
    for seq, status in enumerate(("PARTIAL", "FAILED", "PENDING", "PROCESSING", "SKIPPED"), start=1):
        insert_archive_job(db, lineage_id=result1.lineage_id, seq=seq, status=status)
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=3)
        snap = dialog_snapshot(dialog)
        sql = sql_counts(db)
        coverage = local_pdf_coverage(db).to_dict()
        expected_jobs = {
            "pending": 1,
            "processing": 1,
            "completed": 2,
            "partial": 1,
            "skipped": 1,
            "failed": 1,
        }
        expected = {
            "total_active_pdfs": 3,
            "indexed_active_pdfs": 2,
            "unindexed_active_pdfs": 1,
            "indexed_pages": 3,
            "jobs": expected_jobs,
        }
        expected_label = _coverage_text(
            indexed=2,
            total=3,
            pages=3,
            completed=2,
            partial=1,
            skipped=1,
            failed=1,
            pending=1,
            processing=1,
        )
        raw_file_index_rows = int((db.fetchone("SELECT COUNT(*) AS n FROM file_index") or {}).get("n") or 0)

        def _sql_and_filters() -> None:
            _eq(raw_file_index_rows, 5, "raw file_index rows")
            _eq(sql["total_active_pdfs"], expected["total_active_pdfs"], "SQL total")
            _eq(sql["indexed_active_pdfs"], expected["indexed_active_pdfs"], "SQL indexed")
            _eq(sql["unindexed_active_pdfs"], expected["unindexed_active_pdfs"], "SQL unindexed")
            _eq(sql["indexed_pages"], expected["indexed_pages"], "SQL indexed pages")
            _eq(sql["jobs"], expected_jobs, "SQL job counts")
            _true(sql["indexed_chars"] > 0, "SQL indexed chars > 0")

        def _snapshot() -> None:
            for key in ("total_active_pdfs", "indexed_active_pdfs", "unindexed_active_pdfs", "indexed_pages"):
                _eq(coverage[key], expected[key], f"coverage.{key}")
            _eq(coverage["jobs"], expected_jobs, "coverage.jobs")

        def _ui_label() -> None:
            _eq(panel.coverage_label.isVisible(), True, "coverage visible")
            _eq(panel.coverage_label.text(), expected_label, "coverage label")
            _eq(snap["local"]["coverage"]["text"], expected_label, "snapshot coverage text")

        def _local_hits() -> None:
            _eq(panel.table.rowCount(), 3, "hit rows")
            _eq(
                [panel.table.item(row, 0).text() for row in range(3)],
                ["GB/T 1-2020", "GB/T 1-2020", "GB/T 2-2020"],
                "hit titles",
            )
            _eq(service.calls, [QUERY], "external calls")
            _eq(snap["external"]["result_table"]["row_count"], 1, "external rows")

        checks = [
            (
                "独立 SQL：5 个 file_index 行中仅 3 份 active PDF（排除 docx 与 missing）；"
                "2 已索引/3 页；6 状态作业计数正确",
                _sql_and_filters,
            ),
            ("local_pdf_coverage 快照与 SQL 一致（含 jobs 六状态）", _snapshot),
            ("真实对话框覆盖率标签 = 已索引 2/3、3 页、完成2/部分1/跳过1/失败1/待处理1/处理中1", _ui_label),
            ("本地命中 3 行来自 2 份已索引 PDF；外部结果正常", _local_hits),
        ]
        record_checks(
            "p2-05-coverage",
            {
                "id": "p2-05-coverage-label-vs-sql",
                "title": "P2-05 覆盖率标签与真实 SQL 核对（含过滤与全部作业状态）",
                "entry": (
                    "AggregateSearchDialog + 真实 DB：2 份真实 index_pdf 2 页/1 页 + 1 份未索引 active PDF "
                    "+ docx + missing PDF；5 条受控作业行"
                ),
                "sql_expected": expected,
                "sql_actual": sql,
                "coverage_snapshot": coverage,
                "ui_label": expected_label,
                "ui_label_visible": True,
                "raw_file_index_rows": raw_file_index_rows,
                "synthetic_jobs_note": (
                    "PARTIAL/FAILED/PENDING/PROCESSING/SKIPPED 为受控合成行；"
                    "COMPLETED=2 来自真实 index_pdf；非 p2-06 真实回填"
                ),
                "actual_hits": 3,
            },
            checks,
            id_key="id",
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()


# ── 附加 P2-09：真实新增索引 → 手动刷新（不重开窗口、不重跑外部）──────────


def test_p2_09_refresh_sees_new_index_without_reopen(qtbot, tmp_path, monkeypatch) -> None:
    """对话框打开期间真实 index_pdf 新增一份 PDF：点击刷新本地结果即见新命中，不重开/不重跑外部。"""
    library = tmp_path / "library"
    library.mkdir()
    db = _new_db(tmp_path, "p2-09.db")
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    _add_doc(
        db,
        library,
        "GB_T_1-2020.pdf",
        pages=1,
        logical_code="GB/T",
        number=1,
        year=2020,
        std_name="已有索引样本",
        status="现行",
    )
    cfg = EvidenceConfig(root=str(library))
    dialog = None
    try:
        dialog, service = _new_dialog(qtbot, db, cfg)
        panel = dialog.local_panel
        _local_tab(qtbot, dialog)
        _enter_query(qtbot, dialog)
        _wait_hits(qtbot, dialog, rows=1)
        before = dialog_snapshot(dialog)

        # 打开期间新增真实索引（真实 file_index + 真实 index_pdf；不触碰对话框）。
        _add_doc(
            db,
            library,
            "GB_T_2-2020.pdf",
            pages=1,
            logical_code="GB/T",
            number=2,
            year=2020,
            std_name="打开期间新增索引样本",
            status="现行",
        )
        qtbot.wait(150)
        rows_before_refresh = panel.table.rowCount()

        # 约定方式：手动点击「刷新本地结果」；不重开窗口、不重新触发外部搜索。
        qtbot.mouseClick(panel.btn_refresh, Qt.MouseButton.LeftButton)
        _wait_hits(qtbot, dialog, rows=2)
        after = dialog_snapshot(dialog)
        raw_after = raw_key_hits(dialog)
        expected_coverage = _coverage_text(indexed=2, total=2, pages=2, completed=2)

        def _before() -> None:
            _eq(before["local"]["table"]["row_count"], 1, "rows before new index")
            _eq(before["local"]["table"]["rows"][0][0]["text"], "GB/T 1-2020", "first title")
            _eq(before["local"]["buttons"]["refresh"]["enabled"], True, "refresh enabled")

        def _no_auto_update() -> None:
            _eq(rows_before_refresh, 1, "rows after new index but before refresh")
            _eq(service.calls, [QUERY], "external calls before refresh")

        def _refresh_sees_new() -> None:
            _eq(panel.table.rowCount(), 2, "rows after refresh")
            _eq(
                [panel.table.item(row, 0).text() for row in range(2)],
                ["GB/T 1-2020", "GB/T 2-2020"],
                "titles after refresh",
            )
            _eq(
                [panel.table.item(row, 1).text() for row in range(2)],
                ["已有索引样本", "打开期间新增索引样本"],
                "names after refresh",
            )
            _eq(
                panel.count_label.text(),
                tr("aggregate_search.local.count").format(n=2),
                "count after refresh",
            )
            _eq(panel.btn_open.isEnabled(), True, "open enabled after refresh")
            _eq(panel.btn_retry.isVisible(), False, "retry hidden after refresh")

        def _coverage_and_isolation() -> None:
            _eq(panel.coverage_label.text(), expected_coverage, "coverage after refresh")
            _eq(panel.coverage_label.isVisible(), True, "coverage visible after refresh")
            _eq(service.calls, [QUERY], "refresh must not re-trigger external search")
            _eq(after["external"]["result_table"]["row_count"], 1, "external rows after refresh")
            _eq(after["tabs"]["main_current"], 1, "still on local tab")

        checks = [
            ("刷新前：1 行命中，刷新按钮可用", _before),
            ("打开期间新增真实索引后、未点刷新前不自动改表（约定为手动刷新）", _no_auto_update),
            ("点击刷新本地结果：2 行命中、标题/名称/计数/打开/重试状态正确（无需重开窗口）", _refresh_sees_new),
            ("刷新后覆盖率 2/2 份、2 页、COMPLETED=2；不重跑外部搜索、外部结果不变", _coverage_and_isolation),
            ("无 i18n 原始 key 可见", lambda: _eq(raw_after, [], "raw key hits")),
        ]
        record_checks(
            "p2-09-refresh",
            {
                "id": "p2-09-refresh-new-index",
                "title": "P2-09 对话框打开期间新增真实索引 → 手动刷新本地结果即见（不重开窗口）",
                "expected": (
                    "打开期间真实 index_pdf 新增 1 份 PDF；未刷新时表仍 1 行（手动刷新约定）；"
                    "点击刷新后 2 行、计数/覆盖率更新、外部不重跑"
                ),
                "entry": "AggregateSearchDialog（真实 DB + 真实 index_pdf；对话框保持打开；真实 b_search 刷新）",
                "actual": {
                    "before_refresh": before,
                    "after_refresh": after,
                    "rows_after_new_index_before_refresh": rows_before_refresh,
                    "service_calls": list(service.calls),
                    "raw_key_hits": raw_after,
                },
            },
            checks,
            id_key="id",
        )
    finally:
        if dialog is not None:
            dialog.close()
        db.close()
