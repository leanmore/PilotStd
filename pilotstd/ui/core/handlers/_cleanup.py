# 模块：项目//核心/处理器/_脚本
"""CleanupHandler — 空文件夹清理 + 未识别文件收集，替代 CleanupMixin。

薄包装层：实际文件系统遍历 + Worker 管理 + Qt 控件交互。
纯逻辑委托给 CleanupFlowEngine。
"""

from __future__ import annotations

import logging
import os
import shutil
import stat as _stat
from typing import TYPE_CHECKING, Any, Callable

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressDialog,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from ...errors import format_ui_error

if TYPE_CHECKING:
    from PyQt6.QtWidgets import QWidget

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ....core.file_utils import ensure_long_path, safe_move
from ....i18n import _
from ....platform.desktop_audit import audit_cleanup_deleted
from .cleanup_flow_engine import CleanupFlowEngine

logger = logging.getLogger(__name__)

# 未识别项的路径字段候选（共享扫描结果从「纯路径字符串」升级为对象时兼容旧格式）
_UNRECOGNIZED_PATH_KEYS = ("file_path", "path", "filename", "name")
# 未识别项的原因字段候选：0.254 分类器可能给可读文案（reason_label/reason）或机器键
_UNRECOGNIZED_REASON_KEYS = ("reason_label", "reason", "reason_key", "error", "message")
# 原因列无数据时的占位符（不硬依赖 0.254 的失败原因字段）
_UNRECOGNIZED_REASON_EMPTY = "-"


