# 模块：项目/归档PDF/本地检索指标汇总与阈值判定
"""本地 PDF 检索指标的窗口汇总、来源分项与 FTS/索引优化启动阈值判定（2026-12-30）。

阈值口径与隐私边界见 `b_search_metrics` 模块头；本模块只做纯计算，不读写文件/数据库。
达到阈值只给出 `start_fts_evaluation` 建议，不自动切换 FTS。
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any, Sequence

from pilotstd.archive_pdf.b_search_metrics import (
    DEFAULT_WINDOW_DAYS,
    LARGE_HIT_PAGES_P95,
    MIN_FREQUENCY_QUERIES,
    MIN_MATCHED_PAGE_SAMPLES,
    MIN_SINGLE_CHAR_SAMPLES,
    OUTCOMES,
    SCALE_INDEXED_CHARS_THRESHOLD,
    SCALE_TEXT_ROWS_THRESHOLD,
    SINGLE_CHAR_HARD_LIMIT_MS,
    SINGLE_CHAR_P95_GT_MS,
    SINGLE_CHAR_PER_DAY_THRESHOLD,
    SINGLE_CHAR_SHARE_THRESHOLD,
    SOURCES,
    parse_metric_ts,
)
from pilotstd.core.time_utils import ensure_aware
from pilotstd.core.time_utils import now as current_time


# 汇总层为纯计算：输入记录/窗口，输出统计/判定；不读写文件、不访问数据库。
def _percentile(values: Sequence[float], percentile: float) -> float | None:
    """nearest-rank 百分位（p 取 0–100）；空样本返回 None，结果保留 3 位小数。"""
    # 空样本没有分位意义，直接返回 None，避免把无数据当成 0ms。
    if not values:
        return None
    ordered = sorted(float(value) for value in values)
    rank = max(1, math.ceil(percentile / 100.0 * len(ordered)))
    return round(ordered[rank - 1], 3)


def _distribution(values: Sequence[float]) -> dict[str, Any]:
    """返回样本数 / p50 / p95 / max 的分布摘要。"""
    return {
        "count": len(values),
        "p50": _percentile(values, 50.0),
        "p95": _percentile(values, 95.0),
        "max": round(max(values), 3) if values else None,
    }


def _stats(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """聚合一组记录：总数、结果分布、单字/短词占比、时延与命中规模分布。"""
    # 时延统计包含全部 outcome（timeout/cancel/error 也消耗用户等待时间）；
    # 命中页/返回结果只取 outcome=ok，避免把未完成检索当成命中规模。
    total = len(records)
    outcomes = {key: 0 for key in OUTCOMES}
    for record in records:
        outcomes[str(record["outcome"])] += 1
    single = [record for record in records if record.get("is_single_char") is True]
    short = [record for record in records if record.get("is_short_word") is True]
    ok_records = [record for record in records if record["outcome"] == "ok"]
    single_ok = [record for record in single if record["outcome"] == "ok"]
    return {
        "total": total,
        "outcomes": outcomes,
        "single_char": {
            "count": len(single),
            "share": round(len(single) / total, 4) if total else 0.0,
            "duration_ms": _distribution([record["duration_ms"] for record in single]),
            "matched_pages": _distribution(
                [record["matched_pages"] for record in single_ok if record.get("matched_pages") is not None]
            ),
            "returned_hits": _distribution([record["returned_hits"] for record in single_ok]),
        },
        "short_word": {
            "count": len(short),
            "share": round(len(short) / total, 4) if total else 0.0,
            "duration_ms": _distribution([record["duration_ms"] for record in short]),
        },
        "duration_ms": _distribution([record["duration_ms"] for record in records]),
        "matched_pages": _distribution(
            [record["matched_pages"] for record in ok_records if record.get("matched_pages") is not None]
        ),
        "returned_hits": _distribution([record["returned_hits"] for record in ok_records]),
    }


def _window_records(
    records: Sequence[dict[str, Any]], start: datetime, end: datetime, *, include_end: bool
) -> list[dict[str, Any]]:
    """筛选窗口内记录；上一窗口右开、当前窗口含右端，确保两窗口不重叠。"""
    # 所有时间戳为带偏移 ISO；比较 aware datetime，跨时区记录按绝对时刻归窗。
    selected: list[dict[str, Any]] = []
    for record in records:
        timestamp = parse_metric_ts(record.get("ts"))
        if timestamp is None or timestamp < start:
            continue
        if timestamp > end or (timestamp == end and not include_end):
            continue
        selected.append(record)
    return selected


def summarize_metrics(
    records: Sequence[dict[str, Any]], *, now: datetime | None = None, window_days: int = DEFAULT_WINDOW_DAYS
) -> dict[str, Any]:
    """按当前/上一窗口汇总指标，并给出 Win/Web 来源分项（不改变阈值口径）。"""
    # 总览与来源分项共用同一窗口/统计函数，避免两套口径漂移；窗口按滚动 now 定义。
    if window_days < 1:
        raise ValueError("window_days must be >= 1")
    end = ensure_aware(now if now is not None else current_time())
    start = end - timedelta(days=window_days)
    prev_start = start - timedelta(days=window_days)
    current = _window_records(records, start, end, include_end=True)
    previous = _window_records(records, prev_start, start, include_end=False)
    by_source: dict[str, Any] = {}
    for source in SOURCES:
        source_records = [record for record in records if record.get("source") == source]
        by_source[source] = {
            "current": _stats(_window_records(source_records, start, end, include_end=True)),
            "previous": _stats(_window_records(source_records, prev_start, start, include_end=False)),
        }
    return {
        "window_days": window_days,
        "windows": {
            "current": {
                "start": start.isoformat(timespec="seconds"),
                "end": end.isoformat(timespec="seconds"),
                "stats": _stats(current),
            },
            "previous": {
                "start": prev_start.isoformat(timespec="seconds"),
                "end": start.isoformat(timespec="seconds"),
                "stats": _stats(previous),
            },
        },
        "by_source": by_source,
        "record_counts": {
            "total_in_file": len(records),
            "current": len(current),
            "previous": len(previous),
            "older": len(records) - len(current) - len(previous),
        },
    }


def _latency_condition(stats: dict[str, Any]) -> dict[str, Any]:
    """单个窗口的单字时延判定（样本 ≥ 20 且 p95 > 1000ms）。"""
    # p95 采用 nearest-rank；样本不足 20 时不可判定，不把 1–2 次慢查询当成持续趋势。
    duration = stats["single_char"]["duration_ms"]
    p95 = duration["p95"]
    sufficient = duration["count"] >= MIN_SINGLE_CHAR_SAMPLES
    return {
        "count": duration["count"],
        "p95_ms": p95,
        "sufficient_samples": sufficient,
        "meets": bool(sufficient and p95 is not None and p95 > SINGLE_CHAR_P95_GT_MS),
    }


def _scale_condition(
    text_rows: int | None, indexed_chars: int | None, unavailable_reason: str
) -> tuple[dict[str, Any], list[str], list[str]]:
    """规模前导条件：ACTIVE 文本行或字符达到阈值（不可读时保留原因）。"""
    # 两个规模维度为 OR；不可读时 available=False 并带原因，不伪造 0 行/0 字符。
    available = text_rows is not None or indexed_chars is not None
    rows_met = text_rows is not None and text_rows >= SCALE_TEXT_ROWS_THRESHOLD
    chars_met = indexed_chars is not None and indexed_chars >= SCALE_INDEXED_CHARS_THRESHOLD
    condition = {
        "available": available,
        "text_rows": text_rows,
        "indexed_chars": indexed_chars,
        "unavailable_reason": None if available else unavailable_reason,
        "text_rows_threshold": SCALE_TEXT_ROWS_THRESHOLD,
        "indexed_chars_threshold": SCALE_INDEXED_CHARS_THRESHOLD,
        "text_rows_met": rows_met,
        "indexed_chars_met": chars_met,
        "triggered": bool(rows_met or chars_met),
    }
    reasons = []
    if rows_met:
        reasons.append("scale_text_rows_at_least_25000")
    if chars_met:
        reasons.append("scale_indexed_chars_at_least_20000000")
    notes = [] if available else [unavailable_reason]
    return condition, reasons, notes


def _latency_conditions(
    current: dict[str, Any], previous: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], list[str], list[str]]:
    """真实时延条件：连续两窗口 p95>1s，或当前窗口任意单字查询>1.5s。"""
    # 连续条件要求当前与上一窗口同时达到样本门槛；硬上限只看当前窗口任意一条。
    current_latency = _latency_condition(current)
    previous_latency = _latency_condition(previous)
    consecutive = {
        "current": current_latency,
        "previous": previous_latency,
        "triggered": bool(current_latency["meets"] and previous_latency["meets"]),
    }
    reasons: list[str] = []
    notes: list[str] = []
    if consecutive["triggered"]:
        reasons.append("single_char_p95_gt_1000ms_two_consecutive_windows")
    elif current_latency["meets"]:
        notes.append("p95_gt_1s_current_only")
    if not current_latency["sufficient_samples"] or not previous_latency["sufficient_samples"]:
        notes.append("insufficient_single_char_samples_for_p95")
    duration = current["single_char"]["duration_ms"]
    hard_limit = {
        "evaluable": duration["count"] > 0,
        "count": duration["count"],
        "max_ms": duration["max"],
        "threshold_ms": SINGLE_CHAR_HARD_LIMIT_MS,
        "triggered": bool(duration["max"] is not None and duration["max"] > SINGLE_CHAR_HARD_LIMIT_MS),
    }
    if hard_limit["triggered"]:
        reasons.append("single_char_duration_gt_1500ms")
    return consecutive, hard_limit, reasons, notes


def _frequency_condition(current: dict[str, Any], window_days: int) -> tuple[dict[str, Any], list[str], list[str]]:
    """频率优先级：高占比/高频 + 命中页数大（成功单字命中页 p95≥1000 且样本≥20）。"""
    # “命中页数大”的操作化门槛：成功单字命中页 p95≥1000 且样本≥20；
    # 占比/日均还要求当前窗口检索≥20、命中页样本≥20，避免小样本误触发。
    single_count = current["single_char"]["count"]
    share = current["single_char"]["share"]
    per_day = round(single_count / window_days, 4)
    matched = current["single_char"]["matched_pages"]
    large_hit_volume = bool(
        matched["count"] >= MIN_MATCHED_PAGE_SAMPLES
        and matched["p95"] is not None
        and matched["p95"] >= LARGE_HIT_PAGES_P95
    )
    evaluable = bool(current["total"] >= MIN_FREQUENCY_QUERIES and matched["count"] >= MIN_MATCHED_PAGE_SAMPLES)
    share_trigger = bool(evaluable and share >= SINGLE_CHAR_SHARE_THRESHOLD)
    volume_trigger = bool(evaluable and per_day >= SINGLE_CHAR_PER_DAY_THRESHOLD)
    condition = {
        "evaluable": evaluable,
        "total_queries": current["total"],
        "single_char_queries": single_count,
        "single_char_share": share,
        "single_char_per_day": per_day,
        "share_threshold": SINGLE_CHAR_SHARE_THRESHOLD,
        "per_day_threshold": SINGLE_CHAR_PER_DAY_THRESHOLD,
        "min_queries": MIN_FREQUENCY_QUERIES,
        "matched_pages_count": matched["count"],
        "matched_pages_p95": matched["p95"],
        "large_hit_pages_p95_threshold": LARGE_HIT_PAGES_P95,
        "min_matched_page_samples": MIN_MATCHED_PAGE_SAMPLES,
        "share_trigger": share_trigger,
        "volume_trigger": volume_trigger,
        "high_frequency": bool(share_trigger or volume_trigger),
        "large_hit_volume": large_hit_volume,
        "triggered": bool(evaluable and (share_trigger or volume_trigger) and large_hit_volume),
    }
    reasons: list[str] = []
    notes: list[str] = []
    if condition["triggered"]:
        if share_trigger:
            reasons.append("frequency_single_char_share_at_least_10pct")
        if volume_trigger:
            reasons.append("frequency_single_char_at_least_50_per_day")
        if large_hit_volume:
            reasons.append("frequency_large_hit_volume_p95_at_least_1000_pages")
    elif not evaluable:
        notes.append("insufficient_frequency_sample_or_hit_data")
    elif (share_trigger or volume_trigger) and not large_hit_volume:
        notes.append("high_frequency_but_hit_volume_not_large")
    return condition, reasons, notes


def evaluate_thresholds(
    summary: dict[str, Any],
    *,
    text_rows: int | None,
    indexed_chars: int | None,
    scale_unavailable_reason: str = "scale_not_provided",
) -> dict[str, Any]:
    """按既定阈值评估 FTS/索引优化启动条件；仅返回评估建议，不触发自动切换。"""
    # 组装各条件并汇总原因/备注；仅在任一条件触发时建议启动 FTS/索引优化评估。
    current = summary["windows"]["current"]["stats"]
    previous = summary["windows"]["previous"]["stats"]
    scale, scale_reasons, scale_notes = _scale_condition(text_rows, indexed_chars, scale_unavailable_reason)
    consecutive, hard_limit, latency_reasons, latency_notes = _latency_conditions(current, previous)
    frequency, frequency_reasons, frequency_notes = _frequency_condition(current, int(summary["window_days"]))
    reasons = [*scale_reasons, *latency_reasons, *frequency_reasons]
    notes = [*scale_notes, *latency_notes, *frequency_notes]
    if current["total"] == 0:
        notes.append("no_metrics_records_in_current_window")
    triggered = bool(
        scale["triggered"] or consecutive["triggered"] or hard_limit["triggered"] or frequency["triggered"]
    )
    return {
        "scale": scale,
        "single_char_p95_gt_1s_two_consecutive_windows": consecutive,
        "single_char_any_gt_1_5s": hard_limit,
        "frequency_priority": frequency,
        "triggered": triggered,
        "reasons": reasons,
        "recommendation": "start_fts_evaluation" if triggered else "continue_observing",
        "notes": notes,
    }
