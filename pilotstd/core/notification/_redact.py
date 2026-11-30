"""通知文本的**凭据脱敏**与失败明细的**展示侧脱敏**。

两套口径，按出口选用：

1. `redact_secrets()`（N-05，2026-12-01，安全）：**只掩码凭据本体**，保留协议/主机名/路径/
   HTTP 状态码等排障信息，不截断。用于**所有落库与日志出口**——`notification_log.error_msg`、
   通知正文、渠道 `last_error`、应用日志。
   生产证据：`notification_log.error_msg` 出现
   `https://api.telegram.org/bot<token>/sendMessage`、webhook URL 含 `key=/corpsecret=...`。
2. `redact_message()`（P3，展示侧）：在 1 的基础上再收敛绝对路径/邮箱/手机号，并截断到 120 字。
   仅用于**对外透出**（`GET .../failed-items` 等）。

**口径（重要）**：`failed_items` 仍保存原始报文（同权限 DB 内排障需要）；
`error_msg` 与正文则**落库前即脱敏**——凭据不需要、也不应该为了排障留在库里。

**设计取舍**：
· **纯函数**（无 IO、无状态）⇒ 可单测、可在任意出口复用；
· **删减而非替换为提示语**：掩码后保持可读即可，不添加"此处有敏感信息"这类元信息。
"""

from __future__ import annotations

import re

# URL：保留 scheme://host/path，查询串与 URL 片段一律折叠为 `?…`
_URL_WITH_QUERY = re.compile(r"(https?://[^\s?#]+)[?#][^\s]*", re.IGNORECASE)
# Windows 绝对路径：`C:\a\b\file.ext` ⇒ 只留末段
_WIN_PATH = re.compile(r"[A-Za-z]:\\[^\s]*")
# POSIX 绝对路径：`/a/b/file.ext` ⇒ 只留末段（避免误伤 URL：URL 已在上面折叠且路径已被保留）
_POSIX_PATH = re.compile(r"(?<![\w:/])/(?:[^\s/]+/)+[^\s/]*")
# 令牌样长串：≥24 位的字母数字下划线连字符，或 ≥32 位十六进制
_LONG_TOKEN = re.compile(r"[A-Za-z0-9_\-]{24,}")
_HEX_TOKEN = re.compile(r"\b[0-9a-fA-F]{32,}\b")
# 邮箱：保留首字符与域名
_EMAIL = re.compile(r"([A-Za-z0-9._%+\-])[A-Za-z0-9._%+\-]*@([A-Za-z0-9.\-]+)")
# 中国大陆手机号
_PHONE = re.compile(r"\b1[3-9]\d{9}\b")

MASK = "***"

# ── 凭据类敏感串（N-05）─────────────────────────────────────────────────────
# 判据：只命中"凭据本体"，协议/主机/路径/错误码/业务描述一律保留——排障价值不能丢。
# Telegram bot token：`/bot<id>:<token>`（token 是 35 位左右的字母数字下划线连字符）
_BOT_PATH = re.compile(r"/bot(\d+):([A-Za-z0-9_-]+)")
# 不带 `/bot` 前缀的裸 token（异常文本可能只截到 `bot123:AA...` 片段）
_BOT_BARE = re.compile(r"\bbot(\d{4,}):([A-Za-z0-9_-]{20,})", re.IGNORECASE)
# URL 查询串里的凭据参数（企微 `key=`、钉钉 `access_token=`、签名 `sign=` 等）
_QUERY_SECRET = re.compile(
    r"([?&](?:key|access_token|corpsecret|secret|token|sign|signature|password|passwd|"
    r"ticket|nonce|webhook|auth)=)([^&\s\"'#]+)",
    re.IGNORECASE,
)
# 头/KV 形式的凭据：`corpsecret=...`、`token: ...`。
# 负向前瞻 `(?!https?://)`：URL 本身不是凭据本体（其密钥由 `_QUERY_SECRET`/`_HOOK_PATH`
# 处理），否则 `token: https://host/path` 会把主机名一起吞掉、损害可读性。
_KV_SECRET = re.compile(
    r"(\b(?:corpsecret|access_token|bot_token|webhook_url|api_key|apikey|"
    r"password|passwd|secret|token)\b\s*[:=]\s*)(?!https?://)"
    r"(\"[^\"]*\"|'[^']*'|[^\s,;&]+)",
    re.IGNORECASE,
)
# Authorization 头（含 Bearer 前缀，整体掩码但保留头名可读）
_AUTH_HEADER = re.compile(
    r"(\bauthorization\b\s*[:=]\s*)(?:bearer\s+)?[^\s,;&\"']+", re.IGNORECASE
)
# Bearer 令牌（Authorization 头之外的裸出现也要挡）
_BEARER = re.compile(r"\b(Bearer)\s+[A-Za-z0-9._\-]{8,}", re.IGNORECASE)
# URL 内嵌 basic auth：`https://user:pass@host`
_URL_USERINFO = re.compile(r"(https?://)[^/\s@]+@", re.IGNORECASE)
# 飞书/企微 webhook 路径里的 hook 密钥段：`/hook/<uuid>`
_HOOK_PATH = re.compile(r"(/(?:hook|webhook)/)[A-Za-z0-9_\-]{8,}", re.IGNORECASE)


