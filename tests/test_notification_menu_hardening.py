"""A-27 第二期真机缺陷回归（企微菜单 4 项）。

覆盖（全部 fake transport / fake cfg，不访问真实渠道）：
1. **名称超长**：企微 `button.name` 按 UTF-8 字节 ≤16；存量/自定义文案超长时在**发请求前**
   返回可读 `config` 错误（不再把平台 40058 直接透传给调用方）；
2. **label 兜底**：i18n 缺键时回退 `id`（或可读名）并截断到 ≤16 字节 + `WARNING`，
   保证不会把 `menu.notifications`（17 字节）这类原始 key 原样下发；
3. **agentid 空格**：配置读取/凭证保存/渠道使用三处统一 `strip()`（数字字符串保留）；
4. **hash 路由 URL 形态**：`view` 相对路由规范为
   `<web_base_url>/#/<route>?from=wecom&menu=<id>`（参数在 `#` 之后，前端能读取），
   既有绝对 URL / 已含 `#` 的地址与 `absolute_link` 的非 hash 行为保持不变。
"""

from __future__ import annotations

import copy
import json
import logging
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.core.notification._credentials import CredentialHelper, normalize_credential_values
from pilotstd.core.notification._links import absolute_link, menu_view_link
from pilotstd.core.notification.channels.wechat import WechatChannel
from pilotstd.core.notification.menu import service as menu_service
from pilotstd.core.notification.menu.clients import WecomMenuClient
from pilotstd.core.notification.menu.config import menu_from_config
from pilotstd.core.notification.menu.model import (
    WECOM_MAX_NAME_BYTES,
    MenuValidationError,
    name_bytes,
    wecom_label,
)
from pilotstd.core.notification.menu.service import sync_channel
from pilotstd.i18n import language, t

WEB_BASE = "https://std.example.com"


class _Cfg:
    """最小配置替身（点分键 ↔ 嵌套 dict），只承载菜单/渠道/基址相关键。"""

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
    """按出厂默认模板构造配置，可覆盖点分键（渠道/菜单/基址）。"""
    cfg = _Cfg()
    for key, value in FACTORY_DEFAULTS.items():
        if key.startswith("notification.menus.") or key == "notification.web_base_url":
            cfg.set(key, value)
    for key, value in overrides.items():
        cfg.set(key, value)
    return cfg


def _menu(items: list[dict]):
    """按给定 items 走真实解析/校验（等价 `load_menu` 的行为）。"""
    return menu_from_config("wechat", {"enabled": True, "items": items})


def _view_item(**overrides: object) -> dict:
    """一个合法的 `view` 菜单项；`overrides` 覆盖 id/label_key/url。"""
    item = {
        "id": "pending",
        "label_key": "notification.menu.pending",
        "type": "view",
        "order": 1,
        "url": "/pending",
    }
    item.update(overrides)
    return item


def _recording_transport(errcode: int = 0):
    """记录调用的 fake transport；gettoken 应答 token，其余应答给定 errcode。"""
    calls: list[tuple] = []

    def transport(method: str, url: str, payload=None, headers=None):
        calls.append((method, url, payload))
        if "gettoken" in url:
            return {"errcode": 0, "access_token": "tok"}
        if errcode:
            return {"errcode": errcode, "errmsg": "platform error"}
        return {"errcode": 0}

    return calls, transport


def _client(transport, web_base: str = WEB_BASE) -> WecomMenuClient:
    return WecomMenuClient("corp", "secret", "1000002", transport=transport, web_base_url=web_base)


# ── 1. 名称超长：发请求前可读错误（不透传 40058）──────────────────────────


def test_wecom_name_over_16_bytes_fails_before_http() -> None:
    """i18n 文案 20 字节 > 16 → 返回 `config` 可读错误，且不取 token / 不调菜单接口。"""
    long_key = "notification.menu.command_reply"
    assert name_bytes(t(long_key)) > WECOM_MAX_NAME_BYTES, "前置：该文案确实超 16 字节"
    calls, transport = _recording_transport()

    result = _client(transport).create_menu(_menu([_view_item(label_key=long_key)]))

    assert result.ok is False
    assert result.code == "config"
    assert "16" in result.message and "bytes" in result.message
    assert calls == [], "配置错误不应先取 token / 调菜单接口"


def test_wecom_platform_40058_is_mapped_to_readable_hint() -> None:
    """兜底：若平台仍返回 40058，错误文本给出可读提示而不是裸 `errcode`。"""
    calls, transport = _recording_transport(errcode=40058)

    result = _client(transport).create_menu(_menu([_view_item()]))

    assert result.ok is False
    assert result.code == "40058"
    assert "menu name" in result.message and "16" in result.message


# ── 2. label 缺失兜底：id/可读名 + WARNING + ≤16 字节 ─────────────────────