def _unrecognized_path(entry: Any) -> str:
    """从未识别项取文件路径：字符串原样，字典/对象按候选字段宽松读取。"""
    if isinstance(entry, str):
        return entry
    for key in _UNRECOGNIZED_PATH_KEYS:
        value = entry.get(key) if isinstance(entry, dict) else getattr(entry, key, None)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _unrecognized_reason(entry: Any) -> str:
    """从未识别项取失败原因文案：字符串条目没有原因，返回空串交界面显示占位符。"""
    if isinstance(entry, str):
        return ""
    for key in _UNRECOGNIZED_REASON_KEYS:
        value = entry.get(key) if isinstance(entry, dict) else getattr(entry, key, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


class FileMoveWorker(QThread):
    """后台线程：逐文件搬迁到标准库，通过信号通知进度。"""

    progress_changed = pyqtSignal(int)  # 当前进度 (1-based index)
    move_done = pyqtSignal(int)  # 成功移动数
    error_occurred = pyqtSignal(str)  # 错误信息

    def __init__(self, selected: list[tuple[str, str]], root_dir: str, parent: Any = None) -> None:
        super().__init__(parent)
        self._selected = selected
        self._root_dir = root_dir

    def run(self) -> None:
        """后台线程主循环：逐文件搬迁到标准库，通过信号通知进度。"""
        moved = 0
        for i, (src, rel) in enumerate(self._selected):
            if self.isInterruptionRequested():
                break
            self.progress_changed.emit(i + 1)
            dst = os.path.join(self._root_dir, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            try:
                safe_move(src, dst, on_exists="skip")
                moved += 1
                logger.info("未识别文件已搬迁: %s", rel)
            except OSError as e:
                logger.error("搬迁失败: %s: %s", src, e)
                self.error_occurred.emit(format_ui_error(e))
        self.move_done.emit(moved)


class CleanupHandler:
    """空文件夹清理 + 未识别文件收集。

    通过依赖注入替代 Mixin 继承，所有外部依赖通过构造参数传入。
    """

    def __init__(
        self,
        config: Any,
        status_callback: Callable[[str], None],
        question_dlg: Callable[[str, str], Any],
        get_library_root: Callable[[], str],
        get_unrecognized_files: Callable[[], list[str]],
        clear_unrecognized_files: Callable[[], None],
        get_scan_source_root: Callable[[], str],
        parent: QWidget | None = None,
    ) -> None:
        self._config = config
        self._status = status_callback
        self._question = question_dlg
        self._get_library_root = get_library_root
        self._get_unrecognized_files = get_unrecognized_files
        self._clear_unrecognized_files = clear_unrecognized_files
        self._get_scan_source_root = get_scan_source_root
        self._parent = parent
        self._engine = CleanupFlowEngine()

    # ── 只读属性确认 ─────────────────────────────────────────

    def ensure_clear_readonly(self) -> bool:
        """确认是否可以清除只读属性。首次运行时弹窗询问用户意愿并记忆。"""
        if not self._config.get("file.clear_readonly", True):
            return False
        # 首次询问
        if not self._config.get("file.clear_readonly_asked", False):
            reply = self._question(_("msg_readonly_title"), _("msg_readonly_prompt"))
            self._config.set("file.clear_readonly_asked", True)
            if reply == QMessageBox.StandardButton.No:
                self._config.set("file.clear_readonly", False)
                return False
        return True

    # ── 清理空文件夹 ─────────────────────────────────────────

    def scan_empty_dirs(self, path: str) -> tuple[list[str], list[str], str]:
        """扫描目录：返回 (完全空目录列表, 仅含过期文件夹目录列表, 过期文件夹名)。

        Handler 负责文件系统遍历构建 dir_tree，Engine 负责纯内存分析。
        """
        expire_folder = self._config.get("storage.expire_folder", "过期作废")  # i18n-allow: 业务目录名（数据值）

        # 文件系统遍历→构建_（的/职责）
        dir_tree: dict[str, list[str]] = {}
        try:
            for entry in os.scandir(path):
                if not entry.is_dir():
                    continue
                try:
                    children = list(os.scandir(entry.path))
                    dir_tree[entry.path] = [c.name for c in children]
                except OSError:
                    continue
        except OSError as e:
            # 用户主动点“清理空目录”却失败 ⇒ 不能只在调试里留痕，
            # 否则界面只会显示“没有可清理目录”，看着像正常结果（P2-10 批 4）
            logger.warning("scan cleanup dir tree failed (%s): %s", path, e)

        # ：纯内存分析
        empty_dirs, expire_only = self._engine.scan_empty_dirs(dir_tree, expire_folder_name=expire_folder)

        return empty_dirs, expire_only, expire_folder

    def confirm_empty_dirs_deletion(self, empty_dirs: list[str], expire_only: list[str]) -> bool:
        """弹窗确认删除：显示空目录数 + 仅含过期目录数。返回用户是否确认。"""
        total = len(empty_dirs) + len(expire_only)
        if total == 0:
            QMessageBox.information(self._parent, _("dialog_cleanup_title"), _("msg_cleanup_none"))
            return False

        reply = self._question(
            _("dialog_cleanup_title"),
            _("msg_cleanup_confirm").format(empty=len(empty_dirs), expire=len(expire_only)),
        )
        return bool(reply == QMessageBox.StandardButton.Yes)

    def delete_empty_dirs(self, empty_dirs: list[str], expire_only: list[str], expire_folder: str) -> int:
        """删除空目录 + 逐条确认删除仅含过期文件夹的目录。返回成功删除数。"""
        deleted = 0
        # 删除完全空的目录
        for d in empty_dirs:
            try:
                os.rmdir(d)
                deleted += 1
                logger.info("删除空目录: %s", d)
            except OSError as e:
                logger.error("删除空目录失败: %s: %s", d, e)

        # 对仅含过期文件夹的目录，逐个确认后
        for d in expire_only:
            name = os.path.basename(d)
            reply2 = self._question(
                _("dialog_cleanup_title"),
                _("msg_cleanup_expire_only").format(name=name, expire=expire_folder),
            )
            if reply2 == QMessageBox.StandardButton.Yes:
                if self.ensure_clear_readonly():
                    for _root, _dirs, _files in os.walk(d, followlinks=False):
                        for _f in _files:
                            try:
                                os.chmod(os.path.join(_root, _f), _stat.S_IWRITE)
                            except OSError as e:
                                logger.debug("clear readonly during cleanup failed (%s): %s", _f, e)
                try:
                    shutil.rmtree(d, onerror=lambda _func, _path, _excinfo: None)
                    deleted += 1
                    logger.info("删除仅含过期目录的文件夹: %s", d)
                except OSError as e:
                    logger.error("删除失败: %s: %s", d, e)
                    QMessageBox.warning(
                        self._parent,
                        _("dialog_cleanup_title"),
                        _("archive.delete_failed").format(name=name, error=e),
                    )

        # 本地审计（与 Web CLEAN_EMPTY_DIRS 同名；actor 由 Desktop 注入的 provider 合并）
        audit_cleanup_deleted(deleted)
        QMessageBox.information(self._parent, _("dialog_cleanup_title"), _("msg_cleanup_done").format(count=deleted))
        return deleted

    def on_cleanup_empty_dirs(self) -> None:
        """清理空文件夹：选择目录 → 扫描 → 确认 → 删除 → 汇总。"""
        path = QFileDialog.getExistingDirectory(None, _("dialog_select_cleanup_dir"))
        if not path:
            return
        path = ensure_long_path(path)

        empty_dirs, expire_only, expire_folder = self.scan_empty_dirs(path)
        if not self.confirm_empty_dirs_deletion(empty_dirs, expire_only):
            return

        self.delete_empty_dirs(empty_dirs, expire_only, expire_folder)

    # ── 未识别文件处理 ───────────────────────────────────────

    def build_unrecognized_tree(self, root_dir: str) -> tuple[QTreeWidget, list[QTreeWidgetItem]]:
        """构建未识别文件列表树（含复选框），按后缀分组，四列：文件名/源目录/目标目录/原因。

        原因列消费共享扫描结果里的失败原因（0.254 分类器）；若共享层暂未提供该字段
        （条目仍是纯路径字符串、或对象没有原因），该列显示 `-`，**不在界面侧重造分类规则**。
        """
        tree = QTreeWidget()
        tree.setHeaderLabels(
            [_("header_file_name"), _("header_source_dir"), _("header_target_dir"), _("csv_header_reason")]
        )
        tree.setColumnWidth(0, 260)
        tree.setColumnWidth(1, 280)
        tree.setColumnWidth(2, 260)
        tree.setColumnWidth(3, 200)
        checkboxes: list[QTreeWidgetItem] = []
        scan_root = self._get_scan_source_root()

        # ：按后缀分组（分组仍交给纯逻辑引擎；先把条目归一为路径列表）
        files = self._get_unrecognized_files()
        path_reasons: dict[str, str] = {}
        paths: list[str] = []
        for entry in files:
            path = _unrecognized_path(entry)
            if not path:
                continue
            paths.append(path)
            path_reasons.setdefault(path, _unrecognized_reason(entry))
        grouped = self._engine.build_unrecognized_tree(paths)

        for suffix, suffix_files in sorted(grouped.items()):
            suffix_label = suffix if suffix else _("no_extension")
            group = QTreeWidgetItem([f"{suffix_label} ({len(suffix_files)})", "", "", ""])
            tree.addTopLevelItem(group)
            for fpath in suffix_files:
                try:
                    rel = os.path.relpath(fpath, scan_root)
                # Windows 下 fpath 与 scan_root 跨盘符时 relpath 抛 ValueError，退回 basename 当相对路径。
                # 这样该项会丢失子目录层级、扁平落到目标根目录（同名按 skip 跳过），但整棵树仍能构建完。
                except ValueError:
                    rel = os.path.basename(fpath)
                src_dir = os.path.dirname(fpath)
                tgt_dir = os.path.join(root_dir, os.path.dirname(rel))
                reason = path_reasons.get(fpath) or _UNRECOGNIZED_REASON_EMPTY
                item = QTreeWidgetItem([os.path.basename(fpath), src_dir, tgt_dir, reason])
                item.setCheckState(0, Qt.CheckState.Checked)
                item.setData(0, 1, fpath)
                group.addChild(item)
                checkboxes.append(item)
            group.setExpanded(True)

        return tree, checkboxes

    def collect_selected_files(self, checkboxes: list[QTreeWidgetItem]) -> list[tuple[str, str]]:
        """从勾选的树节点收集 (源路径, 相对路径)。"""
        selected: list[tuple[str, str]] = []
        scan_root = self._get_scan_source_root()
        for item in checkboxes:
            if item.checkState(0) != Qt.CheckState.Checked:
                continue
            src = item.data(0, 1)
            if not os.path.exists(src):
                continue
            try:
                rel = os.path.relpath(src, scan_root)
            # 收集勾选文件时跨盘 ValueError 同样退回 basename：搬迁目标被压平到标准库根目录、丢失原目录层级。
            # 同名项因 on_exists="skip" 不会覆盖；换来整批选择不会因一项路径计算失败。
            except ValueError:
                rel = os.path.basename(src)
            selected.append((src, rel))
        return selected

    def move_unrecognized_files(self, selected: list[tuple[str, str]], parent: QDialog) -> int:
        """后台线程逐文件搬迁到标准库，UI 保持响应。返回成功移动数。"""
        root_dir = self._get_library_root()
        progress = QProgressDialog(_("msg_collect_progress"), _("btn_cancel"), 0, len(selected), parent)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        progress.setValue(0)

        result = {"moved": 0}

        worker = FileMoveWorker(selected, root_dir, parent)
        # 错误不能只发进空处：self._status 即构造注入的 status_callback（主窗口接 status_changed）
        worker.error_occurred.connect(self._status)
        worker.progress_changed.connect(progress.setValue)
        progress.canceled.connect(worker.requestInterruption)
        worker.move_done.connect(lambda n: result.update({"moved": n}))
        worker.move_done.connect(progress.close)
        worker.finished.connect(worker.deleteLater)
        from PyQt6.QtCore import QEventLoop

        loop = QEventLoop()
        worker.move_done.connect(loop.quit)
        worker.finished.connect(loop.quit)
        worker.start()
        loop.exec()
        return result["moved"]

    def on_collect_unrecognized(self) -> None:
        """未识别文件处理：列出扫描中解析失败的文件，用户勾选后搬迁。"""
        files = self._get_unrecognized_files()
        if not files:
            QMessageBox.information(self._parent, _("dialog_collect_unrecognized"), _("msg_collect_none"))
            return

        dlg = BaseDialog(self._parent)
        dlg.setWindowTitle(_("dialog_collect_unrecognized"))
        dlg.setMinimumSize(700, 400)
        layout = QVBoxLayout(dlg)

        info_label = QLabel(_("msg_collect_confirm").format(count=len(files)))
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        root_dir = self._get_library_root()
        tree, checkboxes = self.build_unrecognized_tree(root_dir)
        layout.addWidget(tree)

        btn_layout = QHBoxLayout()
        btn_all = BaseButton(_("select_all"), kind="secondary")
        btn_none = BaseButton(_("deselect_all"), kind="secondary")
        btn_ok = BaseButton(_("btn_ok"), kind="primary")
        btn_cancel = BaseButton(_("btn_cancel"), kind="ghost")

        def _set_all(state: Qt.CheckState) -> None:
            for cb in checkboxes:
                cb.setCheckState(0, state)

        btn_all.clicked.connect(lambda: _set_all(Qt.CheckState.Checked))
        btn_none.clicked.connect(lambda: _set_all(Qt.CheckState.Unchecked))
        btn_ok.clicked.connect(dlg.accept)
        btn_cancel.clicked.connect(dlg.reject)
        btn_layout.addWidget(btn_all)
        btn_layout.addWidget(btn_none)
        btn_layout.addStretch()
        btn_layout.addWidget(btn_ok)
        btn_layout.addWidget(btn_cancel)
        layout.addLayout(btn_layout)

        if dlg.exec() != BaseDialog.DialogCode.Accepted:
            return

        selected = self.collect_selected_files(checkboxes)
        if not selected:
            self._clear_unrecognized_files()
            return

        moved = self.move_unrecognized_files(selected, dlg)

        self._clear_unrecognized_files()
        QMessageBox.information(
            self._parent,
            _("dialog_collect_unrecognized"),
            _("msg_collect_done").format(count=moved),
        )
