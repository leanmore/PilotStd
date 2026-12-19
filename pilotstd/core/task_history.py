# 模块：项目/核心/_脚本
# 阶段2:定时任务执行历史持久化—写入数据库+自动清理+查询
# 阶段3（2026-11-29）:补 started_at/trigger，新增按 limit/offset 的分页查询与健康度取数

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Optional

from .audit import write_audit
from .config import get_db_path
from .db.database import Database
from .retention import build_result, merge_ranges, preview_sql
from .task_status import record_task_result

logger = logging.getLogger(__name__)

# 清理节流：每___次写入触发一次清理
_CLEANUP_EVERY_N = 10
_write_count = 0
_cleanup_lock = threading.Lock()

# 错误摘要截断长度（DB 与 API 同一口径，防止单条异常把行撑爆）
_MAX_ERROR_LEN = 1000
# 可读摘要长度（比错误摘要更短：摘要只给一行结论，明细仍看 error_message）
_MAX_SUMMARY_LEN = 500
# 原因码列长度：只允许 network/auth/timeout/data_missing/permission/unknown 这类短键
_REASON_MAX_LEN = 32
# 触发方式列长度：只允许 cron/manual/startup 这类短标识
_TRIGGER_MAX_LEN = 16
# 健康度默认取数上限：每任务保留 2000 条，20 个任务仍在内存可接受范围
_RECENT_RUNS_LIMIT = 50000

# 执行历史的读取列清单（含批次4新增维度；`SELECT *` 在跨版本库上会因列不一致漂移，
# 统一显式列名，读取端字段语义只有这一份）
_RUN_COLUMNS = (
    "id, task_name, status, error_message, started_at, finished_at, duration_ms, trigger,"
    " reason_code, summary, processed_count, succeeded_count, failed_count, skipped_count"
)

# 测试注入：允许外部设置数据库实例覆盖（仅用于测试）
_db_override: Optional[Database] = None
# 进程级 Database 缓存（按库路径）：避免每次写执行历史都新建 Database
# （v0.267.0：`Database.__init__` 会跑 pragma + 迁移 checksum + 新连接，后台线程/网络卷上
#  这条初始化路径比复用实例脆弱；缓存后写入只新建线程本地连接）。
# 测试通过 `_set_db_override()` 切换/恢复，切换时清空并关闭缓存实例。
_db_cache: dict[str, Database] = {}
_db_cache_lock = threading.Lock()


def _set_db_override(db: Optional[Database]) -> None:
    """设置 DB 覆盖实例（仅测试使用）。传 None 恢复默认（同时清空连接缓存）。"""
    global _db_override
    with _db_cache_lock:
        for cached in _db_cache.values():
            try:
                cached.close_all()
            except Exception as exc:  # noqa: BLE001 — 测试清理失败不影响用例语义
                logger.warning("close cached db failed: %s", exc)
        _db_cache.clear()
        _db_override = db


def _get_db() -> Database:
    """返回 DB 实例：优先测试覆盖，否则按路径缓存默认连接（线程安全）。"""
    if _db_override is not None:
        return _db_override
    path = get_db_path()
    with _db_cache_lock:
        db = _db_cache.get(path)
        if db is None:
            db = Database(path)
            _db_cache[path] = db
    return db


def reset_db_cache() -> None:
    """清空进程级 Database 缓存（测试/长期运行内存收口用）。"""
    with _db_cache_lock:
        for cached in _db_cache.values():
            try:
                cached.close_all()
            except Exception as exc:  # noqa: BLE001 — 缓存收口失败只留痕
                logger.warning("close cached db failed: %s", exc)
        _db_cache.clear()


def _build_record(
    task_name: str,
    status: str,
    error_message: Optional[str],
    duration_ms: Optional[int],
    started_at: Optional[str],
    trigger: str,
    reason_code: Optional[str],
    summary: Optional[str],
    counts: Optional[dict[str, Any]],
) -> dict[str, Any]:
    """把一次执行结果归一为 13 列记录（与 `task_execution_history` 列一一对应）。"""
    trigger_norm = (trigger or "cron").strip().lower()[:_TRIGGER_MAX_LEN] or "cron"
    if error_message is not None:
        error_message = str(error_message)[:_MAX_ERROR_LEN]
    reason_norm = (str(reason_code).strip()[:_REASON_MAX_LEN] or None) if reason_code else None
    summary_norm = (str(summary).strip()[:_MAX_SUMMARY_LEN] or None) if summary else None
    processed, succeeded, failed, skipped = _count_columns(counts)
    return {
        "task_name": task_name,
        "status": status,
        "error_message": error_message,
        "started_at": started_at,
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": duration_ms,
        "trigger": trigger_norm,
        "reason_code": reason_norm,
        "summary": summary_norm,
        "processed_count": processed,
        "succeeded_count": succeeded,
        "failed_count": failed,
        "skipped_count": skipped,
    }


