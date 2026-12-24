"""LLM 日调用数 + 日 token 双预算：事务原子预占、响应后结算、超限显式停止。"""

# 约定：
# 一、每次实际出站（含 Service 重试）先预占 1 call + 上界 token；事务 BEGIN IMMEDIATE 检查并更新。
# 二、预算不足时不调用 Provider、不自动改用 mock/云端；返回明确 error_code。
# 三、Provider usage 为准；缺失时保守估算/按预占计费，不伪装真实 usage。
# 四、cap<=0 视为禁用；日切按本地日期 YYYY-MM-DD，与 legal_daily_budget 同口径。

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from .tokens import estimate_tokens

BUDGET_SCOPE = "all"


@dataclass(frozen=True, slots=True)
class BudgetReservation:
    """一次成功预占的凭据；settle 时用其 reserved_tokens 结算差额。"""

    day: str
    scope: str
    reserved_tokens: int


def reserved_tokens_for(messages: list[dict[str, str]], max_tokens: int) -> int:
    """上界预占：prompt 文本估算 + 本次最大输出；不是精确 tokenizer。"""
    prompt_text = json.dumps(messages, ensure_ascii=False, sort_keys=True)
    return estimate_tokens(prompt_text) + max(1, int(max_tokens))


def reserve_budget(
    db: Any,
    *,
    day: str,
    max_calls_per_day: int,
    max_tokens_per_day: int,
    reserved_tokens: int,
    now: str,
    scope: str = BUDGET_SCOPE,
) -> tuple[BudgetReservation | None, str]:
    """原子预占 1 call + reserved_tokens；成功返回凭据，失败返回错误短码。"""
    calls_cap = int(max_calls_per_day)
    tokens_cap = int(max_tokens_per_day)
    reserve_tokens = max(1, int(reserved_tokens))
    conn = db.connect()
    try:
        # 同一连接内先拿写锁，保证“检查剩余额度 + 预占”没有并发超卖窗口。
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT calls_used,tokens_used FROM llm_daily_budget WHERE day=? AND scope=?",
            (day, scope),
        ).fetchone()
        used_calls = int(row["calls_used"] or 0) if row is not None else 0
        used_tokens = int(row["tokens_used"] or 0) if row is not None else 0
        # cap<=0 表示当日禁用；不能解释成无限制。
        if calls_cap <= 0 or used_calls + 1 > calls_cap:
            conn.rollback()
            return None, "llm_daily_call_budget_exceeded"
        # token 预占不足同样显式停止；不发出可能超预算的请求。
        if tokens_cap <= 0 or used_tokens + reserve_tokens > tokens_cap:
            conn.rollback()
            return None, "llm_daily_token_budget_exceeded"
        conn.execute(
            "INSERT INTO llm_daily_budget (day, scope, calls_used, tokens_used, updated_at) "
            "VALUES (?, ?, 1, ?, ?) ON CONFLICT(day, scope) DO UPDATE SET "
            "calls_used=calls_used+1, tokens_used=tokens_used+excluded.tokens_used, "
            "updated_at=excluded.updated_at",
            (day, scope, reserve_tokens, now),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return BudgetReservation(day=day, scope=scope, reserved_tokens=reserve_tokens), ""


def settle_budget(db: Any, reservation: BudgetReservation, *, actual_tokens: int, now: str) -> None:
    """按实际 token 结算预占差额；失败/缺 usage 时传 reserved_tokens 保守计费。"""
    # tokens_used 不允许被差额结算减成负数；异常差额只修正本日 token 台账。
    delta = int(actual_tokens) - int(reservation.reserved_tokens)
    db.execute(
        "UPDATE llm_daily_budget SET tokens_used=MAX(0, tokens_used + ?), updated_at=? WHERE day=? AND scope=?",
        (delta, now, reservation.day, reservation.scope),
    )
