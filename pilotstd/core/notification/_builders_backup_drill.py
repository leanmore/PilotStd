# 模块：项目/核心/通知—备份可恢复性演练结果构建器
"""备份可恢复性演练结果的消息构建器（复用 `auto_backup` 事件的 `mode="drill"` 分支）。

演练结果与"自动备份成功/失败"共用同一事件键（避免新增事件带来的前端标签与订阅面扩散），
但载荷带 `mode="drill"`，由 `_builders_system._build_auto_backup_message` 委托到本模块，
从而文案、级别与渲染与日常备份通知区分开。三语键见 `pilotstd/i18n/*.json` 的
`notification.system.backup_drill.*` 键族。
"""

from __future__ import annotations

from pilotstd.i18n import t

from .blocks import TextBlock
from .channel import NotificationMessage

# 失败原因码 → 三语文案键前缀（原因码由 `pilotstd/manager/backup_drill.py` 产出）
_REASON_KEY_PREFIX = "notification.system.backup_drill.reason."

# 原因码未知时的兜底文案键（i18n 缺键时 t() 会回退返回键名，故必须再兜一层）
_REASON_UNKNOWN_KEY = "notification.system.backup_drill.reason.unknown"


def _reason_text(reason_code: str) -> str:
    """把机器可读原因码翻译为当前语言的可读文案；未知码回落 `unknown`。"""
    if not reason_code:
        return t("notification.system.backup_drill.reason.ok")
    key = f"{_REASON_KEY_PREFIX}{reason_code}"
    text = t(key)
    return t(_REASON_UNKNOWN_KEY) if text == key else text


def _build_backup_drill_message(data: dict) -> NotificationMessage:
    """备份可恢复性演练结果：标题通过/未通过 + 备份文件/大小/可读原因。"""
    ok = bool(data.get("success", False))
    backup = str(data.get("backup_path", "") or "-")
    size = str(data.get("size_mb", "") or "0")
    reason = _reason_text(str(data.get("error", "") or ""))
    body = t("notification.system.backup_drill.body").format(backup=backup, size=size, reason=reason)
    title = (
        t("notification.system.backup_drill.title.ok")
        if ok
        else t("notification.system.backup_drill.title.fail")
    )
    return NotificationMessage(
        title=title,
        blocks=[TextBlock(text=body)],
        level="info" if ok else "error",
        event_type="auto_backup",
        icon="pi pi-database",
    )
