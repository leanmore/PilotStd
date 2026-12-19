# 模块：项目/核心/网络错误分类
"""网络错误分类（Core 纯函数，B0.6 网络底座）。

把「异常对象 / HTTP 状态码 / 站点错误文案」三种来源归一为稳定的机器码 `reason`，
供查询引擎、下载链与桌面端 UI 共同使用（**唯一口径**，不再各自 if/else 猜原因）：

| reason | 含义 | 可重试 | 下载链 `failures` 口径 |
|---|---|---|---|
| `timeout` | 连接/读取超时（含 408/504） | 是 | `network` |
| `connection` | DNS/TLS/连接被重置/代理失败 | 是 | `network` |
| `blocked` | 请求被站点拦截（403/验证码/风控） | 是 | `auth` |
| `permission` | 登录/会话/鉴权失效（401/缺少 Cookie） | 是 | `auth` |
| `not_found` | 内容不存在（404/410/未收录） | 否 | `not_found` |
| `server` | 站点服务端错误（5xx） | 是 | `network` |
| `unknown` | 无法判定（未知异常） | 是 | `other` |

**与 `pilotstd/download/failure_queue.py` 的关系**：下载链已有一套稳定的
`reason_code`（`no_adapter/requires_hcno/adopted/network/auth/not_found/other`）落库并驱动
跨进程重试，*不能* 再开第二套落库口径。本模块只做**更细的网络原因分类**，并通过
`download_reason()` 单向映射回既有口径；`is_retryable()` 与 `failures.is_retryable()`
对同一原因保持同判（`tests/unit/core/test_network_errors.py` 表驱动断言）。

边界：本模块只做**纯分类**，不发请求、不读配置、不落库、不依赖 Qt / docker。
"""

from __future__ import annotations

from typing import Any

from ..i18n import t

# 稳定机器码（落 task 记录 / UI 状态 / 日志都用它，不翻译）
REASON_TIMEOUT = "timeout"
REASON_CONNECTION = "connection"
REASON_OUTBOUND_BLOCKED = "outbound_blocked"
REASON_BLOCKED = "blocked"
REASON_PERMISSION = "permission"
REASON_NOT_FOUND = "not_found"
REASON_SERVER = "server"
REASON_UNKNOWN = "unknown"

# 顺序即 UI/统计展示顺序（也是人工排查常见优先级）
ALL_REASONS: tuple[str, ...] = (
    REASON_TIMEOUT,
    REASON_CONNECTION,
    REASON_OUTBOUND_BLOCKED,
    REASON_BLOCKED,
    REASON_PERMISSION,
    REASON_NOT_FOUND,
    REASON_SERVER,
    REASON_UNKNOWN,
)

# 可重试 = 瞬时/可恢复故障；`not_found` 是业务终态，重试只会浪费预算。
# 与 `download/failures.py` 的 `RETRYABLE_REASONS` 对齐（见模块 docstring 映射表）。
RETRYABLE_REASONS: frozenset[str] = frozenset(
    {
        REASON_TIMEOUT,
        REASON_CONNECTION,
        REASON_BLOCKED,
        REASON_PERMISSION,
        REASON_SERVER,
        REASON_UNKNOWN,
    }
)

# reason → 下载链既有 reason_code（单向映射，禁止反向依赖 download 包）
_DOWNLOAD_REASON_MAP: dict[str, str] = {
    REASON_TIMEOUT: "network",
    REASON_CONNECTION: "network",
    REASON_OUTBOUND_BLOCKED: "outbound_blocked",
    REASON_SERVER: "network",
    REASON_BLOCKED: "auth",
    REASON_PERMISSION: "auth",
    REASON_NOT_FOUND: "not_found",
    REASON_UNKNOWN: "other",
}

# 文案键命名约定：`network.reason.<reason>`（三语词典由 i18n 门禁校验键对齐）
_LABEL_PREFIX = "network.reason."

