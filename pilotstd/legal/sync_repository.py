"""法规同步台账（legal_sync_run / legal_ingest_job）的持久化入口。"""

# 台账约定：
# 一、运行状态只在此模块用参数化 SQL 更新，状态字面量与 sync 编排保持一致。
# 二、同一 run 的 source_doc_id 唯一；翻页重放/重复行用 INSERT OR IGNORE 幂等。
# 三、job 开始执行时 attempts 加一；requeue 不清 attempts；retry-failed 也不清 attempts。
# 四、retry-failed 只重置 failed→pending 并清空 last_error，旧错误不留 job 行；notes_json 记重试数。
# 五、notes_json 只放可审计小 JSON；不存正文/密钥。
# 六、所有读取返回 dict，时间由调用方传入或本地 ISO 秒精度。

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any, cast

from .repository import now_iso

_logger = logging.getLogger(__name__)

_RUN_FIELDS = {
    "status",
    "updated_at",
    "finished_at",
    "window_start",
    "window_end",
    "total_at_start",
    "page_size",
    "next_page",
    "list_complete",
    "notes_json",
    "last_error",
    "pause_reason",
}
_JOB_STATUSES = ("pending", "running", "done", "failed")


def create_run(
    db: Any,
    source_site: str,
    mode: str,
    *,
    page_size: int = 50,
    window_start: str = "",
    window_end: str = "",
    now: str | None = None,
) -> int:
    """插入 listing 状态的新 run，返回 run id。"""
    stamp = now or now_iso()
    cur = db.execute(
        "INSERT INTO legal_sync_run (source_site, mode, status, started_at, updated_at, "
        "window_start, window_end, page_size, next_page, list_complete, notes_json) "
        "VALUES (?, ?, 'listing', ?, ?, ?, ?, ?, 1, 0, '{}')",
        (source_site, mode, stamp, stamp, window_start, window_end, page_size),
    )
    return int(cur.lastrowid)


def get_run(db: Any, run_id: int) -> dict[str, Any] | None:
    """按 id 取运行台账。"""
    return cast("dict[str, Any] | None", db.fetchone("SELECT * FROM legal_sync_run WHERE id=?", (run_id,)))


def list_runs(db: Any, source_site: str | None = None, limit: int = 20) -> list[dict[str, Any]]:
    """按 id 倒序列运行台账；limit 限制条数。"""
    if source_site:
        return cast(
            "list[dict[str, Any]]",
            db.fetchall(
                "SELECT * FROM legal_sync_run WHERE source_site=? ORDER BY id DESC LIMIT ?",
                (source_site, max(1, int(limit))),
            ),
        )
    return cast(
        "list[dict[str, Any]]",
        db.fetchall("SELECT * FROM legal_sync_run ORDER BY id DESC LIMIT ?", (max(1, int(limit)),)),
    )


def update_run(db: Any, run_id: int, *, now: str | None = None, **fields: Any) -> None:
    """按白名单更新 run 的字段（未列字段拒绝，避免误写任意列）。"""
    unknown = set(fields) - _RUN_FIELDS
    if unknown:
        raise ValueError(f"unsupported run fields: {sorted(unknown)}")
    # 空字段更新直接返回，避免生成无效的 SQL SET 子句。
    if not fields:
        return
    values = dict(fields)
    if "notes_json" in values and not isinstance(values["notes_json"], str):
        values["notes_json"] = json.dumps(values["notes_json"], ensure_ascii=False, sort_keys=True)
    values.setdefault("updated_at", now or now_iso())
    assignments = ", ".join(f"{name}=?" for name in values)
    db.execute(f"UPDATE legal_sync_run SET {assignments} WHERE id=?", (*values.values(), run_id))


def _read_notes(raw: Any) -> dict[str, Any]:
    try:
        data = json.loads(raw or "{}")
    # 历史坏 JSON 只告警并按空备注读取，绝不能阻断续抓。
    except (TypeError, ValueError):
        _logger.warning("legal sync notes_json is not valid JSON; treating as empty")
        return {}
    return data if isinstance(data, dict) else {}


