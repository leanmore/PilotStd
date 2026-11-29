"""菜单客户端工厂与同步服务（渠道无关）。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, TypeAlias

from pilotstd.core.config import get_db_path
from pilotstd.core.db import Database
from pilotstd.core.notification._credentials import SYSTEM_DEFAULT_USER_ID, CredentialHelper
from pilotstd.i18n import t

from .._links import absolute_link, resolve_web_base
from .clients import (
    DingtalkMenuClient,
    FeishuMenuClient,
    MenuClient,
    TelegramCommandClient,
    WecomMenuClient,
    _http_json,
)
from .config import load_menu
from .model import menu_to_dict

logger = logging.getLogger(__name__)
MENU_CHANNELS = ("wechat", "feishu", "telegram", "dingtalk")
# A-27 第一期只验收企微（3+5）与 Telegram（命令列表）；飞书/钉钉/Windows 托盘按用户裁定**冻结**：
# 代码保留、默认关闭、不扩展，状态接口用 `frozen` 明示，避免被误当成第一期交付能力。
PHASE1_CHANNELS = ("wechat", "telegram")
FROZEN_CHANNELS = ("feishu", "dingtalk")


# 渠道基础配置（config.json）；DB 凭证随后覆盖同名字段
def _config_channel(cfg: Any, channel: str) -> dict[str, Any]:
    """读渠道基础配置并归一字符串值（A-27：`agentid=" 1000002"` 这类手滑空格不进 URL）。"""
    raw = cfg.get(f"notification.channels.{channel}") or {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): (v.strip() if isinstance(v, str) else v) for k, v in raw.items()}


def _config_text(cfg: Any, key: str) -> str:
    """读一个字符串配置；非字符串/空值统一归一为空串（不把占位对象拼进 URL）。"""
    raw = cfg.get(key, "") or ""
    return raw.strip() if isinstance(raw, str) else ""


def _credentials(channel: str) -> dict[str, Any]:
    """读系统默认用户的渠道凭证；DB/配置不可用时降级为空。"""
    try:
        db = Database(get_db_path())
        helper = CredentialHelper(db, str(Path(get_db_path()).parent))
        return helper.get_channel(SYSTEM_DEFAULT_USER_ID, channel) or {}
    except Exception as e:  # pragma: no cover - 部署环境/测试替身差异
        # 凭证读取失败不是静默路径：用警告日志留下可观测信号，由调用方报“未配置”
        logger.warning("read menu credentials failed: %s", e)
        return {}


# 客户端工厂注册表（**单一来源**）：新增渠道只在这里加一项，不再改 if/elif
def _wecom_factory(base: dict[str, Any], cfg: Any, transport: Any) -> MenuClient:
    """企微自建应用菜单客户端（corpid + corpsecret + agentid + 站内基址）。"""
    return WecomMenuClient(
        str(base.get("corpid") or ""),
        str(base.get("corpsecret") or ""),
        str(base.get("agentid") or ""),
        transport=transport,
        proxy_url=str(base.get("proxy_url") or ""),
        # 相对路由要靠它拼绝对地址（与通知链接同一份 `_links` 口径）
        web_base_url=_config_text(cfg, "notification.web_base_url"),
    )


def _feishu_factory(base: dict[str, Any], cfg: Any, transport: Any) -> MenuClient:
    """飞书群菜单客户端（app_id + app_secret + chat_id）。"""
    return FeishuMenuClient(
        str(base.get("app_id") or ""),
        str(base.get("app_secret") or ""),
        str(cfg.get("notification.menus.feishu.chat_id") or ""),
        transport=transport,
    )


def _telegram_factory(base: dict[str, Any], cfg: Any, transport: Any) -> MenuClient:
    """Telegram 命令列表客户端（bot_token）。"""
    return TelegramCommandClient(str(base.get("bot_token") or ""), transport=transport)


def _dingtalk_factory(base: dict[str, Any], cfg: Any, transport: Any) -> MenuClient:
    """钉钉：平台无服务端菜单接口，固定返回显式 unsupported 客户端。"""
    return DingtalkMenuClient()


Factory: TypeAlias = Callable[[dict[str, Any], Any, Any], MenuClient]

MENU_CLIENT_FACTORIES: dict[str, Factory] = {
    "wechat": _wecom_factory,
    "feishu": _feishu_factory,
    "telegram": _telegram_factory,
    "dingtalk": _dingtalk_factory,
}


# 客户端工厂：测试可注入 `transport`；未知渠道落到钉钉 `unsupported` 客户端
def build_client(channel: str, cfg: Any, *, transport=_http_json) -> MenuClient:
    """按渠道构造客户端；凭据合并顺序：config 基础字段 → DB 凭证覆盖。"""
    base = _config_channel(cfg, channel)
    base.update(_credentials(channel))
    factory = MENU_CLIENT_FACTORIES.get(str(channel or "").strip(), _dingtalk_factory)
    return factory(base, cfg, transport)


# 同步：先读线上菜单，只有 last_synced 与期望不同才调用写接口
def sync_channel(channel: str, cfg: Any, *, transport=_http_json) -> dict[str, Any]:
    """幂等同步：配置与 `last_synced` 相同且线上可读时跳过写接口。"""
    if channel not in MENU_CHANNELS:
        return {"ok": False, "channel": channel, "changed": False, "error": "unknown channel"}
    menu = load_menu(channel, cfg)
    if not menu.enabled:
        return {"ok": True, "channel": channel, "changed": False, "skipped": "disabled"}
    client = build_client(channel, cfg, transport=transport)
    if not client.supports_menu():
        return {
            "ok": False,
            "channel": channel,
            "changed": False,
            "error": "channel menu capability is not configured",
        }
    desired = menu_to_dict(menu)
    last = cfg.get(f"notification.menus.{channel}.last_synced")
    current = client.get_menu()
    if last == desired and current.ok:
        return {"ok": True, "channel": channel, "changed": False}
    result = client.create_menu(menu)
    if result.ok:
        cfg.set(f"notification.menus.{channel}.last_synced", desired)
        cfg.save()
    return {
        "ok": result.ok,
        "channel": channel,
        "changed": result.ok,
        "code": result.code,
        "error": result.message,
    }


# 状态只读：不发起渠道网络请求，供管理页/排障先看配置
def menu_status(cfg: Any) -> list[dict[str, Any]]:
    """只读状态：不访问渠道网络接口。"""
    out = []
    for channel in MENU_CHANNELS:
        client = build_client(channel, cfg)
        out.append(
            {
                "channel": channel,
                "supported": client.supports_menu(),
                "types": sorted(t for t in ("view", "click", "command", "group") if client.supports_type(t)),
                "enabled": bool((cfg.get(f"notification.menus.{channel}") or {}).get("enabled", False)),
                "last_synced": cfg.get(f"notification.menus.{channel}.last_synced"),
                # A-27 第一期口径：`phase1` 是本次交付能力，`frozen` 是明确不验收的渠道
                "phase1": channel in PHASE1_CHANNELS,
                "frozen": channel in FROZEN_CHANNELS,
            }
        )
    return out


def command_routes(channel: str, cfg: Any) -> dict[str, str]:
    """命令 → 站内路由映射（只读，供状态/配置接口展示；`url` 为空则不登记）。

    命令与企微菜单**共用同一份** `notification.menus.*` 配置源；这里只做“同源映射”的
    纯读取，不访问渠道网络。
    """
    try:
        menu = load_menu(channel, cfg)
    except ValueError as exc:
        # 存量配置非法：状态接口不应因菜单配错而整体报错，但必须留痕（不静默当空配置）
        logger.warning("menu command routes unavailable (invalid config): %s", exc)
        return {}
    return {item.command.strip(): item.url.strip() for item in menu.items if item.command.strip() and item.url.strip()}


# ── Telegram 命令 → 站内链接回复（复用既有接收/发送链路，不新起导航）──


def command_from_update(update: dict[str, Any]) -> str:
    """从一条 Telegram 更新里取出 `/cmd`（非命令消息返回空串）。

    群聊里命令可能写成 `/cmd@bot_name`；这里只保留命令本体，便于和配置同口径比对。
    """
    message = update.get("message") or {}
    text = str(message.get("text") or "").strip()
    if not text.startswith("/"):
        return ""
    return text.split()[0].split("@")[0]


def reply_telegram_command(update: dict[str, Any], cfg: Any, channel: Any) -> bool:
    """命令点击 → 回复站内链接；返回 True 表示本更新已被菜单命令路径消费。

    - 非命令 / 菜单未启用 / 命令未配置 ⇒ False，交回既有回调链路（零行为变更）；
    - 已配置但 `notification.web_base_url` 不可用 ⇒ 回复既有“请前往 Web 端”提示（不生成坏链）；
    - 发送走传入的**既有渠道实例**（复用渠道发送的转义/分段/重试，不新写发送）。
    """
    command = command_from_update(update)
    if not command or not callable(getattr(channel, "send", None)):
        return False
    try:
        menu = load_menu("telegram", cfg)
    except ValueError as exc:
        # 菜单配置非法时不做命令回复，但留 WARNING 供排障；其余更新仍走原回调链路
        logger.warning("telegram menu command reply skipped (invalid config): %s", exc)
        return False
    if not menu.enabled:
        return False
    route = next((i.url.strip() for i in menu.items if i.command.strip() == command and i.url.strip()), "")
    if not route:
        return False
    _send_plain_text(channel, _command_reply_text(cfg, route))
    return True


def _command_reply_text(cfg: Any, route: str) -> str:
    """命令回复文案：优先给绝对站内链接；基址不可用时降级为既有纯文本提示。"""
    url = absolute_link(resolve_web_base(cfg), route)
    if not url:
        logger.warning("telegram menu command reply: web_base_url unavailable; fallback to hint text")
        return t("notification.link.web_hint")
    return t("notification.menu.command_reply").format(url=url)


def _send_plain_text(channel: Any, text: str) -> None:
    """用既有渠道实例发一条纯文本（不写 `notification_log`，不算一次业务通知）。"""
    from ..channel import NotificationMessage

    message = NotificationMessage(title="")
    message.body = text
    if not channel.send(message):
        logger.warning("telegram menu command reply send failed: %s", getattr(channel, "last_error", ""))
