# 模块：项目/核心/通知—自动备份结果构建器
"""自动备份结果构建器（`auto_backup` 事件；0.246.0 从 `_builders_system.py` 拆出守 G-049）。

## 级别口径（N-02 失败语义，0.246.0 收敛）

| 情形 | 级别 | 判据 |
|------|------|------|
| 备份失败 / 校验未通过 | `error` | `success=False`（含 `mode=drill` 的 `ok=false`，见 `_builders_backup_drill`） |
| 备份成功但有告警 | `warning` | 非致命错误文本 / 大小无法读取或为 0 / 耗时超阈值 |
| 备份成功且无告警 | `info` | 其余成功 |

生产证据：`notification_log` 中 `auto_backup` 事件正文含「❌ 错误 / 备份可恢复性校验未通过」
但 `level=warning`（历史行级别由 v79 保守回填，见 `docs/ops/2026-12-01-production-notification-30d-evidence.md`）；
新数据由构建器显式三态落库，不再靠事件规格反推。

## 为什么独立成模块

`_builders_system.py` 有效行已到 G-049 上限（348/350），三态分支加不进去；
本模块由 `_builders_system` **再导出**，`event_spec` 的 `builder_ref` 指向本模块。
"""

from __future__ import annotations

from typing import Any

from pilotstd.i18n import t

from ._redact import redact_secrets
from .blocks import KeyValueBlock, NotificationBlock, TextBlock
from .channel import NotificationMessage

# 成功备份的耗时告警阈值（毫秒）：载荷带 `elapsed_ms` 且超过即 warning；
# 当前调度器未传该字段（不判耗时），演练/后续触发方传入即生效。
BACKUP_SLOW_MS = 5 * 60 * 1000

_WARNING_SLOW_KEY = "notification.system.auto_backup.warning.slow"
_WARNING_SIZE_KEY = "notification.system.auto_backup.warning.size"


def _as_number(value: Any, default: float) -> float:
    """把载荷值转 float；空值/非数字回默认（载荷来自调度器与演练两条路径，不抛）。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def success_warning_reason(data: dict) -> str:
    """成功备份的告警原因（已 i18n/脱敏的可读文案）；无告警返回空串。"""
    error = str(data.get("error") or "").strip()
    if error:
        return redact_secrets(error)
    if _as_number(data.get("size_mb", 0), 0.0) <= 0:
        return t(_WARNING_SIZE_KEY)
    if _as_number(data.get("elapsed_ms", 0), 0.0) >= BACKUP_SLOW_MS:
        return t(_WARNING_SLOW_KEY)
    return ""


def _build_auto_backup_message(data: dict) -> NotificationMessage:
    """自动备份结果（三态）；`mode="drill"` 时是备份可恢复性演练结果，委托演练构建器。"""
    if data.get("mode") == "drill":
        from ._builders_backup_drill import _build_backup_drill_message

        return _build_backup_drill_message(data)
    path = data.get("backup_path", "")
    size = data.get("size_mb", "")
    if not data.get("success", False):
        error_text = redact_secrets(data.get("error", t("notification.common.unknown_error")))
        error_blocks: list[NotificationBlock] = [
            TextBlock(text=t("notification.system.auto_backup.body.error").format(err=error_text))
        ]
        return NotificationMessage(
            title=t("notification.system.auto_backup.title.failed"),
            blocks=error_blocks,
            level="error",
            event_type="auto_backup",
            icon="pi pi-database",
        )
    reason = success_warning_reason(data)
    blocks: list[NotificationBlock] = [
        KeyValueBlock(key=t("notification.system.auto_backup.body.path"), value=str(path)),
        # `size_mb` 由调度器按 `getsize()` 除以 `1024*1024` 计算，是 **float**；
        # `KeyValueBlock.value` 声明 str 但无运行时校验，原样传入会让 Telegram 渲染器的
        # `re.sub` 抛 `TypeError` ⇒ **整条通知投递失败**（生产 notification_log 编号 2034）。
        KeyValueBlock(key=t("notification.system.auto_backup.body.size"), value=str(size)),
    ]
    if reason:
        blocks.append(
            TextBlock(text=t("notification.system.auto_backup.body.warning").format(reason=reason))
        )
        return NotificationMessage(
            title=t("notification.system.auto_backup.title.warning"),
            blocks=blocks,
            level="warning",
            event_type="auto_backup",
            icon="pi pi-database",
        )
    return NotificationMessage(
        title=t("notification.system.auto_backup.title.success"),
        blocks=blocks,
        level="info",
        event_type="auto_backup",
        icon="pi pi-database",
    )
