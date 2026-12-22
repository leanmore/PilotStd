"""法规 v6.4 运行期预算：日请求原子计数、预算估算与多源降级分配。"""

# 约定：
# 一、日预算用单条 UPSERT 行计数，不「先 SELECT COUNT 再决定」；所有来源共享 scope=all。
# 二、预算估算只作运行期监控/排序，不改变抓取层可用性判定（那是 usable_until 的事）。
# 三、多源同降按“先保主力源”分配轮转，超额顺延，避免降级正反馈。
# 四、估算值标明是估算，不能写成实测吞吐或对外承诺。

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from .repository import now_iso

ALL_SCOPE = "all"


def reserve_daily_request(db: Any, *, day: str, cap: int, scope: str = ALL_SCOPE, now: str | None = None) -> bool:
    """原子占用 1 个当日请求额度；返回 False 表示 cap 已满（不得再发请求）。"""
    if int(cap) <= 0:
        return False
    cur = db.execute(
        "INSERT INTO legal_daily_budget (day, scope, used, updated_at) VALUES (?, ?, 1, ?) "
        "ON CONFLICT(day, scope) DO UPDATE SET used=legal_daily_budget.used+1, updated_at=excluded.updated_at "
        "WHERE legal_daily_budget.used < ?",
        (day, scope, now or now_iso(), int(cap)),
    )
    return int(cur.rowcount or 0) == 1


def requests_used(db: Any, *, day: str, scope: str = ALL_SCOPE) -> int:
    """读当日已占用额度（用于报告/测试；判定本身由 reserve 原子完成）。"""
    row = db.fetchone("SELECT used FROM legal_daily_budget WHERE day=? AND scope=?", (day, scope))
    return int(row["used"]) if row else 0


def remaining_requests(db: Any, *, day: str, cap: int, scope: str = ALL_SCOPE) -> int:
    """当日剩余额度；不为负。"""
    return max(0, int(cap) - requests_used(db, day=day, scope=scope))


def allocate_rotation_budget(sources: Sequence[Mapping[str, Any]], *, budget_cap: int) -> dict[str, dict[str, int]]:
    """多源同降轮转分配：主力源优先，其次按输入顺序；不足的计入 deferred。"""
    remaining = max(0, int(budget_cap))
    ordered = sorted(
        enumerate(sources),
        key=lambda pair: (0 if bool(pair[1].get("is_primary")) else 1, pair[0]),
    )
    allocations: dict[str, dict[str, int]] = {}
    for _, item in ordered:
        source = str(item.get("source_site") or "")
        need = max(0, int(item.get("rotation_need", 0) or 0))
        take = min(need, remaining)
        remaining -= take
        allocations[source] = {"allocated": take, "deferred": need - take}
    return allocations


def estimate_daily_change_rate(db: Any, source_site: str) -> float:
    """用最近两次 completed reconcile 的 total 差 ÷ 间隔天数估算日均变更量。"""
    rows = db.fetchall(
        "SELECT total_at_start, started_at FROM legal_sync_run WHERE source_site=? AND mode='reconcile' "
        "AND status='completed' ORDER BY id DESC LIMIT 2",
        (source_site,),
    )
    if len(rows) < 2:
        return 0.0
    newer, older = rows[0], rows[1]
    try:
        delta = abs(int(newer["total_at_start"] or 0) - int(older["total_at_start"] or 0))
        day_new = datetime.fromisoformat(str(newer["started_at"])).date()
        day_old = datetime.fromisoformat(str(older["started_at"])).date()
        days = max(1, (day_new - day_old).days)
    # 日期坏值不能拿来做吞吐估算，按 0 变更率保守处理并保留后续实测校准。
    except ValueError:
        return 0.0
    return delta / days


def build_budget_estimate(
    db: Any, source_site: str, *, daily_cap: int, now: str, queue_size: int = 0
) -> dict[str, Any]:
    """生成当日请求预算估算（含 reconcile 页数、队列量、抽样与熔断余量）。"""
    row = db.fetchone(
        "SELECT total_at_start, page_size FROM legal_sync_run WHERE source_site=? "
        "AND mode IN ('full','reconcile') AND status='completed' AND total_at_start>0 "
        "ORDER BY id DESC LIMIT 1",
        (source_site,),
    )
    pages = (
        0
        if row is None
        else (int(row["total_at_start"] or 0) + int(row["page_size"] or 50) - 1) // int(row["page_size"] or 50)
    )
    change = estimate_daily_change_rate(db, source_site)
    incremental = int(change) * 3
    reserve = int(int(daily_cap) * 0.10)
    total = pages + incremental + queue_size * 3 + 50 + reserve
    return {
        "source_site": source_site,
        "generated_at": now,
        "daily_cap": int(daily_cap),
        "reconcile_pages_est": pages,
        "incremental_requests_est": incremental,
        "change_rate_est": round(change, 4),
        "detail_queue_requests_est": queue_size * 3,
        "drift_sample_weekly": 50,
        "reserve_est": reserve,
        "total_est": total,
        "fits_cap": total <= int(daily_cap),
    }