def increment_note(db: Any, run_id: int, key: str, delta: int = 1, *, now: str | None = None) -> int:
    """把 notes_json[key] 的整数计数加 delta，返回新值。"""
    row = get_run(db, run_id)
    if row is None:
        raise ValueError(f"run not found: {run_id}")
    notes = _read_notes(row["notes_json"])
    value = int(notes.get(key, 0) or 0) + int(delta)
    notes[key] = value
    update_run(db, run_id, notes_json=notes, now=now)
    return value


def set_note(db: Any, run_id: int, key: str, value: Any, *, now: str | None = None) -> None:
    """设置 notes_json[key] 的任意 JSON 值。"""
    row = get_run(db, run_id)
    if row is None:
        raise ValueError(f"run not found: {run_id}")
    notes = _read_notes(row["notes_json"])
    notes[key] = value
    update_run(db, run_id, notes_json=notes, now=now)


def find_unfinished_run(db: Any, source_site: str) -> dict[str, Any] | None:
    """取该来源最近一个 listing/ingesting/paused 的未完成 run（有则不得新建）。"""
    return cast(
        "dict[str, Any] | None",
        db.fetchone(
            "SELECT * FROM legal_sync_run WHERE source_site=? AND status IN ('listing','ingesting','paused') "
            "ORDER BY id DESC LIMIT 1",
            (source_site,),
        ),
    )


def latest_completed_window_end(db: Any, source_site: str) -> str:
    """取最近一个 incremental `completed` run 的 window_end；其他状态不推进水位。"""
    row = db.fetchone(
        "SELECT window_end FROM legal_sync_run WHERE source_site=? AND mode='incremental' "
        "AND status='completed' AND window_end<>'' ORDER BY id DESC LIMIT 1",
        (source_site,),
    )
    return str(row["window_end"]) if row and row["window_end"] else ""


def has_completed_full(db: Any, source_site: str) -> bool:
    """增量前置：该来源必须有 completed full；失败/暂停/reconcile 均不算基线。"""
    row = db.fetchone(
        "SELECT 1 AS x FROM legal_sync_run WHERE source_site=? AND mode='full' AND status='completed' LIMIT 1",
        (source_site,),
    )
    return row is not None


def latest_completed_full_started_at(db: Any, source_site: str) -> str:
    """最近一个 completed full 的开始日期（YYYY-MM-DD），供追平窗口起点。"""
    row = db.fetchone(
        "SELECT started_at FROM legal_sync_run WHERE source_site=? AND mode='full' AND status='completed' "
        "ORDER BY id DESC LIMIT 1",
        (source_site,),
    )
    return str(row["started_at"])[:10] if row and row["started_at"] else ""


def latest_completed_total(db: Any, source_site: str) -> int | None:
    """取最近完成 full/reconcile 的 total_at_start，供 reconcile total 对账。"""
    row = db.fetchone(
        "SELECT total_at_start FROM legal_sync_run WHERE source_site=? AND mode IN ('full','reconcile') "
        "AND status='completed' AND total_at_start>0 ORDER BY id DESC LIMIT 1",
        (source_site,),
    )
    return int(row["total_at_start"]) if row else None


def count_jobs(db: Any, run_id: int) -> int:
    """该 run 的 job 总数（含重复行已去重）。"""
    row = db.fetchone("SELECT COUNT(*) AS n FROM legal_ingest_job WHERE run_id=?", (run_id,))
    return int(row["n"]) if row else 0


def job_counts(db: Any, run_id: int) -> dict[str, int]:
    """按状态返回 job 计数，空状态补 0。"""
    counts = {s: 0 for s in _JOB_STATUSES}
    for row in db.fetchall(
        "SELECT status, COUNT(*) AS n FROM legal_ingest_job WHERE run_id=? GROUP BY status", (run_id,)
    ):
        counts[str(row["status"])] = int(row["n"])
    return counts


