# 模块：项目/核心—有效性标准名称静默回填（L2 实时查询补齐）
"""`standard_validity.std_name` 的静默 L2 名称回填器。

背景（2026-12-03，生产实测）
-------------------------
`standard_validity` 共 1196 行，其中 146 行在 `announcement_record` / `file_index` /
`download_queue` / `standards` 四源均无名称（v82 迁移只能补四源）。既有检查轮次按
`validity.check_ratio` 抽样，这 146 行里很多不会进入检查窗口 ⇒ `std_name` 长期为空。

本模块补最后一跳：按 `last_checked_at` 从旧到新取空名行，用与
`ValidityChecker._check_l2` **同一口径**的 `query_engine.query_standards(...)` 实时查询，
命中即调 `validity_checker_support.write_std_name()` 补写（只填空、不覆盖人工名称）。

边界（用户已拍板：自动 L2 轮询补齐；抓不到保留「（名称未获取）」）
-----------------------------------------------------------------
- **只补名**：不改 `status` / `next_check_at` / 计数，不做替代标准入库等副作用；
- **静默**：不发任何通知事件；失败只记系统日志并降级，展示端继续显示「（名称未获取）」；
- **不中断**：单条解析/查询异常只计数，整体有总预算超时保护，剩余行下一轮继续；
- **幂等**：写成功后 `std_name` 非空，下一轮自然从选取集合中出队。
"""

from __future__ import annotations

import logging
import time
from typing import Any

from .std_utils import parse_std_number
from .validity_checker_support import row_get, write_std_name

logger = logging.getLogger(__name__)

_TABLE = "standard_validity"
# 选取空名行：最久未检查/从未检查优先；`created_at` 作稳定次序。
# 写成功即非空出队；仍为空的行（不可解析/查询无名称）下一轮继续尝试。
_SELECT_SQL = (
    f"SELECT standard_number FROM {_TABLE}"
    " WHERE COALESCE(std_name,'')=''"
    " ORDER BY last_checked_at ASC NULLS FIRST, created_at ASC"
    " LIMIT ?"
)
_COUNT_EMPTY_SQL = f"SELECT COUNT(*) AS cnt FROM {_TABLE} WHERE COALESCE(std_name,'')=''"
_DEFAULT_TIMEOUT_SECONDS = 900.0
_MAX_SAMPLES = 10
# L2 结果名称字段优先级（`QueryResult.standard_name` 为主；`found_name` 兼容旧结果字典）。
_RESULT_NAME_FIELDS = ("standard_name", "found_name", "name")


def _result_name(result: Any) -> str:
    """从单条 L2 查询结果取名称（兼容对象/字典；全空返回空串）。"""
    for field in _RESULT_NAME_FIELDS:
        value = result.get(field) if isinstance(result, dict) else getattr(result, field, "")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _query_standard_name(query_engine: Any, parsed: dict[str, Any]) -> str:
    """按 `ValidityChecker._check_l2` 同款入参查一次名称；网络异常向上抛给调用方降级。"""
    results = query_engine.query_standards([(parsed["code"], parsed["number"], parsed.get("year", 0), "", None, "")])
    if not results:
        return ""
    return _result_name(results[0])


def _pause(batch_interval: float) -> None:
    """行间节流（非正值不等待；避免空跑时也占用时间预算）。"""
    if batch_interval > 0:
        time.sleep(batch_interval)


def _append_sample(samples: list[dict[str, str]], standard_number: str, name: str, status: str) -> None:
    """记录前若干条样本供汇总日志排查（数量封顶，不逐条刷屏）。"""
    if len(samples) < _MAX_SAMPLES:
        samples.append({"standard_number": standard_number, "name": name, "status": status})


def _count_empty(db: Any) -> int | None:
    """统计仍无名称的行数；查询失败返回 `None`（只影响日志，不影响回填结果）。"""
    try:
        row = db.fetchone(_COUNT_EMPTY_SQL)
    except Exception as exc:  # noqa: BLE001 — 计数失败只降级为未知，不阻断已完成的回填
        # i18n-allow: 内部日志
        logger.warning("名称回填: 统计剩余空名行失败: %s", exc)
        return None
    return int(row_get(row, "cnt", 0) or 0)


def _new_stats(dry_run: bool, samples: list[dict[str, str]]) -> dict[str, Any]:
    """初始化统计字典（字段固定，调用方只做增量累加）。"""
    return {
        "checked": 0,
        "found": 0,
        "missing": 0,
        "failed": 0,
        "remaining": None,
        "selected": 0,
        "timed_out": False,
        "dry_run": bool(dry_run),
        "samples": samples,
        "elapsed_ms": 0,
        "skipped": "",
    }


