"""A-27 第一期：企微 3+5 + Telegram 命令列表 + 配置读取（默认关闭）。

覆盖（不访问真实渠道，全部 fake transport）：
- 默认模板：企微 3 个一级 + 5 个二级、全部走站内路由；Telegram 3 条命令带路由；默认关闭；
- 三语 i18n 文案齐全（菜单文案不会把 key 原样显示给用户）；
- 企微 `view` 相对路由复用 `_links` 拼绝对地址；未配 `notification.web_base_url` 时同步显式失败；
- Telegram `setMyCommands` 用 i18n 文案；
- “命令 → 站内链接”回复复用既有渠道发送链路；
- `GET /api/notification/menu/config` 读取（admin 显式权限；结构非法 400）。
"""

from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from docker.api import notification_menu
from docker.auth import COOKIE_NAME, SECRET
from docker.session_store import get_session_store
from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.core.notification.menu.clients import TelegramCommandClient, WecomMenuClient
from pilotstd.core.notification.menu.config import menu_from_config
from pilotstd.core.notification.menu.service import command_routes, reply_telegram_command, sync_channel
from pilotstd.i18n import t

LOCALE_DIR = Path(__file__).resolve().parent.parent / "pilotstd" / "i18n"
LOCALES = ("zh_CN", "zh_TW", "en")
WEB_BASE = "https://std.example.com"


class _Cfg:
    """最小配置替身（点分键 ↔ 嵌套 dict），只承载菜单/基址相关键。"""

    def __init__(self, values: dict[str, object] | None = None) -> None:
        self.data: dict[str, object] = {}
        for key, value in (values or {}).items():
            self.set(key, copy.deepcopy(value))

    def get(self, key: str, default=None):
        node: object = self.data
        for part in key.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    def set(self, key: str, value: object) -> None:
        parts = key.split(".")
        node = self.data
        for part in parts[:-1]:
            node = node.setdefault(part, {})  # type: ignore[assignment]
        node[parts[-1]] = value  # type: ignore[index]

    def save(self) -> None:
        """配置替身不落盘。"""


def _cfg(**overrides: object) -> _Cfg:
    """按出厂默认模板构造配置，可覆盖点分键（如 `notification.web_base_url`）。"""
    cfg = _Cfg()
    for key, value in FACTORY_DEFAULTS.items():
        if key.startswith("notification.menus.") or key == "notification.web_base_url":
            cfg.set(key, value)
    for key, value in overrides.items():
        cfg.set(key, value)
    return cfg


def _default_menu(channel: str):
    """读默认模板并走真实解析/校验（等于首次启动后 `load_menu` 的行为）。"""
    raw = {
        "enabled": FACTORY_DEFAULTS[f"notification.menus.{channel}.enabled"],
        "items": FACTORY_DEFAULTS[f"notification.menus.{channel}.items"],
    }
    return menu_from_config(channel, raw)


def _recording_transport(token: dict | None = None):
    """记录调用的 fake transport；`token` 非空时用于 gettoken/租户 token 应答。"""
    calls: list[tuple] = []

    def transport(method, url, payload, headers):
        calls.append((method, url, payload, headers))
        if token is not None:
            if "gettoken" in url:
                return token
            return {"errcode": 0}
        return {"ok": True, "result": True}

    return calls, transport


# ── 默认模板与 i18n ───────────────────────────────────────────


def test_wecom_default_template_is_3_top_plus_5_children() -> None:
    """企微默认模板 = 3 个一级 + 5 个二级，二级全部是站内路由 `view`。"""
    menu = _default_menu("wechat")
    assert menu.enabled is False, "第一期菜单必须默认关闭"
    assert len(menu.items) == 3
    children = [child for item in menu.items for child in item.children]
    assert len(children) == 5
    assert all(len(item.children) <= 5 for item in menu.items)
    assert all(child.type == "view" and child.url.startswith("/") for child in children)
    tops = [item for item in menu.items if item.type == "view"]
    assert tops and all(item.url.startswith("/") for item in tops)


def test_telegram_default_template_is_command_list_with_routes() -> None:
    """Telegram 默认模板 = 3 条命令，每条命令都映射到站内路由（同一份配置源）。"""
    menu = _default_menu("telegram")
    assert menu.enabled is False
    assert [item.command for item in menu.items] == ["/pending", "/logs", "/settings"]
    assert [item.url for item in menu.items] == ["/pending", "/notification-logs", "/settings"]