def write_execution_record(
    task_name: str,
    status: str,
    error_message: Optional[str] = None,
    duration_ms: Optional[int] = None,
    started_at: Optional[str] = None,
    trigger: str = "cron",
    *,
    reason_code: Optional[str] = None,
    summary: Optional[str] = None,
    counts: Optional[dict[str, Any]] = None,
    db: Optional[Database] = None,
) -> bool:
    """写入执行记录到 DB，同步更新 Phase1 内存缓存，触发清理。

    此函数被 task_status.capture_task_error / observe_task_run 调用。
    `started_at` 缺省（旧调用方）时保持 NULL，读取端按旧记录兼容展示；
    `trigger` 归一为小写短标识（cron/manual/startup），非法值截断为 `cron`。

    批次4新增维度：`reason_code`（稳定机器键）、`summary`（可读摘要）、`counts`
    （processed/succeeded/failed/skipped）。旧调用方不传时四列写 NULL——**不伪造 0**，
    读取端据此区分「历史不可统计」与「确实 0 条」。

    v0.267.0 写库失败兜底（**不再静默**）：正常连接失败 → 全新独立连接直写 →
    补偿 spool + ERROR。返回 `True` 表示记录已落库（含直连兜底成功），`False` 表示只进了
    spool（调用方据此记 ERROR/暴露失败）。`db` 可选：调用方已有可用连接时传入可减少
    新建连接（名称回填后台线程用）。
    """
    record = _build_record(
        task_name,
        status,
        error_message,
        duration_ms,
        started_at,
        trigger,
        reason_code,
        summary,
        counts,
    )
    from .task_history_fallback import persist_execution_record

    target = db
    if target is None:
        try:
            target = _get_db()
        except Exception as exc:  # noqa: BLE001 — 打不开库时继续走兜底链，不向上抛
            logger.warning("open database for execution record failed: %s", exc)
    persisted = persist_execution_record(record, db=target, db_path=get_db_path())

    # 同步更新阶段1内存缓存（保持向前兼容；写库失败也更新，保证 API 可见最近状态）
    record_task_result(
        task_name,
        status,
        record.get("error_message"),
        reason_code=record.get("reason_code"),
        summary=record.get("summary"),
        counts=counts,
    )

    # 节流清理（仅在正常连接可用时执行；兜底路径跳过，避免反复失败）
    if persisted and target is not None:
        _cleanup_if_needed(target)
    return persisted


def _count_columns(counts: Optional[dict[str, Any]]) -> tuple[Optional[int], ...]:
    """把计数 dict 归一为四列插入值；缺项保持 NULL（历史语义：未知而非 0）。"""
    if not counts:
        return (None, None, None, None)
    values: list[Optional[int]] = []
    for key in ("processed", "succeeded", "failed", "skipped"):
        raw = counts.get(key)
        try:
            values.append(None if raw is None else max(0, int(raw)))
        # 调用方回报的计数可能是 None、空串或乱码文本，转 int 失败时写 NULL 表示“未知”，不能伪造成 0，
        # 否则下游会把未上报当成真实为零。
        # 这和缺项保持 NULL 是同一口径，统计端要能区分未知与真实 0。
        except (TypeError, ValueError):
            values.append(None)
    return tuple(values)



def _preview_task_history(
    db: Database, days: int, limit: int
) -> tuple[dict[str, Any], list[dict[str, Any]], int, dict[str, Any]]:
    """计算过期 + 每任务超限两段候选的 count/时间范围（只读）。"""
    expired = preview_sql(
        db,
        "SELECT COUNT(*) AS c, MIN(finished_at) AS min_ts, MAX(finished_at) AS max_ts "
        "FROM task_execution_history WHERE datetime(finished_at) < datetime('now', ?)",
        (f"-{days} days",),
    )
    tasks = db.fetchall(
        "SELECT task_name FROM task_execution_history GROUP BY task_name HAVING COUNT(*) > ?",
        (limit,),
    )
    overflow_ranges: list[dict[str, Any]] = []
    overflow_total = 0
    for row in tasks:
        name = row["task_name"]
        overflow = preview_sql(
            db,
            "SELECT COUNT(*) AS c, MIN(finished_at) AS min_ts, MAX(finished_at) AS max_ts "
            "FROM task_execution_history WHERE task_name = ?"
            " AND datetime(finished_at) >= datetime('now', ?) AND id NOT IN ("
            "  SELECT id FROM task_execution_history WHERE task_name = ?"
            "  AND datetime(finished_at) >= datetime('now', ?)"
            "  ORDER BY finished_at DESC, id DESC LIMIT ?)",
            (name, f"-{days} days", name, f"-{days} days", limit),
        )
        overflow_total += overflow["would_delete"]
        overflow_ranges.append(overflow["time_range"])
    time_range = merge_ranges(expired["time_range"], *overflow_ranges)
    return expired, tasks, overflow_total, time_range


