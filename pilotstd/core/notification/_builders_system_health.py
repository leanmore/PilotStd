# 模块：项目/核心/通知/_系统健康构建器脚本
"""通知系统自身健康类构建器（2026-11-29 从 `_builders_batch.py` 拆出，守 G-049 380 行上限）。

职责：`notification_delivery_failed`（投递失败告警）与 `notification_delivery_recovered`
（投递恢复，P1 新增）两条 **system_health 事件**的消息构造。拆出后 `_builders_batch.py`
回落到防膨胀线以内，且"通知系统自身状态"的文案只在本文一处定义。
"""

from __future__ import annotations

from pilotstd.i18n import t

from .blocks import NotificationBlock, TextBlock
from .channel import NotificationMessage

# 投递错误类型枚举 → i18n 键（构建器侧翻译，渲染层不感知枚举）。
# 分类在 `delivery_health.classify_error`（只产 key，不写展示文案）。
_DELIVERY_ERROR_TYPE_KEYS: dict[str, str] = {
    "network": "notification.delivery_error_type.network",
    "auth": "notification.delivery_error_type.auth",
    "rate_limit": "notification.delivery_error_type.rate_limit",
    "other": "notification.delivery_error_type.other",
}


def _channel_label(channel: str) -> str:
    """渠道名 → 本地化标签；未知渠道原样回退（不显示 i18n 键名）。"""
    if not channel:
        return channel
    key = f"notification.channel.{channel}"
    label = t(key)
    return channel if label == key else label


def _build_notification_delivery_failed_message(data: dict) -> NotificationMessage:
    """通知投递失败告警（P0）：**通知系统自身故障**时发出。

    这是"通知坏了没人知道"的唯一出口。载荷区分两种判据，因为处置方式不同：
    - `consecutive`：渠道**彻底不通**（连败）——通常 token 失效/网络断，需立即处理；
    - `rate`：渠道**在丢消息**（窗口失败率超阈）——通常是限流，可考虑降速或换渠道。

    `samples`/`failures` 给出统计依据，便于判断严重程度。
    2026-11-29 P1：聚合维度是「渠道 + 错误类型」，正文把错误类型说出来（网络/鉴权/限流/其他）。
    """
    channel = str(data.get("channel", "") or "")
    channel_label = _channel_label(channel)
    reason = str(data.get("reason", "") or "")
    samples = int(data.get("samples", 0) or 0)
    failures = int(data.get("failures", 0) or 0)
    consecutive = int(data.get("consecutive", 0) or 0)

    if reason == "consecutive":
        body = t("notification.system.notification_delivery_failed.body.consecutive").format(
            channel=channel_label, consecutive=consecutive
        )
    else:
        percent = round(failures / samples * 100) if samples else 0
        body = t("notification.system.notification_delivery_failed.body.rate").format(
            channel=channel_label, failures=failures, samples=samples, percent=percent
        )

    blocks: list[NotificationBlock] = [
        TextBlock(text=body),
        TextBlock(text=t("notification.system.notification_delivery_failed.body.advice")),
    ]
    error_type = str(data.get("error_type", "") or "")
    if error_type:
        blocks.insert(
            1,
            TextBlock(
                text=t("notification.system.notification_delivery_failed.body.error_type").format(
                    type=t(_DELIVERY_ERROR_TYPE_KEYS.get(error_type, _DELIVERY_ERROR_TYPE_KEYS["other"]))
                )
            ),
        )
    return NotificationMessage(
        title=t("notification.system.notification_delivery_failed.title").format(channel=channel_label),
        blocks=blocks,
        level="error",
        event_type="notification_delivery_failed",
        icon="pi pi-bell-slash",
    )


def _build_notification_delivery_recovered_message(data: dict) -> NotificationMessage:
    """通知渠道**已恢复**（2026-11-29 通知颗粒度 P1）：与投递失败告警配对闭环。

    载荷：`channel`（渠道名）/ `failures`（告警期累计失败数）/ `downtime_seconds`（中断秒数）。
    用户视角一句话：哪个渠道、坏了多久、丢了多少；不做"技术细节"堆砌。
    """
    channel = str(data.get("channel", "") or "")
    channel_label = _channel_label(channel)
    failures = int(data.get("failures", 0) or 0)
    minutes = max(1, round(int(data.get("downtime_seconds", 0) or 0) / 60))
    blocks: list[NotificationBlock] = [
        TextBlock(
            text=t("notification.system.notification_delivery_recovered.body.recovered").format(
                channel=channel_label, failures=failures, minutes=minutes
            )
        ),
        TextBlock(text=t("notification.system.notification_delivery_recovered.body.advice")),
    ]
    return NotificationMessage(
        title=t("notification.system.notification_delivery_recovered.title").format(
            channel=channel_label
        ),
        blocks=blocks,
        level="info",
        event_type="notification_delivery_recovered",
        icon="pi pi-bell",
    )
