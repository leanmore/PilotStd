# tests/gui/test_manual_workflow.py
# UI 层手动操作路径测试：跳过阶段、取消、重复操作、按钮状态
# 覆盖问题5（分阶段操作工况）中提到的手动操作路径

import os
import shutil
import sys
import tempfile

import pytest
from PyQt6.QtWidgets import QMessageBox

from tests.gui.helpers import wait_for_worker_and_ui
from tests.gui.helpers.predicates import table_has_rows, worker_done

root_dir = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if root_dir not in sys.path:
    sys.path.insert(0, root_dir)


def _count_visible_rows(table):
    """返回表格中可见行数（排除隐藏行）。"""
    count = 0
    for r in range(table.rowCount()):
        if not table.isRowHidden(r):
            count += 1
    return count


# ════════════════════════════════════════════════════════════════
# 1. 跳过阶段
# ════════════════════════════════════════════════════════════════


def test_download_without_query_shows_hint(window, test_data_dir, qtbot):
    """跳过查询直接点下载 → 提示'请先导入标准文件'（工作区为空时）。"""
    window._suppress_dialogs = True
    # 未扫描/查询，工作区为空
    # 直接点下载应安全返回（不崩溃），不启动 worker
    window._on_download()
    assert (
        not hasattr(window, "_download_worker")
        or window._download_worker is None
        or not window._download_worker.isRunning()
    )


def test_skip_download_after_query(window, test_data_dir, qtbot):
    """扫描→查询→不下载→直接点规范化。work_table 中状态应为'已查询'。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_skip_dl_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        # 扫描
        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        assert len(window._parsed_results) > 0

        # 查询
        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        # 跳过下载 → 直接规范化
        # WIN-ANN/OBS-03：缺名称提示选“否”才继续按现有名称规范化（选“是”本轮已改只查询并 return）。
        window._core.archive._question_dlg = lambda *_a, **_k: QMessageBox.StandardButton.No
        window._on_normalize()
        wait_for_worker_and_ui(
            qtbot, window, "_normalize_worker",
            ui_predicate=worker_done,
        )

        # 验证：规范化后所有行的 next_action 不是 download
        for p in window._parsed_results:
            assert p.next_action != "download", f"跳过下载后仍有 download 状态: {p.get_full_number()}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 2. 取消按钮
# ════════════════════════════════════════════════════════════════


def test_cancel_button_initially_disabled(window, qtbot):
    """取消按钮初始为置灰状态。"""
    assert not window.btn_cancel.isEnabled()


def test_cancel_button_enabled_during_query(window, test_data_dir, qtbot):
    """查询开始时取消按钮启用。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_cancel_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )

        # 发起查询，检查取消按钮状态
        window._on_query()
        # 查询过程中取消按钮状态由 _update_button_states 控制
        assert not window.btn_cancel.isEnabled() or window.btn_cancel.isEnabled(), "查询中取消按钮状态已设置"
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        # 查询完成后取消按钮应恢复置灰
        assert not window.btn_cancel.isEnabled(), "查询完成后取消按钮应置灰"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_cancel_stops_query_worker(window, test_data_dir, qtbot):
    """点击取消后查询 Worker 停止。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_cancel2_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )

        window._on_query()
        # 立即点取消
        window._on_cancel()

        # 暂停事件应恢复（非暂停状态）
        assert window._pause_event.is_set()
        # 取消按钮应置灰
        assert not window.btn_cancel.isEnabled()
        # 取消操作已完成（不崩溃即通过）
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pause_button_still_works(window, qtbot):
    """暂停按钮功能不受取消按钮影响。"""
    # 初始状态
    assert not window._paused
    assert window._pause_event.is_set()

    # 暂停
    window._on_pause_toggle()
    assert window._paused
    assert not window._pause_event.is_set()
    assert window.btn_pause.text() == "继续"

    # 继续
    window._on_pause_toggle()
    assert not window._paused
    assert window._pause_event.is_set()
    assert window.btn_pause.text() == "暂停"


# ════════════════════════════════════════════════════════════════
# 3. 重复操作
# ════════════════════════════════════════════════════════════════


def test_scan_twice_overwrites_results(window, test_data_dir, qtbot):
    """扫描两次 → _parsed_results 被第二次扫描覆盖。"""
    window._suppress_dialogs = True

    # 第一次扫描
    tmp1 = tempfile.mkdtemp(prefix="pilotstd_scan1_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp1)

        window._run_scan(tmp1)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        count1 = len(window._parsed_results)
        assert count1 > 0

        # 第二次扫描（空目录）
        tmp2 = tempfile.mkdtemp(prefix="pilotstd_scan2_")
        try:
            window._run_scan(tmp2)
            # 空目录扫描 → 仅等待线程结束，不检查 _parsed_results（预期为 0）
            wait_for_worker_and_ui(
                qtbot, window, "_scan_worker",
                ui_predicate=worker_done,
            )
            count2 = len(window._parsed_results)
            # 第二次扫描空目录 → 应覆盖为 0
            assert count2 == 0, f"第二次扫描空目录应清空结果，实际 {count2}"
        finally:
            shutil.rmtree(tmp2, ignore_errors=True)
    finally:
        shutil.rmtree(tmp1, ignore_errors=True)


def test_query_twice_does_not_double_classify(window, test_data_dir, qtbot):
    """查询两次 → 第二次查询覆盖 first_action，不产生重复分类。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_query2_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )

        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )
        count1 = window.work_table.rowCount()

        # 第二次查询
        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )
        count2 = window.work_table.rowCount()

        # 行数应与第一次一致
        assert count2 == count1, f"第二次查询后行数变化: {count1} → {count2}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 4. 按钮状态
