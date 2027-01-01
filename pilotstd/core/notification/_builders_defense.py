# 模块：项目/核心//消息构建器_抗造防线
"""通知构建器（系统 / 抗造防线）：站点反爬、限流、超时与接口结构变化巡检的告警与汇总。

**单一事件**：`defense_probe_alert`。同一条消息承载两种语义——
`alert_count > 0` 为异常告警（warning/error），`alert_count == 0` 为
`monitor.defense_probe.notify_on_ok=True` 时的正常汇总（info）。

载荷字段由事件规格锁定：`alert_count` / `checked_at` / `sites` / `summary` / `total`；
`sites` 每项只消费 `site` / `error_class` / `detail` 三个键（缺值走 i18n 兜底，不产空文本）。
"""

from typing import Any

from pilotstd.i18n import t
from pilotstd.i18n.datetime_format import format_datetime

from .blocks import NotificationBlock, TextBlock
from .channel import NotificationMessage

# 单条通知最多列出的站点行数：异常多站齐发时避免消息体过长（其余汇总为一行"另有 N 项"）
_MAX_SITE_LINES = 8


def _build_defense_probe_alert_message(data: dict[str, Any]) -> NotificationMessage:
    """把巡检报告摘要构建成通知消息（异常=告警，正常=汇总）。"""
    alert_count = int(data.get("alert_count", 0) or 0)
    total = int(data.get("total", 0) or 0)
    checked_at = str(data.get("checked_at", "") or "")
    summary = str(data.get("summary", "") or "")
    sites = data.get("sites") or []
    blocks: list[NotificationBlock] = [
        TextBlock(
            text=t("notification.system.defense_probe_alert.body.summary").format(total=total, alerts=alert_count)
        )
    ]
    if checked_at:
        blocks.append(
            TextBlock(
                text=t("notification.system.defense_probe_alert.body.time").format(
                    time=format_datetime(checked_at)
                )
            )
        )
    unknown_site = t("notification.common.unknown_site")
    unknown_error = t("notification.common.unknown_error")
    shown = 0
    for item in sites:
        if shown >= _MAX_SITE_LINES:
            break
        if not isinstance(item, dict):
            continue
        site = str(item.get("site", "") or unknown_site)
        error = str(item.get("error_class", "") or unknown_error)
        detail = str(item.get("detail", "") or "")
        blocks.append(
            TextBlock(
                text=t("notification.system.defense_probe_alert.body.site").format(
                    site=site, error=error, detail=detail
                )
            )
        )
        shown += 1
    hidden = alert_count - shown
    if hidden > 0:
        blocks.append(
            TextBlock(text=t("notification.system.defense_probe_alert.body.more").format(count=hidden))
        )
    if summary:
        blocks.append(
            TextBlock(text=t("notification.system.defense_probe_alert.body.by_class").format(summary=summary))
        )
    # 级别按异常条数分档：零条为信息、一至两条为警告、三条及以上为错误（纯机器可读判定，不依赖文案）
    if alert_count == 0:
        level = "info"
    elif alert_count <= 2:
        level = "warning"
    else:
        level = "error"
    title = (
        t("notification.system.defense_probe_alert.title.alert")
        if alert_count
        else t("notification.system.defense_probe_alert.title.summary")
    )
    return NotificationMessage(
        title=title,
        blocks=blocks,
        level=level,
        event_type="defense_probe_alert",
        icon="pi pi-shield",
    )
