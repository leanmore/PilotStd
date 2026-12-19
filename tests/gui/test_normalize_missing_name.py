"""OBS-03：缺名称点“是”只跑查询并 return；点否仍按现名启动规范化。"""

from types import SimpleNamespace
from unittest.mock import MagicMock

from PyQt6.QtWidgets import QMessageBox

from pilotstd.ui.core.handlers._archive import ArchiveUIHandler


def _handler(reply: QMessageBox.StandardButton) -> ArchiveUIHandler:
    handler = ArchiveUIHandler.__new__(ArchiveUIHandler)
    handler._parsed_results = [SimpleNamespace(std_name="", found_name="", stage_status="")]
    handler._engine = MagicMock()
    handler._engine.find_missing_names.side_effect = lambda items: [
        "GB/T 1-2020" for p in items if not getattr(p, "std_name", "") and not getattr(p, "found_name", "")
    ]
    handler._question_dlg = MagicMock(return_value=reply)
    handler._run_query_cb = MagicMock()
    handler._suppress_dialogs = lambda: False
    handler._clear_table = MagicMock()
    handler._reset_progress = MagicMock()
    handler._publish_event = MagicMock()
    handler._add_table_row = MagicMock()
    handler._status_cb = MagicMock()
    handler._register_task = MagicMock()
    handler._show_stage_dialog = MagicMock()
    handler._on_raw_progress = MagicMock()
    handler._force_finish_progress = MagicMock()
    handler._factory = MagicMock()
    handler._factory.create_normalize_worker.return_value = MagicMock()
    handler._normalize_worker = None
    return handler


def test_yes_only_runs_query_and_returns_without_normalize_worker() -> None:
    handler = _handler(QMessageBox.StandardButton.Yes)
    handler.on_normalize()
    handler._run_query_cb.assert_called_once_with()
    handler._factory.create_normalize_worker.assert_not_called()
    handler._normalize_worker = None
    handler._clear_table.assert_not_called()
    handler._reset_progress.assert_not_called()


def test_after_query_fills_name_second_normalize_succeeds() -> None:
    handler = _handler(QMessageBox.StandardButton.Yes)
    handler._run_query_cb.side_effect = lambda: setattr(handler._parsed_results[0], "std_name", "补全后的名称")
    handler.on_normalize()
    handler._run_query_cb.assert_called_once_with()
    assert handler._normalize_worker is None
    handler._question_dlg.reset_mock()
    handler.on_normalize()
    handler._question_dlg.assert_not_called()
    handler._factory.create_normalize_worker.assert_called_once()
    handler._normalize_worker.start.assert_called_once_with()


def test_no_keeps_existing_normalize_flow() -> None:
    handler = _handler(QMessageBox.StandardButton.No)
    handler.on_normalize()
    handler._question_dlg.assert_called_once()
    handler._run_query_cb.assert_not_called()
    handler._clear_table.assert_called_once_with()
    handler._reset_progress.assert_called_once_with()
    handler._factory.create_normalize_worker.assert_called_once()
    handler._normalize_worker.start.assert_called_once_with()
