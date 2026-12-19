"""Stage B PR1 regressions: UNREC-01 / SCAN-01 / GUI-02 / GUI-03 / AUTO-01."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pilotstd.download.models import DownloadStatus, DownloadTask
from pilotstd.i18n import language
from pilotstd.manager.facade._download import DownloadHandler
from pilotstd.models import ParsedStdInfo
from pilotstd.query.models import QueryResult
from pilotstd.ui.core.handlers._auto import AutoUIHandler
from pilotstd.ui.core.handlers._download import DownloadUIHandler
from pilotstd.ui.core.handlers.auto_flow_engine import AutoFlowEngine
from pilotstd.ui.workers.scan import ScanWorker


class _FakeScanManager:
    def scan_stream(self, root, on_progress=None, on_batch=None, context=None, on_failed=None):
        """Mixed count contract: 0 parsed, 2 failed paths with reasons."""
        if on_failed:
            on_failed(
                [
                    {"path": "C:/tmp/a.pdf", "reason": "标准号识别失败"},
                    {"path": "C:/tmp/b.txt", "reason": "标准号识别失败"},
                ]
            )
        return []


def test_unrec_scan_worker_receives_failed_paths_and_counts():
    """UNREC-01: all-unrecognized scan must finish with failed=2 and populate unrecognized."""
    worker = ScanWorker(_FakeScanManager(), "C:/tmp")
    finished = []
    worker.finished_signal.connect(lambda success, failed: finished.append((success, failed)))

    worker.run()

    assert worker.unrecognized == ["C:/tmp/a.pdf", "C:/tmp/b.txt"]
    assert finished == [(0, 2)]


def _make_dl_handler(**overrides):
    kwargs = dict(
        mgr=MagicMock(),
        config=MagicMock(),
        pause_event=MagicMock(),
        parent_widget=None,
        work_table=MagicMock(),
        status_callback=MagicMock(),
        progress_callback=MagicMock(),
        show_stage_dialog=MagicMock(),
        question_dlg=MagicMock(),
        stage_prereq_dialog=MagicMock(),
        register_task=MagicMock(),
        project_mark_dirty=MagicMock(),
        suppress_dialogs=MagicMock(return_value=False),
        add_table_row=MagicMock(),
        find_row_by_seq=MagicMock(return_value=-1),
    )
    kwargs.update(overrides)
    parsed_results = kwargs.pop("parsed_results", [])
    clear_table = kwargs.pop("clear_table", MagicMock())
    update_button_states = kwargs.pop("update_button_states", MagicMock())
    handler = DownloadUIHandler(**kwargs)
    handler._parsed_results = parsed_results
    handler._clear_table = clear_table
    handler._update_button_states = update_button_states
    return handler


def _run_import(handler, tmp_path):
    txt = tmp_path / "import.txt"
    txt.write_text("GB 2894-2025\n", encoding="utf-8")
    with (
        patch("pilotstd.ui.core.handlers._download.QFileDialog.getOpenFileName", return_value=(str(txt), "")),
        patch("pilotstd.ui.core.handlers._download.QMessageBox.information") as info,
        patch("pilotstd.ui.core.handlers._download.QMessageBox.warning"),
    ):
        handler.on_import_download()
    return info


def test_gui02_import_download_result_uses_i18n_placeholders(tmp_path):
    """GUI-02: all three locales consume the {} placeholder exactly once."""
    for locale, expected in (
        ("zh_CN", ("下载总数: 3 个", "下载成功: 2 个", "下载失败: 1 个")),
        ("zh_TW", ("下載總數: 3 個", "下載成功: 2 個", "下載失敗: 1 個")),
        ("en", ("Total downloads: 3", "Succeeded: 2", "Failed: 1")),
    ):
        mgr = MagicMock()
        mgr.download_by_numbers.return_value = ([], SimpleNamespace(total=3, success=2, failed=1))
        mgr.adopt_import_download_results.return_value = []
        handler = _make_dl_handler(mgr=mgr)
        with language(locale):
            info = _run_import(handler, tmp_path)
        msg = info.call_args.args[2]
        assert "{}" not in msg
        for line in expected:
            assert line in msg


def test_gui03_import_download_replaces_stale_workspace_rows(tmp_path):
    """GUI-03: old query rows must not survive import-download for a later archive click."""
    old_row = SimpleNamespace(get_full_number=lambda: "GB/T 1.1-2020")
    new_row = SimpleNamespace(get_full_number=lambda: "GB 2894-2025")
    parsed_results = [old_row]
    clear_table = MagicMock()
    add_table_row = MagicMock()
    update_button_states = MagicMock()
    mgr = MagicMock()
    mgr.download_by_numbers.return_value = ([object()], SimpleNamespace(total=1, success=1, failed=0))
    mgr.adopt_import_download_results.return_value = [new_row]
    handler = _make_dl_handler(
        mgr=mgr,
        parsed_results=parsed_results,
        clear_table=clear_table,
        add_table_row=add_table_row,
        update_button_states=update_button_states,
    )

    _run_import(handler, tmp_path)

    assert parsed_results == [new_row]
    clear_table.assert_called_once()
    add_table_row.assert_called_once()
    row_update = add_table_row.call_args.args[0]
    assert row_update.parsed is new_row
    assert row_update.work_status == "已下载"
    update_button_states.assert_called_once()
    mgr.adopt_import_download_results.assert_called_once()


def test_gui03_manager_replaces_all_stage_lists_and_builds_full_parsed(tmp_path):
    """GUI-03 manager side: clear all stale queues, rebuild parsed rows with ext/effect fields."""
    saved = tmp_path / "GB 2894-2025 安全色和安全标志.PDF"
    saved.write_bytes(b"%PDF-test")
    parsed = ParsedStdInfo(raw_filename="GB 2894-2025.PDF", logical_code="GB", number=2894, year=2025)
    parser = MagicMock()
    parser.parse.return_value = parsed
    core = SimpleNamespace(
        parser=parser,
        parsed_results=[object()],
        queried_items=[object()],
        query_results=[object()],
        download_list=[object()],
        expire_list=[object()],
        pending_list=[object()],
        download_tasks=[object()],
    )
    qr = QueryResult(
        standard_number="GB 2894-2025",
        standard_name="安全色和安全标志",
        status="现行",
        match_status="exact",
        source_site="std_gov",
        publish_date="2025-05-30",
        implementation_date="2026-03-01",
        responsible_dept="应急管理部",
    )
    task = DownloadTask(standard_number="GB 2894-2025", query_result=qr, source_site="std_gov")
    task.status = DownloadStatus.SUCCESS
    task.saved_path = str(saved)

    rows = DownloadHandler(core).adopt_import_download_results([task])

    assert rows == [parsed]
    parser.parse.assert_called_once_with("GB 2894-2025")
    assert parsed.ext == ".PDF"
    assert parsed.source_path == str(saved)
    assert parsed.raw_filename == saved.name
    assert (parsed.std_name, parsed.found_name) == ("安全色和安全标志", "安全色和安全标志")
    assert (parsed.effect_status, parsed.match_status) == ("现行", "exact")
    assert parsed.found_publish_date == "2025-05-30"
    assert parsed.found_impl_date == "2026-03-01"
    assert parsed.found_responsible_dept == "应急管理部"
    assert parsed.found_source_site == "std_gov"
    assert parsed.next_action == "archive"
    assert parsed.stage_status == "archive_ready"
    assert core.parsed_results == [parsed]
    assert core.queried_items == [parsed]
    assert core.query_results == []
    assert core.download_list == []
    assert core.expire_list == []
    assert core.pending_list == []


class _FakeAutoResult:
    def __init__(
        self,
        std_name: str,
        is_adopted: bool,
        number: str,
        next_action: str = "",
    ):
        self.std_name = std_name
        self.effect_status = "现行"
        self.is_adopted = is_adopted
        self._number = number
        self.next_action = next_action

    def get_full_number(self):
        return self._number


def test_auto01_available_adopted_excluded_from_manual_and_count():
    results = [_FakeAutoResult("标准化工作导则", True, "GB/T 1.1-2020", "normalize")]
    stats = AutoFlowEngine.build_summary_stats(results, available_numbers={"GB/T 1.1-2020"})
    assert stats["adopted_count"] == 0
    assert stats["manual_all"] == []
    assert stats["found_count"] == 1


def test_auto01_unavailable_adopted_still_manual():
    results = [_FakeAutoResult("标准化工作导则", True, "GB/T 1.1-2020", "download")]
    stats = AutoFlowEngine.build_summary_stats(results, available_numbers=set())
    assert stats["adopted_count"] == 1
    assert [m["reason"] for m in stats["manual_all"]] == ["adopted"]


def test_auto01_router_manual_download_bucket_is_reported():
    results = [_FakeAutoResult("某行业标准", False, "SY/T 1-2020", "manual_download")]
    stats = AutoFlowEngine.build_summary_stats(results, available_numbers=set())
    assert [m["reason"] for m in stats["manual_all"]] == ["manual_download"]


def test_auto01_handler_excludes_file_index_or_processed_but_keeps_unavailable(tmp_path):
    existing_in_library = _FakeAutoResult("标准化工作导则", True, "GB/T 1.1-2020", "normalize")
    processed_now = _FakeAutoResult("安全工作导则", True, "GB/T 2.1-2020", "normalize")
    still_manual = _FakeAutoResult("版权受限标准", True, "GB/T 3.1-2020", "download")
    processed_now.logical_code, processed_now.number, processed_now.year, processed_now.part = (
        "GB/T", 2, 1, 2020,
    )
    existing_in_library.logical_code, existing_in_library.number = "GB/T", 1
    existing_in_library.year, existing_in_library.part = 2020, None
    still_manual.logical_code, still_manual.number, still_manual.year, still_manual.part = (
        "GB/T", 3, 1, 2020,
    )
    index_row = {"file_path": str(tmp_path / "in_library.pdf")}
    (tmp_path / "in_library.pdf").write_bytes(b"pdf")
    handler = AutoUIHandler.__new__(AutoUIHandler)
    handler._mgr = SimpleNamespace(
        file_index=SimpleNamespace(
            find_by_standard=lambda code, number, year, part=None: [index_row] if number == 1 else []
        ),
        _organize_handler=SimpleNamespace(target_path=lambda p: str(tmp_path / "missing.pdf")),
    )
    handler._auto_processed_numbers = {"GB/T 2.1-2020"}

    msg, manual = handler._build_auto_summary_message(
        [existing_in_library, processed_now, still_manual]
    )

    assert manual == ["GB/T 3.1-2020  (采标因版权原因，需自行查找下载)"]
    assert "采标(版权受限): 1" in msg
