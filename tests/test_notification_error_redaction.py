"""N-05（安全）：投递失败 `error_msg` / 通知正文 / 应用日志的凭据脱敏（2026-12-01）。

生产证据：`notification_log.error_msg` 出现
`https://api.telegram.org/bot<token>/sendMessage`、webhook URL 含 `key=/corpsecret=...`。
根因：渠道异常原文（`requests`/`urllib` 的异常串含完整请求 URL）被原样落库与打日志。

修复口径（`_redact.redact_secrets`）：**只掩凭据本体**，保留协议/主机/路径/HTTP 状态码；
覆盖所有渠道（telegram/wechat/feishu/dingtalk）与所有写出口（`NotificationOps.log`、
`update_log_fields`、`_dispatcher.send_now`、渠道 `last_error` 属性、应用日志、builder 正文）。

本文件锁定：
1. 脱敏函数对四类凭据形态的掩码效果（且不误伤可读信息）；
2. 四家渠道异常路径：`last_error` 与日志均无明文、主机/错误码仍可读；
3. 落库出口：`error_msg` 与通知正文在 INSERT 前已脱敏；
4. `_dispatcher` 异常兜底路径同样脱敏。
"""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
import requests

from pilotstd.core.notification._redact import redact_message, redact_secrets

# 假凭据（形态真实、值随机；测试不得使用任何生产 token）
BOT_TOKEN = "123456789:AAHfakeFakeFakeFakeFakeFakeFakeFake123"
WECOM_KEY = "693a9c3f-3f0e-4b7e-9a51-fakewebhookkey"
DING_TOKEN = "fakedingtalkaccesstoken0123456789"
FEISHU_HOOK = "1a2b3c4d-5e6f-7890-abcd-effakehookuuid"
CORPSECRET = "fakecorpsecret_value_123456"
BEARER = "eyJhbGciOiJIUzI1NiJ9.fake.payload"


def test_redacts_telegram_bot_token_keeps_host_and_status() -> None:
    raw = (
        "HTTPConnectionPool(host='api.telegram.org', port=443): Max retries exceeded with url: "
        f"/bot{BOT_TOKEN}/sendMessage (Caused by ProxyError)"
    )
    out = redact_secrets(raw)
    assert BOT_TOKEN not in out
    assert "api.telegram.org" in out, "主机名必须保留（可排障）"
    assert "/sendMessage" in out
    assert "ProxyError" in out


def test_redacts_webhook_query_secret_and_corpsecret() -> None:
    wecom = f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={WECOM_KEY}"
    ding = f"https://oapi.dingtalk.com/robot/send?access_token={DING_TOKEN}&timestamp=1"
    token = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid=ww1&corpsecret={CORPSECRET}"
    for raw, secret, host in (
        (f"urlopen error: {wecom}", WECOM_KEY, "qyapi.weixin.qq.com"),
        (f"post failed: {ding}", DING_TOKEN, "oapi.dingtalk.com"),
        (f"token: {token}", CORPSECRET, "qyapi.weixin.qq.com"),
    ):
        out = redact_secrets(raw)
        assert secret not in out, out
        assert host in out, f"主机名丢失: {out}"
        assert "?" in out, "查询串结构保留，便于看出是哪个端点"


def test_redacts_feishu_hook_path() -> None:
    raw = f"https://open.feishu.cn/open-apis/bot/v2/hook/{FEISHU_HOOK} returned 400"
    out = redact_secrets(raw)
    assert FEISHU_HOOK not in out
    assert "open.feishu.cn" in out and "returned 400" in out


def test_redacts_authorization_header_and_bearer() -> None:
    out = redact_secrets(f"Authorization: Bearer {BEARER}")
    assert BEARER not in out
    assert "Authorization" in out
    out2 = redact_secrets(f"headers={{'Authorization': 'Bearer {BEARER}'}}")
    assert BEARER not in out2


def test_plain_readable_error_is_unchanged() -> None:
    """非凭据文本不得被误伤：标准号/中文原因/HTTP 码原样保留。"""
    raw = "HTTP 500 服务端异常：标准号 GB/T 1234-2020 归档失败"
    assert redact_secrets(raw) == raw


def test_redact_message_display_path_also_masks_secrets() -> None:
    out = redact_message(f"tg url: https://api.telegram.org/bot{BOT_TOKEN}/sendMessage")
    assert BOT_TOKEN not in out


# ── 四家渠道：异常 → last_error / 日志均无明文 ───────────────────────────────


def _msg():
    from pilotstd.core.notification.channel import NotificationMessage

    return NotificationMessage(title="T", body="b")


@pytest.fixture(autouse=True)
def _no_retry_sleep(monkeypatch):
    """渠道重试会真实 sleep(2/4s)：测试里打桩，别让安全用例变成慢用例。"""
    from pilotstd.core.notification.channels import base

    monkeypatch.setattr(base.time, "sleep", lambda _s: None)


def test_telegram_exception_redacted_in_last_error_and_logs(caplog) -> None:
    from pilotstd.core.notification.channels import telegram as tg

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"

    def _raise(*_a, **_kw):
        raise requests.ConnectionError(f"Max retries exceeded with url: {url}")

    # `requests` 是共享模块对象；在 pytest 之外手工替换并在 finally 恢复
    original = requests.post
    requests.post = _raise
    try:
        ch = tg.TelegramChannel(BOT_TOKEN, "42")
        with caplog.at_level(logging.WARNING):
            assert ch.send(_msg()) is False
    finally:
        requests.post = original

    assert BOT_TOKEN not in ch.last_error
    assert "api.telegram.org" in ch.last_error
    assert BOT_TOKEN not in caplog.text, "应用日志不得出现 bot token 明文"