def redact_secrets(text: object, limit: int = 0) -> str:
    """**凭据脱敏**（N-05）：掩码 bot token / webhook 密钥 / corpsecret / access_token /
    Authorization / URL 内嵌凭据；保留主机名、路径、HTTP 状态码等可排障信息。

    · `limit > 0` 时才截断（默认 0 = 不截断：错误文本本身就是排障材料，长度由列宽/日志承载）；
    · 永不抛（非字符串输入返回空串），可在任意写库/日志出口直接调用；
    · 未知新渠道只要把凭据放在 URL 查询串或 `key=value` 里，即被 `_QUERY_SECRET`/`_KV_SECRET` 覆盖。
    """
    if not isinstance(text, str):
        return ""
    value = text
    if not value:
        return ""
    # 顺序即语义：先挡"凭据本体"（bot token/URL 内嵌），再挡参数/头形式
    value = _BOT_PATH.sub("/bot***", value)
    value = _BOT_BARE.sub(r"bot\1:***", value)
    value = _URL_USERINFO.sub(r"\1***:***@", value)
    value = _HOOK_PATH.sub(r"\1***", value)
    value = _QUERY_SECRET.sub(r"\1***", value)
    value = _AUTH_HEADER.sub(r"\1***", value)
    value = _BEARER.sub(r"\1 ***", value)
    value = _KV_SECRET.sub(r"\1***", value)
    if limit > 0 and len(value) > limit:
        value = value[:limit].rstrip() + "…"
    return value


def redact_message(text: object, limit: int = 120) -> str:
    """把任意输入收敛为**可安全透出**的短文本（永不抛）。

    处理顺序（顺序即语义）：凭据脱敏 → URL 查询串 → 绝对路径 → 长令牌 → 邮箱/手机号 → 截断。
    """
    if not isinstance(text, str):
        return ""
    value = text.strip()
    if not value:
        return ""

    # N-05：先把凭据本体挡掉，再做展示侧收敛（URL 查询串整体折叠会漏掉无查询串的 bot path）
    value = redact_secrets(value)
    value = _URL_WITH_QUERY.sub(r"\1?…", value)

    def _win(match: re.Match[str]) -> str:
        tail = match.group(0).replace("\\", "/").rsplit("/", 1)[-1]
        return f"…/{tail}" if tail else "…"

    def _posix(match: re.Match[str]) -> str:
        tail = match.group(0).rstrip("/").rsplit("/", 1)[-1]
        return f"…/{tail}" if tail else "…"

    value = _WIN_PATH.sub(_win, value)
    value = _POSIX_PATH.sub(_posix, value)
    value = _HEX_TOKEN.sub(MASK, value)
    value = _LONG_TOKEN.sub(MASK, value)
    value = _EMAIL.sub(r"\1***@\2", value)
    value = _PHONE.sub("1**********", value)

    if limit > 0 and len(value) > limit:
        value = value[:limit].rstrip() + "…"
    return value
