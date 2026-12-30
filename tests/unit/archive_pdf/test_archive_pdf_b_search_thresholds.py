"""本地 PDF 检索指标汇总与 FTS 启动阈值判定：窗口、分位、频率/时延/规模边界。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pilotstd.archive_pdf import b_search_metrics as metrics
from pilotstd.archive_pdf import b_search_thresholds as thresholds

NOW = datetime(2026, 12, 30, 21, 0, 0, tzinfo=timezone(timedelta(hours=8)))


def _ts(days: float = 0.0, *, seconds: float = 0.0) -> str:
    """以固定 NOW 生成带偏移时间戳（负值表示过去）。"""
    return (NOW - timedelta(days=days, seconds=seconds)).isoformat(timespec="seconds")


def _record(
    *,
    ts: str | None = None,
    source: str = "win",
    terms: tuple[str, ...] = ("管",),
    duration_ms: float = 100.0,
    matched_pages: int | None = 0,
    returned_hits: int = 0,
    limit: int = 20,
    outcome: str = "ok",
) -> dict[str, object]:
    """构造与落盘 schema 一致的记录，供纯汇总/判定测试。"""
    lengths = [len(term) for term in terms]
    return {
        "schema": 1,
        "ts": ts if ts is not None else _ts(0.5),
        "source": source,
        "query_chars": sum(lengths),
        "term_count": len(terms),
        "term_lengths": lengths,
        "is_single_char": len(lengths) == 1 and lengths[0] == 1,
        "is_short_word": any(length < 3 for length in lengths),
        "duration_ms": duration_ms,
        "matched_pages": matched_pages if outcome == "ok" else None,
        "returned_hits": returned_hits if outcome == "ok" else 0,
        "limit": limit,
        "outcome": outcome,
    }


def _single_many(count: int, *, duration_ms: float = 100.0, matched_pages: int = 100, ts: str | None = None):
    """批量生成当前窗口内的单字记录。"""
    return [
        _record(ts=ts or _ts(0.5), duration_ms=duration_ms, matched_pages=matched_pages, returned_hits=10)
        for _ in range(count)
    ]


def _summary(records, *, window_days: int = 7):
    return thresholds.summarize_metrics(records, now=NOW, window_days=window_days)


def _evaluate(records, *, text_rows=None, indexed_chars=None, window_days: int = 7):
    return thresholds.evaluate_thresholds(
        _summary(records, window_days=window_days), text_rows=text_rows, indexed_chars=indexed_chars
    )


def test_windows_are_non_overlapping_and_break_down_by_source() -> None:
    """当前窗口 [now-N, now] 含两端；上一窗口 [now-2N, now-N) 不含右端；按来源分项。"""
    records = [
        _record(ts=_ts(0), returned_hits=1),  # 当前窗口右端（含）
        _record(ts=_ts(7)),  # 当前窗口左端（含）
        _record(ts=_ts(7, seconds=1)),  # 上一窗口右端前一点
        _record(ts=_ts(14)),  # 上一窗口左端（含）
        _record(ts=_ts(14, seconds=1)),  # 更早
        _record(ts=_ts(1), source="web", terms=("管道材料",), returned_hits=1),  # 非短词
        _record(ts=_ts(2), source="web", terms=("安全",), returned_hits=1),  # 短词但非单字
    ]
    summary = _summary(records)
    current, previous = summary["windows"]["current"], summary["windows"]["previous"]
    assert summary["window_days"] == 7
    assert current["start"] == _ts(7) and current["end"] == _ts(0)
    assert previous["start"] == _ts(14) and previous["end"] == _ts(7)
    assert current["stats"]["total"] == 4 and previous["stats"]["total"] == 2
    assert summary["record_counts"] == {"total_in_file": 7, "current": 4, "previous": 2, "older": 1}
    assert current["stats"]["single_char"]["count"] == 2
    assert current["stats"]["single_char"]["share"] == 0.5
    assert current["stats"]["short_word"]["count"] == 3
    assert current["stats"]["short_word"]["share"] == 0.75
    assert summary["by_source"]["win"]["current"]["total"] == 2
    assert summary["by_source"]["win"]["previous"]["total"] == 2
    assert summary["by_source"]["web"]["current"]["total"] == 2
    assert summary["by_source"]["web"]["current"]["single_char"]["count"] == 0
    assert summary["by_source"]["web"]["previous"]["total"] == 0


def test_p95_uses_nearest_rank_and_distributions_track_ok_samples() -> None:
    """20 条样本 p50 为第 10 个、p95 为第 19 个；命中页只统计 ok 记录。"""
    records = [
        _record(ts=_ts(0.5, seconds=index), duration_ms=float(index + 1), matched_pages=(index + 1) * 100)
        for index in range(20)
    ]
    stats = _summary(records)["windows"]["current"]["stats"]
    assert stats["duration_ms"] == {"count": 20, "p50": 10.0, "p95": 19.0, "max": 20.0}
    assert stats["single_char"]["matched_pages"] == {"count": 20, "p50": 1000.0, "p95": 1900.0, "max": 2000.0}
    assert stats["single_char"]["duration_ms"]["p95"] == 19.0


def test_two_consecutive_windows_p95_gt_1s_trigger_evaluation() -> None:
    """连续两个窗口各 20 条、p95 1,200ms（无 >1,500ms）：触发 FTS 评估。"""
    records = [_record(ts=_ts(0.5), duration_ms=100.0, matched_pages=100) for _ in range(18)]
    records += [_record(ts=_ts(0.5), duration_ms=1200.0, matched_pages=100) for _ in range(2)]
    records += [_record(ts=_ts(8), duration_ms=100.0, matched_pages=100) for _ in range(18)]
    records += [_record(ts=_ts(8), duration_ms=1200.0, matched_pages=100) for _ in range(2)]
    assessment = _evaluate(records, text_rows=619, indexed_chars=514226)
    latency = assessment["single_char_p95_gt_1s_two_consecutive_windows"]
    assert latency["current"]["p95_ms"] == 1200.0 and latency["previous"]["p95_ms"] == 1200.0
    assert latency["triggered"] is True and latency["current"]["meets"] is True
    assert assessment["single_char_any_gt_1_5s"]["triggered"] is False
    assert assessment["frequency_priority"]["triggered"] is False
    assert assessment["triggered"] is True
    assert assessment["reasons"] == ["single_char_p95_gt_1000ms_two_consecutive_windows"]
    assert assessment["recommendation"] == "start_fts_evaluation"


def test_single_window_p95_gt_1s_does_not_trigger_but_is_noted() -> None:
    """只有当前窗口 p95>1s、上一窗口样本不足：不触发连续两窗口条件。"""
    records = [_record(ts=_ts(0.5), duration_ms=100.0, matched_pages=100) for _ in range(18)]
    records += [_record(ts=_ts(0.5), duration_ms=1200.0, matched_pages=100) for _ in range(2)]
    records += [_record(ts=_ts(8), duration_ms=100.0, matched_pages=100) for _ in range(2)]
    assessment = _evaluate(records)
    latency = assessment["single_char_p95_gt_1s_two_consecutive_windows"]
    assert latency["current"]["meets"] is True and latency["previous"]["meets"] is False
    assert latency["triggered"] is False and assessment["triggered"] is False
    assert "p95_gt_1s_current_only" in assessment["notes"]
    assert "insufficient_single_char_samples_for_p95" in assessment["notes"]


def test_p95_exactly_1000ms_and_minimum_19_samples_do_not_trigger() -> None:
    """边界：p95 必须严格 >1000ms，且样本必须 ≥20；19 条 1200ms 不满足。"""
    exact = [
        _record(ts=_ts(0.5), duration_ms=1000.0 if index < 2 else 100.0, matched_pages=100)
        for index in range(20)
    ]
    previous_exact = [
        _record(ts=_ts(8), duration_ms=1000.0 if index < 2 else 100.0, matched_pages=100)
        for index in range(20)
    ]
    assessment = _evaluate(exact + previous_exact)
    assert assessment["single_char_p95_gt_1s_two_consecutive_windows"]["current"]["p95_ms"] == 1000.0
    assert assessment["triggered"] is False
    small = [_record(ts=_ts(0.5), duration_ms=1200.0, matched_pages=100) for _ in range(19)]
    previous_small = [_record(ts=_ts(8), duration_ms=1200.0, matched_pages=100) for _ in range(19)]
    assessment = _evaluate(small + previous_small)
    latency = assessment["single_char_p95_gt_1s_two_consecutive_windows"]
    assert latency["current"]["count"] == 19 and latency["current"]["meets"] is False
    assert assessment["single_char_any_gt_1_5s"]["triggered"] is False
    assert assessment["triggered"] is False
    assert "insufficient_single_char_samples_for_p95" in assessment["notes"]


def test_any_single_char_search_over_1500ms_triggers_even_if_p95_low() -> None:
    """任意单字查询 >1.5s 即触发（含 timeout 实际耗时），无需 20 条样本。"""
    records = [_record(ts=_ts(0.5), duration_ms=100.0, matched_pages=100) for _ in range(19)]
    records.append(_record(ts=_ts(0.5), duration_ms=2000.0, terms=("管",), outcome="timeout"))
    assessment = _evaluate(records)
    latency = assessment["single_char_p95_gt_1s_two_consecutive_windows"]
    assert latency["current"]["p95_ms"] == 100.0 and latency["current"]["meets"] is False
    hard_limit = assessment["single_char_any_gt_1_5s"]
    assert hard_limit["triggered"] is True and hard_limit["max_ms"] == 2000.0
    assert assessment["single_char_p95_gt_1s_two_consecutive_windows"]["triggered"] is False
    assert assessment["triggered"] is True
    assert assessment["reasons"] == ["single_char_duration_gt_1500ms"]
    assert assessment["recommendation"] == "start_fts_evaluation"


def test_frequency_requires_enough_matched_page_samples_and_large_hits() -> None:
    """频率：至少 20 条成功单字命中页样本，且命中页 p95≥1,000；不足不触发。"""
    two_single = [_record(ts=_ts(0.5), matched_pages=2000, returned_hits=10) for _ in range(2)]
    two_single += [_record(ts=_ts(0.5), terms=("管道材料",), matched_pages=0) for _ in range(18)]
    assessment = _evaluate(two_single)
    frequency = assessment["frequency_priority"]
    assert frequency["single_char_share"] == 0.1
    assert frequency["share_trigger"] is False and frequency["evaluable"] is False
    assert frequency["triggered"] is False and "insufficient_frequency_sample_or_hit_data" in assessment["notes"]

    at_boundary = _single_many(20, matched_pages=1000)
    at_boundary += [_record(ts=_ts(0.5), terms=("管道材料",), matched_pages=0) for _ in range(180)]
    assessment = _evaluate(at_boundary)
    frequency = assessment["frequency_priority"]
    assert frequency["single_char_queries"] == 20 and frequency["single_char_share"] == 0.1
    assert frequency["matched_pages_count"] == 20 and frequency["matched_pages_p95"] == 1000
    assert frequency["large_hit_volume"] is True and frequency["evaluable"] is True
    assert frequency["share_trigger"] is True and frequency["volume_trigger"] is False
    assert frequency["triggered"] is True and assessment["triggered"] is True
    assert assessment["reasons"] == [
        "frequency_single_char_share_at_least_10pct",
        "frequency_large_hit_volume_p95_at_least_1000_pages",
    ]

    small_hits = _single_many(20, matched_pages=999)
    small_hits += [_record(ts=_ts(0.5), terms=("管道材料",), matched_pages=0) for _ in range(180)]
    assessment = _evaluate(small_hits)
    frequency = assessment["frequency_priority"]
    assert frequency["share_trigger"] is True and frequency["large_hit_volume"] is False
    assert frequency["triggered"] is False and assessment["triggered"] is False
    assert "high_frequency_but_hit_volume_not_large" in assessment["notes"]


def test_frequency_volume_per_day_trigger_without_share_threshold() -> None:
    """1 天窗口：单字 60 次/日（占比 <10%）且命中页 p95≥1,000 → 频率优先触发。"""
    records = _single_many(60, matched_pages=2000)
    records += [_record(ts=_ts(0.5), terms=("管道材料",), matched_pages=0) for _ in range(600)]
    assessment = _evaluate(records, window_days=1)
    frequency = assessment["frequency_priority"]
    assert frequency["single_char_share"] < 0.10
    assert frequency["single_char_per_day"] == 60.0
    assert frequency["share_trigger"] is False and frequency["volume_trigger"] is True
    assert frequency["large_hit_volume"] is True and frequency["triggered"] is True
    assert assessment["reasons"] == [
        "frequency_single_char_at_least_50_per_day",
        "frequency_large_hit_volume_p95_at_least_1000_pages",
    ]


def test_scale_thresholds_are_or_with_exact_boundaries() -> None:
    """规模：文本行≥25,000 或字符≥20,000,000；规模不可读时明确原因，不误判触发。"""
    base = _evaluate([], text_rows=24_999, indexed_chars=19_999_999)
    assert base["scale"]["available"] is True and base["scale"]["triggered"] is False
    assert base["reasons"] == [] and base["triggered"] is False
    rows = _evaluate([], text_rows=25_000, indexed_chars=0)
    assert rows["scale"]["triggered"] is True and rows["reasons"] == ["scale_text_rows_at_least_25000"]
    assert rows["triggered"] is True and rows["recommendation"] == "start_fts_evaluation"
    chars = _evaluate([], text_rows=0, indexed_chars=20_000_000)
    assert chars["scale"]["triggered"] is True and chars["reasons"] == ["scale_indexed_chars_at_least_20000000"]
    unavailable = thresholds.evaluate_thresholds(
        _summary([]), text_rows=None, indexed_chars=None, scale_unavailable_reason="db_not_found"
    )
    assert unavailable["scale"]["available"] is False
    assert unavailable["scale"]["unavailable_reason"] == "db_not_found"
    assert "db_not_found" in unavailable["notes"]
    assert unavailable["triggered"] is False
    assert "no_metrics_records_in_current_window" in unavailable["notes"]


def test_empty_metrics_are_not_triggered_and_report_notes() -> None:
    """无记录：所有条件为假、给出无记录/样本不足说明，建议继续观察。"""
    assessment = _evaluate([], text_rows=619, indexed_chars=514226)
    assert assessment["triggered"] is False
    assert assessment["recommendation"] == "continue_observing"
    assert assessment["reasons"] == []
    assert "no_metrics_records_in_current_window" in assessment["notes"]
    assert "insufficient_single_char_samples_for_p95" in assessment["notes"]
    assert assessment["single_char_any_gt_1_5s"]["evaluable"] is False
    assert assessment["frequency_priority"]["evaluable"] is False
    assert metrics.SINGLE_CHAR_HARD_LIMIT_MS == 1500.0
