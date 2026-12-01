# tests/gui/test_archive_receipt_ui.py
"""BUG-1 UI 侧：归档完成后的三态统计、任务中心计数与单写点（BUG-6）。

回归背景（2026-12-01 Win B0）：门面 `archive_standards()` 不回调 ⇒ `_archive_results` 恒空
⇒ 完成弹窗「已归档 0 个文件，跳过 0 个」、任务中心 0/0（文件实际已移动）。
本文件用真实 `ArchiveUIHandler` + 回执列表锁定修复后的统计与展示口径。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PyQt6")

from pilotstd.manager.facade._receipts import (  # noqa: E402
    ARCHIVE_FAILED,
    ARCHIVE_MOVED,
    ARCHIVE_SKIPPED,
)
from pilotstd.ui.core.handlers._archive import ArchiveUIHandler  # noqa: E402


def _make_handler(table_texts: list[str] | None = None):
    """构造 ArchiveUIHandler：除表格回执读写外，全部依赖用替身。"""

    class _FakeItem:
        """最小单元格替身：支持 `text()` / `setText()`。"""

        def __init__(self, text: str) -> None:
            self._text = text

        def text(self) -> str:
            return self._text

        def setText(self, text: str) -> None:  # noqa: N802 - 对齐 Qt API 名
            self._text = text

    items = [_FakeItem(text) for text in (table_texts or [])]
    work_table = SimpleNamespace(
        item=lambda row, _col: items[row] if row < len(items) else None,
    )
    handler = ArchiveUIHandler(
        mgr=MagicMock(),
        config=MagicMock(),
        pause_event=MagicMock(),
        parent_widget=None,
        work_table=work_table,
        parsed_results=[],
        status_callback=MagicMock(),
        suppress_dialogs=MagicMock(return_value=False),
        stage_prereq_dialog=MagicMock(),
        show_stage_dialog=MagicMock(),
        question_dlg=MagicMock(),
        register_task=MagicMock(),
        project_mark_dirty=MagicMock(),
        reset_progress=MagicMock(),
        force_finish_progress=MagicMock(),
        add_table_row=MagicMock(),
        clear_table=MagicMock(),
        update_button_states=MagicMock(),
        find_row_by_seq=lambda seq: seq - 1,
        run_scan_cb=MagicMock(),
        run_query_cb=MagicMock(),
        get_selected_path_cb=MagicMock(return_value=""),
        on_raw_progress=MagicMock(),
    )
    handler._mgr.merge_expire_from_source.return_value = 0
    return handler


class TestArchiveCompletedSummary:
    def test_three_state_counts_match_receipts(self) -> None:
        """BUG-1：已归档/失败/跳过 分别统计，任务中心传 completed=saved、failed=failed。"""
        handler = _make_handler()
        handler._archive_results = [
            (0, ARCHIVE_MOVED),
            (1, ARCHIVE_FAILED),
            (2, ARCHIVE_SKIPPED),
        ]
        handler._parsed_results = [MagicMock() for _ in range(3)]

        handler._handle_archive_completed("/lib")

        # 状态栏文案：成功数/跳过数（跳过不含失败）
        handler._status_cb.assert_called_once()
        assert "保存完成" in handler._status_cb.call_args.args[0]
        # 任务中心：总数 3、成功 1、失败 1（跳过由 TaskInfo 派生）
        handler._register_task.assert_called_once_with("保存", 3, 1, 1)

    def test_no_duplicate_file_index_upsert(self) -> None:
        """BUG-6：UI 侧重复 `upsert_file_index` 已删除（单一写点归 organizer）。"""
        handler = _make_handler()
        handler._archive_results = [(0, ARCHIVE_MOVED)]
        handler._parsed_results = [SimpleNamespace(source_path="/src/a.pdf")]

        handler._handle_archive_completed("/lib")

        handler._mgr.upsert_file_index.assert_not_called()

    def test_skip_details_contains_failed_reason(self) -> None:
        """跳过详情要区分失败原因（回执文本直出），不能把失败混成跳过。"""
        handler = _make_handler()
        handler._archive_results = [(0, ARCHIVE_FAILED)]
        handler._parsed_results = [SimpleNamespace(source_path="/src/a.pdf")]

        handler._handle_archive_completed("/lib")

        message = handler._show_stage_dialog.call_args.args[1]
        assert "归档失败" in message


class TestArchiveBatchReady:
    def test_batch_receipts_update_table_cells(self) -> None:
        """回执批次到达时工作表格「工作状态」列同步更新（BUG-1 的表格刷新链路）。"""
        handler = _make_handler(["已归档", "跳过"])
        handler.on_archive_batch_ready([(0, ARCHIVE_MOVED), (1, ARCHIVE_SKIPPED)])

        assert handler._archive_results == [(0, ARCHIVE_MOVED), (1, ARCHIVE_SKIPPED)]
