"""LLM Provider 构造：按 llm.enabled/provider/base_url 选择实现；不自动联网、不回退。"""

# 约定：
# 一、enabled=false 一律 DisabledProvider，即使 provider/base_url 配了也不出站。
# 二、enabled=true+provider=mock 返回 MockProvider（零出站），供离线/验收。
# 三、openai_compatible 只在 base_url/model 配置齐全时构造；缺配置显式 config_error。
# 四、api_key 只经 secrets SSOT resolve_secret 取值；不写日志、不进缓存键/异常。

from __future__ import annotations

from typing import Any

from pilotstd.core.config.secrets import resolve_secret

from .mock import MockProvider
from .models import LlmConfigError
from .openai_compatible import OpenAICompatibleProvider
from .provider import DisabledProvider, LlmProvider


def build_provider(
    config: Any,
    *,
    transport: Any | None = None,
    mock_payload: dict[str, Any] | None = None,
) -> LlmProvider:
    """按配置构造 Provider；此函数不发起任何请求、不打印密钥。"""
    # 默认关闭优先于任何 provider 配置，保证 disabled 时不存在出站路径。
    if not bool(config.get("llm.enabled", False)):
        return DisabledProvider()
    provider = str(config.get("llm.provider", "mock") or "mock").strip().lower()
    # mock 是显式选择的零网络实现；即使 enabled=true 也不产生 HTTP。
    if provider in ("", "mock"):
        return MockProvider(payload=mock_payload)
    if provider == "openai_compatible":
        base_url = str(config.get("llm.base_url", "") or "").strip()
        model = str(config.get("llm.model", "") or "").strip()
        # base_url/model 缺失时不能自动填官方默认值或偷偷联网，必须显式配置。
        if not base_url or not model:
            raise LlmConfigError("llm_config_incomplete")
        return OpenAICompatibleProvider(
            base_url=base_url,
            model=model,
            api_key=resolve_secret(config, "llm.api_key"),
            temperature=float(config.get("llm.temperature", 0.0) or 0.0),
            max_tokens=int(config.get("llm.max_tokens", 4096) or 4096),
            transport=transport,
        )
    # 未知 provider 不得静默回退 mock/云端，显式报告配置错误。
    raise LlmConfigError("llm_provider_unknown")
