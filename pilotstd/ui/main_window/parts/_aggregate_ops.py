"""聚合搜索入口的 MainWindow 方法（Win B2，0.253.0，G-010 拆出）。

职责很薄：把工具栏/菜单/B1 名称引导的请求转成一次聚合窗口打开；入口可用性
由配置开关 ``query.aggregate.enabled`` 决定（与 Web 409 语义对齐：关闭时置灰，
Win 侧干脆不发起）。窗口/线程/工厂分别在
``pilotstd/ui/pages/aggregate_search.py``、``pilotstd/ui/workers/aggregate.py``、
``pilotstd/platform/aggregate_factory.py``。
"""

from __future__ import annotations

import logging

from ....i18n import _
from ....platform.aggregate_factory import is_aggregate_enabled

logger = logging.getLogger("pilotstd.ui")


def _on_aggregate_search(self, initial_query: str = "") -> None:
    """打开聚合搜索窗口；`initial_query` 为 B1 未识别行的原文（预填并自动检索）。"""
    if not self._mgr_ready:
        return
    from ...pages.aggregate_search_launcher import open_aggregate_search

    try:
        open_aggregate_search(
            self,
            manager=self._mgr,
            config=self._config,
            initial_query=str(initial_query or ""),
        )
    except Exception as exc:  # noqa: BLE001 - UI 边界：窗口构造失败必须可见、可诊断
        logger.exception("failed to open aggregate search window: %s", exc)
        from PyQt6.QtWidgets import QMessageBox

        QMessageBox.critical(self, _("title_error"), _("aggregate_search.open_failed").format(error=exc))


def _apply_aggregate_entry_state(self) -> None:
    """按 ``query.aggregate.enabled`` 启用/置灰工具栏按钮与菜单项（入口级不发起请求）。"""
    enabled = is_aggregate_enabled(self._config)
    button = getattr(self, "btn_aggregate", None)
    if button is not None:
        button.setEnabled(enabled)
        button.setToolTip(_("toolbar_aggregate_tooltip") if enabled else _("aggregate_disabled_hint"))
    action = getattr(self, "_aggregate_action", None)
    if action is not None:
        action.setEnabled(enabled)
