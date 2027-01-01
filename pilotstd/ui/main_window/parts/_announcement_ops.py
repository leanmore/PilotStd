"""WIN-ANN 主窗口接线：后台采集生命周期与来源/本机更新时间展示。"""

from __future__ import annotations

import logging
from typing import Any

from ....i18n import _
from ....i18n.datetime_format import format_datetime

logger = logging.getLogger(__name__)

_SOURCE_KEYS = {
    "web": "announcement.source.web",
    "local": "announcement.source.local",
    "none": "announcement.source.none",
}
# 状态栏来源键只做显示映射，不参与选源；真实来源由查询/后台回写状态决定。


def _start_announcement_auto(self) -> None:
    """manager 就绪后建立 Win 本地公告定时器：A 开才会真正抓取，A 关零网络。"""
    # 已启动或 manager 未就绪直接返回，避免重复定时器/空管理器启动后台线程。
    if getattr(self, "_announcement_auto", None) is not None or getattr(self, "_mgr", None) is None:
        return
    from ...runtime.announcement_auto import AnnouncementAutoCollector

    self._announcement_auto = AnnouncementAutoCollector(
        self._mgr, self._config, parent=self, on_changed=self._refresh_announcement_source_ui
    )
    pending = getattr(self, "_pending_announcement_backfill", None)
    if pending is not None:
        self._pending_announcement_backfill = None
        self._announcement_auto.request_backfill(pending)
    self._announcement_auto.start()
    if not getattr(self, "_announcement_bus_subscribed", False):
        from ...core.event_bus import EventBus

        EventBus.instance().subscribe("query.finished", self._on_announcement_source_event)
        self._announcement_bus_subscribed = True
    self._refresh_announcement_source_ui()


def _stop_announcement_auto(self) -> None:
    """窗口退出：停小时定时器并协作式停在跑后台抓取。"""
    collector = getattr(self, "_announcement_auto", None)
    if collector is not None:
        collector.stop()
        self._announcement_auto = None
    if getattr(self, "_announcement_bus_subscribed", False):
        from ...core.event_bus import EventBus

        EventBus.instance().unsubscribe("query.finished", self._on_announcement_source_event)
        self._announcement_bus_subscribed = False


def _on_announcement_source_event(self, *_args: Any) -> None:
    """查询结束刷新当前来源：Web 中途失败转本机/无时状态栏跟随真实结果。"""
    self._refresh_announcement_source_ui()


def _apply_announcement_settings_changed(self, backfill_since: str | None = None) -> None:
    """开关/起始日期保存后同步：关 A 停采集；开 A 启动一次；改早排队一次回填。"""
    # 改早的日期先保存为待回填，即使当前手动/后台在跑也不覆盖它，后续按一次回填消费。
    if backfill_since is not None:
        self._pending_announcement_backfill = backfill_since
    enabled = bool(self._config.get("announcement.enabled", False))
    collector = getattr(self, "_announcement_auto", None)
    if not enabled:
        # A 关：停止周期与在跑 worker；B 是否可达完全不影响这里。
        if collector is not None:
            collector.stop()
            self._announcement_auto = None
        self._refresh_announcement_source_ui()
        return
    if getattr(self, "_mgr", None) is None:
        return
    if collector is None:
        # 首次启用：start 内部立即 tick 一次，并按 1 小时周期继续。
        self._start_announcement_auto()
        collector = getattr(self, "_announcement_auto", None)
    elif not collector.running:
        pending = getattr(self, "_pending_announcement_backfill", None)
        if pending is not None:
            self._pending_announcement_backfill = None
            collector.request_backfill(pending)
        collector.start()
    if collector is not None and getattr(self, "_pending_announcement_backfill", None) is not None:
        since = self._pending_announcement_backfill
        self._pending_announcement_backfill = None
        collector.request_backfill(since)
    self._refresh_announcement_source_ui()


def _refresh_announcement_source_ui(self) -> None:
    """状态栏常驻显示当前选源 + 本机更新时间；B 开但缺地址/密钥明确 Web 未配置。"""
    label = getattr(self, "_announcement_source_label", None)
    if label is None:
        return
    state: dict[str, Any] = {
        "source": "none",
        "web_unconfigured": False,
        "local_updated_at": "",
    }
    mgr = getattr(self, "_mgr", None)
    getter = getattr(mgr, "get_announcement_source_state", None)
    if callable(getter):
        try:
            state = getter()
        except Exception as exc:  # noqa: BLE001 - 状态栏展示失败不能阻断设置/查询
            logger.warning("announcement source status unavailable: %s", exc)
    if state.get("web_unconfigured"):
        # B 开但缺地址/密钥优先明确告警 Web 未配置，不把回退本机伪装成 Web 可用。
        source_text = _("announcement.source.web_unconfigured")
    else:
        source_text = _(_SOURCE_KEYS.get(str(state.get("source", "none")), "announcement.source.none"))
    updated = str(state.get("local_updated_at", "") or "")
    # 从未抓过/无更新时间显示“未采集”，与真正的空命中区分。
    updated_text = (
        _("announcement.local_updated").format(time=format_datetime(updated))
        if updated
        else _("announcement.local_never")
    )
    label.setText(f"{source_text} | {updated_text}")
