"""OpenAI 兼容 HTTP Provider：base_url 可切换，单次出站；不记录/回显密钥与响应正文。"""

# 约定：
# 一、只在 complete() 内创建/使用 httpx 客户端；import/构造/is_available 均不联网。
# 二、base_url 仅接受 http(s) 且无 userinfo/query/fragment；endpoint 为 .../chat/completions。
# 三、HTTP 非 200 归 provider_error（仅 408/429/5xx 可重试）；200 但非 JSON/缺 choices 归 invalid_output。
# 四、异常只带短码；不包含 api_key、Authorization、响应 body 或带签名 URL。

from __future__ import annotations

import json
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from .models import (
    LlmConfigError,
    LlmOutputFormatError,
    LlmProviderError,
    LlmRequest,
    LlmResponse,
)
from .prompts import render_prompt
from .tokens import estimate_tokens

_RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})


def normalize_base_url(base_url: str) -> str:
    """校验并规范化 base_url：http(s)、无 userinfo/query/fragment、去尾斜杠。"""
    raw = str(base_url or "").strip()
    # 空地址无法确定 endpoint，明确报错避免偷偷用官方默认地址。
    if not raw:
        raise LlmConfigError("llm_base_url_missing")
    parsed = urlparse(raw)
    # 只接受 http(s) 主机；本地 Ollama/兼容网关与云端同实现。
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LlmConfigError("llm_base_url_invalid")
    # URL 中不放凭据/查询串，防止密钥进入日志或缓存键；密钥只走 Authorization。
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LlmConfigError("llm_base_url_invalid")
    path = parsed.path.rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def chat_completions_url(base_url: str) -> str:
    """由 base_url 派生 /chat/completions URL；已带该后缀时不重复拼接。"""
    normalized = normalize_base_url(base_url)
    if normalized.endswith("/chat/completions"):
        return normalized
    return normalized + "/chat/completions"


def _parse_content(content: str) -> dict[str, Any]:
    """解析模型 content 为 JSON 对象；失败/非对象归 invalid_output，不泄露原文。"""
    text = str(content or "").strip()
    # 兼容受约束的 ```json 代码块，但仍只接受完整 JSON 对象。
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        payload = json.loads(text)
    # 模型输出不是 JSON：归 invalid_output，不能把异常原文回传/落日志。
    except ValueError:
        raise LlmOutputFormatError("invalid_json") from None
    # 顶层必须是对象；数组/标量不符合 response_schema，避免当合法对象放行。
    if not isinstance(payload, dict):
        raise LlmOutputFormatError("invalid_json")
    return payload


def _usage(data: dict[str, Any], messages: list[dict[str, str]], content: str) -> tuple[int, int, str]:
    """优取 Provider usage；缺失时按字符保守估算并标 estimated，不冒充真实 usage。"""
    raw = data.get("usage") if isinstance(data.get("usage"), dict) else {}
    prompt_tokens = raw.get("prompt_tokens") if isinstance(raw, dict) else None
    completion_tokens = raw.get("completion_tokens") if isinstance(raw, dict) else None
    prompt_int = prompt_tokens if isinstance(prompt_tokens, int) and not isinstance(prompt_tokens, bool) else None
    completion_int = (
        completion_tokens if isinstance(completion_tokens, int) and not isinstance(completion_tokens, bool) else None
    )
    has_prompt = prompt_int is not None and prompt_int >= 0
    has_completion = completion_int is not None and completion_int >= 0
    # 只有两项 usage 都合法才标 provider；任缺一项就整体按估算并标 estimated。
    if has_prompt and has_completion:
        return int(prompt_int or 0), int(completion_int or 0), "provider"
    prompt_text = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    return estimate_tokens(prompt_text), estimate_tokens(content), "estimated"


class OpenAICompatibleProvider:
    """OpenAI 兼容 Chat Completions Provider；base_url 可切本地/云端，代码不变。"""

    name = "openai_compatible"

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        temperature: float = 0.0,
        max_tokens: int = 4096,
        timeout_seconds: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = normalize_base_url(base_url)
        self.model = str(model or "").strip()
        # 缺 model 时无法构造合法请求，显式配置错误而非自动选模型。
        if not self.model:
            raise LlmConfigError("llm_model_missing")
        self._url = chat_completions_url(self.base_url)
        self._api_key = str(api_key or "")
        self._temperature = float(temperature)
        self._max_tokens = max(1, int(max_tokens))
        self._timeout_seconds = max(1.0, float(timeout_seconds))
        self._transport = transport

    def __repr__(self) -> str:
        """调试 repr 不暴露密钥；只显示规范化 base_url/model。"""
        return f"OpenAICompatibleProvider(base_url={self.base_url!r}, model={self.model!r}, api_key='***')"

    def is_available(self) -> bool:
        """构造时已校验 base_url/model；这里只读本地属性，不探活。"""
        return bool(self.base_url and self.model)

    def complete(self, req: LlmRequest) -> LlmResponse:
        """单次 HTTP POST；不在此重试（由 service 统一预算/日志地重试）。"""
        rendered = render_prompt(req)
        temperature = self._temperature if req.temperature is None else float(req.temperature)
        max_tokens = self._max_tokens if req.max_tokens is None else max(1, int(req.max_tokens))
        body = {
            "model": self.model,
            "messages": [dict(m) for m in rendered.messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        # 本地 Ollama 等可不配 key；只有显式密钥才发 Authorization，且绝不落日志。
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        start = time.monotonic()
        try:
            with httpx.Client(
                timeout=self._timeout_seconds,
                transport=self._transport,
                follow_redirects=False,
            ) as client:
                response = client.post(self._url, json=body, headers=headers)
        # 超时/网络错误按瞬态映射，service 可在预算内重试；异常不携带密钥/请求体。
        except httpx.TimeoutException:
            raise LlmProviderError("timeout", retryable=True) from None
        except httpx.HTTPError:
            raise LlmProviderError("network_error", retryable=True) from None
        latency_ms = int((time.monotonic() - start) * 1000)
        # 非 200 不读取/不回传响应正文；仅保留状态码短码与是否可重试。
        if response.status_code != 200:
            raise LlmProviderError(f"http_{response.status_code}", retryable=response.status_code in _RETRYABLE_STATUS)
        try:
            data = response.json()
        # 200 但不是合法 JSON 响应体：按模型输出/协议格式失败，归 invalid_output。
        except ValueError:
            raise LlmOutputFormatError("invalid_json") from None
        # 响应体必须是对象；非对象协议结构不合法，同样不能当成功。
        if not isinstance(data, dict):
            raise LlmOutputFormatError("invalid_json")
        choices = data.get("choices")
        # 没有 choices 无法拿到模型内容，不能静默当空输出成功。
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise LlmOutputFormatError("empty_content")
        message = choices[0].get("message")
        content = message.get("content") if isinstance(message, dict) else None
        # 空 content 等同模型未返回合法 JSON，归 invalid_output，避免当成功。
        if not isinstance(content, str) or not content.strip():
            raise LlmOutputFormatError("empty_content")
        payload = _parse_content(content)
        input_tokens, output_tokens, usage_source = _usage(data, [dict(m) for m in rendered.messages], content)
        response_model = data.get("model") if isinstance(data.get("model"), str) else self.model
        return LlmResponse(
            provider=self.name,
            model=str(response_model or self.model),
            payload=payload,
            prompt_hash=rendered.prompt_hash,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cached=False,
            usage_source=usage_source,
        )
