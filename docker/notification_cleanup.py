"""通知日志定时清理（从 `scheduler.py` 拆出，守 G-010 单文件上限）。

`scheduler.py` 仅 import 并注册本函数，保持原有调用契约不变。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def cleanup_notification_logs(notification_mgr=None) -> None:
    """清理过期通知日志（保留天数由 `notification.log_retention_days` 决定）。"""
    if notification_mgr is None:
        from .manager import get_manager

        notification_mgr = get_manager().notification_mgr
    from pilotstd.core.config import ConfigManager

    cfg = ConfigManager()
    retention_days = int(cfg.get("notification.log_retention_days", 30))
    try:
        deleted = notification_mgr.ops.cleanup_logs(days=retention_days)
        logger.info(
            "[cleanup] notification logs cleaned, deleted=%d retention_days=%d",
            deleted,
            retention_days,
        )  # i18n-allow: internal ops log
    except Exception:
        logger.exception("[cleanup] notification logs cleanup failed")  # i18n-allow: internal ops log
