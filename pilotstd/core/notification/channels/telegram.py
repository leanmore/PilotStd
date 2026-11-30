# 模块：项目/核心//渠道/脚本
"""Telegram Bot API 通知渠道。"""

import json
import logging
from typing import TYPE_CHECKING, Any

import requests

from pilotstd.i18n import t

from .._redact import redact_secrets
from ..channel import NotificationMessage
from ..interaction import ANCHOR_MESSAGE_ID

if TYPE_CHECKING:  # pragma: no cover - 仅类型检查
    from ..interaction import ChannelCapabilities, MessageHandle
from ..renderer import TelegramRenderer, split_for_channel
from .base import (
    MAX_ATTEMPTS,
    RETRY_AFTER_CAP_SECONDS,
    RETRY_BACKOFF_SECONDS,
    NotificationChannel,
    parse_retry_after,
)

logger = logging.getLogger(__name__)

# ⚠️ 2026-10-17：重试节奏/限流解析/错误去重已**提升到渠道基座**（`channels/base.py`）——
# 它们此前只长在本文件，导致 dingtalk/feishu/wechat 遇到 429 或网络抖动时当场丢通知。
# 下面三个模块级别名保留**仅为兼容既有引用**（测试分别引用 7/7/12 处），实现以基座为准。
_MAX_ATTEMPTS = MAX_ATTEMPTS
_RETRY_BACKOFF_SECONDS = RETRY_BACKOFF_SECONDS
_RETRY_AFTER_CAP_SECONDS = RETRY_AFTER_CAP_SECONDS


def _parse_retry_after(error_text: str) -> float | None:
    """兼容别名：实现已提升到 `channels/base.parse_retry_after`。"""
    return parse_retry_after(error_text)


def _log_trace_id() -> str:
    """生成日志结构化上下文用的短随机追踪号（线程安全，无依赖）。"""
    import secrets

    return secrets.token_hex(4)


