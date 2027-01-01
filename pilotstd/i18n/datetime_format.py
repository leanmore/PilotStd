"""日期时间显示格式化：按当前应用语言输出用户可见时间。

存储层继续保留 ISO 8601 原始字符串；本模块只负责显示期格式化，不写回 DB。
格式模板放在三语语言包（`datetime.datetime` / `datetime.date`），不使用
`strftime` 的本地化月份或系统 locale，避免 Win 端显示随操作系统语言漂移。

时区口径：
- 带偏移的 ISO（`+08:00` / `Z`）按偏移解析后转成本地时区显示；
- 无偏移的历史时间默认按本地时区解释（与 `time_utils.parse_iso` 一致）；
- 只有已知由 SQLite `CURRENT_TIMESTAMP` 写入的 UTC 无偏移字段才传
  `assume_utc=True`（如公告失败明细 `created_at`）；
- 仅日期字符串不参与时区换算，直接按日期模板显示。
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone, tzinfo

from ..core.time_utils import local_tz, parse_iso
from . import _

__all__ = ["format_date", "format_datetime"]

_DATE_ONLY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 仅用于判断时区偏移是否存在；避免用 fromisoformat 抛异常再回退，少一条不可见失败路径。
_OFFSET_RE = re.compile(r"(?:Z|[+-]\d{2}(?::?\d{2})?)$", re.IGNORECASE)


def _raw_text(value: object) -> str:
    """保留调用方原始文本；空值保持空串，由调用方决定是否显示短横线。"""
    return "" if value is None else str(value)


def _is_naive_datetime_text(text: str) -> bool:
    """判断输入是否缺少时区偏移，供 assume_utc 决定是否按 UTC 解释。"""
    # 只认结尾的 Z/±偏移；真正解析仍交给 time_utils.parse_iso，避免这里吞掉格式异常。
    return _OFFSET_RE.search(text) is None


def _parse_datetime_text(text: str, assume_utc: bool) -> datetime | None:
    """解析 ISO 文本为带时区 datetime；失败返回 None 由调用方回退原文。"""
    dt = parse_iso(text)
    if dt is None:
        return None
    if assume_utc and _is_naive_datetime_text(text):
        # SQLite CURRENT_TIMESTAMP 写出的无偏移值实际是 UTC；parse_iso 已按本地挂上
        # tzinfo 但未改墙上时间，这里把同一墙上时间改标为 UTC，再统一转本地显示。
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _format_date_obj(value: date) -> str:
    """用当前语言日期模板格式化日期对象。"""
    return _("datetime.date").format(y=f"{value.year:04d}", m=f"{value.month:02d}", d=f"{value.day:02d}")


def _format_date_text(text: str, raw: str) -> str:
    """格式化仅日期文本；非法日期回退原文，避免丢失历史脏值。"""
    try:
        parsed_date = date.fromisoformat(text)
    except ValueError:
        # 非法日历日期（如 2026-13-40）无法格式化，回退原文以免丢失历史脏值。
        return raw
    return _format_date_obj(parsed_date)


def format_datetime(value: object, *, assume_utc: bool = False, tz: tzinfo | None = None) -> str:
    """把时间戳文本按当前语言格式化；空值、非法值原样回退。

    支持带偏移 ISO、`Z` 结尾、旧空格分隔格式与无偏移 naive 时间。带偏移值会转成
    目标时区（默认本地时区）后显示；仅日期输入按日期模板输出，不补造 00:00:00。
    """
    raw = _raw_text(value)
    text = raw.strip()
    # 空值保持调用方原有空白/短横线约定，避免把空显示成伪造时间。
    if not text:
        return ""
    if _DATE_ONLY_RE.match(text):
        # 仅日期没有时刻，不能做时区换算，否则可能把日期推到前一天。
        return _format_date_text(text, raw)
    dt = _parse_datetime_text(text, assume_utc)
    if dt is None:
        # 解析失败回退原文：源数据占位符或历史脏值不能被显示层吞掉。
        return raw
    target_tz = tz if tz is not None else local_tz()
    local_dt = dt.astimezone(target_tz)
    return _("datetime.datetime").format(
        y=f"{local_dt.year:04d}",
        m=f"{local_dt.month:02d}",
        d=f"{local_dt.day:02d}",
        H=f"{local_dt.hour:02d}",
        M=f"{local_dt.minute:02d}",
        S=f"{local_dt.second:02d}",
    )


def format_date(value: object, *, assume_utc: bool = False, tz: tzinfo | None = None) -> str:
    """把日期文本按当前语言格式化；仅日期直接输出，时刻输入转目标时区后取日期。"""
    raw = _raw_text(value)
    text = raw.strip()
    # 空值保持调用方原有空白/短横线约定，避免把空显示成伪造日期。
    if not text:
        return ""
    if _DATE_ONLY_RE.match(text):
        return _format_date_text(text, raw)
    dt = _parse_datetime_text(text, assume_utc)
    if dt is None:
        return raw
    target_tz = tz if tz is not None else local_tz()
    return _format_date_obj(dt.astimezone(target_tz).date())