def _delete_task_history(
    db: Database, tasks: list[dict[str, Any]], days: int, limit: int
) -> tuple[int, int]:
    """执行两段 DELETE，返回 (过期, 超限) 实际行数（审计已在此之前写好）。"""
    cursor = db.execute(
        "DELETE FROM task_execution_history WHERE finished_at < datetime('now', ?)",
        (f"-{days} days",),
    )
    deleted_expired = int(getattr(cursor, "rowcount", 0) or 0)
    deleted_overflow = 0
    for row in tasks:
        name = row["task_name"]
        cursor = db.execute(
            "DELETE FROM task_execution_history WHERE task_name = ? AND id NOT IN ("
            "  SELECT id FROM task_execution_history WHERE task_name = ?"
            "  AND datetime(finished_at) >= datetime('now', ?)"
            "  ORDER BY finished_at DESC, id DESC LIMIT ?)",
            (name, name, f"-{days} days", limit),
        )
        deleted_overflow += int(getattr(cursor, "rowcount", 0) or 0)
    return deleted_expired, deleted_overflow


def cleanup_task_history(
    db: Database,
    *,
    retention_days: int = 30,
    per_task_limit: int = 2000,
    dry_run: bool = False,
) -> dict[str, Any]:
    """双条件清理：30 天过期 + 单任务 ≤2000 条；审计先行，失败则不删。

    0.274.17：先算候选（count/min/max）→ 写 `TASK_HISTORY_CLEANUP` 审计 → 再执行两段
    DELETE。审计写失败时整组跳过（`skipped_reason="audit_failed"`）；`dry_run=True`
    只返回 `would_delete`/`time_range`，不写审计、不删行。
    """
    days = max(1, int(retention_days))
    limit = max(1, int(per_task_limit))
    expired, tasks, overflow_total, time_range = _preview_task_history(db, days, limit)
    result = build_result(
        dry_run=dry_run,
        would_delete=expired["would_delete"] + overflow_total,
        time_range=time_range,
        deleted_expired=expired["would_delete"],
        deleted_over_limit=overflow_total,
        retention_days=days,
        per_task_limit=limit,
    )
    if dry_run or result["would_delete"] == 0:
        return result
    detail = {
        "deleted_expired": expired["would_delete"],
        "deleted_over_limit": overflow_total,
        "would_delete": result["would_delete"],
        "time_range": time_range,
        "retention_days": days,
        "per_task_limit": limit,
    }
    try:
        audit_id = write_audit(
            action="TASK_HISTORY_CLEANUP",
            resource="task_execution_history",
            detail=detail,
            db=db,
            strict=True,
        )
    except Exception:
        logger.exception("task_execution_history 清理审计失败，跳过删除")
        result["skipped_reason"] = "audit_failed"
        return result
    if not audit_id:
        result["skipped_reason"] = "audit_failed"
        return result
    deleted_expired, deleted_overflow = _delete_task_history(db, tasks, days, limit)
    result.update(
        deleted=deleted_expired + deleted_overflow,
        audit_id=int(audit_id),
        deleted_expired=deleted_expired,
        deleted_over_limit=deleted_overflow,
    )
    return result


def _cleanup_if_needed(db: Database, *, dry_run: bool = False) -> dict[str, Any] | None:
    """双条件清理入口：每 N 次写入触发一次；`dry_run=True` 只预览、不走节流。"""
    global _write_count
    if dry_run:
        return cleanup_task_history(db, dry_run=True)
    _write_count += 1
    if _write_count % _CLEANUP_EVERY_N != 0:
        return None

    # 非阻塞尝试获取锁，其他线程已在清理则跳过
    if not _cleanup_lock.acquire(blocking=False):
        return None
    try:
        return cleanup_task_history(db)
    except Exception:
        logger.exception("task_execution_history 清理失败")
        return None
    finally:
        _cleanup_lock.release()


