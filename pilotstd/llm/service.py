"""LLM 服务编排：配置门→缓存→双预算→Provider（有界重试）→硬校验→缓存/留痕。"""

# 约定：
# 一、enabled=false 永远先返回 disabled（不出站、不占预算）；enabled=true+provider=mock 也不联网。
# 二、缓存命中零出站/零预算；缓存只读/写通过硬校验的 payload，命中后仍复验。
# 三、每次实际出站（含重试）各预占 1 call + token、各写一行 llm_call_log；失败按预占保守计费。
# 四、任一结构化错误整条 invalid_output；不交付 payload、不写缓存、不把失败当无问题。
# 五、本层不写 P4 的 compliance_*、不改 legal_*/标准表；只写 llm_call_log/llm_cache/llm_daily_budget。

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import date
from typing import Any

from pilotstd.legal.repository import now_iso

from .audit import log_call_event
from .budget import BudgetReservation, reserve_budget, reserved_tokens_for, settle_budget
from .cache import build_cache_key, evict_cache, get_cached_payload, put_cached_payload, touch_cache_hit
from .models import (
    LlmCallOutcome,
    LlmConfigError,
    LlmDisabledError,
    LlmOutputFormatError,
    LlmProviderError,
    LlmRequest,
    LlmResponse,
    ValidationContext,
)
from .outcomes import config_outcome, disabled_outcome, refund_reservation
from .prompts import RenderedPrompt, render_prompt
from .provider import DisabledProvider, LlmProvider
from .registry import build_provider
from .structured import validate_structured_output

logger = logging.getLogger(__name__)


