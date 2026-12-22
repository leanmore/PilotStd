"""漂移抽样判定（滚动 4 周、最小样本 200、连续 2 窗检出）；只产出建议，不直接改来源态。"""

# 约定：
# 一、只有累计样本≥200 才允许自动降级或恢复；池不足必须记样本代表性下降。
# 二、降级需累计不一致率≥5% 且最近至少 2 个窗口有检出；单次命中不得自动降级。
# 三、滚动 4 周 0 不一致且样本足量 → 建议 pending_healthy；仍由抓取层状态机同事务 bump。
# 四、返回值只作建议，调用方必须走 transition_source_state，不能绕过 generation 协议。

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

# 最少 200 样本才允许自动判定，避免小样本波动误伤来源可靠性。
MIN_SAMPLES = 200
# 滚动累计不一致率达到 5% 才建议降级，避免把个别采样偏差放大成停用。
DRIFT_RATE = 0.05
# 连续至少 2 个窗口有检出才降级，避免单次偶发不一致直接停用来源。
MIN_DETECTION_WINDOWS = 2
# 滚动评估 4 个周窗口，确保结论覆盖足够长的时间。
WINDOW_COUNT = 4
# 每周随机抽样 30 篇，覆盖一般分布且避免只挑热点文档。
SAMPLING_RANDOM = 30
# 每周必取 20 篇深页/曾出现 null-sxx 文档，避免尾部文档长期漏检。
SAMPLING_DEEP = 20


@dataclass(frozen=True, slots=True)
class DriftVerdict:
    """一次滚动窗口评估的建议与依据。"""

    suggestion: str
    sample_count: int
    inconsistent: int
    detection_windows: int
    representative: bool


def _window(row: Mapping[str, Any]) -> tuple[int, int, int]:
    samples = max(0, int(row.get("sample_count", 0) or 0))
    bad = min(samples, max(0, int(row.get("inconsistent", 0) or 0)))
    deep_shortfall = 1 if bool(row.get("deep_shortfall", False)) else 0
    return samples, bad, deep_shortfall


def evaluate_drift_windows(windows: Sequence[Mapping[str, Any]]) -> DriftVerdict:
    """评估最近 4 个窗口；返回 degraded/pending_healthy/keep，并标代表性。"""
    recent = list(windows)[-WINDOW_COUNT:]
    samples = sum(_window(row)[0] for row in recent)
    inconsistent = sum(_window(row)[1] for row in recent)
    detection_windows = sum(1 for row in recent if _window(row)[1] > 0)
    deep_shortfall = any(_window(row)[2] for row in recent)
    representative = not deep_shortfall and len(recent) >= WINDOW_COUNT
    # 样本不足 200 时无论命中率多高都不自动下结论，避免小样本误伤来源。
    if samples < MIN_SAMPLES:
        return DriftVerdict("keep", samples, inconsistent, detection_windows, representative)
    rate = inconsistent / samples
    # 连续 ≥2 个窗口有检出 + 累计不一致率≥5% 才建议降级；单次波动只继续观察。
    if rate >= DRIFT_RATE and detection_windows >= MIN_DETECTION_WINDOWS:
        return DriftVerdict("degraded", samples, inconsistent, detection_windows, representative)
    # 滚动 4 周 0 检出且代表性足够，才建议恢复；深页池不足不得当可靠证明。
    if inconsistent == 0 and representative:
        return DriftVerdict("pending_healthy", samples, 0, 0, True)
    return DriftVerdict("keep", samples, inconsistent, detection_windows, representative)


def week_start_iso(now: str) -> str:
    """取当前时间所在周周一日期，作为周窗口键。"""
    dt = datetime.fromisoformat(now).date()
    return (dt - timedelta(days=dt.weekday())).isoformat()


