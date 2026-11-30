"""事件构建器共享助手（T-41/5 从 `_builders_batch.py` 拆出，守 G-010）。

**依赖图（先行确认）**：本模块只依赖标准库与 `.blocks`/`.channel`；
`_builders_batch.py` 与 `_builders_batch_download.py` 都从本模块取助手 ⇒ **单向、无环**。
"""

from __future__ import annotations

import os
from datetime import date, timedelta

from pilotstd.i18n import t


def _std_label(standard_number: str, standard_name: str) -> str:
    """标准号与名称的统一展示串；名称缺失时才退化为单独标准号。"""
    number = (standard_number or "").strip()
    name = (standard_name or "").strip()
    if number and name:
        return f"{number} {name}"
    return number or name


def _make_link(standard_number: str | None) -> str | None:
    """根据标准号生成跳转链接（与 _builders_system 同款，避免跨模块依赖）。

    链接用于站内跳转到标准详情页；标准号为空时返回 None（消息不含跳转）。
    """
    return f"/standards/{standard_number}" if standard_number else None


# 标准类型标签键（随 `_std_type_text` 一并迁入；主模块再导出以保持既有导入方兼容）
_STD_TYPE_LABEL_KEYS = {
    "NationalStd": "notification.common.std_type.national",
    "IndustryStd": "notification.common.std_type.industry",
    "LocalStd": "notification.common.std_type.local",
}


def _std_type_text(standard_type: str) -> str:
    """标准类型标签（未知类型返回空串，模板中省略该行）。"""
    key = _STD_TYPE_LABEL_KEYS.get(standard_type or "")
    return t(key) if key else ""


def _expected_download_date(publish_date: str) -> str:
    """预计自动下载日期 = 发布日期 + 冷却期天数。

    冷却期与收藏下载链同源（ARCHIVE_COOLDOWN_DAYS 环境变量，默认 28），
    避免双源漂移；日期无法解析时返回空串（模板回退为通用提示）。
    """
    if not publish_date:
        return ""
    try:
        d = date.fromisoformat(str(publish_date)[:10])
        cooldown = int(os.environ.get("ARCHIVE_COOLDOWN_DAYS", "28"))
        return (d + timedelta(days=cooldown)).isoformat()
    except (ValueError, TypeError):
        return ""


# 批次完成事件的级别判定顺序：先看失败数（0 ⇒ info），再区分部分/全部失败。
# 调用方负责把各事件的载荷计数口径归一为（成功数, 失败数）两个整数。
# 与 `batch_query_summary` 的失败语义对齐，避免各构建器各写一套。
def batch_level(success: int, failed: int) -> str:
    """批量完成事件的**级别矩阵**（N-02，2026-12-01）。

    与批次1 `batch_query_summary` 的失败语义对齐：
    · 无失败/异常 ⇒ `info`（"完成"就是完成，不假装告警）；
    · 有失败但仍有成功 ⇒ `warning`（部分失败，需要人看一眼）；
    · 全部失败（成功数为 0 且失败数 > 0）⇒ `error`（"完成"不能吞掉全失败）。

    调用方按事件载荷算出**成功数/失败数**再调用（不在这里猜字段名，避免各事件口径漂移）。
    """
    if failed <= 0:
        return "info"
    return "error" if success <= 0 else "warning"


# 正文只列失败对象 topN（去重保序）；完整明细仍由 blocks/落库列承载。
def failed_top_numbers(data: dict, limit: int = 3) -> list[str]:
    """从载荷 `failed_items` 取失败对象**标准号**（去重、保序、topN）。

    正文只列 topN 是既定口径（`_builders_archive` 已用同一规则）；明细本体仍在
    `blocks`/`failed_items` 落库列里，正文压缩不丢信息。
    """
    seen: set[str] = set()
    numbers: list[str] = []
    for item in data.get("failed_items") or []:
        if not isinstance(item, dict):
            continue
        number = str(item.get("standard_number") or "").strip()
        if not number or number in seen:
            continue
        seen.add(number)
        numbers.append(number)
        if len(numbers) >= limit:
            break
    return numbers
