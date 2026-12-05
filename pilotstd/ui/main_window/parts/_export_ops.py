"""Extracted export methods for MainWindow."""

from __future__ import annotations

import logging
import os
from typing import Any

from PyQt6.QtCore import QStandardPaths
from PyQt6.QtWidgets import QFileDialog

from ....i18n import _
from ...dialogs import ExportFileListDialog
from ...table_constants import WORK_COLUMN_KEYS, WORK_COLUMNS
from ...widgets.base_dialog import BaseDialog

logger = logging.getLogger("pilotstd.ui")

_MAX_FOLDER_DEPTH = 50


# ── 文件清单导出 ──


def _on_export_file_list(self) -> None:
    """导出文件清单到 txt/csv 文件（可选是否包含完整路径）。"""
    path = self._get_selected_path()
    if not path:
        path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    dlg = ExportFileListDialog(self, path)
    if dlg.exec() != BaseDialog.DialogCode.Accepted:
        return
    root = dlg.source_path
    include_path = dlg.include_path
    save_path, __ = QFileDialog.getSaveFileName(
        self, _("export_file_list"), "file_list.txt", "TXT (*.txt);;CSV (*.csv)"
    )
    if not save_path:
        return
    lines = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in ("过期作废", "__pycache__")]  # i18n-allow: 业务目录名
        for fn in filenames:
            try:
                full = os.path.join(dirpath, fn)
                lines.append(full if include_path else fn)
            except OSError as e:
                logger.debug("export file list entry failed (%s): %s", fn, e)
    with open(save_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    self.status_changed.emit(_("export.file_list_saved").format(path=save_path, count=len(lines)))


# ── 文件夹树导出 ──


def _on_export_folder_tree(self) -> None:
    """导出文件夹树形层次结构到 txt 文件。"""
    path = self._get_selected_path()
    if not path:
        path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)
    if not os.path.isdir(path):
        return
    save_path, __ = QFileDialog.getSaveFileName(self, _("export_folder_tree"), "folder_tree.txt", "TXT (*.txt)")
    if not save_path:
        return
    lines: list[str] = []
    self._collect_folder_tree(path, lines, prefix="")
    with open(save_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    self.status_changed.emit(_("export.folder_tree_saved").format(path=save_path, count=len(lines)))


# ── 树形结构递归收集 ──


def _collect_folder_tree(self, root: str, lines: list[Any], prefix: str, depth: int = 0) -> None:
    """递归收集文件夹树形结构（带深度保护，跳过隐藏和过期目录）。"""
    if depth > _MAX_FOLDER_DEPTH:
        lines.append(_("common.more_depth").format(prefix=prefix, max=_MAX_FOLDER_DEPTH))
        return
    lines.append(f"{prefix}{os.path.basename(root) or root}")
    try:
        entries = sorted(os.scandir(root), key=lambda e: (not e.is_dir(), e.name.lower()))
    except (PermissionError, OSError) as e:
        # 导出内容会被静默截断（缺这一层子树），必须留痕（U-3/U-4 批 3 升为警告）
        # i18n-allow: 内部运维日志
        logger.warning("导出失败（目录树被截断，无法读取目录）: %s: %s", root, e)
        return
    count = 0
    for entry in entries:
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            continue
        # i18n-allow: 业务目录名（数据值）
        if not is_dir or entry.name.startswith(".") or entry.name in ("__pycache__", "过期作废"):
            continue
        count += 1
    idx = 0
    for entry in entries:
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            continue
        # i18n-allow: 业务目录名（数据值）
        if not is_dir or entry.name.startswith(".") or entry.name in ("__pycache__", "过期作废"):
            continue
        idx += 1
        connector = "├── " if idx < count else "└── "
        child_prefix = prefix + ("│   " if idx < count else "    ")
        lines.append(f"{prefix}{connector}{entry.name}")
        self._collect_folder_tree(entry.path, lines, child_prefix, depth + 1)


# ── 诊断报告导出 ──


def _on_export_diag(self) -> None:
    """导出诊断报告到日志文件：配置 + 工作区状态 + 运行日志。"""
    import platform
    from datetime import datetime

    path, __ = QFileDialog.getSaveFileName(
        self, _("export_diag"), f"pilotstd_diag_{datetime.now():%Y%m%d_%H%M%S}.log", "LOG (*.log)"
    )
    if not path:
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(_("export.diag.header"))
        f.write(_("export.diag.time").format(time=f"{datetime.now():%Y-%m-%d %H:%M:%S}"))
        f.write(f"Python: {platform.python_version()} | {platform.system()} {platform.release()}\n\n")
        f.write(_("export.diag.config"))
        for key in [
            "storage.root_dir",
            "query.use_cache",
            "query.site_order",
            "appearance.theme",
            "appearance.column_visibility",
            "scan.skip_folders",
            "scan.extensions",
        ]:
            f.write(f"  {key}: {self._config.get(key, 'N/A')}\n")
        f.write(_("export.diag.workspace"))
        f.write(_("export.diag.parsed_count").format(count=len(self._parsed_results)))
        f.write(_("export.diag.table_rows").format(count=self.work_table.rowCount()))
        hidden_cols = [_(WORK_COLUMN_KEYS[c]) for c in range(len(WORK_COLUMNS)) if self.work_table.isColumnHidden(c)]
        f.write(_("export.diag.hidden_cols").format(cols=hidden_cols))
        f.write(_("export.diag.log"))
        f.write(self.log_view.toPlainText())
    self.status_changed.emit(_("export.diag_saved").format(path=path))