def run_summary(db: Any, run_id: int) -> dict[str, Any]:
    """run 行 + jobs 计数 + jobs_total，供 CLI/服务统一输出。"""
    row = get_run(db, run_id)
    if row is None:
        raise ValueError(f"run not found: {run_id}")
    counts = job_counts(db, run_id)
    result = dict(row)
    result["jobs"] = counts
    result["jobs_total"] = sum(counts.values())
    result["notes"] = _read_notes(row.get("notes_json"))
    return result


def enqueue_jobs(
    db: Any, run_id: int, source_site: str, docs: Sequence[tuple[str, str]], *, now: str | None = None
) -> tuple[int, int]:
    """批量入队 (bbbs,row_json)；返回 (inserted, ignored)。"""
    # 空批次直接返回零，避免空 executemany 与无意义查询。
    if not docs:
        return 0, 0
    stamp = now or now_iso()
    before = count_jobs(db, run_id)
    db.executemany(
        "INSERT OR IGNORE INTO legal_ingest_job (run_id, source_site, source_doc_id, row_json, "
        "status, attempts, last_error, created_at, updated_at) VALUES (?, ?, ?, ?, 'pending', 0, '', ?, ?)",
        [(run_id, source_site, bbbs, row_json, stamp, stamp) for bbbs, row_json in docs],
    )
    inserted = count_jobs(db, run_id) - before
    return inserted, len(docs) - inserted


def next_pending_job(db: Any, run_id: int) -> dict[str, Any] | None:
    """按 id 顺序取下一个 pending job。"""
    return cast(
        "dict[str, Any] | None",
        db.fetchone(
            "SELECT * FROM legal_ingest_job WHERE run_id=? AND status='pending' ORDER BY id LIMIT 1",
            (run_id,),
        ),
    )


def mark_job_running(db: Any, job_id: int, *, now: str | None = None) -> bool:
    """pending→running 且 attempts+1；条件更新防重复领取。"""
    cur = db.execute(
        "UPDATE legal_ingest_job SET status='running', attempts=attempts+1, updated_at=? "
        "WHERE id=? AND status='pending'",
        (now or now_iso(), job_id),
    )
    return int(cur.rowcount) > 0


def mark_job_done(db: Any, job_id: int, *, now: str | None = None) -> None:
    """running→done，清空 last_error。"""
    db.execute(
        "UPDATE legal_ingest_job SET status='done', last_error='', updated_at=? WHERE id=?",
        (now or now_iso(), job_id),
    )


def mark_job_failed(db: Any, job_id: int, error: str, *, now: str | None = None) -> None:
    """running→failed，错误信息截断保存。"""
    db.execute(
        "UPDATE legal_ingest_job SET status='failed', last_error=?, updated_at=? WHERE id=?",
        (str(error)[:2000], now or now_iso(), job_id),
    )


def requeue_job_pending(db: Any, job_id: int, *, now: str | None = None) -> None:
    """日配额暂停时把本次 running job 退回 pending（attempts 不回退）。"""
    db.execute(
        "UPDATE legal_ingest_job SET status='pending', last_error='', updated_at=? WHERE id=?",
        (now or now_iso(), job_id),
    )


def reset_running_jobs(db: Any, run_id: int, *, now: str | None = None) -> int:
    """崩溃恢复：把该 run 的 stale running 全部退回 pending（attempts 不变）。"""
    cur = db.execute(
        "UPDATE legal_ingest_job SET status='pending', last_error='', updated_at=? WHERE run_id=? AND status='running'",
        (now or now_iso(), run_id),
    )
    return max(0, int(cur.rowcount))


def retry_failed_jobs(db: Any, run_id: int, *, now: str | None = None) -> int:
    """--retry-failed：failed→pending、last_error=''，attempts 不重置。"""
    cur = db.execute(
        "UPDATE legal_ingest_job SET status='pending', last_error='', updated_at=? WHERE run_id=? AND status='failed'",
        (now or now_iso(), run_id),
    )
    return max(0, int(cur.rowcount))