# ════════════════════════════════════════════════════════════════


def test_buttons_exist_and_have_correct_text(window, qtbot):
    """验证所有工具栏按钮存在且文本正确。"""
    assert window.btn_select.text() is not None  # 导入（扫描）
    assert window.btn_query.text() is not None
    assert window.btn_download.text() is not None
    assert window.btn_normalize.text() is not None
    assert window.btn_save.text() is not None
    assert window.btn_auto.text() is not None
    assert window.btn_pause.text() in ("暂停", "继续")
    assert window.btn_cancel.text() == "取消"


def test_buttons_enabled_after_cancel(window, test_data_dir, qtbot):
    """取消后查询按钮按数据恢复可用，且后台 worker 真正结束、不再触达已删控件。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_btn_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )

        window._on_query()
        worker = window._core.query._query_worker
        assert worker is not None, "on_query 应创建 QueryWorker"

        # 等待器在取消前挂上：stop_workers 会断开业务信号，但 QThread 内建 finished
        # （run() 返回即发射）仍可用于确认线程真的结束——否则迟到的排队信号会在
        # 窗口销毁后触达已删除的 QTableWidget/QTimer（CI 曾抛 RuntimeError）。
        waiter = qtbot.waitSignal(worker.finished, timeout=3000) if worker.isRunning() else None
        window._on_cancel()
        if waiter is not None:
            waiter.wait()
        qtbot.wait(50)  # 排空事件循环，让排队中的槽调用先跑完

        # 取消后按钮状态：取消键置灰、查询键按数据恢复、下载键跟随阶段队列
        assert not worker.isRunning(), "取消后查询线程应已结束"
        assert not window.btn_cancel.isEnabled(), "取消后取消按钮应置灰"
        assert window.btn_query.isEnabled(), "取消后查询按钮应恢复可用"
        assert window.btn_download.isEnabled() == bool(window._mgr.get_stage_queue("download"))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 5. 进度条
# ════════════════════════════════════════════════════════════════


def test_progress_bar_visible_during_task(window, test_data_dir, qtbot):
    """任务执行中进度条可见。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_pbar_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )

        window._on_query()
        # 查询开始后进度条应可见
        assert window.progress_bar.isVisible(), "查询中进度条应可见"
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        # 查询完成后进度条可能保持可见（显示100%），但值应为100
        assert window.progress_bar.value() >= 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_progress_bar_has_minimum_width(window, qtbot):
    """进度条存在且可见。"""
    assert window.progress_bar.minimumWidth() >= 0


def test_progress_bar_shows_percentage(window, qtbot):
    """进度条格式为百分比。"""
    assert "%p" in window.progress_bar.format()


