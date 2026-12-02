# 模块：项目/界面/核心/处理器/数据目录诊断面板
"""设置页「数据目录诊断」只读面板（架构矩阵 §七：诊断替代"安装目录/UAC"模型）。

展示内容（全部只读，不可编辑）：
- 当前数据目录 / 数据库 / 日志 / 备份目录；
- 来源标记（portable=exe 同级、appdata=%APPDATA%、temp=%TEMP%、dev=开发仓库）；
- 可写性（真实写探测）与磁盘可用/总量；
- 迁移说明：不同来源下"数据在哪、换目录/换机器需要搬哪些文件"。

**不是**用户/角色页：Win 是便携单用户模型，没有 RBAC；本面板只做本地诊断。
数据来源 `pilotstd.platform.portable_paths.describe_paths()`（Desktop 宿主层）。
"""

from __future__ import annotations

import logging
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QFormLayout, QGroupBox, QLabel, QWidget

from ....i18n import _

logger = logging.getLogger(__name__)

# 来源 → 三语文案键（未知来源回退为 generic）
_SOURCE_KEYS = {
    "portable": "storage_diag_source_portable",
    "appdata": "storage_diag_source_appdata",
    "temp": "storage_diag_source_temp",
    "dev": "storage_diag_source_dev",
    "default": "storage_diag_source_default",
}

# 磁盘空间换算：GB 单位（保留 1 位小数，仅供诊断展示）
_BYTES_PER_GB = 1024**3


def _fmt_disk(free_bytes: int, total_bytes: int) -> str:
    """把字节数格式化为"可用/总计 GB"；数据缺失时返回占位符。"""
    if total_bytes <= 0:
        return "—"
    free_gb = free_bytes / _BYTES_PER_GB
    total_gb = total_bytes / _BYTES_PER_GB
    return f"{free_gb:.1f} / {total_gb:.1f} GB"


def _source_text(source: str) -> str:
    """来源标记 → 三语可读文案（未知来源直接回显原始标记，便于排障）。"""
    key = _SOURCE_KEYS.get(source)
    return _(key) if key else source


def _migration_hint(diag: dict[str, Any]) -> str:
    """迁移说明：按来源选择文案；键缺失时回退通用说明。"""
    key = str(diag.get("migration_hint_key") or "storage.diag.hint.default")
    text = _(key)
    # i18n 缺键时 `_` 返回键名本身：回退到通用说明，避免界面显示裸键
    return text if text != key else _("storage.diag.hint.default")


def _diagnostic_values(diag: dict[str, Any]) -> dict[str, str]:
    """把 describe_paths() 结果翻译为面板各行的展示文本。"""
    return {
        "data_dir": str(diag.get("data_dir") or "—"),
        "db_path": str(diag.get("db_path") or "—"),
        "log_dir": str(diag.get("log_dir") or "—"),
        "backup_dir": str(diag.get("backup_dir") or "—"),
        "source": _source_text(str(diag.get("source") or "")),
        "writable": _("storage_diag_writable_yes") if diag.get("writable") else _("storage_diag_writable_no"),
        "disk": _fmt_disk(int(diag.get("disk_free_bytes") or 0), int(diag.get("disk_total_bytes") or 0)),
        "migration": _migration_hint(diag),
    }


def build_data_dir_diag_panel() -> QWidget:
    """构建只读诊断面板（QGroupBox + 只读 QLabel 行）。"""
    group = QGroupBox(_("storage_diag_group"))
    form = QFormLayout(group)

    diag: dict[str, Any] = {}
    try:
        from ....platform.portable_paths import describe_paths

        diag = describe_paths()
    except Exception:
        # 诊断失败不能阻断设置页：以空数据渲染占位符，并留 warning 供排障
        logger.warning("data dir diagnostics unavailable", exc_info=True)

    values = _diagnostic_values(diag)
    rows = (
        ("storage_diag_data_dir", "data_dir"),
        ("storage_diag_db_path", "db_path"),
        ("storage_diag_log_dir", "log_dir"),
        ("storage_diag_backup_dir", "backup_dir"),
        ("storage_diag_source", "source"),
        ("storage_diag_writable", "writable"),
        ("storage_diag_disk", "disk"),
        ("storage_diag_migration", "migration"),
    )
    for label_key, value_key in rows:
        value = QLabel(values.get(value_key, "—"))
        value.setWordWrap(True)
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow(_(label_key), value)

    note = QLabel(_("storage_diag_note"))
    note.setWordWrap(True)
    form.addRow(note)
    return group