def read_sample_windows(db: Any, source_site: str) -> list[dict[str, Any]]:
    """读来源的滚动抽样窗口（持久化在 sample_state_json，不参与 generation）。"""
    row = db.fetchone("SELECT sample_state_json FROM legal_source_state WHERE source_site=?", (source_site,))
    if row is None:
        return []
    try:
        data = json.loads(str(row["sample_state_json"] or "{}"))
    except (TypeError, ValueError):
        # 坏 JSON 只告警并按空窗口继续，不能阻断来源；后续写入会覆盖为规范格式。
        from .alerts import record_alert

        record_alert(db, source_site, "sample_state_corrupt", "sample_state_json is not valid JSON")
        return []
    weeks = data.get("weeks", []) if isinstance(data, dict) else []
    return [dict(w) for w in weeks if isinstance(w, dict)]


def record_sample_window(
    db: Any,
    source_site: str,
    *,
    week_start: str,
    sample_count: int,
    inconsistent: int,
    deep_shortfall: bool,
    now: str,
) -> DriftVerdict:
    """合并本周抽样结果并返回滚动 4 周建议；不在此处改来源态。"""
    from .freshness import ensure_source_state

    ensure_source_state(db, source_site, now=now)
    weeks = [w for w in read_sample_windows(db, source_site) if str(w.get("week_start")) != week_start]
    weeks.append(
        {
            "week_start": week_start,
            "sample_count": max(0, int(sample_count)),
            "inconsistent": max(0, int(inconsistent)),
            "deep_shortfall": bool(deep_shortfall),
        }
    )
    weeks.sort(key=lambda w: str(w.get("week_start") or ""))
    weeks = weeks[-WINDOW_COUNT:]
    db.execute(
        "UPDATE legal_source_state SET sample_state_json=?, updated_at=? WHERE source_site=?",
        (json.dumps({"weeks": weeks}, ensure_ascii=False, sort_keys=True), now, source_site),
    )
    return evaluate_drift_windows(weeks)