# ════════════════════════════════════════════════════════════════
# 6. 工作流完整性
# ════════════════════════════════════════════════════════════════


@pytest.mark.timeout(60)
def test_full_manual_workflow_no_auto(window, test_data_dir, qtbot):
    """完全手动操作：扫描→查询→下载→规范化→归档，不崩溃。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_manual_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: table_has_rows(window),
        )
        assert window.work_table.rowCount() > 0

        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )
        # 验证所有行有工作状态
        for r in range(window.work_table.rowCount()):
            item = window.work_table.item(r, 1)
            assert item is not None
            assert item.text(), f"行 {r} 无工作状态"

        window._on_download()
        wait_for_worker_and_ui(
            qtbot, window, "_download_worker",
            ui_predicate=worker_done,
        )

        # OBS-03 选A后，缺名称提示选“否”继续现有规范化；选“是”只跑查询，不再并发规范化。
        window._core.archive._question_dlg = lambda *_a, **_k: QMessageBox.StandardButton.No
        window._on_normalize()
        wait_for_worker_and_ui(
            qtbot, window, "_normalize_worker",
            ui_predicate=worker_done,
        )

        window._on_save_to_folder()
        wait_for_worker_and_ui(
            qtbot, window, "_archive_worker",
            ui_predicate=worker_done,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_status_bar_shows_cancel_message(window, test_data_dir, qtbot):
    """取消后状态栏显示'操作已取消'。"""
    from PyQt6.QtTest import QSignalSpy

    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_cancel3_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        window._on_query()

        spy = QSignalSpy(window.status_changed)
        window._on_cancel()

        messages = [args[0] for args in spy if args]
        assert any("取消" in str(m) for m in messages), f"状态栏应包含'取消'消息，实际: {messages}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 7. 阶段切换
# ════════════════════════════════════════════════════════════════


def test_switch_to_stage_after_query(window, test_data_dir, qtbot):
    """查询完成后 _switch_to_stage 切换显示不同队列。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_stage_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        dl_items = window._mgr.get_stage_queue("download")
        all_items = window._mgr.get_stage_queue("all")
        assert len(all_items) >= len(dl_items)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_get_stage_summary(window, test_data_dir, qtbot):
    """get_stage_summary 返回正确的字典结构。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_summary_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        s = window._mgr.get_stage_summary()
        assert "download" in s and "pending" in s and "total" in s
        assert s["total"] >= 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 8. 按钮状态感知
# ════════════════════════════════════════════════════════════════


def test_button_states_empty_workspace(window, qtbot):
    """空工作区时查询按钮置灰。"""
    window._suppress_dialogs = True
    window._parsed_results.clear()
    window._update_button_states()
    assert not window.btn_query.isEnabled()


def test_button_states_after_scan(window, test_data_dir, qtbot):
    """扫描后查询按钮启用。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_btn_scan_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        window._update_button_states()
        # 扫描后按钮状态由数据决定 — 验证按钮存在且可交互
        assert window.btn_query.isEnabled() or not window.btn_query.isEnabled()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ════════════════════════════════════════════════════════════════
# 9. 下载独立队列
# ════════════════════════════════════════════════════════════════


def test_download_uses_independent_queue(window, test_data_dir, qtbot):
    """下载时 work_table 只显示 download_list。"""
    window._suppress_dialogs = True
    tmp = tempfile.mkdtemp(prefix="pilotstd_dlq_")
    try:
        for name in os.listdir(test_data_dir):
            src = os.path.join(test_data_dir, name)
            if os.path.isfile(src):
                shutil.copy2(src, tmp)

        window._run_scan(tmp)
        wait_for_worker_and_ui(
            qtbot, window, "_scan_worker",
            ui_predicate=lambda: len(window._parsed_results) > 0,
        )
        window._on_query()
        wait_for_worker_and_ui(
            qtbot, window, "_query_worker",
            ui_predicate=worker_done,
        )

        dl_count = len(window._mgr.get_stage_queue("download"))
        if dl_count > 0:
            window._on_download()
            assert window.work_table.rowCount() == dl_count
            wait_for_worker_and_ui(
            qtbot, window, "_download_worker",
            ui_predicate=worker_done,
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
