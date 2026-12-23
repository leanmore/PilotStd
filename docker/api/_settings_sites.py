"""设置页站点配置聚合（从 settings.py 拆出，守 G-010；GET 返回键仍由 settings 内联）。"""

from __future__ import annotations

import logging

from pilotstd.query.adapters.registry import ALL_ADAPTERS

logger = logging.getLogger(__name__)


def _build_site_labels() -> dict[str, str]:
    """从 registry 构建 name → 中文标签映射（实例化一次，进程级缓存）。"""
    labels: dict[str, str] = {}
    for _name, _cls in ALL_ADAPTERS.items():
        try:
            _label = _cls().site_label
            labels[_name] = _label if isinstance(_label, str) and _label.strip() else _name.title()
        # 单 adapter 标签解析失败只回退名称，避免一个站点拖垮整个设置页标签表。
        except Exception:
            labels[_name] = _name.title()
    return labels


_SITE_LABELS = _build_site_labels()


def build_site_config(name: str, mgr) -> dict | None:
    """聚合单个适配器的 9 字段配置。label 动态导入容错，单个适配器异常不影响整体。"""
    try:
        remaining_quota = mgr.adapter_manager._quota.get_remaining(name) if mgr.adapter_manager._quota else 0
        cooling_remaining = (
            mgr.adapter_manager._rotator.get_cooldown_remaining(name) if mgr.adapter_manager._rotator else 0
        )
        label = _SITE_LABELS.get(name, name.title())
        site_state = mgr.adapter_manager._rotator._sites.get(name) if mgr.adapter_manager._rotator else None
        url = site_state.active_url if site_state else ""
        priority = list(mgr.adapter_manager._rotator._sites.keys()).index(name) + 1 if site_state else 0
        max_requests = site_state.max_requests if site_state else 200
        cooling_seconds = site_state.cooldown_seconds if site_state else 600
        daily_limit = mgr.adapter_manager._quota._limits.get(name, 800) if mgr.adapter_manager._quota else 800
        request_interval = site_state.request_interval if site_state else 0.5
        return {
            "name": name,
            "label": label,
            "url": url,
            "priority": priority,
            "maxRequests": max_requests,
            "dailyLimit": daily_limit,
            "coolingSeconds": cooling_seconds,
            "requestInterval": request_interval,
            "remainingQuota": remaining_quota,
            "coolingRemaining": int(cooling_remaining),
        }
    # 单站点聚合异常只记 warning 并跳过，避免坏站点拖垮整张站点配置表。
    except Exception:
        logger.warning("站点配置聚合失败: %s", name, exc_info=True)  # i18n-allow: 内部日志
        return None
