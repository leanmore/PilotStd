# tests/gui/test_scan_input_tolerance_and_state.py
"""B1：Win 扫描/CSV 输入容错 + BUG-7 扫描期 file_index 写点收敛（GUI 回归）。

- 输入容错：`TSG 气瓶安全技术规程 23-2021.pdf` 单文件扫描应解析为规范编号
  `TSG 23-2021`，表格保留原串用于展示；
- BUG-7：单文件扫描**不得**把 file_index 写成「现行」（旧实现扫描即写 = 伪造有效性），
  file_index 单一写点归 organizer。
"""

from __future__ import annotations

import csv
import os
import shutil
import tempfile

import pytest

pytest.importorskip("PyQt6")


def _copy_as(test_data_dir: str, tmp_dir: str, target_name: str) -> str:
    """复制 fixture PDF 到临时目录并重命名为目标文件名。"""
    src = os.path.join(test_data_dir, "GBT 1.1-2020.pdf")
    dst = os.path.join(tmp_dir, target_name)
    shutil.copy2(src, dst)
    return dst


def test_single_file_scan_parses_mixed_name(window, test_data_dir):
    """名称+编号混输文件名：扫描命中规范编号，名称列回显原串。"""
    tmp = tempfile.mkdtemp(prefix="pilotstd_b1_scan_mixed_")
    try:
        path = _copy_as(test_data_dir, tmp, "TSG 气瓶安全技术规程 23-2021.pdf")
        handler = window._core.scan
        handler.run_scan(path)

        table = window.work_table
        assert table.rowCount() == 1, "混输文件名应被解析为 1 条标准"
        assert table.item(0, 2).text() == "TSG 23-2021"
        assert "TSG 气瓶安全技术规程 23-2021" in table.item(0, 3).text()

        parsed = window._parsed_results[0]
        assert parsed.get_full_number() == "TSG 23-2021"
        assert parsed.raw_filename == "TSG 气瓶安全技术规程 23-2021"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_single_file_scan_does_not_write_file_index(window, test_data_dir):
    """BUG-7：扫描只登记工作区，不写 file_index（未查询前有效性未知，不得写「现行」）。"""
    tmp = tempfile.mkdtemp(prefix="pilotstd_b1_scan_index_")
    try:
        path = _copy_as(test_data_dir, tmp, "GBT 1.1-2020.pdf")
        handler = window._core.scan
        handler.run_scan(path)

        assert window._parsed_results, "单文件扫描应解析成功（测试前提）"
        # file_index 无记录：扫描期不写；后续查询/归档由 organizer 按真实状态写入
        assert window._mgr.get_file_index(path) is None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def test_pending_csv_parses_mixed_input(window, tmp_path):
    """待确认 CSV（编号列）同样走解析器容错：混输行可解析、纯名称行仍进失败清单。"""
    csv_path = tmp_path / "pending.csv"
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["标准编号", "标准名称"])
        writer.writerow(["TSG 气瓶安全技术规程 23-2021", ""])
        writer.writerow(["GB/T 1.1-2020", "标准化导则"])
        writer.writerow(["纯名称", ""])

    parsed_list, failed_names = window._core.query.parse_pending_csv(str(csv_path))

    assert [item.get_full_number() for item in parsed_list] == ["TSG 23-2021", "GB/T 1.1-2020"]
    assert failed_names == ["纯名称"]