class LlmService:
    """P3 唯一调用入口；P4 传入 request + 权威 ValidationContext，本类不替 P4 落 finding。"""

    def __init__(
        self,
        db: Any,
        config: Any,
        *,
        provider: LlmProvider | None = None,
        today_provider: Any = lambda: date.today().isoformat(),
        now_provider: Any = now_iso,
        max_retries: int = 1,
        transport: Any | None = None,
    ) -> None:
        self._db = db
        self._cfg = config
        self._provider = provider
        self._transport = transport
        self._today = today_provider
        self._now = now_provider
        self._max_retries = max(0, int(max_retries))

    def complete(self, req: LlmRequest, context: ValidationContext | None = None) -> LlmCallOutcome:
        """执行一次逻辑调用；返回状态供 P4 映射，不抛 Provider/校验异常给调用方。"""
        provider = self._provider
        cfg = self._cfg
        # 默认关闭优先且绝对：即使注入了 provider，enabled=false 也绝不调用它。
        if not bool(cfg.get("llm.enabled", False)):
            return disabled_outcome(self._db, req, now=self._now())
        if provider is None:
            try:
                provider = build_provider(cfg, transport=self._transport)
                self._provider = provider
            # 配置不完整/未知 provider 显式 config_error；不自动回退 mock/云端。
            except LlmConfigError as exc:
                return config_outcome(self._db, req, cfg=cfg, now=self._now(), error_code=exc.error_code)
        # provider 不可用/被禁用时绝不能尝试出站，直接返回 disabled。
        if provider is None or provider.name == DisabledProvider.name or not provider.is_available():
            return disabled_outcome(self._db, req, now=self._now())
        if context is None:
            return config_outcome(
                self._db, req, cfg=cfg, now=self._now(), error_code="validation_context_missing", provider=provider
            )
        try:
            rendered = render_prompt(req)
        # 模板缺失/版本不符/变量缺失/错型都是配置问题；未出站、不占预算。
        # 模板配置错误必须显式 config_error，避免无模板也出站。
        except LlmConfigError as exc:
            return config_outcome(self._db, req, cfg=cfg, now=self._now(), error_code=exc.error_code, provider=provider)
        temperature, max_tokens = self._effective_limits(req)
        model_config = self._model_config(provider, temperature, max_tokens)
        cache_key = build_cache_key(req, prompt_hash=rendered.prompt_hash, model_config=model_config)
        cached = self._try_cache(req, context, rendered, provider, cache_key)
        # 缓存命中直接返回 cache_hit，避免命中后仍重复出站/消耗预算。
        if cached is not None:
            return cached
        return self._call_with_retries(req, context, rendered, provider, cache_key, max_tokens)

    def _effective_limits(self, req: LlmRequest) -> tuple[float, int]:
        """请求级覆盖优先，否则用配置值；实际生效值进缓存键与 Provider 请求。"""
        cfg = self._cfg
        temperature = cfg.get("llm.temperature", 0.0) if req.temperature is None else req.temperature
        max_tokens = cfg.get("llm.max_tokens", 4096) if req.max_tokens is None else req.max_tokens
        return float(temperature or 0.0), max(1, int(max_tokens or 4096))

    @staticmethod
    def _model_config(provider: LlmProvider, temperature: float, max_tokens: int) -> dict[str, Any]:
        """取实际 Provider 的公开模型配置（不含 key），用于 cache_key。"""
        return {
            "provider": str(provider.name),
            "base_url": str(getattr(provider, "base_url", "") or ""),
            "model": str(getattr(provider, "model", "") or ""),
            "temperature": temperature,
            "max_tokens": max_tokens,
        }

    def _try_cache(
        self,
        req: LlmRequest,
        context: ValidationContext,
        rendered: RenderedPrompt,
        provider: LlmProvider,
        cache_key: str,
    ) -> LlmCallOutcome | None:
        """命中并复验通过的缓存直接返回 cache_hit；损坏项驱逐后当未命中。"""
        cached_payload = get_cached_payload(self._db, cache_key)
        # 无缓存项是常规未命中，继续走预算+Provider。
        if cached_payload is None:
            return None
        validation = validate_structured_output(req, cached_payload, context)
        # 损坏/不兼容缓存不能当合法输出；驱逐后按未命中继续。
        if not validation.ok:
            evict_cache(self._db, cache_key)
            return None
        stamp = self._now()
        touch_cache_hit(self._db, cache_key, now=stamp)
        model = str(getattr(provider, "model", "") or "")
        response = LlmResponse(
            provider=provider.name,
            model=model,
            payload=cached_payload,
            prompt_hash=rendered.prompt_hash,
            input_tokens=0,
            output_tokens=0,
            latency_ms=0,
            cached=True,
            cache_key=cache_key,
            usage_source="cache",
        )
        log_call_event(
            self._db,
            req,
            attempt=1,
            provider=provider.name,
            model=model,
            prompt_hash=rendered.prompt_hash,
            cache_key=cache_key,
            cached=True,
            input_tokens=0,
            output_tokens=0,
            usage_source="cache",
            latency_ms=0,
            status="cache_hit",
            error_code="",
            now=stamp,
        )
        return LlmCallOutcome(status="cache_hit", payload=cached_payload, response=response, cached=True)

    def _call_with_retries(
        self,
        req: LlmRequest,
        context: ValidationContext,
        rendered: RenderedPrompt,
        provider: LlmProvider,
        cache_key: str,
        max_tokens: int,
    ) -> LlmCallOutcome:
        """按 attempt 循环：每次出站独立预占/结算/留痕；默认最多 1 次重试。"""
        cfg = self._cfg
        max_calls = int(cfg.get("llm.max_calls_per_day", 200) or 0)
        max_tokens_day = int(cfg.get("llm.max_tokens_per_day", 2000000) or 0)
        reserved = reserved_tokens_for(list(rendered.messages), max_tokens)
        max_attempts = 1 + self._max_retries
        for attempt in range(1, max_attempts + 1):
            now = self._now()
            reservation, budget_error = reserve_budget(
                self._db,
                day=self._today(),
                max_calls_per_day=max_calls,
                max_tokens_per_day=max_tokens_day,
                reserved_tokens=reserved,
                now=now,
            )
            # 预算不足立即显式停止：不出站、不调用 Provider、不落缓存。
            if reservation is None:
                log_call_event(
                    self._db,
                    req,
                    attempt=attempt,
                    provider=provider.name,
                    model=str(getattr(provider, "model", "") or ""),
                    prompt_hash=rendered.prompt_hash,
                    cache_key=cache_key,
                    cached=False,
                    input_tokens=0,
                    output_tokens=0,
                    usage_source="none",
                    latency_ms=0,
                    status="budget_exceeded",
                    error_code=budget_error,
                    now=now,
                )
                return LlmCallOutcome(status="budget_exceeded", error_code=budget_error)
            outcome = self._attempt_once(
                req, context, rendered, provider, cache_key, reservation, attempt, max_attempts, now
            )
            # 有明确结果/不可重试即返回，避免越过重试上限继续出站。
            if outcome is not None:
                return outcome
        return LlmCallOutcome(status="provider_error", error_code="provider_error")

    def _attempt_once(
        self,
        req: LlmRequest,
        context: ValidationContext,
        rendered: RenderedPrompt,
        provider: LlmProvider,
        cache_key: str,
        reservation: BudgetReservation,
        attempt: int,
        max_attempts: int,
        now: str,
    ) -> LlmCallOutcome | None:
        """一次实际出站；None 表示可重试且未到上限，由外层继续下一 attempt。"""
        provider_model = str(getattr(provider, "model", "") or "")
        try:
            response = provider.complete(req)
        # Provider 明确错误：按预占保守计费并留痕；仅 retryable 且还有 attempt 才返回 None。
        except LlmProviderError as exc:
            self._charge_failed_attempt(
                reservation, attempt, req, provider, provider_model, rendered, cache_key, exc.error_code, now
            )
            if exc.retryable and attempt < max_attempts:
                return None
            return LlmCallOutcome(status="provider_error", error_code=exc.error_code)
        # Provider 已返回但输出不是合法 JSON/缺少 choices：归 invalid_output；不自动重试，避免当成功。
        except LlmOutputFormatError as exc:
            settle_budget(self._db, reservation, actual_tokens=reservation.reserved_tokens, now=now)
            log_call_event(
                self._db,
                req,
                attempt=attempt,
                provider=provider.name,
                model=provider_model,
                prompt_hash=rendered.prompt_hash,
                cache_key=cache_key,
                cached=False,
                input_tokens=reservation.reserved_tokens,
                output_tokens=0,
                usage_source="reserved",
                latency_ms=0,
                status="invalid_output",
                error_code=exc.error_code,
                now=now,
            )
            return LlmCallOutcome(status="invalid_output", error_code=exc.error_code)
        # 被注入 DisabledProvider 等显式禁用：退回预占并返回 disabled。
        except LlmDisabledError:
            refund_reservation(self._db, reservation, now=now)
            log_call_event(
                self._db,
                req,
                attempt=attempt,
                provider=provider.name,
                model=provider_model,
                prompt_hash=rendered.prompt_hash,
                cache_key=cache_key,
                cached=False,
                input_tokens=0,
                output_tokens=0,
                usage_source="none",
                latency_ms=0,
                status="disabled",
                error_code="llm_disabled",
                now=now,
            )
            return LlmCallOutcome(status="disabled", error_code="llm_disabled")
        return self._handle_response(req, context, rendered, response, cache_key, reservation, attempt, now)

    def _handle_response(
        self,
        req: LlmRequest,
        context: ValidationContext,
        rendered: RenderedPrompt,
        response: LlmResponse,
        cache_key: str,
        reservation: BudgetReservation,
        attempt: int,
        now: str,
    ) -> LlmCallOutcome:
        """结算实际 token 并硬校验；合法才缓存/交付，非法整条丢弃。"""
        actual = max(0, int(response.input_tokens or 0)) + max(0, int(response.output_tokens or 0))
        actual = max(actual, reservation.reserved_tokens) if response.usage_source == "reserved" else actual
        settle_budget(self._db, reservation, actual_tokens=actual, now=now)
        validation = validate_structured_output(req, response.payload, context)
        # 结构化校验任一失败：整条丢弃、不缓存，避免交付部分 findings 或非法输出。
        if not validation.ok:
            error_code = validation.first_error or "invalid_output"
            log_call_event(
                self._db,
                req,
                attempt=attempt,
                provider=response.provider,
                model=response.model,
                prompt_hash=rendered.prompt_hash,
                cache_key=cache_key,
                cached=False,
                input_tokens=max(0, int(response.input_tokens or 0)),
                output_tokens=max(0, int(response.output_tokens or 0)),
                usage_source=response.usage_source,
                latency_ms=response.latency_ms,
                status="invalid_output",
                error_code=error_code,
                now=now,
            )
            return LlmCallOutcome(
                status="invalid_output",
                error_code=error_code,
                validation_errors=validation.issues,
                response=replace(response, cache_key=cache_key),
            )
        put_cached_payload(
            self._db,
            cache_key,
            response.payload,
            prompt_key=req.prompt_key,
            prompt_version=req.prompt_version,
            basis_snapshot_hash=req.basis_snapshot_hash,
            provider=response.provider,
            model=response.model,
            now=now,
        )
        log_call_event(
            self._db,
            req,
            attempt=attempt,
            provider=response.provider,
            model=response.model,
            prompt_hash=rendered.prompt_hash,
            cache_key=cache_key,
            cached=False,
            input_tokens=max(0, int(response.input_tokens or 0)),
            output_tokens=max(0, int(response.output_tokens or 0)),
            usage_source=response.usage_source,
            latency_ms=response.latency_ms,
            status="ok",
            error_code="",
            now=now,
        )
        return LlmCallOutcome(status="ok", payload=response.payload, response=replace(response, cache_key=cache_key))

    def _charge_failed_attempt(
        self,
        reservation: BudgetReservation,
        attempt: int,
        req: LlmRequest,
        provider: LlmProvider,
        provider_model: str,
        rendered: RenderedPrompt,
        cache_key: str,
        error_code: str,
        now: str,
    ) -> None:
        """Provider 错误无 usage：按预占保守计费并写 provider_error 行。"""
        settle_budget(self._db, reservation, actual_tokens=reservation.reserved_tokens, now=now)
        log_call_event(
            self._db,
            req,
            attempt=attempt,
            provider=provider.name,
            model=provider_model,
            prompt_hash=rendered.prompt_hash,
            cache_key=cache_key,
            cached=False,
            input_tokens=reservation.reserved_tokens,
            output_tokens=0,
            usage_source="reserved",
            latency_ms=0,
            status="provider_error",
            error_code=error_code,
            now=now,
        )
