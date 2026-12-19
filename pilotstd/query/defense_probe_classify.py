"""站点巡检的内容分类与计数（从巡检主模块拆出，控制单文件规模）。

本模块只做纯文本/JSON 判定，不发网络请求；主模块 `defense_probe` 负责调度与探测。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

CLASS_OK = "ok"
CLASS_HTTP_ERROR = "http_error"
CLASS_BLOCKED_403 = "blocked_403"
CLASS_BLOCKED_429 = "blocked_429"
CLASS_CAPTCHA = "captcha"
CLASS_TIMEOUT = "timeout"
CLASS_NETWORK = "network"
CLASS_SERVER_ERROR = "server_error"
CLASS_NO_RESULT = "no_result"
CLASS_COUNT_DROP = "count_drop"
CLASS_PARSE_ERROR = "parse_error"
CLASS_SKIPPED = "skipped"

# 反爬 / 验证码页特征词：命中即判 `captcha`（页面可能仍是 200，必须看正文）
CAPTCHA_MARKERS: tuple[str, ...] = (
    "验证码",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "人机验证",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "安全验证",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "滑动验证",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "访问过于频繁",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "请求过于频繁",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "访问受限",  # i18n-allow: 反爬页固定特征词（检测数据，非用户文案）
    "captcha",
    "verify you are human",
    "are you a robot",
    "cf-challenge",
    "challenge-platform",
    "attention required",
)

# 标准号形态（用于 HTML 正文的"能解析出多少条"估算；JSON 端点优先走结构化计数）
_STD_NUMBER_RE = re.compile(
    r"(?:GB|JB|DB|NB|JJG|ISO|ASME|HG|SH|SY|QB|CJ|JT|TB|DL|SL|CECS|TSG)"
    r"(?:/[A-Z])?\s*\d{1,5}(?:\.\d{1,3})?(?:[-—]\d{4})?",
    re.IGNORECASE,
)
# 正文扫描上限：反爬/错误页可能很大，限制同一条请求的内存与 CPU 开销
_MAX_SCAN_CHARS = 300_000

# 探测请求的默认浏览器 UA（与查询适配器保持一致，避免"裸 UA 被拦"的假信号）
_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/135.0.0.0 Safari/537.36"
)

@dataclass(frozen=True)
class SiteRow:
    """单个站点一次探测的结果行（报告的最小单元）。"""

    site: str
    phase: str  # reachability=全站可达性 / query=抽样深度探测 / skipped=dry-run
    ok: bool
    latency_ms: int
    http_status: int | None
    error_class: str
    count: int | None = None
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        """转成 JSON 可序列化字典（报告文件与告警载荷共用）。"""
        return {
            "site": self.site,
            "phase": self.phase,
            "ok": self.ok,
            "latency_ms": self.latency_ms,
            "http_status": self.http_status,
            "count": self.count,
            "error_class": self.error_class,
            "detail": self.detail,
        }


# ── 响应分类（纯函数，单测直接覆盖）──────────────────────────


def detect_captcha(text: str) -> str:
    """扫描正文中的反爬/验证码特征词；命中返回命中的特征词，否则返回空串。"""
    if not text:
        return ""
    sample = text[:_MAX_SCAN_CHARS].lower()
    for marker in CAPTCHA_MARKERS:
        if marker.lower() in sample:
            return marker
    return ""


def classify_status(status_code: int) -> str:
    """按 HTTP 状态码归类：先判封禁/限流，再判服务端/客户端错误。"""
    if status_code == 403:
        return CLASS_BLOCKED_403
    if status_code == 429:
        return CLASS_BLOCKED_429
    if 500 <= status_code:
        return CLASS_SERVER_ERROR
    if 400 <= status_code:
        return CLASS_HTTP_ERROR
    return CLASS_OK


def classify_response(status_code: int, text: str) -> tuple[str, str]:
    """把一次响应归类为 `(error_class, detail)`；正文验证码页优先于 200 成功。"""
    error_class = classify_status(status_code)
    if error_class != CLASS_OK:
        return error_class, f"http {status_code}"
    marker = detect_captcha(text)
    if marker:
        return CLASS_CAPTCHA, f"captcha marker: {marker}"
    return CLASS_OK, ""


def _count_json_items(payload: Any, depth: int = 0) -> int | None:
    """从 JSON 载荷里估算结果条数：列表取长度，字典取 total/count 或首个列表子项。"""
    # 探测只从浅层包装找结果列表/计数，depth 从 0 起超过 3 就返回 None，不再往下找；上层把 None 当解析不可用归
    # parse_error，而不是 0 条。
    # 代价是深层嵌套的有效计数不会被采纳，会被归为解析错误；为何取 3 层待作者确认。
    if depth > 3:
        return None
    if isinstance(payload, list):
        return len(payload)
    if isinstance(payload, dict):
        for key in ("total", "count", "totalCount", "recordCount", "totalElements"):
            value = payload.get(key)
            if isinstance(value, int) and value >= 0:
                return value
        for value in payload.values():
            if isinstance(value, list | dict):
                found = _count_json_items(value, depth + 1)
                if found is not None:
                    return found
    return None


def count_results(text: str) -> int | None:
    """估算一次响应里"可解析的结果条数"；取不到时返回 None（不臆造 0 条）。"""
    if not text:
        return None
    sample = text[:_MAX_SCAN_CHARS]
    stripped = sample.strip()
    if stripped.startswith(("{", "[")):
        try:
            return _count_json_items(json.loads(stripped))
        except (ValueError, TypeError) as exc:
            # 半截 JSON 不是"空结果"，而是解析失败信号，交由调用方归入 parse_error
            logger.info("defense_probe: json body parse failed (%s)", exc)
            return None
    numbers = _STD_NUMBER_RE.findall(sample)
    return len(numbers) if numbers else 0


# ── 网络探测（唯一网络出口；测试通过猴补丁替换网络库调用实现零网络）────────