def _skip_without_engine(db: Any, stats: dict[str, Any], started: float) -> dict[str, Any]:
    """无 L2 引擎时跳过本轮（仍统计剩余空名量，供运维观测）。"""
    stats["skipped"] = "no_query_engine"
    if db is not None:
        stats["remaining"] = _count_empty(db)
    stats["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    # i18n-allow: 内部日志
    logger.info("有效性名称回填跳过: 无 L2 查询引擎，剩余空名 %s 行", stats["remaining"])
    return stats


def _backfill_one_row(db: Any, query_engine: Any, standard_number: str, dry_run: bool) -> tuple[str, str]:
    """处理单条空名行，返回 `(结果类别, 名称)`；名称仅在命中时非空。

    结果类别：`found`（命中并补写）/`missing`（查询无名称）/`unparsable`（编号不可解析）/
    `parse_failed`、`query_failed`（解析/查询异常）。单条异常只降级为本行失败，绝不向上抛。
    """
    try:
        parsed = parse_std_number(standard_number)
    except Exception as exc:  # noqa: BLE001 — 单条解析异常只降级，不中断整轮
        # i18n-allow: 内部日志
        logger.warning("名称回填: 标准号解析异常 %s: %s", standard_number, exc)
        return "parse_failed", ""
    if not parsed:
        return "unparsable", ""
    try:
        name = _query_standard_name(query_engine, parsed)
    except Exception as exc:  # noqa: BLE001 — 单条网络异常只降级，不中断整轮
        # i18n-allow: 内部日志
        logger.warning("名称回填: L2 查询失败 %s: %s", standard_number, exc)
        return "query_failed", ""
    if not name:
        return "missing", ""
    if not dry_run:
        write_std_name(db, standard_number, name)
    return "found", name


def _apply_row_outcome(
    stats: dict[str, Any],
    samples: list[dict[str, str]],
    standard_number: str,
    outcome: str,
    name: str,
) -> None:
    """把单条结果计入统计与样本（`found`/`missing`，其余类别按失败计）。"""
    if outcome == "found":
        stats["found"] += 1
    elif outcome == "missing":
        stats["missing"] += 1
    else:
        stats["failed"] += 1
    _append_sample(samples, standard_number, name, outcome)


def _log_summary(stats: dict[str, Any], samples: list[dict[str, str]]) -> None:
    """只打一条汇总（不逐条刷屏）：找到/缺失/失败/剩余 + 前几条样本。"""
    logger.info(  # i18n-allow: 内部日志
        "有效性名称回填完成: selected=%d checked=%d found=%d missing=%d failed=%d"
        " remaining=%s timed_out=%s dry_run=%s elapsed_ms=%d samples=%s",
        stats["selected"],
        stats["checked"],
        stats["found"],
        stats["missing"],
        stats["failed"],
        stats["remaining"],
        stats["timed_out"],
        stats["dry_run"],
        stats["elapsed_ms"],
        samples,
    )


def backfill_missing_names(
    db: Any,
    query_engine: Any = None,
    limit: int = 50,
    timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    batch_interval: float = 0.0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """执行一轮静默名称回填，返回统计 `{checked, found, missing, failed, ...}`。

    - 选行：空名行按 `last_checked_at` 升序（`NULLS FIRST`）取 `limit` 条，最多处理一轮；
    - 单条：`parse_std_number` 校验 → `query_engine.query_standards(...)` 取名称 →
      非空且非 `dry_run` 时 `write_std_name`（只填空白，不覆盖已有名称）；
    - 预算：`timeout_seconds > 0` 时总耗时到达预算即停止，返回 `timed_out=True`；
    - `dry_run=True` 仍会查询但不写库（供运维先看命中率）；
    - 不发通知、不改状态；`query_engine` 为空时直接返回 `skipped="no_query_engine"`。
    """
    started = time.monotonic()
    samples: list[dict[str, str]] = []
    stats = _new_stats(dry_run, samples)
    if query_engine is None:
        return _skip_without_engine(db, stats, started)
    rows = db.fetchall(_SELECT_SQL, (max(0, int(limit)),))
    stats["selected"] = len(rows)
    for row in rows:
        if timeout_seconds > 0 and time.monotonic() - started >= timeout_seconds:
            stats["timed_out"] = True
            break
        standard_number = str(row_get(row, "standard_number") or "").strip()
        if not standard_number:
            continue
        stats["checked"] += 1
        outcome, name = _backfill_one_row(db, query_engine, standard_number, dry_run)
        _apply_row_outcome(stats, samples, standard_number, outcome, name)
        _pause(batch_interval)
    stats["remaining"] = _count_empty(db)
    stats["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    _log_summary(stats, samples)
    return stats


def record_task_outcome(stats: dict[str, Any]) -> None:
    """把一轮统计写入任务历史上下文（**只允许在 `observe_task_run` 块内调用**）。

    调度器负责包裹观测上下文；本函数只做「跳过标记 + 计数」，避免把任务历史的
    写入口径散落在调度器里。手动入口（运维直接调 `backfill_missing_names`）不经过这里。
    """
    from .task_status import mark_task_counts, mark_task_skipped

    if stats.get("skipped"):
        mark_task_skipped(str(stats.get("skipped")))
    mark_task_counts(
        processed=int(stats.get("checked", 0) or 0),
        succeeded=int(stats.get("found", 0) or 0),
        failed=int(stats.get("failed", 0) or 0),
        skipped=int(stats.get("missing", 0) or 0),
    )


def run_scheduled_backfill(db: Any = None, query_engine: Any = None, config: Any = None) -> dict[str, Any]:
    """调度器/运维入口：按配置执行一轮（关闭时返回 skipped，不写任何数据）。

    配置项（`pilotstd/core/config/defaults.py`）：`validity.name_backfill_enabled` /
    `validity.name_backfill_limit` / `validity.name_backfill_interval_hours`；
    行间节流复用 `validity.batch_interval`（与有效性检查同一口径）。
    """
    from .config import ConfigManager

    cfg = config if config is not None else ConfigManager()
    if not bool(cfg.get("validity.name_backfill_enabled", True)):
        return {
            "skipped": "disabled",
            "checked": 0,
            "found": 0,
            "missing": 0,
            "failed": 0,
            "elapsed_ms": 0,
            "dry_run": False,
            "samples": [],
            "remaining": None,
        }
    limit = max(1, int(cfg.get("validity.name_backfill_limit", 50) or 50))
    batch_interval = float(cfg.get("validity.batch_interval", 5) or 0)
    if query_engine is None:
        return backfill_missing_names(db, query_engine=None, limit=limit)
    if db is None:
        from .config import get_db_path
        from .db import Database

        db = Database(get_db_path())
    return backfill_missing_names(
        db,
        query_engine=query_engine,
        limit=limit,
        batch_interval=batch_interval,
    )
