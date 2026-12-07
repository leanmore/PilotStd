#!/usr/bin/env python3
# 模块：脚本/门禁—能力书测量块校验（G-059 拆分件，守 G-010）
"""能力书 `status.measurement_a/b` 测量块校验（`scripts/check_site_capabilities.py` 的拆分件）。

v0.272.0 起测量字段从 `measurement_round1/2` 改为 `measurement_a/b`（按 `finished_at` 排序：
a=较早、b=较晚，字段名不暗示先后），每块带 `run_id`/`started_at`/`finished_at`/`inferred` +
计数 + `sample_size`/`measured_at`。本模块只做纯数据校验（无 AST/无网络/不 import pilotstd），
由门禁主文件调用；拆分目的：主文件有效代码行控制（G-010），逻辑与错误文案不变。
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

logger = logging.getLogger("check_site_capabilities")

#: v0.272.0 测量块字段名（按时间较早/较晚；字段名不暗示先后）
MEASUREMENT_BLOCK_KEYS = ("measurement_a", "measurement_b")
#: 已废弃字段名（只能出现在历史文档/旧卷；仓库能力书必须迁移）
LEGACY_MEASUREMENT_KEYS = ("measurement_round1", "measurement_round2")


def _parse_iso(value: Any) -> datetime | None:
    """解析带时区的 ISO 8601（用于测量块时间戳）；非法返回 None。"""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        # i18n-allow: 门禁内部诊断日志（非 UI 文案）
        logger.info("测量块时间戳不是 ISO 8601（按非法处理）: %r", value)
        return None
    return parsed if parsed.tzinfo is not None else None


def _check_measurement_block(block: Any, site_id: str, block_name: str, violations: list[str]) -> datetime | None:
    """校验单个测量块（run_id/时间戳/inferred/计数/样本量/实测日期）；返回 finished_at。"""
    prefix = f"[{site_id}] status.{block_name}"
    if not isinstance(block, dict):
        violations.append(f"{prefix} 必须是映射（run_id/started_at/finished_at/inferred/计数）")
        return None
    if not isinstance(block.get("run_id"), str) or not block.get("run_id"):
        violations.append(f"{prefix}.run_id 必须是非空字符串（实测来源标识）")
    started = _parse_iso(block.get("started_at"))
    finished = _parse_iso(block.get("finished_at"))
    if started is None:
        violations.append(f"{prefix}.started_at 必须是带时区的 ISO 8601")
    if finished is None:
        violations.append(f"{prefix}.finished_at 必须是带时区的 ISO 8601")
    if not isinstance(block.get("inferred"), bool):
        violations.append(f"{prefix}.inferred 必须是布尔（时间戳是否由运行记录推导）")
    for key in ("exact", "semi", "miss"):
        value = block.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            violations.append(f"{prefix}.{key} 必须是非负整数（当前 {value!r}）")
    for key in ("name_hit", "name_miss"):
        value = block.get(key)
        if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 0):
            violations.append(f"{prefix}.{key} 必须是非负整数（当前 {value!r}）")
    sample = block.get("sample_size")
    if isinstance(sample, bool) or not isinstance(sample, int) or sample < 0:
        violations.append(f"{prefix}.sample_size 必须是非负整数（当前 {sample!r}）")
    measured_at = block.get("measured_at")
    try:
        date.fromisoformat(str(measured_at))
    except ValueError:
        violations.append(f"{prefix}.measured_at 必须是 YYYY-MM-DD（当前 {measured_at!r}）")
    return finished


def check_measurement_blocks(entry: dict[str, Any], site_id: str, violations: list[str]) -> None:
    """校验 `status.measurement_a/b`：旧字段名必须迁移，块结构合法，a 的时间早于 b。"""
    status = entry.get("status") or {}
    legacy = [key for key in LEGACY_MEASUREMENT_KEYS if key in status]
    if legacy:
        violations.append(
            f"[{site_id}] 旧测量字段 {legacy} 已废弃：必须迁移为 measurement_a/measurement_b（按时间较早/较晚）"
        )
    if status.get("measurement_status") != "measured":
        return
    finished: dict[str, datetime | None] = {}
    for block_name in MEASUREMENT_BLOCK_KEYS:
        block = status.get(block_name)
        if block is None:
            violations.append(f"[{site_id}] measurement_status=measured 但缺 status.{block_name}")
            continue
        finished[block_name] = _check_measurement_block(block, site_id, block_name, violations)
    first, second = finished.get("measurement_a"), finished.get("measurement_b")
    if first is not None and second is not None and first > second:
        violations.append(
            f"[{site_id}] measurement_a.finished_at 晚于 measurement_b（a 必须是较早一轮，按时间而非字段名排序）"
        )


__all__ = ["LEGACY_MEASUREMENT_KEYS", "MEASUREMENT_BLOCK_KEYS", "check_measurement_blocks"]