def get_task_history(
    task_name: Optional[str] = None,
    page: int = 1,
    size: int = 20,
) -> dict[str, Any]:
    """分页查询执行历史，支持按 task_name 过滤。

    返回 {total, page, size, items: [...]}。
    """
    db = _get_db()
    page = max(1, page)
    size = min(max(1, size), 100)
    offset = (page - 1) * size

    if task_name:
        total_row = db.fetchone(
            "SELECT COUNT(*) AS cnt FROM task_execution_history WHERE task_name = ?",
            (task_name,),
        )
        rows = db.fetchall(
            f"SELECT {_RUN_COLUMNS} FROM task_execution_history WHERE task_name = ?"
            " ORDER BY finished_at DESC, id DESC LIMIT ? OFFSET ?",
            (task_name, size, offset),
        )
    else:
        total_row = db.fetchone("SELECT COUNT(*) AS cnt FROM task_execution_history")
        rows = db.fetchall(
            f"SELECT {_RUN_COLUMNS} FROM task_execution_history"
            " ORDER BY finished_at DESC, id DESC LIMIT ? OFFSET ?",
            (size, offset),
        )

    total = total_row["cnt"] if total_row else 0
    return {
        "total": total,
        "page": page,
        "size": size,
        "items": [dict(r) for r in rows],
    }


def get_task_stats() -> list[dict[str, Any]]:
    """获取每个任务的聚合统计：成功率、平均耗时、最近错误、最近成功时间。

    批次4：补 `partial_count`（部分成功次数）与 `failure_count` 显式列——原实现只有
    success 计数，成功率分母用 COUNT(*)，无法区分"部分成功"与"完全失败"。
    """
    db = _get_db()
    rows = db.fetchall(
        "SELECT"
        "  task_name,"
        "  COUNT(*) AS total_count,"
        "  SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS success_count,"
        "  SUM(CASE WHEN status='partial' THEN 1 ELSE 0 END) AS partial_count,"
        "  SUM(CASE WHEN status IN ('error','failed') THEN 1 ELSE 0 END) AS failure_count,"
        "  CAST(SUM(CASE WHEN status='success' THEN 1 ELSE 0 END) AS REAL) / COUNT(*) AS success_rate,"
        "  CAST(AVG(CASE WHEN duration_ms IS NOT NULL THEN duration_ms END) AS INTEGER) AS avg_duration_ms,"
        "  (SELECT error_message FROM task_execution_history t2"
        "   WHERE t2.task_name = t1.task_name AND t2.status IN ('error','failed')"
        "   ORDER BY t2.finished_at DESC, t2.id DESC LIMIT 1) AS last_error,"
        "  (SELECT finished_at FROM task_execution_history t3"
        "   WHERE t3.task_name = t1.task_name AND t3.status = 'success'"
        "   ORDER BY t3.finished_at DESC, t3.id DESC LIMIT 1) AS last_success"
        " FROM task_execution_history t1"
        " GROUP BY task_name"
        " ORDER BY task_name"
    )
    return [dict(r) for r in rows]


def get_task_runs(
    task_name: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> dict[str, Any]:
    """按 `limit`/`offset` 查询执行历史（任务可观测性 API 使用）。

    与 `get_task_history` 的 page/size 契约并存：老接口不动，新接口用 limit/offset
    （前端展开行按「最近 N 条」取数）。返回 {total, limit, offset, items}。
    """
    db = _get_db()
    limit = min(max(1, int(limit)), 100)
    offset = max(0, int(offset))

    if task_name:
        total_row = db.fetchone(
            "SELECT COUNT(*) AS cnt FROM task_execution_history WHERE task_name = ?",
            (task_name,),
        )
        rows = db.fetchall(
            f"SELECT {_RUN_COLUMNS} FROM task_execution_history WHERE task_name = ?"
            " ORDER BY finished_at DESC, id DESC LIMIT ? OFFSET ?",
            (task_name, limit, offset),
        )
    else:
        total_row = db.fetchone("SELECT COUNT(*) AS cnt FROM task_execution_history")
        rows = db.fetchall(
            f"SELECT {_RUN_COLUMNS} FROM task_execution_history"
            " ORDER BY finished_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )

    total = total_row["cnt"] if total_row else 0
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [dict(r) for r in rows],
    }


def get_recent_runs(limit: int = _RECENT_RUNS_LIMIT) -> list[dict[str, Any]]:
    """取执行记录（降序），供健康度/停滞检测在内存聚合。

    清理策略已保证 30 天 + 每任务 2000 条上限；时间窗口过滤放调用端（健康度模块），
    因为历史数据存在 `isoformat()`（带时区）与 `datetime('now')`（空格分隔）两种格式，
    交给 Python 统一解析比 SQL 字符串比较可靠。这里再兜一层 LIMIT 防异常库撑爆内存。
    """
    db = _get_db()
    limit = min(max(1, int(limit)), _RECENT_RUNS_LIMIT)
    rows = db.fetchall(
        f"SELECT {_RUN_COLUMNS} FROM task_execution_history ORDER BY finished_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    return [dict(r) for r in rows]
