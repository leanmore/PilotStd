"""零网络 MockProvider：离线单测/验收专用，不依赖任何外部服务。"""

# 约定：不创建 httpx 客户端、不导入网络栈；payload 与 token 数由测试注入，便于预算/硬校验测试。

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from .models import LlmRequest, LlmResponse
from .prompts import render_prompt


class MockProvider:
    """离线 Provider：默认返回合法空 findings；测试可注入 payload 或 callable。"""

    name = "mock"

    def __init__(
        self,
        payload: dict[str, Any] | Callable[[LlmRequest], dict[str, Any]] | None = None,
        *,
        model: str = "mock",
        input_tokens: int = 10,
        output_tokens: int = 5,
        latency_ms: int = 0,
    ) -> None:
        self._payload = {"verdict": "no_issue", "findings": []} if payload is None else payload
        self.model = model
        self._input_tokens = max(0, int(input_tokens))
        self._output_tokens = max(0, int(output_tokens))
        self._latency_ms = max(0, int(latency_ms))

    def is_available(self) -> bool:
        """Mock 永远可用；实际调用仍由 service 的 enabled 开关门控。"""
        return True

    def complete(self, req: LlmRequest) -> LlmResponse:
        """返回注入的 payload；不发起任何网络请求。"""
        rendered = render_prompt(req)
        raw = self._payload(req) if callable(self._payload) else self._payload
        payload: Any = copy.deepcopy(raw) if isinstance(raw, dict) else raw
        return LlmResponse(
            provider=self.name,
            model=self.model,
            # 故意允许注入非法 payload 交给 structured 拒绝；不在 Mock 层伪造成功。
            payload=payload,
            prompt_hash=rendered.prompt_hash,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            latency_ms=self._latency_ms,
            cached=False,
            usage_source="provider",
        )
