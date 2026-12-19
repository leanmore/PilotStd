# 模块：项目/核心—有效性标准名称静默回填（L2 实时查询 + 轮转补齐）
"""`standard_validity.std_name` 的静默 L2 名称回填器。

背景（2026-12-03，生产实测）
-------------------------
`standard_validity` 共 1196 行，其中 146 行在 `announcement_record` / `file_index` /
`download_queue` / `standards` 四源均无名称（v82 迁移只能补四源）。既有检查轮次按
`validity.check_ratio` 抽样，这 146 行里很多不会进入检查窗口 ⇒ `std_name` 长期为空。

本模块补最后一跳：按「上次尝试时间」轮转取空名行，用与
`ValidityChecker._check_l2` **同一口径**的 `query_engine.query_standards(...)` 实时查询，
命中即调 `validity_checker_support.write_std_name()` 补写（只填空、不覆盖人工名称）。

入参口径（v0.262.0，2026-12-04 生产实证修复）
-------------------------------------------
v0.261.0 生产轮转已生效（`name_backfill_attempted_at` 正常推进、每轮换批），但连续多轮
`found=0 / missing=50`。抽样验证：这些行的标准号经正常查询 API 都能拿到名称（如
`GB/T 5293-1999`、`TSG Z 001-2020`），说明不是网络/站点问题，而是回填调用的**标准号编码传错**。
根因：`_query_standard_name` 传 `parsed["code"]`（去斜杠 `GBT`/`NBT`）且只传 6 元组，
适配器拼出的检索词 `GBT 5293-1999` 匹配不到站点上的 `GB/T 5293-1999`；TSG/DB 系列还丢
`num_prefix`。现统一走 `validity_checker_support.build_l2_query_item()`（`raw_code` 优先 + 7 元组），
与生产正常查询路径 `manager/scheduled_service.query_by_numbers` 同口径。

轮转（v83，2026-12-03 生产实证修复）
----------------------------------
v0.259.0 生产连续三轮 `processed_count=50, succeeded_count=0, failed_count=0,
skipped_count=50`、`summary="处理 50 条，全部成功"`、约 7 分钟/轮——选行只按
`last_checked_at ASC NULLS FIRST, created_at ASC`，而**只有查到名称才会让行出队**：
队头 50 条（多为 2026-07 创建、`last_checked_at=NULL` 的旧行）L2 查不到名称 ⇒ 每轮重复
处理同一批，364 条空名行被永久饿死。修复：v83 增 `name_backfill_attempted_at`，选行改为
「从未尝试优先 → 按 attempted_at 最久优先重试」（`... ORDER BY name_backfill_attempted_at
ASC NULLS FIRST, last_checked_at ASC NULLS FIRST, created_at ASC`），且**每条尝试后都推进**
该时间戳（无论 found/missing/failed/不可解析），因此第二轮必然选到不同的下一批；一个完整
循环（364 条按 50/轮 ≈ 8 轮 ≈ 2 天）走完后才进入重试轮。

边界（用户已拍板：自动 L2 轮询补齐；抓不到保留「（名称未获取）」）
-----------------------------------------------------------------
- **只补名**：不改 `status` / `next_check_at` / 计数，不做替代标准入库等副作用；
- **静默**：不发任何通知事件；失败只记系统日志并降级，展示端继续显示「（名称未获取）」；
- **不中断**：单条解析/查询异常只计数，整体有总预算超时保护，剩余行下一轮继续；
- **轮转幂等**：补名成功 → `std_name` 非空出队；查不到的行走队尾，循环一圈后再试。
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any

from .std_utils import parse_std_number
from .validity_checker_support import query_l2_candidates, row_get, write_std_name
from .validity_part_family import (
    REASON_INDEX_MISSING_PART,
    REASON_NOT_PART_SERIES,
    REASON_SUB_PART_NAME_UNRESOLVABLE,
    STD_NAME_SOURCE_SUB_PART_INFERRED,
    infer_part_family_name,
)

logger = logging.getLogger(__name__)

# 分部族名回填结果（v0.267.0）：命中 `.1` 且族名可推导 → 写族名 + 来源标记；
# 命中但名称无「第N部分…」后缀 → 不写（sub_part_name_unresolvable）；候选未命中 →
# index_missing_part。三者都必须进 stats/日志（用户要求：不静默失败）。
_OUTCOME_FOUND_PART_INFERRED = "found_part_inferred"
_PART_REASON_OUTCOMES = (REASON_INDEX_MISSING_PART, REASON_SUB_PART_NAME_UNRESOLVABLE)

_TABLE = "standard_validity"
# 轮转选行分两阶段（v83，2026-12-03 生产实证修复）：
# ① **首轮尝试**：只选 `name_backfill_attempted_at IS NULL` 的行（一个循环内不重复查询）；
# ② **重试轮**：全部行都尝试过一轮后，按 attempted_at 最久优先重试（NULLS FIRST 兜底）。
# 这样 364 条空名行先 50/轮各试一次（≈8 轮≈2 天），再进入重试循环，队头不再永久饥饿。
_SELECT_FIRST_SQL = (
    f"SELECT id, standard_number FROM {_TABLE}"
    " WHERE COALESCE(std_name,'')='' AND name_backfill_attempted_at IS NULL"
    " ORDER BY last_checked_at ASC NULLS FIRST, created_at ASC"
    " LIMIT ?"
)
_SELECT_RETRY_SQL = (
    f"SELECT id, standard_number FROM {_TABLE}"
    " WHERE COALESCE(std_name,'')=''"
    " ORDER BY name_backfill_attempted_at ASC NULLS FIRST,"
    " last_checked_at ASC NULLS FIRST, created_at ASC"
    " LIMIT ?"
)
# 每条尝试后推进轮转时间戳（按 id 精确更新本批 selected 行，不动其它行）。
_ATTEMPTED_UPDATE_SQL = f"UPDATE {_TABLE} SET name_backfill_attempted_at=? WHERE id=?"
_COUNT_EMPTY_SQL = f"SELECT COUNT(*) AS cnt FROM {_TABLE} WHERE COALESCE(std_name,'')=''"
# 单轮回填的总耗时预算默认 900 秒；到点后循环 break，已尝试的行推进 attempted_at，未处理的行不推进、下一轮仍优先。
# 这是给调度任务和外部站点查询设时间上限，具体为何取 15 分钟待作者确认。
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
    """按 L2 唯一入参口径查一次名称；网络异常向上抛给调用方降级。

    v0.262.0 根因修复：条目必须由 `build_l2_query_item(parsed)` 构造——`logical_code` 用
    `raw_code`（`GB/T`/`DB35/T`）而非去斜杠的 `code`，且带 `part/num_prefix/num_suffix` 的
    7 元组。此前手写 `(parsed["code"], ..., None, "")` 会让适配器拼出 `GBT 5293-1999`
    这类检索词，站点上只有 `GB/T 5293-1999` ⇒ 连续多轮 `found=0 / missing=50`。

    v0.265.0 别名归一：改走 `query_l2_candidates()`——先原始写法、再 canonical、再家族变体，
    **查到即止**（总量 ≤3 次）；站点若收录别名写法即可命中（生产 dry-run 显示部分别名行
    站点仍未收录，属覆盖问题，见 75 条报告）。
    """
    results = query_l2_candidates(query_engine, parsed)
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
        "attempted": 0,
        "remaining": None,
        "selected": 0,
        "timed_out": False,
        "dry_run": bool(dry_run),
        "samples": samples,
        "elapsed_ms": 0,
        "skipped": "",
        # v0.267.0 分部族名回填：命中并写族名数 + 按原因码计数的可见统计
        "part_inferred": 0,
        "reason_codes": {},
        # v0.270.2（2026-12-06）：失败结果类别计数，保证任务摘要/历史可见失败原因
        "failed_reasons": {},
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


def _backfill_part_family(
    db: Any, query_engine: Any, standard_number: str, parsed: dict[str, Any], dry_run: bool
) -> tuple[str, str]:
    """基号查不到名称后的**有界**分部候选（仅 `.1`）：命中写族名 + 来源标记。

    返回 `(结果类别, 名称)`：
    - `found_part_inferred`：`.1` 命中且族名可推导，已写族名（dry_run 不写）；
    - `missing`：非分部语义白名单（不发请求、不记原因），或候选未命中；
    - `index_missing_part`：分部语义候选未命中（原因码进 stats/日志，不静默）；
    - `sub_part_name_unresolvable`：候选命中但名称无「第N部分…」后缀 ⇒ **不写**；
    - `query_failed`：候选查询异常（按失败计数，与本行其它查询异常同口径）。
    """
    try:
        family, _matched, reason = infer_part_family_name(query_engine, parsed)
    except Exception as exc:  # noqa: BLE001 — 单条候选查询异常只降级本行
        # i18n-allow: 内部日志
        logger.warning("名称回填: 分部候选查询失败 %s: %s", standard_number, exc)
        return "query_failed", ""
    if reason == REASON_NOT_PART_SERIES:
        return "missing", ""
    if reason:
        return reason, ""
    if not dry_run:
        write_std_name(
            db,
            standard_number,
            family,
            source=STD_NAME_SOURCE_SUB_PART_INFERRED,
        )
    return _OUTCOME_FOUND_PART_INFERRED, family


def _backfill_one_row(db: Any, query_engine: Any, standard_number: str, dry_run: bool) -> tuple[str, str]:
    """处理单条空名行，返回 `(结果类别, 名称)`；名称仅在命中时非空。

    结果类别：`found`（命中并补写）/`found_part_inferred`（`.1` 候选命中后写族名）/
    `missing`（查询无名称）/`index_missing_part`、`sub_part_name_unresolvable`（分部候选
    未命中/族名不可推导）/`unparsable`（编号不可解析）/`parse_failed`、`query_failed`
    （解析/查询异常）。单条异常只降级为本行失败，绝不向上抛。
    """
    try:
        parsed = parse_std_number(standard_number)
    except Exception as exc:  # noqa: BLE001 — 单条解析异常只降级，不中断整轮
        # i18n-allow: 内部日志
        logger.warning("名称回填: 标准号解析异常 %s: %s", standard_number, exc)
        return "parse_failed", ""
    if not parsed:
        # i18n-allow: 内部日志
        logger.warning("名称回填: 标准号不可解析，计入失败并留原因: %s", standard_number)
        return "unparsable", ""
    try:
        name = _query_standard_name(query_engine, parsed)
    except Exception as exc:  # noqa: BLE001 — 单条网络异常只降级，不中断整轮
        # i18n-allow: 内部日志
        logger.warning("名称回填: L2 查询失败 %s: %s", standard_number, exc)
        return "query_failed", ""
    if not name:
        return _backfill_part_family(db, query_engine, standard_number, parsed, dry_run)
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
    """把单条结果计入统计与样本。

    守恒口径（与 `record_task_outcome` 一致）：`checked == found + missing + failed`；
    `found` 含 `found_part_inferred`（写族名也是补名成功）；分部候选未命中/族名不可推导
    计入 `missing` + 原因码计数（**不静默**，task summary 与日志可见）。
    """
    reason_codes: dict[str, int] = stats["reason_codes"]
    if outcome in ("found", _OUTCOME_FOUND_PART_INFERRED):
        stats["found"] += 1
        if outcome == _OUTCOME_FOUND_PART_INFERRED:
            stats["part_inferred"] += 1
        sample_status = "found"
    elif outcome == "missing":
        stats["missing"] += 1
        sample_status = "missing"
    elif outcome in _PART_REASON_OUTCOMES:
        stats["missing"] += 1
        reason_codes[outcome] = reason_codes.get(outcome, 0) + 1
        sample_status = "missing"
    else:
        stats["failed"] += 1
        failed_reasons = stats.setdefault("failed_reasons", {})
        failed_reasons[outcome] = failed_reasons.get(outcome, 0) + 1
        sample_status = outcome
    _append_sample(samples, standard_number, name, sample_status)


def _now_iso() -> str:
    """当前 UTC 时间（ISO 8601 带时区偏移），写入 `name_backfill_attempted_at`。"""
    return datetime.now(timezone.utc).isoformat()


def _select_batch(db: Any, limit: int) -> list[dict[str, Any]]:
    """选本轮批次：优先「从未尝试」的行；一个循环全部试过后才进入重试轮。"""
    rows: list[dict[str, Any]] = db.fetchall(_SELECT_FIRST_SQL, (limit,))
    if rows:
        return rows
    retry_rows: list[dict[str, Any]] = db.fetchall(_SELECT_RETRY_SQL, (limit,))
    return retry_rows


def _flush_attempts(db: Any, attempted_ids: list[int], dry_run: bool) -> int:
    """批量推进本轮已尝试行的轮转时间戳（单次 `executemany` = 同一事务）。

    - `dry_run=True` 或没有已尝试行 ⇒ 不写库、返回 0（dry-run 只读边界）；
    - 只更新本批 selected 的 id，不动其它行（超时未处理的行保持 NULL，下一轮仍优先）；
    - 写失败降级为 WARNING（下一轮会重复本轮批次，但不会把整轮结果丢弃）。
    """
    if dry_run or not attempted_ids:
        return 0
    attempted_at = _now_iso()
    try:
        db.executemany(_ATTEMPTED_UPDATE_SQL, [(attempted_at, row_id) for row_id in attempted_ids])
    except Exception as exc:  # noqa: BLE001 — 轮转时间戳写失败不阻断已完成的补名
        # i18n-allow: 内部日志
        logger.warning("名称回填: 推进 name_backfill_attempted_at 失败（轮转可能退化）: %s", exc)
        return 0
    return len(attempted_ids)


def _log_summary(stats: dict[str, Any], samples: list[dict[str, str]]) -> None:
    """只打一条汇总（不逐条刷屏）：找到/缺失/失败/尝试/剩余/分部族名 + 前几条样本。"""
    logger.info(  # i18n-allow: 内部日志
        "有效性名称回填完成: selected=%d checked=%d attempted=%d found=%d missing=%d failed=%d"
        " part_inferred=%d reason_codes=%s remaining=%s timed_out=%s dry_run=%s elapsed_ms=%d samples=%s",
        stats["selected"],
        stats["checked"],
        stats["attempted"],
        stats["found"],
        stats["missing"],
        stats["failed"],
        stats.get("part_inferred", 0),
        stats.get("reason_codes") or {},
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

    - 选行：先取 `name_backfill_attempted_at IS NULL` 的空名行（按 `last_checked_at` /
      `created_at` 升序，`NULLS FIRST`）；全部行都尝试过一轮后才按 `attempted_at` 最久优先
      重试（`ORDER BY name_backfill_attempted_at ASC NULLS FIRST, last_checked_at ASC
      NULLS FIRST, created_at ASC`）。每条尝试后推进 `attempted_at`，因此下一轮选不同批次；
    - 单条：`parse_std_number` 校验 → `query_engine.query_standards(...)` 取名称 →
      非空且非 `dry_run` 时 `write_std_name`（只填空白，不覆盖已有名称）；
    - 预算：`timeout_seconds > 0` 时总耗时到达预算即停止，返回 `timed_out=True`
      （未处理的行**不推进** attempted_at，下一轮仍优先）；
    - `dry_run=True` 仍会查询但不写库（既不写 `std_name` 也不推进 attempted_at）；
    - 不发通知、不改状态；`query_engine` 为空时直接返回 `skipped="no_query_engine"`。
    """
    started = time.monotonic()
    samples: list[dict[str, str]] = []
    stats = _new_stats(dry_run, samples)
    if query_engine is None:
        return _skip_without_engine(db, stats, started)
    rows = _select_batch(db, max(0, int(limit)))
    stats["selected"] = len(rows)
    attempted_ids: list[int] = []
    try:
        for row in rows:
            if timeout_seconds > 0 and time.monotonic() - started >= timeout_seconds:
                stats["timed_out"] = True
                break
            row_id = row_get(row, "id")
            if row_id is not None:
                attempted_ids.append(int(row_id))
            standard_number = str(row_get(row, "standard_number") or "").strip()
            if not standard_number:
                # 空标准号无法解析/查询，同样推进 attempted_at，避免永久占据队头
                continue
            stats["checked"] += 1
            outcome, name = _backfill_one_row(db, query_engine, standard_number, dry_run)
            _apply_row_outcome(stats, samples, standard_number, outcome, name)
            _pause(batch_interval)
    finally:
        # 批量推进放在 finally：超时/异常中断时，已尝试的行也正常换批
        stats["attempted"] = _flush_attempts(db, attempted_ids, dry_run)
    stats["remaining"] = _count_empty(db)
    stats["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    _log_summary(stats, samples)
    return stats


def _summary_text(stats: dict[str, Any]) -> str:
    """生成任务历史的可读摘要（模板在三语词典 `task_run.summary.name_backfill`）。

    v0.267.0：分部候选未命中/族名不可推导时追加原因条款（`index_missing_part` /
    `sub_part_name_unresolvable`），保证「候选失败不静默」在任务历史里可见。
    """
    from ..i18n import t

    remaining = stats.get("remaining")
    summary = t("task_run.summary.name_backfill").format(
        processed=int(stats.get("checked", 0) or 0),
        found=int(stats.get("found", 0) or 0),
        missing=int(stats.get("missing", 0) or 0),
        failed=int(stats.get("failed", 0) or 0),
        remaining="-" if remaining is None else int(remaining),
    )
    reason_codes = stats.get("reason_codes") or {}
    if reason_codes:
        summary += t("task_run.summary.name_backfill_reasons").format(
            index_missing_part=int(reason_codes.get(REASON_INDEX_MISSING_PART, 0) or 0),
            sub_part_name_unresolvable=int(reason_codes.get(REASON_SUB_PART_NAME_UNRESOLVABLE, 0) or 0),
        )
    failed_reasons = stats.get("failed_reasons") or {}
    if failed_reasons:
        reasons = ", ".join(f"{key}={value}" for key, value in sorted(failed_reasons.items()))
        summary += t("task_run.summary.name_backfill_failed_reasons").format(reasons=reasons)
    return summary


def record_task_outcome(stats: dict[str, Any]) -> None:
    """把一轮统计写入任务历史上下文（**只允许在 `observe_task_run` 块内调用**）。

    调度器负责包裹观测上下文；本函数只做「跳过标记 + 计数 + 摘要」，避免把任务历史的
    写入口径散落在调度器里。手动入口（运维直接调 `backfill_missing_names`）不经过这里。

    计数口径（v0.261.0 起，消除「全部成功」误导；v0.267.0 起含分部族名回填）：
    - `succeeded = found`（真正补到名称的行，**含** `.1` 候选命中后写族名的行）；
    - `failed = failed`（解析/查询异常行，框架据此判定 `partial`）；
    - `skipped = missing`（L2 无名称；含分部候选未命中/族名不可推导，原因码进摘要）；
    - **严格守恒**：`processed == succeeded + failed + skipped`，
      与摘要「补名 X / 无名称 Y / 失败 Z / 剩余 N」一一对应。
    """
    from .task_status import mark_task_counts, mark_task_skipped

    if stats.get("skipped"):
        mark_task_skipped(str(stats.get("skipped")))
    missing = int(stats.get("missing", 0) or 0)
    failed = int(stats.get("failed", 0) or 0)
    mark_task_counts(
        processed=int(stats.get("checked", 0) or 0),
        succeeded=int(stats.get("found", 0) or 0),
        failed=failed,
        skipped=missing,
        summary=_summary_text(stats),
    )


def run_scheduled_backfill(db: Any = None, query_engine: Any = None, config: Any = None) -> dict[str, Any]:
    """调度器/运维入口：按配置执行一轮（关闭时返回 skipped，不写任何数据）。

    配置项（`pilotstd/core/config/defaults.py`）：`validity.name_backfill_enabled` /
    `validity.name_backfill_limit` / `validity.name_backfill_interval_hours`；
    行间节流复用 `validity.batch_interval`（与有效性检查同一口径）。
    """
    from .config import ConfigManager

    cfg = config if config is not None else ConfigManager()
    # 名称回填默认开启（defaults.py 中 validity.name_backfill_enabled=True），只补空名、不改状态；
    # 调度器在关闭时根本不注册该任务。
    # 直接调用本入口也会在这里提前返回 skipped='disabled' 的零统计：不查站点、不写 std_name/attempted_at，任务历史记
    # skipped 而不是失败。
    if not bool(cfg.get("validity.name_backfill_enabled", True)):
        return {
            "skipped": "disabled",
            "checked": 0,
            "found": 0,
            "missing": 0,
            "failed": 0,
            "attempted": 0,
            "elapsed_ms": 0,
            "dry_run": False,
            "samples": [],
            "remaining": None,
            "part_inferred": 0,
            "reason_codes": {},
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
