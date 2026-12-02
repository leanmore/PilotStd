# 模块：项目/核心/有效性检查辅助（名称回退链 + 旧库列兼容）
"""有效性检查的 DB 辅助：标准名称回退链与 `standard_validity` 列兼容探测。

## 为什么单独成模块
`validity_checker.py` 已顶到 G-010 的 500 有效行硬上限；名称解析（四源回退链）与
列探测都是**纯 DB 辅助**，与状态机判定无关，拆出后 `_validity_pipeline` 与
`validity_checker` 复用**同一实现**（避免"通知链路一条链、检查器另一条链"的口径漂移）。

## 名称回退链（2026-12-02 名称缺口修复，单一实现）
`announcement_record.std_name` → `file_index.std_name`（按逻辑代号/编号/年份/分册匹配）
→ `download_queue.standard_name` → `standards.name`（按逻辑代号唯一匹配）。
本轮 L2 查询结果名由调用方在链尾自行追加（它不在 DB 里）。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from .status import Status
from .std_utils import parse_std_number

logger = logging.getLogger(__name__)

_TABLE = "standard_validity"

# 名称回退链的查询上限：每个标准最多 4 次（公告/文件索引/下载队列/标准表）。
# 只在"确有变更"的少量条目上调用，因此不构成全量查询放大。


def row_get(row: Any, key: str, default: Any = None) -> Any:
    """兼容取列：`Database` 返回 dict、旧测试替身可能返回 sqlite3.Row/元组。"""
    if row is None:
        return default
    if hasattr(row, "get"):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return default


def _fetch_name(
    db: Any,
    sql: str,
    params: tuple[Any, ...],
    standard_number: str,
    log: logging.Logger,
) -> str:
    """执行单源名称查询；缺失/异常返回空串（任何一步失败都继续下一来源）。"""
    try:
        row = db.fetchone(sql, params)
    except Exception as exc:  # noqa: BLE001 — 单源查询失败降级为空（继续下一来源）
        # 名称查询失败属"降级为空"的既有路径；用 info（可见但不按失败告警）记录，
        # 与 v0.254 名称回退链统一口径；G-050 禁止新增 debug 吞错（不静默）。
        log.info("std_name lookup failed for %s: %s", standard_number, exc)
        return ""
    if not row:
        return ""
    value = row_get(row, "name")
    return str(value).strip() if isinstance(value, str) else ""


def lookup_announcement_name(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """公告记录名称（历史主来源）；查不到/异常返回空串。"""
    return _fetch_name(
        db,
        "SELECT std_name AS name FROM announcement_record"
        " WHERE standard_number=? AND COALESCE(std_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
        log or logger,
    )


def lookup_local_std_name(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """本地四源名称回退链（不含本轮 L2 结果）；全空返回空串。"""
    if not standard_number:
        return ""
    active_log = log or logger
    # ① 公告记录：历史主来源；命中即返回，避免多余查询。
    name = lookup_announcement_name(db, standard_number, active_log)
    if name:
        return name
    parsed: dict[str, Any] | None = None
    try:
        parsed = parse_std_number(standard_number)
    except Exception as exc:  # noqa: BLE001 — 解析失败只影响按编号匹配的来源
        active_log.info("std_name parse failed for %s: %s", standard_number, exc)
    # ② 本地文件索引：按逻辑代号/编号/年份/分册匹配，同标准多文件取最早一条。
    if parsed:
        sql = (
            "SELECT std_name AS name FROM file_index"
            " WHERE logical_code=? AND number=? AND year=? AND COALESCE(std_name,'')<>''"
        )
        params: list[Any] = [parsed["code"], parsed["number"], parsed.get("year", 0)]
        part = parsed.get("part")
        if isinstance(part, int) and part >= 0:
            sql += " AND part=?"
            params.append(part)
        name = _fetch_name(db, sql + " ORDER BY id LIMIT 1", tuple(params), standard_number, active_log)
        if name:
            return name
    # ③ 下载队列：待下载标准通常带网站名称。
    name = _fetch_name(
        db,
        "SELECT standard_name AS name FROM download_queue"
        " WHERE standard_number=? AND COALESCE(standard_name,'')<>'' LIMIT 1",
        (standard_number,),
        standard_number,
        active_log,
    )
    if name:
        return name
    # ④ 标准表：只有逻辑代号没有编号，按代号取首条非空名称。
    if parsed:
        return _fetch_name(
            db,
            "SELECT name FROM standards WHERE code=? AND COALESCE(name,'')<>'' ORDER BY id LIMIT 1",
            (parsed["code"],),
            standard_number,
            active_log,
        )
    return ""


def ensure_standard_validity_columns(db: Any) -> None:
    """幂等补 `last_changed_at`（历史）与 `std_name`（v82）列；旧库/测试替身兜底。

    迁移链正常情况下已建列；本函数只防"库版本落后于代码"时状态写入失败。
    """
    # 先读现有列，只补缺列（幂等；重复执行无副作用）。
    cols = [str(row_get(row, "name") or "") for row in db.fetchall(f"PRAGMA table_info({_TABLE})")]
    if "last_changed_at" not in cols:
        db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN last_changed_at TEXT")
        db.execute(f"UPDATE {_TABLE} SET last_changed_at = updated_at")
        logger.info("standard_validity 表已添加 last_changed_at 字段并回填")  # i18n-allow: 内部日志
    if "std_name" not in cols:
        db.execute(f"ALTER TABLE {_TABLE} ADD COLUMN std_name TEXT NOT NULL DEFAULT ''")
        logger.info("standard_validity 表已添加 std_name 字段（v82 兜底）")  # i18n-allow: 内部日志


def write_std_name(db: Any, standard_number: str, standard_name: str) -> None:
    """空名补写（**不覆盖已有非空**）；名称是展示元信息，写入失败只记警告日志。"""
    # 只填空：已有非空名称可能是人工修正，优先级高于自动解析。
    if not standard_name:
        return
    try:
        db.execute(
            f"UPDATE {_TABLE} SET std_name=? WHERE standard_number=? AND COALESCE(std_name,'')=''",
            (standard_name, standard_number),
        )
    except Exception as exc:  # noqa: BLE001 — 名称写入失败不得阻断状态写入
        # i18n-allow: 内部日志
        logger.warning("standard_validity std_name 写入失败: %s, error=%s", standard_number, exc)


def read_cached_announcement_status(
    db: Any, standard_number: str, log: logging.Logger | None = None
) -> str:
    """读 `announcement_match.result_json.status`（matcher 计算的结构化状态）。

    这是公告侧唯一的权威状态来源；`announcement_record` 没有公告类型/状态列，
    只靠名称关键词无法判断"废止"（2026-11-04 审计结论）。
    """
    active_log = log or logger
    row = None
    try:
        row = db.fetchone(
            "SELECT result_json FROM announcement_match"
            " WHERE standard_number=? ORDER BY cached_at DESC LIMIT 1",
            (standard_number,),
        )
    except Exception as exc:  # noqa: BLE001 — 读缓存失败按"无状态"处理，但必须留痕
        active_log.warning("read announcement_match status failed: %s (%s)", standard_number, exc)
    if not row or not row_get(row, "result_json"):
        return ""
    try:
        loaded = json.loads(row_get(row, "result_json"))
    except (TypeError, ValueError) as exc:
        active_log.warning("invalid announcement_match json: %s (%s)", standard_number, exc)
        return ""
    if not isinstance(loaded, dict):
        return ""
    return str(loaded.get("status") or "")


def name_says_abolished(std_name: str) -> bool:
    """名称里出现废止类词才算"废止"的正证据（保守判定，避免误杀）。"""
    name_lower = (std_name or "").lower()
    return any(
        keyword in name_lower
        for keyword in (
            Status.WITHDRAWN.value,
            Status.VOIDED.value,
            Status.SUPERSEDED.value,
            "abolished",
            "withdrawn",
            "obsolete",
        )
    )


def parallel_period_active(
    new_standard: str, implementation_date: str, log: logging.Logger | None = None
) -> bool:
    """新标准实施日前视为并行期；缺日期/解析失败时不阻塞搬移。"""
    if not new_standard or not implementation_date:
        return False
    try:
        impl = datetime.fromisoformat(str(implementation_date)[:10]).date()
    except (ValueError, TypeError) as exc:
        (log or logger).warning("parallel period date invalid: %s (%s)", implementation_date, exc)
        return False
    return impl > datetime.now(timezone.utc).date()
