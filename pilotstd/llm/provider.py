"""LLM Provider 协议与默认关闭的 DisabledProvider。"""

# 约定：Provider 只负责单次出站/返回；重试、预算、缓存、硬校验与留痕都在 service 层统一处理。

from __future__ import annotations

from typing import Protocol

from .models import LlmDisabledError, LlmRequest, LlmResponse


class LlmProvider(Protocol):
    """可插拔 LLM Provider 最小协议；实现不得在 import/初始化时发起网络。"""

    name: str

    def is_available(self) -> bool:
        """配置/凭据是否足以完成一次调用；不得网络探活。"""
        ...

    def complete(self, req: LlmRequest) -> LlmResponse:
        """执行一次出站并返回响应；错误用 LlmError 子类显式抛。"""
        ...


class DisabledProvider:
    """默认关闭/显式禁用：is_available=False，complete 显式报错且绝不联网。"""

    name = "disabled"

    def is_available(self) -> bool:
        """关闭态永远不可用；不因配置了 base_url/model 而变化。"""
        return False

    def complete(self, req: LlmRequest) -> LlmResponse:
        """显式抛 LlmDisabledError，不静默返回、不自动回退 mock/云端。"""
        raise LlmDisabledError()
