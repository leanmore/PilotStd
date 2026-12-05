"""Extracted dialog/progress methods for MainWindow."""

from __future__ import annotations

import logging
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_dialog import BaseDialog

from ....i18n import _

logger = logging.getLogger("pilotstd.ui")


# ── 对话框操作 ──


def _question_dlg(self, title: str, msg: str) -> QMessageBox.StandardButton:
    """弹出是/否确认对话框。自动运行时跳过对话框直接返回是。"""
    if self._suppress_dialogs:
        return QMessageBox.StandardButton.Yes
    dlg = QMessageBox(self)  # type: ignore[call-overload]
    dlg.setWindowTitle(title)
    dlg.setText(msg)
    dlg.setIcon(QMessageBox.Icon.Question)
    btn_yes = dlg.addButton(_("btn_yes"), QMessageBox.ButtonRole.YesRole)
    dlg.addButton(_("btn_no"), QMessageBox.ButtonRole.NoRole)
    dlg.exec()
    return QMessageBox.StandardButton.Yes if dlg.clickedButton() == btn_yes else QMessageBox.StandardButton.No


def _stage_prereq_dialog(self, title: str, msg: str, prereq_label: str = "") -> str:
    """弹出阶段前置条件对话框。返回 'run_prereq' / 'skip' / 'cancel'。"""
    if self._suppress_dialogs:
        return "skip"
    dlg = QMessageBox(self)  # type: ignore[call-overload]
    dlg.setWindowTitle(title)
    dlg.setText(msg)
    dlg.setIcon(QMessageBox.Icon.Warning)
    btn_prereq = dlg.addButton(prereq_label or _("btn_run_prereq"), QMessageBox.ButtonRole.AcceptRole)
    btn_skip = dlg.addButton(_("btn_skip_prereq"), QMessageBox.ButtonRole.NoRole)
    dlg.addButton(_("btn_cancel"), QMessageBox.ButtonRole.RejectRole)
    dlg.exec()
    clicked = dlg.clickedButton()
    if clicked == btn_prereq:
        return "run_prereq"
    if clicked == btn_skip:
        return "skip"
    return "cancel"


# ── 阶段弹窗 ──


def _show_stage_dialog(self, title: str, message: str, next_action: Any = None, next_label: str = "") -> None:
    """弹出阶段结果展示对话框，可选"下一步"按钮触发后续操作。"""
    if self._suppress_dialogs:
        if next_action:
            next_action()
        return
    dlg = BaseDialog(self)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(400)
    dlg.resize(600, 500)
    dlg.setSizeGripEnabled(False)
    dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    layout = QVBoxLayout(dlg)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    container = QWidget()
    container_layout = QVBoxLayout(container)
    label = QLabel(message)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    container_layout.addWidget(label)
    container_layout.addStretch()
    scroll.setWidget(container)
    layout.addWidget(scroll)
    btn_layout = QHBoxLayout()
    btn_layout.addStretch()
    if next_action:
        next_btn = BaseButton(next_label, kind="secondary")
        next_btn.clicked.connect(lambda: [dlg.accept(), next_action()])  # type: ignore[func-returns-value]
        btn_layout.addWidget(next_btn)
    close_btn = BaseButton(_("btn_close"), kind="ghost")
    close_btn.clicked.connect(dlg.accept)
    btn_layout.addWidget(close_btn)
    layout.addLayout(btn_layout)
    dlg.exec()


# ── 任务注册 ──


def _register_task(self, label: str, total: int, completed: int, failed: int = 0) -> None:
    """将操作记录为后台任务（用于任务中心展示）。失败时静默降级。"""
    try:
        from ....task.models import TaskType

        # 与任务中心展示侧的 6 类业务名对齐（W1 §3.3 指出写入方原先只映射 4 类、缺 `expire`；
        # 2026-12-01 Win B0 / BUG-4：归档路径传 `label=「保存」`，缺键会落成 `SCAN`（显示「扫描」），
        # 故补 `保存 → TaskType.ARCHIVE`，与「规范化 → ORGANIZE」区分开。
        type_map = {
            _("task_scan"): TaskType.SCAN,
            _("task_query"): TaskType.QUERY,
            _("task_download"): TaskType.DOWNLOAD,
            _("task_normalize"): TaskType.ORGANIZE,
            _("task_save"): TaskType.ARCHIVE,
            _("task_expire"): TaskType.EXPIRE,
        }
        task = self._mgr.task_queue.enqueue(type_map.get(label, TaskType.SCAN), total_items=total)
        self._mgr.task_queue.update_progress(task, completed=completed, failed=failed)
    except Exception as e:
        logger.warning(_("task_register_failed").format(error=e))


# 进度条缓动已迁移至项目..核心._.
