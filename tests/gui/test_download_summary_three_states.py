# tests/gui/test_download_summary_three_states.py
"""BUG-5：下载完成汇总按「成功 / 失败 / 跳过（已存在 / 采标）」分列统计。

回归背景（2026-12-01 Win B0）：`on_download_finished` 只用「已下载」判成功、其余全进
失败明细，并用 `总数 - 成功 - 过新 - 未排队` 反推失败数 ⇒ 对已存在于库的标准再下载一次，
汇总显示「失败 1」（实际是已存在跳过），任务中心也把它计入失败。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

pytest.importorskip("PyQt6")

from pilotstd.manager.facade._receipts import (  # noqa: E402
    DOWNLOAD_FAILED,
    DOWNLOAD_SKIPPED_ADOPTED,
    DOWNLOAD_SKIPPED_EXISTS,
    DOWNLOAD_SUCCESS,
)
from pilotstd.ui.core.handlers._download import DownloadUIHandler  # noqa: E402


class _FakeWorkTable:
    """最小工作表替身：只实现 `item(row, col).text()`（Handler 只读第 2 列回执）。"""

    def __init__(self, statuses: list[str]) -> None:
        self._statuses = statuses

    def item(self, row: int, _col: int) -> SimpleNamespace | None:
        if 0 <= row < len(self._statuses):
            return SimpleNamespace(text=lambda: self._statuses[row])
        return None


def _make_handler(statuses: list[str], **overrides):
    """构造 DownloadUIHandler：表格回执由 statuses 提供，弹窗/任务注册用替身记录。"""
    kwargs = dict(
        mgr=MagicMock(),
        config=MagicMock(),
        pause_event=MagicMock(),
        parent_widget=None,
        work_table=_FakeWorkTable(statuses),
        status_callback=MagicMock(),
        progress_callback=MagicMock(),
        show_stage_dialog=MagicMock(),
        question_dlg=MagicMock(),
        stage_prereq_dialog=MagicMock(),
        register_task=MagicMock(),
        project_mark_dirty=MagicMock(),
        suppress_dialogs=MagicMock(return_value=False),
        add_table_row=MagicMock(),
        find_row_by_seq=lambda seq: seq - 1,
    )
    kwargs.update(overrides)
    return DownloadUIHandler(**kwargs)


@pytest.fixture(autouse=True)
def _fake_notify(monkeypatch) -> None:
    """通知服务替身（GUI 用例不弹真实托盘气泡）。"""
    fake = SimpleNamespace(show=MagicMock(), show_warning=MagicMock())
    monkeypatch.setattr(
        "pilotstd.platform.notify.NotifyService",
        SimpleNamespace(get=lambda: fake),
    )


def _parsed(index: int) -> SimpleNamespace:
    return SimpleNamespace(
        source_path="",
        raw_filename=f"GB_{index}.pdf",
        get_full_number=lambda: f"GB {index}-2020",
    )


def test_summary_separates_skip_from_failure() -> None:
    """三态（成功/失败/跳过）与两种跳过必须分开计数，且失败明细只含真失败。"""
    statuses = [DOWNLOAD_SUCCESS, DOWNLOAD_FAILED, DOWNLOAD_SKIPPED_EXISTS, DOWNLOAD_SKIPPED_ADOPTED]
    to_download = [(i, _parsed(i)) for i in range(len(statuses))]
    handler = _make_handler(statuses)

    handler.on_download_finished(to_download, set(), total=4)

    # 任务中心：成功 1 / 失败 1，跳过 2 由 TaskInfo「总数-成功-失败」派生
    handler._register_task.assert_called_once_with("下载", 4, 1, 1)

    # 汇总弹窗文案：失败数不含两种跳过，跳过分别列行
    _title, message = handler._show_stage_dialog.call_args.args[:2]
    assert "下载失败: 1 个" in message
    assert "跳过（文件已存在）: 1 个" in message
    assert "跳过（采标受限）: 1 个" in message
    # 失败明细只列真失败那一条
    assert "GB_1.pdf" in message
    assert "GB_2.pdf" not in message
    assert "GB_3.pdf" not in message


def test_summary_only_skips_is_not_all_failed() -> None:
    """全是「已存在跳过」时不得提示「下载全部失败」，也不能把跳过算失败。"""
    statuses = [DOWNLOAD_SKIPPED_EXISTS, DOWNLOAD_SKIPPED_EXISTS]
    to_download = [(i, _parsed(i)) for i in range(len(statuses))]
    handler = _make_handler(statuses)

    handler.on_download_finished(to_download, set(), total=2)

    handler._register_task.assert_called_once_with("下载", 2, 0, 0)
    _title, message = handler._show_stage_dialog.call_args.args[:2]
    assert "下载失败: 0 个" in message
    assert "下载全部失败" not in message


def test_too_new_and_unqueueable_not_counted_as_failed() -> None:
    """过新（入等待队列）与入队失败（未排队）都不是失败，仍计入"未下载"总数。"""
    statuses = [DOWNLOAD_SUCCESS, DOWNLOAD_FAILED]  # 只有 2 条真正参与下载
    to_download = [
        (0, _parsed(0)),
        (1, _parsed(1)),
        (2, _parsed(2)),  # too_new 已入队，表格状态可能仍为"待下载"
        (3, _parsed(3)),  # 入队失败（skipped_set）
    ]
    handler = _make_handler(statuses)

    handler.on_download_finished(to_download, too_new_set={2}, total=4, skipped_set={3})

    handler._register_task.assert_called_once_with("下载", 4, 1, 1)
    _title, message = handler._show_stage_dialog.call_args.args[:2]
    assert "暂不可下载: 1 个" in message
    assert "下载失败: 1 个" in message
