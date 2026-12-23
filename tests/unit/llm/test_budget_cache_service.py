"""P3 预算/缓存/Service 测试：原子预占、双预算、缓存键、非法丢弃、重试、留痕脱敏。"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import httpx

from pilotstd.llm.budget import reserve_budget
from pilotstd.llm.cache import build_cache_key, normalized_model_config
from pilotstd.llm.mock import MockProvider
from pilotstd.llm.models import (
    LlmProviderError,
    LlmResponse,
)
from pilotstd.llm.prompts import render_prompt
from pilotstd.llm.service import LlmService
from tests.unit.llm.helpers import (
    NOW,
    TODAY,
    clone_payload,
    fresh_db,
    sample_context,
    sample_payload,
    sample_request,
)


def _config(**overrides):
    data = {
        "llm.enabled": True,
        "llm.provider": "mock",
        "llm.base_url": "",
        "llm.model": "",
        "llm.api_key": "",
        "llm.temperature": 0,
        "llm.max_tokens": 32,
        "llm.max_calls_per_day": 10,
        "llm.max_tokens_per_day": 1000000,
    }
    data.update(overrides)
    return data


def _service(db, provider=None, cfg=None, **kwargs):
    return LlmService(
        db,
        cfg if cfg is not None else _config(),
        provider=provider,
        today_provider=lambda: TODAY,
        now_provider=lambda: NOW,
        **kwargs,
    )


class _CountingMock(MockProvider):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.calls = 0

    def complete(self, req):
        self.calls += 1
        return super().complete(req)


class _FailingProvider:
    name = "mock"
    model = "failing"

    def __init__(self, *, retryable: bool = True) -> None:
        self.calls = 0
        self.retryable = retryable

    def is_available(self) -> bool:
        return True

    def complete(self, req):
        self.calls += 1
        raise LlmProviderError("timeout" if self.retryable else "http_401", retryable=self.retryable)


class _FlakyProvider:
    name = "mock"
    model = "flaky"

    def __init__(self) -> None:
        self.calls = 0

    def is_available(self) -> bool:
        return True

    def complete(self, req):
        self.calls += 1
        if self.calls == 1:
            raise LlmProviderError("timeout", retryable=True)
        return LlmResponse(
            provider="mock",
            model="flaky",
            payload=sample_payload(),
            prompt_hash=render_prompt(req).prompt_hash,
            input_tokens=3,
            output_tokens=4,
            latency_ms=5,
        )


class _NoHttpClient:
    """若被构造即失败：用于证明 disabled/mock 路径不创建 HTTP 客户端。"""

    def __init__(self, *args, **kwargs):
        raise AssertionError("httpx.Client must not be constructed in disabled/mock path")


def test_disabled_and_mock_never_outbound_and_disabled_logs(tmp_path, monkeypatch) -> None:
    db = fresh_db(tmp_path)
    try:
        # disabled：即使注入 Provider，也绝不调用其 complete。
        provider = _CountingMock(payload=sample_payload())
        svc = _service(db, provider, cfg=_config(**{"llm.enabled": False}))
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "disabled" and outcome.error_code == "llm_disabled"
        assert provider.calls == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_daily_budget")["n"] == 0
        row = db.fetchone("SELECT * FROM llm_call_log")
        assert row["status"] == "disabled" and row["input_tokens"] == 0
        # enabled=true + provider=mock：无 HTTP 客户端；仍零出站。
        monkeypatch.setattr("httpx.Client", _NoHttpClient)
        mock = _CountingMock(payload=sample_payload())
        svc2 = _service(db, mock, cfg=_config())
        outcome2 = svc2.complete(sample_request(policy_clause_id="policy-1"), sample_context())
        assert outcome2.status == "ok" and mock.calls == 1
    finally:
        db.close()


def test_config_error_no_outbound(tmp_path, monkeypatch) -> None:
    db = fresh_db(tmp_path)
    try:
        monkeypatch.setattr("httpx.Client", _NoHttpClient)
        cfg = _config(**{"llm.provider": "openai_compatible", "llm.base_url": "", "llm.model": ""})
        svc = _service(db, None, cfg=cfg)
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "config_error" and outcome.error_code == "llm_config_incomplete"
        assert db.fetchone("SELECT status FROM llm_call_log")["status"] == "config_error"
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_daily_budget")["n"] == 0
    finally:
        db.close()


def test_success_logs_only_scalars_and_cache_contains_validated_payload(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        provider = _CountingMock(payload=sample_payload(), input_tokens=3, output_tokens=4)
        svc = _service(db, provider)
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "ok" and outcome.payload == sample_payload()
        log = db.fetchone("SELECT * FROM llm_call_log")
        assert log["status"] == "ok" and log["attempt"] == 1
        assert log["review_id"] == 7 and log["review_item_id"] == 11
        assert log["input_tokens"] == 3 and log["output_tokens"] == 4
        assert log["prompt_key"] == "review_basis" and log["prompt_version"] == "v1"
        assert log["prompt_hash"] and log["basis_snapshot_hash"] == "basis-snapshot-hash-1"
        assert log["cache_key"] and log["provider"] == "mock" and log["model"] == "mock"
        log_text = json.dumps(dict(log), ensure_ascii=False)
        # llm_call_log 不记原文/payload/变量/密钥（本地缓存 payload 可含引文，是另一张表）。
        assert "公司应当" not in log_text and "禁止违法行为" not in log_text
        assert "fake-secret" not in log_text and "basis-snapshots" not in log_text
        cache = db.fetchone("SELECT * FROM llm_cache")
        assert cache["cache_key"] == log["cache_key"]
        assert json.loads(cache["payload_json"]) == sample_payload()
        assert db.fetchone("SELECT calls_used,tokens_used FROM llm_daily_budget")["calls_used"] == 1
        assert db.fetchone("SELECT calls_used,tokens_used FROM llm_daily_budget")["tokens_used"] == 7
    finally:
        db.close()


def test_cache_hit_no_outbound_no_budget_and_logs_cache_hit(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        provider = _CountingMock(payload=sample_payload(), input_tokens=3, output_tokens=4)
        svc = _service(db, provider)
        first = svc.complete(sample_request(), sample_context())
        second = svc.complete(sample_request(), sample_context())
        assert first.status == "ok" and second.status == "cache_hit" and second.cached
        assert second.payload == sample_payload() and provider.calls == 1
        rows = db.fetchall("SELECT status,cached,input_tokens,output_tokens,usage_source FROM llm_call_log ORDER BY id")
        assert [(r["status"], r["cached"]) for r in rows] == [("ok", 0), ("cache_hit", 1)]
        assert rows[1]["input_tokens"] == 0 and rows[1]["output_tokens"] == 0
        assert db.fetchone("SELECT calls_used,tokens_used FROM llm_daily_budget")["calls_used"] == 1
        cache = db.fetchone("SELECT hit_count FROM llm_cache")
        assert cache["hit_count"] == 1
    finally:
        db.close()


def test_invalid_output_discarded_not_cached_and_retried_as_new_call(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        bad = clone_payload()
        bad["findings"][0].pop("quote_legal")
        provider = _CountingMock(payload=bad, input_tokens=10, output_tokens=5)
        svc = _service(db, provider)
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "invalid_output" and outcome.payload is None
        assert outcome.error_code and "missing_required_field" in [i.code for i in outcome.validation_errors]
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
        log = db.fetchone("SELECT status,error_code FROM llm_call_log")
        assert log["status"] == "invalid_output" and log["error_code"]
        # 第二次同请求未命中缓存，重新出站；仍 invalid 且不落缓存/不交付部分 finding。
        second = svc.complete(sample_request(), sample_context())
        assert second.status == "invalid_output" and provider.calls == 2
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
    finally:
        db.close()


def test_budget_call_cap_and_zero_caps_stop_explicitly(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        provider = _CountingMock(payload=sample_payload())
        svc = _service(db, provider, cfg=_config(**{"llm.max_calls_per_day": 1}))
        first = svc.complete(sample_request(), sample_context())
        assert first.status == "ok" and provider.calls == 1
        # 换请求（避免缓存命中）触发预算门；不得出站。
        second = svc.complete(sample_request(basis_snapshot_hash="other-hash"), sample_context())
        assert second.status == "budget_exceeded" and second.error_code == "llm_daily_call_budget_exceeded"
        assert provider.calls == 1
        assert db.fetchone("SELECT calls_used FROM llm_daily_budget")["calls_used"] == 1
        log = db.fetchone("SELECT status,error_code FROM llm_call_log ORDER BY id DESC LIMIT 1")
        assert log["status"] == "budget_exceeded" and log["error_code"] == "llm_daily_call_budget_exceeded"
        # max_calls=0 视为禁用：首次即停止。
        db2 = fresh_db(tmp_path / "zero")
        try:
            p2 = _CountingMock(payload=sample_payload())
            zero = _service(db2, p2, cfg=_config(**{"llm.max_calls_per_day": 0})).complete(
                sample_request(), sample_context()
            )
            assert zero.status == "budget_exceeded" and p2.calls == 0
        finally:
            db2.close()
    finally:
        db.close()


def test_token_budget_precheck_stops_before_provider(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        provider = _CountingMock(payload=sample_payload())
        svc = _service(db, provider, cfg=_config(**{"llm.max_tokens_per_day": 10}))
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "budget_exceeded" and outcome.error_code == "llm_daily_token_budget_exceeded"
        assert provider.calls == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_daily_budget")["n"] == 0
    finally:
        db.close()


def test_retry_each_attempt_reserves_and_logs_and_exhaustion_stops(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        flaky = _FlakyProvider()
        svc = _service(db, flaky, cfg=_config(**{"llm.max_calls_per_day": 2}))
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "ok" and flaky.calls == 2
        rows = db.fetchall("SELECT attempt,status FROM llm_call_log ORDER BY id")
        assert [(r["attempt"], r["status"]) for r in rows] == [(1, "provider_error"), (2, "ok")]
        assert db.fetchone("SELECT calls_used FROM llm_daily_budget")["calls_used"] == 2
        # 预算只够 1 次：第一次可重试错误后，第二次预占失败即停，不超卖。
        db2 = fresh_db(tmp_path / "limited")
        try:
            flaky2 = _FlakyProvider()
            svc2 = _service(db2, flaky2, cfg=_config(**{"llm.max_calls_per_day": 1}))
            limited = svc2.complete(sample_request(), sample_context())
            assert limited.status == "budget_exceeded"
            assert flaky2.calls == 1
            rows2 = db2.fetchall("SELECT attempt,status FROM llm_call_log ORDER BY id")
            assert [(r["attempt"], r["status"]) for r in rows2] == [
                (1, "provider_error"),
                (2, "budget_exceeded"),
            ]
            assert db2.fetchone("SELECT calls_used FROM llm_daily_budget")["calls_used"] == 1
        finally:
            db2.close()
    finally:
        db.close()


def test_non_retryable_provider_error_has_one_attempt(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:
        failing = _FailingProvider(retryable=False)
        outcome = _service(db, failing).complete(sample_request(), sample_context())
        assert outcome.status == "provider_error" and outcome.error_code == "http_401"
        assert failing.calls == 1 and db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_call_log")["n"] == 1
    finally:
        db.close()


def test_budget_reservation_atomic_no_oversell(tmp_path) -> None:
    db = fresh_db(tmp_path)
    try:

        def worker(_i):
            return reserve_budget(
                db,
                day=TODAY,
                max_calls_per_day=1,
                max_tokens_per_day=1000000,
                reserved_tokens=10,
                now=NOW,
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(worker, range(4)))
        ok = [r for r in results if r[0] is not None]
        failed = [r for r in results if r[0] is None]
        assert len(ok) == 1 and len(failed) == 3
        assert all(r[1] == "llm_daily_call_budget_exceeded" for r in failed)
        assert db.fetchone("SELECT calls_used FROM llm_daily_budget")["calls_used"] == 1
    finally:
        db.close()


def test_cache_key_dimensions_and_api_key_excluded() -> None:
    req = sample_request()
    rendered = render_prompt(req)
    base_cfg = {
        "provider": "openai_compatible",
        "base_url": "https://api.example.com/v1",
        "model": "m",
        "temperature": 0.0,
        "max_tokens": 32,
    }
    base = build_cache_key(req, prompt_hash=rendered.prompt_hash, model_config=base_cfg)
    assert base == build_cache_key(
        req, prompt_hash=rendered.prompt_hash, model_config={**base_cfg, "api_key": "secret"}
    )
    assert normalized_model_config({**base_cfg, "api_key": "secret", "extra": "x"}) == normalized_model_config(base_cfg)
    variants = [
        ("prompt_version", replace(req, prompt_version="v2"), rendered.prompt_hash, base_cfg),
        ("prompt_hash", req, "different-prompt-hash", base_cfg),
        ("basis_hash", sample_request(basis_snapshot_hash="different-basis"), rendered.prompt_hash, base_cfg),
        ("provider", req, rendered.prompt_hash, {**base_cfg, "provider": "mock"}),
        ("base_url", req, rendered.prompt_hash, {**base_cfg, "base_url": "https://api.other.com/v1"}),
        ("model", req, rendered.prompt_hash, {**base_cfg, "model": "m2"}),
        ("temperature", req, rendered.prompt_hash, {**base_cfg, "temperature": 0.5}),
        ("max_tokens", req, rendered.prompt_hash, {**base_cfg, "max_tokens": 64}),
        ("schema", sample_request(response_schema="review_finding_v2"), rendered.prompt_hash, base_cfg),
        (
            "input_hash",
            sample_request(variables={"policy_clause": "不同条款", "basis_snapshots": "x"}),
            rendered.prompt_hash,
            base_cfg,
        ),
    ]
    for name, r, ph, config in variants:
        key = build_cache_key(r, prompt_hash=ph, model_config=config)
        assert key != base, name
    assert build_cache_key(req, prompt_hash=rendered.prompt_hash, model_config=base_cfg) == base


def test_service_openai_invalid_json_is_invalid_output_and_not_cached(tmp_path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "not-json-secret-body"}}]})

    db = fresh_db(tmp_path)
    try:
        cfg = _config(
            **{
                "llm.provider": "openai_compatible",
                "llm.base_url": "https://api.example.com/v1",
                "llm.model": "m",
            }
        )
        svc = LlmService(
            db,
            cfg,
            transport=httpx.MockTransport(handler),
            today_provider=lambda: TODAY,
            now_provider=lambda: NOW,
        )
        outcome = svc.complete(sample_request(), sample_context())
        assert outcome.status == "invalid_output" and outcome.error_code == "invalid_json"
        assert db.fetchone("SELECT COUNT(*) AS n FROM llm_cache")["n"] == 0
        log = db.fetchone("SELECT status,error_code FROM llm_call_log")
        assert log["status"] == "invalid_output" and log["error_code"] == "invalid_json"
        log_text = json.dumps(dict(db.fetchone("SELECT * FROM llm_call_log")), ensure_ascii=False)
        assert "not-json-secret-body" not in log_text
        assert db.fetchone("SELECT calls_used FROM llm_daily_budget")["calls_used"] == 1
    finally:
        db.close()