class TelegramChannel(NotificationChannel):
    """Telegram Bot API。支持 parse_mode=MarkdownV2。"""

    def __init__(self, bot_token: str, chat_id: str):
        self._token = bot_token.strip()
        self._chat_id = chat_id.strip()
        self._renderer = TelegramRenderer()
        # 错误详情透传给管理层（发送日志记录使用）
        self.last_error = ""
        # 去重：记录上次错误信息及时间戳
        self._last_error_key: str = ""
        self._last_error_time: float = 0.0

    def send(self, message: NotificationMessage) -> bool:
        """发送通知。瞬时故障按退避重试，配置类错误（401/404）不重试。

        **退避优先取服务端建议值**（限流时 Telegram 会在响应里给 `retry after N`）：
        本地固定退避（2+4=6 秒）**小于**服务端要求（实测 3~44 秒），只用本地值会让
        3 次尝试全部撞在限流上 → 通知丢失。故每次失败后用 `_parse_retry_after`
        读取 `last_error`，取到就用它（上限 60 秒），取不到才回退固定退避。
        """
        # 每次发送前重置错误详情，避免上次失败残留
        self.last_error = ""
        if not self._token or not self._chat_id:
            self.last_error = t("notification.channel.not_configured_telegram")
            return False
        # 使用电报渲染2文本
        # 标准号已由构建器渲染进正文（批次2 尾部重复行消除），发送层不再追加
        text = self._renderer.render(message)
        # 2026-10-05 通知聚合 B1（分段）：按**转义后**长度判定；超过渠道上限时切分为多段发送，
        # 段间由 split_for_channel 标注「续 N/M」；未超限时该函数原样返回单元素列表（零行为变更）。
        # P5b（交互按钮）：`reply_markup` **只挂最后一段**——决策与理由见
        # `renderer.TelegramRenderer.build_reply_markup()` docstring（勿改为每段都挂）。
        segments = split_for_channel(text, "telegram")
        reply_markup = self._renderer.build_reply_markup(message)
        last = len(segments) - 1
        for idx, seg in enumerate(segments):
            if not self._send_segment(seg, reply_markup if idx == last else None):
                return False
        return True

    def _send_segment(self, text: str, reply_markup: dict | None = None) -> bool:
        """发送**单个分段**（重试用基座 `_with_retry`，按段落独立重试；失败即整体失败）。

        `reply_markup` 非空时随该段一起投递（仅最后一段会带，见 `send()` 的说明）。
        """
        return self._with_retry(lambda _attempt: self._post_once(text, reply_markup))

    def _post_once(self, text: str, reply_markup: dict | None = None) -> tuple[bool, bool]:
        """单次投递，返回 (是否成功, 是否可重试)；失败原因写入 last_error。

        可重试口径：网络类异常（含连接重置/握手超时）与 HTTP 429/5xx。
        401/404 属配置错误（token 无效/撤销），重试无意义。

        `reply_markup` 非空时写入请求体（Telegram 交互按钮；未携带时请求体**逐字节不变**）。
        """
        # 变量名用 `payload_body`：**避开 `except` 分支里的 `body`（那是 str）**——
        # 同名会让 mypy 报类型冲突（该文件既有的同名教训见 feishu.py 的同款注释）。
        payload_body: dict[str, object] = {
            "chat_id": self._chat_id,
            "text": text,
            "parse_mode": "MarkdownV2",
        }
        if reply_markup:
            payload_body["reply_markup"] = reply_markup
        # ensure_ascii=False：直接发送 UTF-8 中文，避免客户端把 \uXXXX 转义显示成乱码
        payload = json.dumps(payload_body, ensure_ascii=False).encode("utf-8")
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        try:
            resp = requests.post(
                url,
                data=payload,
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=10,
            )
            if resp.status_code != 200:
                # 与 `urllib` 路径对齐：非 200 抛 HTTPError，统一走下方同一个错误分支
                raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
            data = json.loads(resp.content)
            if data.get("ok"):
                return True, False
            desc = data.get("description", "")
            self.last_error = t("notification.channel.telegram.send_failed").format(detail=desc)
            logger.warning("Telegram 通知失败: %s", redact_secrets(desc))
            return False, False
        except requests.HTTPError as e:
            http_resp = e.response
            code = http_resp.status_code if http_resp is not None else 0
            # 读取响应体（含说明字段）用于诊断 `4xx` 具体原因
            body = ""
            try:
                body = (http_resp.text if http_resp is not None else "")[:500]
            except Exception:
                # P1-4 修复：响应体读取失败需带结构化上下文记录，禁止静默吞错
                logger.warning(
                    "Telegram 响应体读取失败: trace_id=%s source_type=telegram_channel target_chat_id=%s code=%s",
                    _log_trace_id(),
                    self._chat_id,
                    code,
                    exc_info=True,
                )
            # 提取具体错误描述透传（优先取 JSON 中的说明字段）
            try:
                desc = json.loads(body).get("description", body) if body else str(e)
            except Exception:
                # P1-4 修复：描述解析失败需记录，禁止静默吞错
                logger.warning(
                    "Telegram 错误描述解析失败: trace_id=%s source_type=telegram_channel "
                    "target_chat_id=%s code=%s body=%s",
                    _log_trace_id(),
                    self._chat_id,
                    code,
                    body[:100],
                    exc_info=True,
                )
                desc = body or str(e)
            self.last_error = f"HTTP {code}: {desc}"
            logger.warning("Telegram send failed: HTTP %s, body=%s", code, redact_secrets(body))
            # 404/401→配置错误（无效/已撤销），不应重试
            # 429/`5xx`→服务端临时故障，退避重试
            if code == 404:
                self._log_dedup(
                    "Telegram 404 — bot token 无效或已撤销，请检查配置中的 bot_token。"
                    " 在修复配置之前，Telegram 通知将静默跳过。"
                )
            elif code == 401:
                self._log_dedup("Telegram 401 Unauthorized — bot token 鉴权失败，请重新生成 token。")
            else:
                logger.warning("Telegram HTTP %s: %s", code, redact_secrets(str(e)))
            return False, code == 429 or code >= 500
        except (requests.RequestException, OSError) as e:
            # 网络类异常（连接重置/握手超时/域名解析失败，含网络库错误）属瞬时故障 → 退避重试
            self.last_error = t("notification.channel.telegram.send_exception").format(error=e)
            logger.warning("Telegram 通知异常: %s", redact_secrets(str(e)))
            return False, True
        except Exception as e:
            # 非网络类异常（如解析/编程错误）重试无意义
            self.last_error = t("notification.channel.telegram.send_exception").format(error=e)
            logger.warning("Telegram 通知异常: %s", redact_secrets(str(e)))
            return False, False

    def _log_dedup(self, msg: str) -> None:
        """去重日志（实现已提升到基座 `NotificationChannel._log_dedup`，此处保留方法名）。"""
        super()._log_dedup(msg)

    # ── 交互能力（阶段 B）──

    @property
    def capabilities(self) -> "ChannelCapabilities":
        """Telegram 是四家中唯一形态已就绪的渠道：可回调、可编辑，锚点为 message_id。"""
        from ..interaction import ChannelCapabilities

        return ChannelCapabilities(
            supports_callback=True, supports_edit=True, edit_anchor=ANCHOR_MESSAGE_ID
        )

    def edit_message(self, handle: "MessageHandle", message: NotificationMessage) -> bool:
        """按 `message_id` 更新已发出的消息（Telegram `editMessageText`）。

        与 `send()` 同口径：失败写 `last_error` 并返回 False；只做**一次**尝试
        （编辑是低频补偿动作，不引入与发送相同的重试放大）。
        """
        self.last_error = ""
        if handle.anchor != ANCHOR_MESSAGE_ID:
            self.last_error = t("notification.channel.edit_anchor_unsupported").format(
                anchor=handle.anchor
            )
            return False
        return self._call_api(
            "editMessageText",
            {
                "chat_id": self._chat_id,
                "message_id": handle.value,
                "text": self._renderer.render(message),
            },
        )

    def _call_api(self, method: str, payload: dict) -> bool:
        """调用 Bot API 的单个方法（编辑等低频动作），失败写 last_error 并返回 False。"""
        url = f"https://api.telegram.org/bot{self._token}/{method}"
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            resp = requests.post(
                url, data=body, headers={"Content-Type": "application/json"}, timeout=10
            )
            if resp.status_code != 200:
                self.last_error = f"Telegram {method} HTTP {resp.status_code}"
                logger.warning("Telegram %s HTTP %d", method, resp.status_code)
                return False
            data = json.loads(resp.content.decode("utf-8"))
        except Exception as e:
            api_error = redact_secrets(
                t("notification.channel.api_exception").format(method=method, error=e)
            )
            self.last_error = api_error
            # N-05：不得带 `exc_info=True`——traceback 里含原始异常文本（请求 URL 含 bot token）
            logger.warning("Telegram %s 调用异常 (%s): %s", method, type(e).__name__, api_error)
            return False
        if data.get("ok") is True:
            return True
        api_error = t("notification.channel.api_failed").format(
            method=method,
            detail=data.get("description") or t("notification.channel.api_unknown_error"),
        )
        self.last_error = api_error
        logger.warning("%s", api_error)
        return False

    @staticmethod
    def validate_config(config: dict) -> bool:
        return bool(config.get("bot_token") and config.get("chat_id"))

    # ── 渠道契约（第一版修订二：继承自渠道基类的通知渠道接口） ──

    @property
    def name(self) -> str:
        """渠道唯一标识。"""
        return "telegram"

    def test(self) -> bool:
        """发送一条测试消息验证渠道连通性。"""
        return self.send(
            NotificationMessage(
                title=t("notification.channel.test.title"),
                body=t("notification.channel.test.body"),
            )
        )

    def get_config_schema(self) -> dict[str, Any]:
        """渠道配置字段 schema（供前端动态渲染配置表单）——由 `channel_spec` 派生。"""
        from ..channel_spec import legacy_schema, spec_for

        return legacy_schema(spec_for(self.name), t)