def test_wecom_name_missing_i18n_falls_back_to_id(caplog) -> None:
    """`menu.notifications` 缺三语文案（原始 key 17 字节）→ 回退 id 并告警，仍能下发。"""
    caplog.set_level(logging.WARNING, logger="pilotstd.core.notification.menu.model")
    calls, transport = _recording_transport()

    result = _client(transport).create_menu(
        _menu([_view_item(id="notifications", label_key="menu.notifications")])
    )

    assert result.ok is True
    name = calls[-1][2]["button"][0]["name"]
    assert name == "notifications"
    assert name != "menu.notifications"
    assert name_bytes(name) <= WECOM_MAX_NAME_BYTES
    assert any("menu.notifications" in record.getMessage() for record in caplog.records)


def test_wecom_name_fallback_is_byte_truncated() -> None:
    """兜底 id 自身超 16 字节 → 按 UTF-8 字节截断（不切坏字符），仍 ≤16。"""
    calls, transport = _recording_transport()

    result = _client(transport).create_menu(
        _menu([_view_item(id="standard_notification_logs", label_key="menu.unknown")])
    )

    assert result.ok is True
    name = calls[-1][2]["button"][0]["name"]
    assert name_bytes(name) <= WECOM_MAX_NAME_BYTES
    assert name and name != "menu.unknown"


# ── 3. 缺省模板 × 三语：名称全部 ≤16 字节（模板自身校验通过）───────────────


def test_default_wechat_template_fits_limit_in_all_locales() -> None:
    """出厂模板在 zh_CN / zh_TW / en 下全部 ≤16 字节（否则默认菜单永远同步失败）。"""
    menu = _menu(list(FACTORY_DEFAULTS["notification.menus.wechat.items"]))
    for locale in ("zh_CN", "zh_TW", "en"):
        with language(locale):
            calls, transport = _recording_transport()
            result = _client(transport).create_menu(menu)
            assert result.ok is True, f"{locale}: {result.message}"
            buttons = calls[-1][2]["button"]
            names = [b["name"] for b in buttons]
            names.extend(child["name"] for b in buttons for child in b.get("sub_button", []))
            assert names
            for name in names:
                assert name_bytes(name) <= WECOM_MAX_NAME_BYTES, f"{locale}: {name!r} 超限"


def test_wecom_labels_hit_i18n_in_all_three_locales() -> None:
    """三语命中：名称取翻译文案（不是原始 key），且各语种不同。"""
    menu = _menu([_view_item()])
    item = menu.items[0]
    labels = {}
    for locale in ("zh_CN", "zh_TW", "en"):
        with language(locale):
            labels[locale] = wecom_label(item)
    assert all(label and not label.startswith("notification.") for label in labels.values())
    assert len(set(labels.values())) == 3, labels


# ── 4. hash 路由 URL 形态 ─────────────────────────────────────────────────


def test_menu_view_link_uses_hash_shape() -> None:
    """站内相对路由 → `<base>/#/<route>?from=wecom&menu=<id>`（参数在 hash 内）。"""
    assert (
        menu_view_link(WEB_BASE, "/pending", "pending")
        == f"{WEB_BASE}/#/pending?from=wecom&menu=pending"
    )


def test_menu_view_link_keeps_existing_query_params() -> None:
    """路由自带 query 时保留并按 `&` 追加（不产生两个 `?`）。"""
    assert (
        menu_view_link(WEB_BASE, "/pending?tab=todo", "pending")
        == f"{WEB_BASE}/#/pending?tab=todo&from=wecom&menu=pending"
    )


def test_menu_view_link_does_not_reprocess_absolute_or_hash_urls() -> None:
    """已配置绝对 URL / 已含 `#` → 原样（不重复注入参数）；无基址的相对路由仍为空。"""
    absolute = "https://other.example/settings?tab=1"
    assert menu_view_link(WEB_BASE, absolute, "settings") == absolute
    assert menu_view_link("", absolute, "settings") == absolute
    legacy_hash = "/legacy#/pending"
    assert menu_view_link(WEB_BASE, legacy_hash, "pending") == f"{WEB_BASE}/legacy#/pending"
    assert menu_view_link("", "/pending", "pending") == ""


def test_absolute_link_behavior_is_unchanged_for_non_menu_links() -> None:
    """`_links.absolute_link` 对普通站内链接的既有行为不变（通知动作/日志页等仍在用）。"""
    assert absolute_link(WEB_BASE, "/notification-logs") == f"{WEB_BASE}/notification-logs"
    assert absolute_link(WEB_BASE, "https://other.example/x") == "https://other.example/x"
    assert absolute_link("", "/notification-logs") == ""


def test_wecom_payload_uses_hash_url() -> None:
    """客户端下发的 `view.url` 已是 hash 形态（含 from/menu 参数）。"""
    calls, transport = _recording_transport()

    result = _client(transport).create_menu(_menu([_view_item()]))

    assert result.ok is True
    button = calls[-1][2]["button"][0]
    assert button["url"] == f"{WEB_BASE}/#/pending?from=wecom&menu=pending"
    assert button["name"] == t("notification.menu.pending")