# 文案关键词规则：顺序有意义（先判"可恢复的传输层"，再判业务拦截/终态）。
# 关键词来自源站/requests 真实错误文案，属"分类依据"而非 UI 文案 → i18n-allow。
_TEXT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        REASON_OUTBOUND_BLOCKED,
        (
            "[winerror 10013]",
            "winerror 10013",
            "wsaeacces",
        ),
    ),
    (
        REASON_TIMEOUT,
        (
            "timeout",
            "timed out",
            "read timed out",
            "408",
            "504",
            "超时",  # i18n-allow: 源站/requests 错误文案关键词（分类依据）
        ),
    ),
    (
        REASON_BLOCKED,
        (
            "403",
            "429",
            "forbidden",
            "blocked",
            "captcha",
            "waf",
            "rate limit",
            "too many requests",
            "验证码",  # i18n-allow: 源站错误文案关键词（分类依据）
            "拦截",  # i18n-allow: 源站错误文案关键词（分类依据）
            "风控",  # i18n-allow: 源站错误文案关键词（分类依据）
        ),
    ),
    (
        REASON_PERMISSION,
        (
            "401",
            "unauthorized",
            "login required",
            "not logged in",
            "cookie",
            "session expired",
            "登录",  # i18n-allow: 源站错误文案关键词（分类依据）
            "鉴权",  # i18n-allow: 源站错误文案关键词（分类依据）
            "认证",  # i18n-allow: 源站错误文案关键词（分类依据）
            "会话",  # i18n-allow: 源站错误文案关键词（分类依据）
        ),
    ),
    (
        REASON_NOT_FOUND,
        (
            "404",
            "410",
            "not found",
            "no such",
            "不存在",  # i18n-allow: 源站错误文案关键词（分类依据）
            "未找到",  # i18n-allow: 源站错误文案关键词（分类依据）
            "未收录",  # i18n-allow: 源站错误文案关键词（分类依据）
            "暂无全文",  # i18n-allow: 源站错误文案关键词（分类依据）
        ),
    ),
    (
        REASON_SERVER,
        (
            "500",
            "501",
            "502",
            "503",
            "505",
            "internal server error",
            "bad gateway",
            "service unavailable",
            "服务器错误",  # i18n-allow: 源站错误文案关键词（分类依据）
            "服务不可用",  # i18n-allow: 源站错误文案关键词（分类依据）
        ),
    ),
    (
        REASON_CONNECTION,
        (
            "connection",
            "connect",
            "dns",
            "name resolution",
            "refused",
            "reset by peer",
            "unreachable",
            "ssl",
            "tls",
            "proxy",
            "网络",  # i18n-allow: 源站错误文案关键词（分类依据）
            "代理",  # i18n-allow: 源站错误文案关键词（分类依据）
        ),
    ),
)

# 异常类名关键词 → reason（不 import requests：异常对象可能来自替身/第三方）
_EXCEPTION_CLASS_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (REASON_TIMEOUT, ("timeout", "timedout")),
    (REASON_BLOCKED, ("toomanyredirects", "proxyauth")),
    (REASON_CONNECTION, ("connection", "connectionerror", "sslerror", "proxyerror", "dns", "socket")),
)

_STATUS_RULES: dict[int, str] = {
    401: REASON_PERMISSION,
    403: REASON_BLOCKED,
    407: REASON_PERMISSION,
    408: REASON_TIMEOUT,
    410: REASON_NOT_FOUND,
    429: REASON_BLOCKED,
    504: REASON_TIMEOUT,
}


# ── 分类入口 ────────────────────────────────────────────────


def classify_text(text: str) -> str:
    """按错误文案判定 reason；无法判定返回空串（调用方决定是否回退 `unknown`）。"""
    lowered = (text or "").strip().lower()
    if not lowered:
        return ""
    for reason, keywords in _TEXT_RULES:
        if any(keyword in lowered for keyword in keywords):
            return reason
    return ""


def classify_status(status: Any) -> str:
    """按 HTTP 状态码判定 reason；非整数/未知码返回空串。"""
    try:
        code = int(status)
    except (TypeError, ValueError):
        code = 0
    if not code:
        return ""
    if code in _STATUS_RULES:
        return _STATUS_RULES[code]
    if 500 <= code <= 599:
        return REASON_SERVER
    if code == 404:
        return REASON_NOT_FOUND
    return ""


def classify_exception(exc: Any) -> str:
    """按异常对象判定 reason（类名优先，再回退 str(exc) 文案分类）。"""
    for klass in type(exc).__mro__:
        name = klass.__name__.lower()
        for reason, keywords in _EXCEPTION_CLASS_RULES:
            if any(keyword in name for keyword in keywords):
                return reason
    return classify_text(str(exc))


def classify(status: Any = None, exc: Any = None, text: str = "") -> str:
    """统一分类入口：状态码 → 异常 → 文案；全无依据时返回 `unknown`。

    优先级按"证据确定性"排序：HTTP 状态码是确定性事实，异常类型次之，文案最弱。
    """
    reason = classify_status(status)
    if reason:
        return reason
    if exc is not None:
        reason = classify_exception(exc)
        if reason:
            return reason
    reason = classify_text(text)
    return reason or REASON_UNKNOWN


def is_retryable(reason: str) -> bool:
    """reason 是否可重试（与下载链 `failures.is_retryable` 同判，见模块 docstring）。"""
    return reason in RETRYABLE_REASONS


def download_reason(reason: str) -> str:
    """把细粒度网络 reason 映射回下载链既有 `reason_code`（落库/重试队列共用口径）。"""
    return _DOWNLOAD_REASON_MAP.get(reason, "other")


def reason_text(reason: str) -> str:
    """reason → 可读三语文案（未知值回退 `unknown` 文案，不回显裸机器码）。"""
    key_reason = reason if reason in ALL_REASONS else REASON_UNKNOWN
    return t(_LABEL_PREFIX + key_reason)
