# 模块：项目/核心//_构建器_监控脚本
# 监控/运维巡检类通知消息构建器（0.218.0 数据完整性周巡检）。
# 独立成模块的原因：`_builders_system.py` 已被 G-049 锁定为薄文件（≤350 有效行），
# 新增构建器必须放入独立模块，避免把热点文件撑大。

from pilotstd.i18n import t

from .blocks import NotificationBlock, TextBlock
from .channel import NotificationMessage


def _build_data_reconcile_alert_message(data: dict) -> NotificationMessage:
    """运维巡检汇总（数据完整性周巡检）：漂移总数 + 有漂移的组 + 库体积，单条不刷屏。

    载荷：`drift_total` / `groups`（`[{key, drift}]`，只含有漂移的组，最多 10 组）/
    `db_size_mb`。组名经 i18n 键（`...group.<组名>`）本地化；未知组名回退原键，
    不产出空行（G-046 空文本守卫）。
    """
    drift_total = int(data.get("drift_total", 0) or 0)
    groups = data.get("groups", []) or []
    db_size_mb = float(data.get("db_size_mb", 0) or 0)
    blocks: list[NotificationBlock] = [
        TextBlock(text=t("notification.system.data_reconcile_alert.body.summary").format(n=drift_total))
    ]
    for group in groups[:10]:
        key = str(group.get("key", "") or "")
        label = t(f"notification.system.data_reconcile_alert.group.{key}") if key else key
        blocks.append(
            TextBlock(
                text=t("notification.system.data_reconcile_alert.body.group_line").format(
                    group=label, n=int(group.get("drift", 0) or 0)
                )
            )
        )
    if db_size_mb > 0:
        blocks.append(
            TextBlock(text=t("notification.system.data_reconcile_alert.body.db_size").format(mb=db_size_mb))
        )
    blocks.append(TextBlock(text=t("notification.system.data_reconcile_alert.body.hint")))
    return NotificationMessage(
        title=t("notification.system.data_reconcile_alert.title"),
        blocks=blocks,
        level="warning",
        event_type="data_reconcile_alert",
        icon="pi pi-database",
    )


__all__ = ["_build_data_reconcile_alert_message"]
