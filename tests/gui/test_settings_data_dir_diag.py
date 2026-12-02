# tests/gui/test_settings_data_dir_diag.py
"""设置页「数据目录诊断」只读面板（B0.5 V3）：存在性/字段/只读性。"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QGroupBox, QLabel  # noqa: E402

from pilotstd.i18n import _  # noqa: E402


def _make_page(qapp):
    """构造真实 SettingsPage（触发全部设置页构建）。"""
    from pilotstd.core.config import ConfigManager
    from pilotstd.ui.pages.settings._core import SettingsPage

    del qapp  # qapp fixture 只用于保证 QApplication 已创建
    return SettingsPage(ConfigManager())


class TestDataDirDiagPanel:
    """面板存在且内容来自宿主路径端口。"""

    def test_panel_rendered_with_expected_rows(self, qapp):
        page = _make_page(qapp)
        try:
            titles = [box.title() for box in page.findChildren(QGroupBox)]
            assert _("storage_diag_group") in titles

            labels = [label.text() for label in page.findChildren(QLabel)]
            joined = "\n".join(labels)
            # 目录来源行必须出现（真实路径由 portable_paths 描述）
            assert any("pilotstd" in text.lower() or "PilotStd" in text for text in labels)
            # 迁移说明与可写性文案必须出现（不是空白面板）
            assert _("storage_diag_writable") in joined or _("storage_diag_writable_yes") in joined
            assert _("storage_diag_migration") in joined
        finally:
            page.close()
            page.deleteLater()