def test_sync_channel_returns_readable_config_error(monkeypatch) -> None:
    """同步失败返回可读原因（名称超长），且不调用 `menu/create` 写接口。"""
    monkeypatch.setattr(menu_service, "_credentials", lambda channel: {})
    long_key = "notification.menu.command_reply"
    cfg = _cfg(
        **{
            "notification.channels.wechat": {
                "corpid": "corp",
                "corpsecret": "secret",
                "agentid": " 1000002 ",
            },
            "notification.web_base_url": WEB_BASE,
            "notification.menus.wechat.enabled": True,
            "notification.menus.wechat.items": [_view_item(label_key=long_key)],
        }
    )
    calls, transport = _recording_transport()

    result = sync_channel("wechat", cfg, transport=transport)

    assert result["ok"] is False
    assert result["code"] == "config"
    assert "16" in result["error"] and "bytes" in result["error"]
    assert not any("menu/create" in call[1] for call in calls)


# ── 5. agentid 空格：读取/保存/使用三处归一 ──────────────────────────────


def test_normalize_credential_values_keeps_numeric_strings() -> None:
    """凭证归一：字符串去空白、数字字符串保持数字（不是 int）。"""
    assert normalize_credential_values(
        {"agentid": " 1000002 ", "retry_count": 3, "enabled": "true"}
    ) == {"agentid": "1000002", "retry_count": "3", "enabled": "true"}


def _real_helper(tmp_path: Path) -> CredentialHelper:
    """构造可加解密的 CredentialHelper（临时目录 + 隔离空库，参考 credentials 测试）。"""
    from pilotstd.core.config.crypto import _get_fernet

    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    with patch("pilotstd.core.config.paths.get_db_path", return_value=str(empty_db)):
        _get_fernet(str(tmp_path))
    db = MagicMock()
    return CredentialHelper(db, str(tmp_path))


def test_credential_helper_normalizes_on_read(tmp_path, monkeypatch) -> None:
    """读取即归一：DB 存量 `agentid=" 1000002 "` 读出来已是 `1000002`。"""
    helper = _real_helper(tmp_path)
    db = helper._db
    db.fetchone.return_value = {"credentials": "ignored"}
    monkeypatch.setattr(
        helper,
        "_decrypt_credentials",
        lambda *a, **k: {"agentid": " 1000002 ", "webhook_url": " https://hook "},
    )

    assert helper.get_channel(1, "wechat") == {
        "agentid": "1000002",
        "webhook_url": "https://hook",
    }


def test_credential_helper_normalizes_on_save(tmp_path) -> None:
    """保存即归一：落库值不再带前导空格（留 DB 的脏值下次读取仍会被归一兜底）。"""
    helper = _real_helper(tmp_path)
    db = helper._db
    db.fetchone.return_value = None

    helper.set_channel(1, "wechat", {"agentid": " 1000002 ", "corpid": " corp "})

    db.execute.assert_called_once()
    params = db.execute.call_args[0][1]
    stored = json.loads(helper._fernet.decrypt(params[2].encode()).decode())
    assert stored["agentid"] == "1000002"
    assert stored["corpid"] == "corp"


def test_wechat_channel_uses_stripped_agentid() -> None:
    """使用处兜底：通知渠道构造后 `agentid` 无空格（防止其它构造路径绕过归一）。"""
    channel = WechatChannel("", " ww123 ", " 1000002 ", " secret ", " ", " @all ")

    assert channel._corpid == "ww123"
    assert channel._agentid == "1000002"
    assert channel._corpsecret == "secret"
    assert channel._touser == "@all"


def test_menu_client_factory_strips_config_agentid(monkeypatch) -> None:
    """菜单工厂读取 config.json 渠道配置时同样归一（读取处，不依赖客户端构造）。"""
    monkeypatch.setattr(menu_service, "_credentials", lambda channel: {})
    cfg = _cfg(
        **{
            "notification.channels.wechat": {
                "corpid": "corp",
                "corpsecret": "secret",
                "agentid": " 1000002 ",
            }
        }
    )

    client = menu_service.build_client("wechat", cfg)

    assert isinstance(client, WecomMenuClient)
    assert client._agentid == "1000002"


def test_wecom_label_boundary_and_readable_error() -> None:
    """名称辅助函数边界：16 字节内原样返回、超长抛可读错误。"""
    menu = _menu([_view_item(id="pending", label_key="notification.menu.pending")])
    assert wecom_label(menu.items[0]) == t("notification.menu.pending")
    long_item = _menu([_view_item(id="pending", label_key="notification.menu.command_reply")]).items[0]
    with pytest.raises(MenuValidationError, match="16"):
        wecom_label(long_item)