def select_weekly_sample(
    db: Any,
    source_site: str,
    *,
    now: str,
    week_start: str | None = None,
    random_count: int = SAMPLING_RANDOM,
    deep_count: int = SAMPLING_DEEP,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """分层抽样：30 随机 + 20 深页/曾 null-sxx；深页池不足时随机补足并标退化。"""
    week = week_start or week_start_iso(now)
    rows = db.fetchall(
        "SELECT d.id, d.raw_status_code, v.coverage_annotation FROM legal_document d "
        "LEFT JOIN legal_validity v ON v.legal_document_id=d.id WHERE d.source_site=? ORDER BY d.id",
        (source_site,),
    )
    all_ids = [int(r["id"]) for r in rows]
    # 来源还没有文档时不抽样、不造 0 样本结论，交上层保持现状。
    if not all_ids:
        return {"week_start": week, "ids": [], "sample_count": 0, "deep_shortfall": False, "pool_size": 0}
    n = len(all_ids)
    deep_cut = max(0, n - max(1, n // 10))
    deep_pool: list[int] = list(all_ids[deep_cut:])
    for r in rows:
        doc_id = int(r["id"])
        if str(r["raw_status_code"] or "") == "" or str(r["coverage_annotation"] or "").startswith("null-sxx"):
            if doc_id not in deep_pool:
                deep_pool.append(doc_id)
    seed_material = f"{source_site}:{week}".encode("utf-8")
    picker = rng or random.Random(int(hashlib.sha256(seed_material).hexdigest()[:16], 16))
    # 先锁定必取深页/null 段，再从剩余总体随机抽；避免随机与深页池重叠导致必取不足。
    deep_selected = picker.sample(deep_pool, min(max(0, int(deep_count)), len(deep_pool)))
    shortfall = len(deep_selected) < max(0, int(deep_count))
    random_pool = [i for i in all_ids if i not in deep_selected]
    selected = picker.sample(random_pool, min(max(0, int(random_count)), len(random_pool)))
    chosen = selected + deep_selected
    # 深页池不足时从剩余总体随机补足，并保留 shortfall 标记供周报说明代表性下降。
    if len(chosen) < int(random_count) + int(deep_count):
        rest = [i for i in all_ids if i not in chosen]
        need = min(len(rest), int(random_count) + int(deep_count) - len(chosen))
        if need > 0:
            chosen.extend(picker.sample(rest, need))
    return {
        "week_start": week,
        "ids": chosen,
        "sample_count": len(chosen),
        "deep_shortfall": shortfall,
        "pool_size": n,
        "deep_pool_size": len(deep_pool),
    }


def all_flipped(db: Any, source_site: str) -> bool:
    """pending_healthy 退出条件：该来源全部有文档都满足 list_at > detail_at。"""
    row = db.fetchone(
        "SELECT COUNT(*) AS total, "
        "SUM(CASE WHEN v.list_at<>'' AND v.detail_at<>'' AND v.list_at>v.detail_at THEN 1 ELSE 0 END) AS flipped "
        "FROM legal_document d LEFT JOIN legal_validity v ON v.legal_document_id=d.id WHERE d.source_site=?",
        (source_site,),
    )
    if row is None:
        return False
    total = int(row["total"] or 0)
    return total > 0 and int(row["flipped"] or 0) == total


def apply_drift_verdict(db: Any, source_site: str, verdict: DriftVerdict, *, now: str) -> str:
    """把抽样建议落到来源态：同事务 transition bump generation，随后重算全部见证。"""
    from .alerts import record_alert, resolve_alerts
    from .freshness import SourceState, get_source_state, refresh_source_conclusions, transition_source_state

    state: SourceState = get_source_state(db, source_site)
    if state.drift_mode == "healthy" and verdict.suggestion == "degraded":
        transition_source_state(db, source_site, drift_mode="degraded", degraded_at=now, now=now)
        refresh_source_conclusions(db, source_site, now=now)
        record_alert(db, source_site, "source_degraded", "drift sampling reached downgrade threshold", now=now)
        return "degraded"
    if state.drift_mode == "degraded" and verdict.suggestion == "pending_healthy":
        transition_source_state(db, source_site, drift_mode="pending_healthy", now=now)
        refresh_source_conclusions(db, source_site, now=now)
        record_alert(db, source_site, "source_pending_healthy", "rolling 4-week sampling clean; double-run", now=now)
        return "pending_healthy"
    if state.drift_mode == "pending_healthy":
        if verdict.suggestion == "degraded":
            transition_source_state(db, source_site, drift_mode="degraded", degraded_at=now, now=now)
            refresh_source_conclusions(db, source_site, now=now)
            record_alert(db, source_site, "source_degraded", "pending_healthy regressed to degraded", now=now)
            return "degraded"
        if all_flipped(db, source_site):
            transition_source_state(db, source_site, drift_mode="healthy", degraded_at="", now=now)
            refresh_source_conclusions(db, source_site, now=now)
            resolve_alerts(db, source_site, kind="source_degraded", now=now)
            resolve_alerts(db, source_site, kind="source_pending_healthy", now=now)
            record_alert(db, source_site, "source_healthy", "all documents flipped; pending_healthy exited", now=now)
            return "healthy"
    return state.drift_mode


def apply_reconcile_drift_rate(db: Any, source_site: str, *, detected: int, checked: int, now: str) -> str:
    """单周期 reconcile 检出率≥5% 直接降级（不等抽样）；返回当前 drift_mode。"""
    from .alerts import record_alert
    from .freshness import get_source_state, refresh_source_conclusions, transition_source_state

    state = get_source_state(db, source_site)
    if checked <= 0 or detected <= 0 or detected / checked < DRIFT_RATE:
        return state.drift_mode
    if state.drift_mode not in ("healthy", "pending_healthy"):
        return state.drift_mode
    transition_source_state(db, source_site, drift_mode="degraded", degraded_at=now, now=now)
    refresh_source_conclusions(db, source_site, now=now)
    record_alert(
        db,
        source_site,
        "source_degraded",
        f"reconcile drift rate {detected}/{checked} >= {DRIFT_RATE}",
        now=now,
        payload={"detected": detected, "checked": checked},
    )
    return "degraded"