def test_default_templates_i18n_keys_exist_in_all_locales() -> None:
    """菜单文案必须三语齐全：否则企微/Telegram 会把 key 原样显示给用户（G-047）。"""
    locales = {
        name: json.loads((LOCALE_DIR / f"{name}.json").read_text(encoding="utf-8")) for name in LOCALES
    }
    keys: list[str] = []
    for channel in ("wechat", "telegram"):
        for item in _default_menu(channel).items:
            keys.append(item.label_key)
            keys.extend(child.label_key for child in item.children)
    assert keys
    for key in keys:
        for locale, data in locales.items():
            assert key in data, f"{locale} 缺菜单文案键: {key}"
            assert str(data[key]).strip(), f"{locale} 菜单文案为空: {key}"


# ── 默认关闭：零渠道请求 ─────────────────────────────────────


@pytest.mark.parametrize("channel", ["wechat", "telegram"])
def test_disabled_menu_makes_zero_channel_requests(channel: str) -> None:
    """默认关闭时 sync 直接 skipped，不取 token、不调渠道接口。"""
    calls: list[tuple] = []

    def transport(*args):
        calls.append(args)
        raise AssertionError("默认关闭不应发起渠道请求")

    result = sync_channel(channel, _cfg(), transport=transport)

    assert result == {"ok": True, "channel": channel, "changed": False, "skipped": "disabled"}
    assert calls == []


# ── 企微：相对路由复用 `_links` 拼绝对地址 ───────────────────


def test_wecom_view_routes_are_absolutized_with_web_base() -> None:
    """`view` 相对路由拼 `notification.web_base_url`，点击即跳现有 Web 页面。"""
    calls, transport = _recording_transport({"errcode": 0, "access_token": "tok"})
    client = WecomMenuClient("corp", "secret", "1000001", transport=transport, web_base_url=WEB_BASE)
    result = client.create_menu(_default_menu("wechat"))

    assert result.ok is True
    body = calls[-1][2]["button"]
    # A-27 第二期：参数/路由收进 hash 内（真机前端 hash 路由能读取；见 test_notification_menu_hardening）
    assert body[0]["sub_button"][0]["url"] == f"{WEB_BASE}/#/pending?from=wecom&menu=pending"
    assert body[2]["url"] == f"{WEB_BASE}/#/settings?from=wecom&menu=settings"


def test_wecom_relative_route_without_web_base_fails_loudly() -> None:
    """未配基址时在发请求前显式失败（不静默下发点不开的相对地址）。"""
    calls, transport = _recording_transport({"errcode": 0, "access_token": "tok"})
    menu = menu_from_config(
        "wechat",
        {
            "enabled": True,
            "items": [
                {
                    "id": "pending",
                    "label_key": "notification.menu.pending",
                    "type": "view",
                    "order": 1,
                    "url": "/pending",
                }
            ],
        },
    )
    result = WecomMenuClient("corp", "secret", "1000001", transport=transport).create_menu(menu)

    assert result.ok is False
    assert result.code == "config"
    assert "web_base_url" in result.message
    assert calls == [], "配置错误不应先取 token / 调菜单接口"


def test_wecom_absolute_url_is_kept_without_web_base() -> None:
    """绝对地址不依赖基址，未配基址也能下发。"""
    calls, transport = _recording_transport({"errcode": 0, "access_token": "tok"})
    menu = menu_from_config(
        "wechat",
        {
            "enabled": True,
            "items": [
                {"id": "abs", "label_key": "notification.menu.settings", "type": "view", "order": 1, "url": "https://other.example/settings"}
            ],
        },
    )
    result = WecomMenuClient("corp", "secret", "1000001", transport=transport).create_menu(menu)

    assert result.ok is True
    assert calls[-1][2]["button"][0]["url"] == "https://other.example/settings"


# ── Telegram：setMyCommands + 命令回复 ────────────────────────


def test_telegram_set_my_commands_uses_i18n_descriptions() -> None:
    """setMyCommands 的 description 走 i18n（不是原始 key）。"""
    calls, transport = _recording_transport()
    client = TelegramCommandClient("bot-token", transport=transport)
    result = client.create_menu(_default_menu("telegram"))

    assert result.ok is True
    assert calls[-1][1].endswith("/setMyCommands")
    commands = calls[-1][2]["commands"]
    assert [c["command"] for c in commands] == ["pending", "logs", "settings"]
    assert commands[0]["description"] == t("notification.menu.cmd_pending")
    assert not commands[0]["description"].startswith("notification.")


def test_command_routes_reads_same_menu_config() -> None:
    """命令 → 路由映射与菜单配置同源（不另写一套导航表）。"""
    assert command_routes("telegram", _cfg()) == {
        "/pending": "/pending",
        "/logs": "/notification-logs",
        "/settings": "/settings",
    }


class _FakeChannel:
    """记录发送内容的既有渠道实例替身（`send()` 即现有发送链路）。"""

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.last_error = ""

    def send(self, message) -> bool:
        self.sent.append(str(getattr(message, "body", "")))
        return True


