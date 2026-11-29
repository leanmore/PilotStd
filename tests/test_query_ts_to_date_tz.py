"""ts_to_date 时区回归：固定 UTC+8，避免 CI（UTC）与本地（+08）日期漂移。"""

from __future__ import annotations

from pilotstd.query.search_strategy import ts_to_date


def test_ts_to_date_uses_china_timezone() -> None:
    """2020-01-01T00:00:00+08 == 2019-12-31T16:00:00Z；UTC 环境旧实现会输出 2019-12-31。"""
    ts_ms = 1577808000000
    assert ts_to_date(ts_ms) == "2020-01-01"


def test_ts_to_date_empty_and_invalid() -> None:
    assert ts_to_date(None) == ""
    assert ts_to_date(0) == ""
    assert ts_to_date("not-a-number") == ""
