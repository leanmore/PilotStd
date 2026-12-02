"""B3 扫描消费 lane：未识别文件树的「原因」列消费共享扫描失败原因。

共享 0.254 lane 的扫描分类器给未识别项带失败原因（文件格式不支持/非标准文件/…）；
Win 侧只做展示接线：有原因就显示，字段暂缺（仍是纯路径字符串）就显示 `-`，
**不在界面侧重造分类规则**。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import Qt

from pilotstd.i18n import _
from pilotstd.ui.core.handlers._cleanup import CleanupHandler
from pilotstd.ui.core.handlers.cleanup_flow_engine import CleanupFlowEngine


def _handler(entries: list, scan_root: str) -> CleanupHandler:
    """构造只含树构建依赖的处理器替身（不走真实文件系统遍历）。"""
    handler = CleanupHandler.__new__(CleanupHandler)
    handler._engine = CleanupFlowEngine()
    handler._get_unrecognized_files = lambda: entries
    handler._get_scan_source_root = lambda: scan_root
    return handler


def _child_reason(tree, basename: str) -> str:
    """按文件名找子节点，返回原因列文本。"""
    for i in range(tree.topLevelItemCount()):
        group = tree.topLevelItem(i)
        for j in range(group.childCount()):
            item = group.child(j)
            if item.text(0) == basename:
                return item.text(3)
    raise AssertionError(f"未找到子节点: {basename}")


def test_reason_column_added_and_grouping_kept(qapp, tmp_path) -> None:
    """四列表头（含原因）；按后缀分组行为保留。"""
    root = str(tmp_path)
    entries = [
        f"{root}/a.pdf",
        f"{root}/b.pdf",
        f"{root}/c.txt",
    ]
    tree, checkboxes = _handler(entries, root).build_unrecognized_tree(str(tmp_path / "target"))

    assert tree.columnCount() == 4
    assert tree.headerItem().text(3) == _("csv_header_reason")
    assert tree.topLevelItemCount() == 2  # .pdf / .txt 两组
    assert tree.topLevelItem(0).text(0).startswith(".pdf (2)")
    assert tree.topLevelItem(1).text(0).startswith(".txt (1)")
    assert len(checkboxes) == 3


def test_reason_missing_renders_placeholder(qapp, tmp_path) -> None:
    """共享层暂未提供原因（纯路径字符串）时显示 `-`，不硬依赖 0.254 字段。"""
    root = str(tmp_path)
    tree, _ = _handler([f"{root}/a.pdf"], root).build_unrecognized_tree(str(tmp_path / "t"))
    assert _child_reason(tree, "a.pdf") == "-"


def test_reason_consumed_from_dict_and_object(qapp, tmp_path) -> None:
    """条目为字典/对象时消费共享原因字段（文案优先，机器键也可显示）。"""
    root = str(tmp_path)
    entries = [
        {"file_path": f"{root}/a.pdf", "reason": "文件格式不支持"},
        SimpleNamespace(file_path=f"{root}/b.pdf", reason_key="file_missing"),
    ]
    tree, checkboxes = _handler(entries, root).build_unrecognized_tree(str(tmp_path / "t"))
    assert _child_reason(tree, "a.pdf") == "文件格式不支持"
    assert _child_reason(tree, "b.pdf") == "file_missing"
    assert len(checkboxes) == 2


def test_collect_selected_still_works_for_object_entries(qapp, tmp_path) -> None:
    """原因字段接入后，「收集未识别文件」仍按路径收集勾选项。"""
    src = tmp_path / "x.pdf"
    src.write_bytes(b"x")
    root = str(tmp_path)
    entry = {"file_path": str(src), "reason": "非标准资料"}
    tree, checkboxes = _handler([entry], root).build_unrecognized_tree(str(tmp_path / "target"))
    assert checkboxes[0].checkState(0) == Qt.CheckState.Checked
    selected = _handler([entry], root).collect_selected_files(checkboxes)
    assert selected == [(str(src), "x.pdf")]
