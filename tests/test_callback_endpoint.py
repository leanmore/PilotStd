"""阶段 B2b-1/B2b-2：回调闭环（端点 + 持久化幂等）。

设计依据：裁决 B2b（代码完整落地、配置留给部署）、
[03-实施路径.md](../../docs/plans/notification-redesign/03-实施路径.md) §3.4。
端到端（真实渠道回调）标注"部署后取证"。
"""

import base64
import hashlib
import hmac
import json
import sqlite3
from pathlib import Path

from pilotstd.core.notification.callback_service import handle_callback
from pilotstd.core.notification.callback_store import LogBackedReplayGuard

SECRET = "call-secret"
NOW = 1_700_000_000.0


class _Db:
    """把内存库包装成 `Database` 同款接口（fetchall 返回字典行）。"""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE notification_log (
    user_id INTEGER NOT NULL DEFAULT 1,
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_type TEXT, channel TEXT, title TEXT, body TEXT, standard_number TEXT,
                status TEXT, error_msg TEXT, sent_at TEXT, is_read INTEGER DEFAULT 0,
                aggregated_count INTEGER DEFAULT 1, link TEXT, icon TEXT, message_id TEXT,
                correlation_id TEXT, delivery_status TEXT, ack_status TEXT DEFAULT '',
                task_id TEXT, notify_event TEXT, content_type TEXT, task_context TEXT,
                actions TEXT, callback_data TEXT, attachments TEXT,
                channel_message_ids TEXT, task_kind TEXT,
                failed_items TEXT NOT NULL DEFAULT '[]',
                level TEXT NOT NULL DEFAULT 'info',
                reason_code TEXT NOT NULL DEFAULT ''
            );
            -- 与生产 users 表列集一致（Schema 一致性门禁要求测试表不得缺列）
            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                username TEXT,
                password_hash TEXT,
                salt TEXT,
                role TEXT,
                must_change_password INTEGER DEFAULT 0,
                created_at TEXT
            );
            """
        )
        self.conn.commit()

    def fetchall(self, sql: str, params: tuple = ()) -> list[dict]:
        cur = self.conn.execute(sql, params)
        rows = [dict(r) for r in cur.fetchall()]
        self.conn.commit()
        return rows

    def fetchone(self, sql: str, params: tuple = ()) -> dict | None:
        rows = self.fetchall(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: tuple = ()):
        cur = self.conn.execute(sql, params)
        self.conn.commit()
        return cur

    def seed_notification(self, log_id: int = 7, user_id: int = 1, channel: str = "telegram") -> str:
        """插入一条"已发出、可被回调操作"的通知，返回按钮 token。"""
        self.execute(
            "INSERT INTO notification_log"
            " (id, event_type, channel, title, body, status, sent_at, ack_status, callback_data)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                log_id,
                "scan_complete",
                channel,
                "标题",
                "正文",
                "success",
                "2026-10-03T00:00:00",
                "",
                "",
            ),
        )
        self.execute(
            "INSERT OR REPLACE INTO users (id, username, role) VALUES (?, ?, ?)",
            (user_id, "u", "admin"),
        )
        return f"{log_id}:{user_id}"


def _telegram_body(action: str = "ignore", token: str = "7:1", event_id: str = "tg-evt-1") -> bytes:
    payload = {"callback_query": {"id": event_id, "data": f"{action}:{token}", "from": {"id": 42}}}
    return json.dumps(payload).encode("utf-8")


def _telegram_headers(secret: str = SECRET) -> dict[str, str]:
    return {"X-Telegram-Bot-Api-Secret-Token": secret}


def _dingtalk_body(action: str = "ignore", token: str = "7:1") -> bytes:
    return json.dumps({"action": action, "outTrackId": token, "userId": "u1"}).encode("utf-8")


def _dingtalk_headers(secret: str = SECRET) -> dict[str, str]:
    stamp = str(int(NOW * 1000))
    raw = hmac.new(secret.encode(), f"{stamp}\n{secret}".encode(), hashlib.sha256).digest()
    return {"timestamp": stamp, "sign": base64.b64encode(raw).decode()}


def _creds(user_id: int, channel: str) -> dict[str, str]:
    """该用户该渠道的**完整**凭证（重投要按 `spec.ctor` 重建渠道 ⇒ 只有 `secret` 不够）。

    `bot_token`/`chat_id` 是 telegram 的构造必需字段（`channel_spec` 的 `ctor_required`）。
    """
    return {"secret": SECRET, "bot_token": "1:x", "chat_id": "42"}


class TestCallbackService:
    def _handle(self, db, channel="telegram", headers=None, body=None, guard=None):
        return handle_callback(
            db,
            channel,
            headers if headers is not None else _telegram_headers(),
            body if body is not None else _telegram_body(),
            _creds,
            now=NOW,
            guard=guard,
        )

    def test_unknown_token_rejected(self):
        db = _Db()
        db.seed_notification(log_id=7)
        # 阶段 3 · P5b（用户裁定）：**格式合法但记录已不存在**（如日志被保留策略清理）
        # ⇒ **410 优雅降级**（"操作已失效或数据已丢失"），而不是语焉不详的"签名错误"，
        # 也不是 500/无响应。畸形 token 仍按 401 处理（见下一条用例），以免变成可枚举面。
        outcome = self._handle(db, body=_telegram_body(token="999:1"))
        assert outcome.status == 410
        assert outcome.reason_key == "notification.callback.action_expired"

    def test_malformed_token_rejected_as_unauthorized(self):
        """畸形/缺失 token ⇒ 仍与验签失败同码（401），不给攻击者一个可枚举的探针面。"""
        db = _Db()
        db.seed_notification(log_id=7)
        for bad in ("not-a-token", "", "abc:def", "999", ":1"):
            outcome = self._handle(db, body=_telegram_body(token=bad))
            assert outcome.status == 401, f"token={bad!r} 应为 401"

    def test_bad_signature_rejected(self):
        db = _Db()
        db.seed_notification()
        outcome = self._handle(db, headers=_telegram_headers("wrong"))
        assert outcome.status == 401

    def test_non_admin_forbidden(self):
        db = _Db()
        db.seed_notification()
        db.execute("UPDATE users SET role = ? WHERE id = 1", ("user",))
        outcome = self._handle(db)
        assert outcome.status == 403

    def test_admin_ignore_updates_ack_status(self):
        db = _Db()
        db.seed_notification()
        outcome = self._handle(db)
        assert outcome.status == 200 and outcome.payload["ok"] is True
        row = db.fetchone("SELECT ack_status FROM notification_log WHERE id = 7")
        assert row["ack_status"] == "ignored"

    def test_snooze_and_retry_paths(self):
        """`snooze` 落 `snoozed`；`retry` **真正重投**（打桩渠道发送）并把结果写回同一行。

        `retry` 自阶段 3 收尾起会真实重建渠道并发送 ⇒ 本用例把 `channel_class` 打桩为
        "发送成功"的假渠道，避免单测打真实网络；渠道**构造口径**本身由 `channel_spec` 的 `ctor` 驱动。
        """
        from unittest.mock import patch

        class _FakeChannel:
            last_error = ""

            def __init__(self, *args: object) -> None:
                self.args = args

            def send(self, msg: object) -> bool:
                return True

        db = _Db()
        db.seed_notification()
        assert self._handle(db, body=_telegram_body(action="snooze", event_id="e-s")).status == 200
        assert db.fetchone("SELECT ack_status FROM notification_log WHERE id = 7")["ack_status"] == "snoozed"

        with patch("pilotstd.core.notification.channel_spec.channel_class", lambda spec: _FakeChannel):
            assert self._handle(db, body=_telegram_body(action="retry", event_id="e-r")).status == 200
        row = db.fetchone("SELECT ack_status, status FROM notification_log WHERE id = 7")
        assert row["ack_status"] == "retry_requested"
        assert row["status"] == "success", "重投成功必须把真发结果写回同一行"

    def test_replay_is_idempotent(self):
        """同一事件号第二次到达：返回 200，但**动作不重复执行**。"""
        db = _Db()
        db.seed_notification()
        first = self._handle(db)
        assert first.status == 200
        db.execute("UPDATE notification_log SET ack_status = '' WHERE id = 7")
        second = self._handle(db)
        assert second.status == 200
        assert second.reason_key == "notification.callback.replayed"
        assert db.fetchone("SELECT ack_status FROM notification_log WHERE id = 7")["ack_status"] == ""

    def test_unknown_action_forbidden(self):
        db = _Db()
        db.seed_notification()
        outcome = self._handle(db, body=_telegram_body(action="boom"))
        assert outcome.status == 403

    def test_dingtalk_channel_round_trip(self):
        db = _Db()
        db.seed_notification(channel="dingtalk")
        outcome = handle_callback(
            db, "dingtalk", _dingtalk_headers(), _dingtalk_body(), _creds, now=NOW
        )
        assert outcome.status == 200

    def test_wechat_channel_rejected_without_credentials(self):
        """企微启用后（T-43）：**缺企业级凭据** ⇒ 401（不再是"协议未实现"的 501）。

        请求体是 JSON（不是企微的密文 XML）且 `_creds` 里没有 `token`/`encoding_aes_key`
        ⇒ 走"凭据缺失"拒绝路径，且**不得**抛未捕获异常。
        """
        db = _Db()
        db.seed_notification(channel="wechat")
        outcome = handle_callback(
            db, "wechat", {}, _telegram_body(token="7:1"), _creds, now=NOW
        )
        assert outcome.status == 401


class TestPersistentReplayGuard:
    def test_admit_persists_across_instances(self):
        """跨实例（等价于跨重启/跨 worker）幂等：第一次放行、第二次拒绝。"""
        db = _Db()
        assert LogBackedReplayGuard(db).admit("telegram", "evt-1", NOW) is True
        assert LogBackedReplayGuard(db).admit("telegram", "evt-1", NOW) is False

    def test_window_expiry_allows_again_and_prunes(self):
        db = _Db()
        guard = LogBackedReplayGuard(db, window_seconds=60.0)
        assert guard.admit("telegram", "evt-1", NOW) is True
        assert guard.admit("telegram", "evt-1", NOW + 61) is True
        rows = db.fetchall("SELECT COUNT(*) AS n FROM notification_log WHERE event_type = 'callback'")
        assert rows[0]["n"] == 1  # 过期行被清理

    def test_empty_event_id_not_admitted(self):
        db = _Db()
        assert LogBackedReplayGuard(db).admit("telegram", "", NOW) is False


class TestEndpointWiring:
    """端点接线：白名单、路由注册、支持渠道闭集。"""

    def test_whitelist_covers_callback_prefix(self):
        from docker.auth_state import AUTH_WHITELIST

        paths = [p for p, _ in AUTH_WHITELIST]
        assert "/api/notification/callback" in paths
        # 中间件按 path.startswith 匹配，故前缀覆盖 {channel} 路径参数
        assert "/api/notification/callback/telegram".startswith("/api/notification/callback")

    def test_router_registers_route(self):
        from docker.api.notification_callback import router

        paths = [route.path for route in router.routes]
        assert "/api/notification/callback/{channel}" in paths

    def test_supported_channel_closure(self):
        from docker.api.notification_callback import SUPPORTED_CALLBACK_CHANNELS

        # 企微自 T-43 起启用（此前 501）
        assert set(SUPPORTED_CALLBACK_CHANNELS) == {"telegram", "dingtalk", "feishu", "wechat"}

    def test_wechat_url_verification_route_registered(self):
        """企微 URL 验证（GET）是企微协议要求的独立路由，必须注册。"""
        from docker.api.notification_callback import router

        methods = {
            (route.path, method)
            for route in router.routes
            for method in getattr(route, "methods", set())
        }
        assert ("/api/notification/callback/wechat", "GET") in methods

    def test_app_registers_callback_router(self):
        src = Path("docker/app.py").read_text(encoding="utf-8")
        assert "notification_callback_router" in src
