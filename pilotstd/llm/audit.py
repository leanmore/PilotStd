"""LLM 调用留痕：llm_call_log 只写 token/耗时/状态/错误码/哈希，不写原文与密钥。"""

# 约定：
# 一、只接受标量元数据，不接受 payload/messages/variables/api_key/响应正文参数。
# 二、prompt/basis/cache 只存哈希或短标识；error_code 只存短码，不存外部响应 body。
# 三、写入失败显式 warning（不静默）；调用方依据返回值/异常按业务决定是否告警。
# 四、每次 Service 调用尝试（含 disabled/budget_exceeded/cache_hit/invalid_output）一行。

from __future__ import annotations

import logging
from typing import Any

from .models import LlmRequest

logger = logging.getLogger(__name__)

LOG_STATUSES = frozenset(
    {"ok", "cache_hit", "invalid_output", "provider_error", "budget_exceeded", "disabled", "config_error"}
)


def write_llm_call_log(
    db: Any,
    *,
    review_id: int | None,
    review_item_id: int | None,
    attempt: int,
    provider: str,
    model: str,
    prompt_key: str,
    prompt_version: str,
    prompt_hash: str,
    basis_snapshot_hash: str,
    cache_key: str,
    cached: bool,
    input_tokens: int,
    output_tokens: int,
    usage_source: str,
    latency_ms: int,
    status: str,
    error_code: str,
    created_at: str,
) -> int:
    """写一条 llm_call_log；字段均为短标量，绝不接收原文/响应体/密钥。"""
    # 状态限定在已知枚举内，防止把任意原文误当状态写进日志。
    safe_status = str(status) if str(status) in LOG_STATUSES else "provider_error"
    try:
        cursor = db.execute(
            "INSERT INTO llm_call_log (review_id, review_item_id, attempt, provider, model, "
            "prompt_key, prompt_version, prompt_hash, basis_snapshot_hash, cache_key, cached, "
            "input_tokens, output_tokens, usage_source, latency_ms, status, error_code, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                review_id,
                review_item_id,
                max(1, int(attempt)),
                str(provider or ""),
                str(model or ""),
                str(prompt_key or ""),
                str(prompt_version or ""),
                str(prompt_hash or ""),
                str(basis_snapshot_hash or ""),
                str(cache_key or ""),
                1 if cached else 0,
                max(0, int(input_tokens or 0)),
                max(0, int(output_tokens or 0)),
                str(usage_source or ""),
                max(0, int(latency_ms or 0)),
                safe_status,
                str(error_code or "")[:128],
                str(created_at or ""),
            ),
        )
        return int(getattr(cursor, "lastrowid", 0) or 0)
    # 日志是审计旁路：写失败必须可观测，但不能回滚已完成的模型调用/预算结算。
    except Exception as exc:  # noqa: BLE001 — 审计写失败不阻断业务，显式告警
        logger.warning("llm_call_log write failed: %s", type(exc).__name__)
        return 0


def log_call_event(
    db: Any,
    req: LlmRequest,
    *,
    attempt: int,
    provider: str,
    model: str,
    prompt_hash: str,
    cache_key: str,
    cached: bool,
    input_tokens: int,
    output_tokens: int,
    usage_source: str,
    latency_ms: int,
    status: str,
    error_code: str,
    now: str,
) -> int:
    """Service 专用留痕入口：从 LlmRequest 取关联/哈希字段，只转发短标量到日志。"""
    return write_llm_call_log(
        db,
        review_id=req.review_id,
        review_item_id=req.review_item_id,
        attempt=attempt,
        provider=provider,
        model=model,
        prompt_key=req.prompt_key,
        prompt_version=req.prompt_version,
        prompt_hash=prompt_hash,
        basis_snapshot_hash=req.basis_snapshot_hash,
        cache_key=cache_key,
        cached=cached,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        usage_source=usage_source,
        latency_ms=latency_ms,
        status=status,
        error_code=error_code,
        created_at=now,
    )