def test_telegram_command_reply_uses_existing_send_path() -> None:
    """点 `/pending` → 回复绝对站内链接（发送复用既有渠道实例）。"""
    cfg = _cfg(**{"notification.menus.telegram.enabled": True, "notification.web_base_url": WEB_BASE})
    channel = _FakeChannel()

    handled = reply_telegram_command({"message": {"text": "/pending"}}, cfg, channel)

    assert handled is True
    assert channel.sent == [t("notification.menu.command_reply").format(url=f"{WEB_BASE}/pending")]


def test_telegram_command_reply_ignores_non_command_updates() -> None:
    """非命令更新（按钮回调等）交回既有回调链路，零行为变更。"""
    cfg = _cfg(**{"notification.menus.telegram.enabled": True, "notification.web_base_url": WEB_BASE})
    channel = _FakeChannel()

    assert reply_telegram_command({"callback_query": {"data": "ignore:1:1"}}, cfg, channel) is False
    assert reply_telegram_command({"message": {"text": "hello"}}, cfg, channel) is False
    assert channel.sent == []


def test_telegram_command_reply_falls_back_when_web_base_missing() -> None:
    """未配基址时回复既有“请前往 Web 端”提示，不生成坏链。"""
    cfg = _cfg(**{"notification.menus.telegram.enabled": True})
    channel = _FakeChannel()

    handled = reply_telegram_command({"message": {"text": "/logs"}}, cfg, channel)

    assert handled is True
    assert channel.sent == [t("notification.link.web_hint")]


# ── GET /api/notification/menu/config（admin）────────────────


def _admin_cookie(role: str = "admin") -> str:
    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )
    get_session_store().add(token, 1, role)
    return token


@pytest.fixture()
def client(monkeypatch):
    """路由 + admin 会话 + 默认模板配置替身（不访问真实渠道）。"""
    cfg = _cfg()
    monkeypatch.setattr(notification_menu, "ConfigManager", lambda: cfg)
    app = FastAPI()
    app.include_router(notification_menu.router)
    c = TestClient(app)
    c.cookies.set(COOKIE_NAME, _admin_cookie())
    c.fake_cfg = cfg  # type: ignore[attr-defined]
    return c


def test_get_menu_config_admin_reads_wechat_template(client) -> None:
    r = client.get("/api/notification/menu/config", params={"channel": "wechat"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["channel"] == "wechat"
    assert body["enabled"] is False
    assert len(body["items"]) == 3
    assert body["phase1"] is True and body["frozen"] is False


def test_get_menu_config_admin_reads_telegram_command_routes(client) -> None:
    r = client.get("/api/notification/menu/config", params={"channel": "telegram"})
    assert r.status_code == 200, r.text
    assert r.json()["commands"] == {
        "/pending": "/pending",
        "/logs": "/notification-logs",
        "/settings": "/settings",
    }


def test_get_menu_config_marks_frozen_channels(client) -> None:
    r = client.get("/api/notification/menu/config", params={"channel": "feishu"})
    assert r.status_code == 200, r.text
    assert r.json()["frozen"] is True
    assert r.json()["phase1"] is False


def test_get_menu_config_unknown_channel_is_400(client) -> None:
    r = client.get("/api/notification/menu/config", params={"channel": "weibo"})
    assert r.status_code == 400


def test_get_menu_config_non_admin_is_forbidden(client) -> None:
    client.cookies.set(COOKIE_NAME, _admin_cookie("user"))
    r = client.get("/api/notification/menu/config", params={"channel": "wechat"})
    assert r.status_code == 403


def test_get_menu_config_invalid_stored_config_is_400(client) -> None:
    client.fake_cfg.set(
        "notification.menus.wechat.items",
        [
            {"id": f"m{i}", "label_key": "notification.menu.pending", "type": "view", "order": i, "url": "/pending"}
            for i in range(1, 5)
        ],
    )
    r = client.get("/api/notification/menu/config", params={"channel": "wechat"})
    assert r.status_code == 400
    assert "too many top-level" in r.json()["detail"]


def test_menu_status_flags_phase1_and_frozen(monkeypatch) -> None:
    """状态接口明示第一期能力与冻结渠道（飞书/钉钉冻结、不验收）。"""
    from pilotstd.core.notification.menu import service as menu_service

    class _StubClient:
        def supports_menu(self):
            return True

        def supports_type(self, item_type):
            return item_type == "view"

    monkeypatch.setattr(menu_service, "build_client", lambda *a, **k: _StubClient())
    status = {item["channel"]: item for item in menu_service.menu_status(_cfg())}

    assert status["wechat"]["phase1"] is True and status["wechat"]["frozen"] is False
    assert status["telegram"]["phase1"] is True and status["telegram"]["frozen"] is False
    assert status["feishu"]["frozen"] is True and status["feishu"]["phase1"] is False
    assert status["dingtalk"]["frozen"] is True and status["dingtalk"]["phase1"] is False
