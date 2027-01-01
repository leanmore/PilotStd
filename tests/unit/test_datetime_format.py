"""Win 日期时间显示格式化单测（GOV-03a）。

覆盖：三语模板、时区转换、`assume_utc`、naive 本地时间、仅日期、非法回退与
“语言在调用时读取”。测试固定 `TZ=Asia/Shanghai`，避免依赖测试机本地时区。
"""

from __future__ import annotations

import json
from datetime import timedelta, timezone
from pathlib import Path

import pytest

from pilotstd.i18n import language
from pilotstd.i18n.datetime_format import format_date, format_datetime

I18N_DIR = Path(__file__).resolve().parents[2] / "pilotstd" / "i18n"


@pytest.fixture(autouse=True)
def _fixed_local_tz(monkeypatch):
    """固定本地时区，避免 CI 容器与 Windows 开发机时区差异导致期望漂移。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")


@pytest.mark.parametrize(
    ("locale", "expected"),
    [
        ("zh_CN", "2026/12/19 10:30:45"),
        ("zh_TW", "2026/12/19 10:30:45"),
        ("en", "12/19/2026 10:30:45"),
    ],
)
def test_datetime_follows_current_language(locale: str, expected: str) -> None:
    """同一时间在三语下按各自模板输出；en 与中文的日期顺序不同。"""
    with language(locale):
        assert format_datetime("2026-12-19T10:30:45+08:00") == expected


def test_language_is_read_at_call_time_not_import_time() -> None:
    """模板在调用时按当前语言读取；模块导入后切换语言必须立即生效。"""
    raw = "2026-12-19T10:30:45+08:00"
    with language("zh_CN"):
        zh = format_datetime(raw)
    with language("en"):
        en = format_datetime(raw)
    assert zh == "2026/12/19 10:30:45"
    assert en == "12/19/2026 10:30:45"
    assert zh != en


@pytest.mark.parametrize(
    "raw",
    ["2026-12-19T02:30:45+00:00", "2026-12-19T02:30:45Z", "2026-12-19 02:30:45+00:00"],
)
def test_utc_offset_converts_to_local_time(raw: str) -> None:
    """带 UTC 偏移（含 Z）的时间转成本地时区后再显示。"""
    with language("zh_CN"):
        assert format_datetime(raw) == "2026/12/19 10:30:45"


def test_explicit_tz_parameter_controls_display_zone() -> None:
    """显式注入时区可覆盖本地时区，便于无副作用测试与复用。"""
    with language("en"):
        rendered = format_datetime("2026-12-19T02:30:45+00:00", tz=timezone(timedelta(hours=5, minutes=30)))
    assert rendered == "12/19/2026 08:00:45"


def test_naive_local_time_keeps_wall_clock() -> None:
    """无偏移历史值默认按本地时间解释，显示时保持原墙上时间。"""
    with language("zh_CN"):
        assert format_datetime("2026-12-19T10:30:45") == "2026/12/19 10:30:45"
        assert format_datetime("2026-12-19 10:30:45") == "2026/12/19 10:30:45"


def test_assume_utc_reads_naive_as_utc() -> None:
    """SQLite CURRENT_TIMESTAMP 的 naive 值按 UTC 解释；未声明时仍按本地 naive。"""
    with language("zh_CN"):
        assert format_datetime("2026-12-19 02:30:45", assume_utc=True) == "2026/12/19 10:30:45"
        assert format_datetime("2026-12-19 02:30:45") == "2026/12/19 02:30:45"


def test_assume_utc_does_not_rewrite_explicit_offset() -> None:
    """已经带偏移的输入按原偏移解析，不能被 assume_utc 二次改标。"""
    with language("zh_CN"):
        assert format_datetime("2026-12-19T10:30:45+08:00", assume_utc=True) == "2026/12/19 10:30:45"
        assert format_datetime("2026-12-19T02:30:45+00:00", assume_utc=True) == "2026/12/19 10:30:45"


@pytest.mark.parametrize(
    ("locale", "expected"),
    [("zh_CN", "2026/12/19"), ("zh_TW", "2026/12/19"), ("en", "12/19/2026")],
)
def test_date_only_uses_date_template_without_time(locale: str, expected: str) -> None:
    """仅日期输出日期模板，不补造 00:00:00，也不做时区换算。"""
    with language(locale):
        assert format_date("2026-12-19") == expected
        assert format_datetime("2026-12-19") == expected


def test_format_date_from_timestamp_uses_local_date() -> None:
    """时刻输入转本地时区后取日期；跨日时日期随之变化。"""
    with language("zh_CN"):
        assert format_date("2026-12-19T23:30:00+00:00") == "2026/12/20"


@pytest.mark.parametrize("raw", ["网站无此分类", "not-a-date", "2026-13-40", "2026", "2026-12", "-"])
def test_invalid_text_falls_back_verbatim(raw: str) -> None:
    """非法/占位文本原样回退，避免显示层吞掉源数据。"""
    with language("zh_CN"):
        assert format_datetime(raw) == raw
        assert format_date(raw) == raw


def test_empty_values_stay_empty() -> None:
    """空值保持空串，调用方自行决定是否显示短横线。"""
    assert format_datetime(None) == ""
    assert format_datetime("") == ""
    assert format_date(None) == ""
    assert format_date("") == ""


def test_datetime_patterns_exist_in_three_language_packs() -> None:
    """模板 key 必须三语齐全且含日期/时间占位符（防缺键回显原始 key）。"""
    patterns: dict[str, dict[str, str]] = {}
    for locale in ("zh_CN", "zh_TW", "en"):
        data = json.loads((I18N_DIR / f"{locale}.json").read_text(encoding="utf-8"))
        patterns[locale] = data
        assert data["datetime.datetime"].strip()
        assert data["datetime.date"].strip()
        assert "{y}" in data["datetime.datetime"] and "{H}" in data["datetime.datetime"]
        assert "{y}" in data["datetime.date"]
    assert patterns["zh_CN"]["datetime.datetime"] != patterns["en"]["datetime.datetime"]
    assert patterns["zh_CN"]["datetime.date"] != patterns["en"]["datetime.date"]
