"""Service 结果构造辅助：disabled/config_error/预占退回，统一不泄露原文/密钥。"""

# 约定：这里的辅助只写 llm_call_log/llm_daily_budget 的元数据，不接触模型 payload。
# 关闭/配置错误路径 token 恒为 0，不改变预算；refund 只退回未实际出站的预占。
# 所有错误文本由调用方传短码；本模块不拼接响应正文/密钥。

from __future__ import annotations

from typing import Any

from .audit import log_call_event
from .budget import BudgetReservation
from .models import LlmCallOutcome, LlmRequest
from .provider import LlmProvider


def disabled_outcome(db: Any, req: LlmRequest, *, now: str) -> LlmCallOutcome:
    """关闭态统一出口：只写 disabled 日志（0 token/0 耗时），绝不联网/占预算。"""
    # provider 固定写 disabled，避免把用户配置的云端名称写进关闭状态造成误解。
    log_call_event(
        db,
        req,
        attempt=1,
        provider="disabled",
        model="",
        prompt_hash="",
        cache_key="",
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


def config_outcome(
    db: Any,
    req: LlmRequest,
    *,
    cfg: Any,
    now: str,
    error_code: str,
    provider: LlmProvider | None = None,
) -> LlmCallOutcome:
    """配置/模板/上下文错误：显式 config_error，不出站/不占预算/不写缓存。"""
    provider_name = provider.name if provider is not None else str(cfg.get("llm.provider", "") or "")
    model = str(getattr(provider, "model", "") or cfg.get("llm.model", "") or "")
    log_call_event(
        db,
        req,
        attempt=1,
        provider=provider_name,
        model=model,
        prompt_hash="",
        cache_key="",
        cached=False,
        input_tokens=0,
        output_tokens=0,
        usage_source="none",
        latency_ms=0,
        status="config_error",
        error_code=error_code,
        now=now,
    )
    return LlmCallOutcome(status="config_error", error_code=error_code)


def refund_reservation(db: Any, reservation: BudgetReservation, *, now: str) -> None:
    """显式 disabled 未实际出站：退回本次预占（call -1/token -reserved）。"""
    db.execute(
        "UPDATE llm_daily_budget SET calls_used=MAX(0,calls_used-1), "
        "tokens_used=MAX(0,tokens_used-?), updated_at=? WHERE day=? AND scope=?",
        (reservation.reserved_tokens, now, reservation.day, reservation.scope),
    )
