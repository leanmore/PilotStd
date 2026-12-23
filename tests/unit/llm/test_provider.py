"""P3 Provider 契约：Mock 零网络、OpenAI 兼容 base_url 切换、错误映射与配置门。"""

from __future__ import annotations

import json

import httpx
import pytest

from pilotstd.llm.mock import MockProvider
from pilotstd.llm.models import (
    LlmConfigError,
    LlmOutputFormatError,
    LlmProviderError,
)
from pilotstd.llm.openai_compatible import OpenAICompatibleProvider, chat_completions_url, normalize_base_url
from pilotstd.llm.provider import DisabledProvider
from pilotstd.llm.registry import build_provider
from tests.unit.llm.helpers import sample_payload, sample_request


def test_mock_provider_zero_network_and_payload() -> None:
    provider = MockProvider(payload=sample_payload(), input_tokens=3, output_tokens=4, model="mock-v1")
    response = provider.complete(sample_request())
    assert response.provider == "mock" and response.model == "mock-v1"
    assert response.payload == sample_payload()
    assert response.input_tokens == 3 and response.output_tokens == 4
    assert response.prompt_hash and not response.cached
    assert provider.is_available() is True


def test_base_url_normalization_and_chat_completions_url() -> None:
    assert normalize_base_url("https://api.example.com/v1/") == "https://api.example.com/v1"
    assert chat_completions_url("https://api.example.com/v1") == "https://api.example.com/v1/chat/completions"
    assert chat_completions_url("http://127.0.0.1:11434/v1/chat/completions") == (
        "http://127.0.0.1:11434/v1/chat/completions"
    )
    for bad in ("", "ftp://example.com/v1", "https://user:pass@example.com/v1", "https://api.example.com/v1?key=x"):
        with pytest.raises(LlmConfigError):
            normalize_base_url(bad)


def test_openai_compatible_request_and_parse_with_mocktransport() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(
            200,
            json={
                "model": "served-model",
                "choices": [{"message": {"content": json.dumps(sample_payload(), ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 7},
            },
        )

    provider = OpenAICompatibleProvider(
        base_url="https://llm-a.example.com/v1",
        model="model-a",
        api_key="fake-secret-key-xyz",
        temperature=0.1,
        max_tokens=321,
        transport=httpx.MockTransport(handler),
    )
    response = provider.complete(sample_request())
    assert response.provider == "openai_compatible" and response.model == "served-model"
    assert response.payload == sample_payload()
    assert (response.input_tokens, response.output_tokens, response.usage_source) == (11, 7, "provider")
    request = captured[0]
    assert str(request.url) == "https://llm-a.example.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer fake-secret-key-xyz"
    body = json.loads(request.content)
    assert body["model"] == "model-a" and body["temperature"] == 0.1 and body["max_tokens"] == 321
    assert body["response_format"] == {"type": "json_object"} and body["stream"] is False
    assert body["messages"][0]["role"] == "system" and body["messages"][1]["role"] == "user"
    assert "fake-secret-key-xyz" not in repr(provider)
    assert "fake-secret-key-xyz" not in str(request.headers["authorization"]).replace("fake-secret-key-xyz", "")


def test_base_url_switch_without_code_change() -> None:
    seen: list[str] = []

    def make_provider(base_url: str) -> OpenAICompatibleProvider:
        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(str(request.url))
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": json.dumps({"verdict": "no_issue", "findings": []})}}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                },
            )

        return OpenAICompatibleProvider(base_url=base_url, model="same-model", transport=httpx.MockTransport(handler))

    # 同一个类/同一行调用代码：只换配置里的 base_url。
    p_local = make_provider("http://127.0.0.1:11434/v1")
    p_cloud = make_provider("https://api.openai.com/v1")
    assert p_local.complete(sample_request()).payload["verdict"] == "no_issue"
    assert p_cloud.complete(sample_request()).payload["verdict"] == "no_issue"
    assert seen == [
        "http://127.0.0.1:11434/v1/chat/completions",
        "https://api.openai.com/v1/chat/completions",
    ]


@pytest.mark.parametrize(
    ("status", "code", "retryable"),
    [(429, "http_429", True), (500, "http_500", True), (401, "http_401", False), (400, "http_400", False)],
)
def test_openai_http_error_mapping_never_leaks_secret_or_body(status: int, code: str, retryable: bool) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="provider-secret-body fake-secret-key")

    provider = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1",
        model="m",
        api_key="fake-secret-key",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(LlmProviderError) as excinfo:
        provider.complete(sample_request())
    err = excinfo.value
    assert err.error_code == code and err.retryable is retryable
    assert "provider-secret-body" not in str(err) and "fake-secret-key" not in str(err)


def test_openai_invalid_json_and_timeout_classes() -> None:
    def bad_json(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "not-json"}}]})

    provider = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1", model="m", transport=httpx.MockTransport(bad_json)
    )
    with pytest.raises(LlmOutputFormatError) as excinfo:
        provider.complete(sample_request())
    assert excinfo.value.error_code == "invalid_json"

    def timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout")

    provider2 = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1", model="m", transport=httpx.MockTransport(timeout)
    )
    with pytest.raises(LlmProviderError) as excinfo2:
        provider2.complete(sample_request())
    assert excinfo2.value.error_code == "timeout" and excinfo2.value.retryable is True


def test_openai_missing_usage_falls_back_to_estimated_and_fenced_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        content = "```json\n" + json.dumps({"verdict": "no_issue", "findings": []}) + "\n```"
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    provider = OpenAICompatibleProvider(
        base_url="https://api.example.com/v1", model="m", transport=httpx.MockTransport(handler)
    )
    response = provider.complete(sample_request())
    assert response.payload == {"verdict": "no_issue", "findings": []}
    assert response.usage_source == "estimated" and response.input_tokens > 0 and response.output_tokens > 0


def test_build_provider_defaults_and_no_auto_fallback(monkeypatch) -> None:
    monkeypatch.delenv("PILOTSTD_LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert isinstance(build_provider({"llm.enabled": False, "llm.provider": "mock"}), DisabledProvider)
    # 即使 provider=openai_compatible + base_url/model 配齐，enabled=false 仍必须 disabled 且零出站。
    disabled = build_provider(
        {
            "llm.enabled": False,
            "llm.provider": "openai_compatible",
            "llm.base_url": "https://api.example.com/v1",
            "llm.model": "m",
        }
    )
    assert isinstance(disabled, DisabledProvider)
    assert isinstance(build_provider({"llm.enabled": True, "llm.provider": "mock"}), MockProvider)
    with pytest.raises(LlmConfigError):
        build_provider({"llm.enabled": True, "llm.provider": "openai_compatible", "llm.model": "m"})
    with pytest.raises(LlmConfigError):
        build_provider({"llm.enabled": True, "llm.provider": "unknown"})