def test_wechat_webhook_exception_redacted(monkeypatch, caplog) -> None:
    from pilotstd.core.notification.channels import wechat as wx

    url = f"https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={WECOM_KEY}"

    def _raise(*_a, **_kw):
        from urllib.error import URLError

        raise URLError(f"urlopen error [Errno 111] Connection refused: {url}")

    monkeypatch.setattr(wx, "urlopen", _raise)
    ch = wx.WechatChannel(url)
    with caplog.at_level(logging.WARNING):
        assert ch.send(_msg()) is False
    assert WECOM_KEY not in ch.last_error
    assert "qyapi.weixin.qq.com" in ch.last_error
    assert WECOM_KEY not in caplog.text


def test_feishu_webhook_exception_redacted(monkeypatch, caplog) -> None:
    from pilotstd.core.notification.channels import feishu

    url = f"https://open.feishu.cn/open-apis/bot/v2/hook/{FEISHU_HOOK}"

    def _raise(*_a, **_kw):
        raise requests.ConnectionError(f"connection failed for url: {url}")

    monkeypatch.setattr(feishu.requests, "post", _raise)
    ch = feishu.FeishuChannel(webhook_url=url)
    with caplog.at_level(logging.WARNING):
        assert ch.send(_msg()) is False
    assert FEISHU_HOOK not in ch.last_error
    assert "open.feishu.cn" in ch.last_error
    assert FEISHU_HOOK not in caplog.text


def test_dingtalk_webhook_exception_redacted(monkeypatch, caplog) -> None:
    from pilotstd.core.notification.channels import dingtalk

    url = f"https://oapi.dingtalk.com/robot/send?access_token={DING_TOKEN}"

    def _raise(*_a, **_kw):
        raise requests.ConnectionError(f"connection failed for url: {url}")

    monkeypatch.setattr(dingtalk.requests, "post", _raise)
    ch = dingtalk.DingTalkChannel(webhook_url=url)
    with caplog.at_level(logging.WARNING):
        assert ch.send(_msg()) is False
    assert DING_TOKEN not in ch.last_error
    assert "oapi.dingtalk.com" in ch.last_error
    assert DING_TOKEN not in caplog.text


# ── 落库出口：INSERT/UPDATE 前已脱敏 ─────────────────────────────────────────


class _FakeMgr:
    def __init__(self, db: MagicMock) -> None:
        self._db = db


def _log_row(msg) -> dict:  # noqa: ANN001
    from pilotstd.core.notification._manager_ops import NotificationOps

    db = MagicMock()
    NotificationOps(_FakeMgr(db)).log(
        "download_failed", "telegram", msg, "failed", f"url: https://api.telegram.org/bot{BOT_TOKEN}/x", "t"
    )
    sql, params = db.execute.call_args[0]
    cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
    return dict(zip(cols, params))


def test_ops_log_redacts_error_msg_and_body() -> None:
    """落库前脱敏：error_msg 与正文都不允许出现 bot token 明文。"""
    from pilotstd.core.notification.channel import NotificationMessage

    msg = NotificationMessage(
        title="T",
        body=f"投递失败：https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={WECOM_KEY}",
    )
    row = _log_row(msg)
    assert BOT_TOKEN not in row["error_msg"]
    assert WECOM_KEY not in row["body"]
    assert "qyapi.weixin.qq.com" in row["body"], "正文里的主机名仍可读"


def test_update_log_fields_redacts_error_msg() -> None:
    from pilotstd.core.notification._manager_ops import NotificationOps

    db = MagicMock()
    ops = NotificationOps(_FakeMgr(db))
    ops.update_log_fields(7, status="failed", error_msg=f"/bot{BOT_TOKEN}/sendMessage")
    sql, params = db.execute.call_args[0]
    assert "error_msg = ?" in sql
    assert BOT_TOKEN not in str(params)


def test_dispatcher_exception_fallback_redacts(monkeypatch) -> None:
    """`_send_now` 的 except 兜底分支（渠道 send 抛异常）同样不得把明文写进日志行。"""
    from pilotstd.core.notification.manager import NotificationManager

    mgr = MagicMock(spec=NotificationManager)
    channel = MagicMock()
    channel.send.side_effect = RuntimeError(
        f"boom url: https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    )
    mgr._channels = {"telegram": channel}
    mgr._log = MagicMock(return_value=7)
    mgr.ops = MagicMock()

    NotificationManager._send_now(mgr, _msg(), ["telegram"])

    kwargs = mgr.ops.update_log_fields.call_args.kwargs
    assert kwargs["status"] == "failed"
    assert BOT_TOKEN not in kwargs["error_msg"]
    assert "api.telegram.org" in kwargs["error_msg"] or "boom" in kwargs["error_msg"]


def test_builder_does_not_emit_credential_in_body() -> None:
    """构建器把 error 载荷写进正文时也要脱敏（auto_backup 是生产真实路径）。"""
    from pilotstd.core.notification._builders_system import _build_auto_backup_message

    msg = _build_auto_backup_message(
        {
            "success": False,
            "error": f"upload failed: https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key={WECOM_KEY}",
        }
    )
    text = "\n".join(str(getattr(b, "text", "")) for b in msg.blocks)
    assert WECOM_KEY not in text
    assert "qyapi.weixin.qq.com" in text
