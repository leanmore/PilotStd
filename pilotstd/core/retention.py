"""0.274.17：保留期清理统一执行器（审计先行 + dry-run/apply 统一结果）。

不变量（PR3 五组 retention 共同遵守）：

1. **审计先行**：任何 `DELETE` / `retire_path` 之前必须先写审计；审计写失败则整组跳过，
   不删行、不移文件。
2. **dry-run 只读**：不写审计、不删行、不移文件，只返回候选行数 `would_delete` 与
   时间范围 `time_range`。
3. **结果字段固定**：`would_delete` / `deleted` / `audit_id` / `time_range` 四键必有；
   组内字段只增不改（旧调用方按原返回契约取字段仍然可用）。
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from typing import Any

from .audit import write_audit

logger = logging.getLogger(__name__)


# 删前预览：只读查询，不写库
def preview_sql(db: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any]:
    """执行 `SELECT COUNT(*) AS c, MIN(ts) AS min_ts, MAX(ts) AS max_ts ...` 删前预览。"""
    row = db.fetchone(sql, params) or {}
    return {
        "would_delete": int(row.get("c") or 0),
        "time_range": _range(row.get("min_ts"), row.get("max_ts")),
    }


# 从候选时间值求最小与最大值
def range_of(values: list[Any]) -> dict[str, str | None]:
    """从时间值列表求 min/max（跳过空值）；ISO 字符串按文本序比较即可。"""
    clean = [str(value) for value in values if value is not None and str(value) != ""]
    if not clean:
        return {"min": None, "max": None}
    return {"min": min(clean), "max": max(clean)}


# 合并多个时间范围，取全局最小与最大
def merge_ranges(*ranges: dict[str, Any]) -> dict[str, str | None]:
    """合并多个 `time_range`，取全局 min/max。"""
    mins = [str(item["min"]) for item in ranges if item and item.get("min") is not None]
    maxs = [str(item["max"]) for item in ranges if item and item.get("max") is not None]
    return {"min": min(mins) if mins else None, "max": max(maxs) if maxs else None}


# 文件候选的修改时间范围
def mtime_range(files: list[dict[str, Any]]) -> dict[str, str | None]:
    """文件候选的 mtime 时间范围（epoch 秒 → 本地 ISO 时间）。"""
    return range_of([_iso_ts(item.get("mtime")) for item in files])


# 统一结果：预演与执行共用同一套结果键
def build_result(
    *,
    dry_run: bool,
    would_delete: int,
    deleted: int = 0,
    audit_id: int = 0,
    time_range: dict[str, Any] | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """构造统一结果：dry-run 与 apply 都带 would_delete/time_range，apply 额外带 deleted/audit_id。"""
    result: dict[str, Any] = {
        "dry_run": bool(dry_run),
        "would_delete": int(would_delete),
        "deleted": int(deleted),
        "audit_id": int(audit_id or 0),
        "time_range": dict(time_range or {"min": None, "max": None}),
    }
    result.update(extra)
    return result


# 按登记路径是否存在拆分恢复与删除候选
def split_by_existence(
    rows: list[dict[str, Any]], key: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按登记路径是否重新出现，拆成「恢复（文件回归）」与「删除（确认丢失）」候选。"""
    restore = [row for row in rows if os.path.exists(str(row.get(key) or ""))]
    delete = [row for row in rows if row not in restore]
    return restore, delete


# 批量执行更新与删除；行数由候选长度决定
def apply_id_statements(
    db: Any, statements: list[tuple[str, list[dict[str, Any]]]]
) -> None:
    """按 id 批量执行 UPDATE/DELETE（空候选跳过；行数由调用方按候选长度计）。"""
    for sql, rows in statements:
        if rows:
            db.executemany(sql, [(row["id"],) for row in rows])


# 删前预览：两张表分别计算时间基准与候选范围
def _preview_audit_pipeline(
    db: Any, audit_days: int, pipeline_days: int
) -> tuple[Any, Any, dict[str, Any], dict[str, Any]]:
    """计算两张表的 cutoff 与删前预览（UTC/本地两套时间基准分开）。"""
    audit_cutoff = db.fetchone(
        "SELECT datetime('now', ?) AS cutoff", (f"-{audit_days} days",)
    )["cutoff"]
    pipeline_cutoff = db.fetchone(
        "SELECT datetime('now', 'localtime', ?) AS cutoff", (f"-{pipeline_days} days",)
    )["cutoff"]
    audit_preview = preview_sql(
        db,
        "SELECT COUNT(*) AS c, MIN(timestamp) AS min_ts, MAX(timestamp) AS max_ts "
        "FROM audit_logs WHERE datetime(timestamp) < datetime(?)",
        (audit_cutoff,),
    )
    pipeline_preview = preview_sql(
        db,
        "SELECT COUNT(*) AS c, MIN(created_at) AS min_ts, MAX(created_at) AS max_ts "
        "FROM pipeline_runs WHERE datetime(created_at) < datetime(?)",
        (pipeline_cutoff,),
    )
    return audit_cutoff, pipeline_cutoff, audit_preview, pipeline_preview


# 删除入口：调用方已确认审计写成功
def _delete_audit_pipeline(
    db: Any, audit_cutoff: Any, pipeline_cutoff: Any, cfg: Any
) -> tuple[int, int, int]:
    """执行两张表删除 + validity 病历清理，返回 (audit, pipeline, validity) 行数。"""
    audit_deleted = db.execute(
        "DELETE FROM audit_logs WHERE datetime(timestamp) < datetime(?)",
        (audit_cutoff,),
    ).rowcount
    pipeline_deleted = db.execute(
        "DELETE FROM pipeline_runs WHERE datetime(created_at) < datetime(?)",
        (pipeline_cutoff,),
    ).rowcount
    validity_days = int(cfg.get("validity.log_retention_days", 90) or 90)
    from .validity_log import cleanup as cleanup_validity_log

    validity_deleted = cleanup_validity_log(db, validity_days)
    return int(audit_deleted), int(pipeline_deleted), int(validity_deleted)


# 通知日志保留期清理入口
def cleanup_notification_logs(
    db: Any,
    days: int = 30,
    *,
    dry_run: bool = False,
    audit_writer: Any = None,
) -> dict[str, Any]:
    """通知日志保留期清理：先写 `NOTIFICATION_LOG_CLEANUP` 审计，再删 `< cutoff`。

    `sent_at` 存 ISO 字符串，字典序即时间序；审计写失败则整组跳过。`dry_run=True`
    只返回 `would_delete`/`time_range`，不写审计、不删行。
    """
    writer = audit_writer or write_audit
    days = max(1, int(days))
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
    preview = preview_sql(
        db,
        "SELECT COUNT(*) AS c, MIN(sent_at) AS min_ts, MAX(sent_at) AS max_ts "
        "FROM notification_log WHERE sent_at < ?",
        (cutoff,),
    )
    result = build_result(
        dry_run=dry_run,
        would_delete=preview["would_delete"],
        time_range=preview["time_range"],
        days=days,
        cutoff=cutoff,
    )
    if dry_run or result["would_delete"] == 0:
        return result
    detail = {**result, "days": days, "cutoff": cutoff}
    detail["deleted"] = result["would_delete"]
    detail.pop("audit_id", None)
    try:
        audit_id = writer(
            action="NOTIFICATION_LOG_CLEANUP",
            resource="notification_log",
            detail=detail,
            db=db,
            strict=True,
        )
    except Exception:
        logger.exception("通知日志清理审计失败，跳过删除")  # i18n-allow: 内部运维日志
        result["skipped_reason"] = "audit_failed"
        return result
    if not audit_id:
        result["skipped_reason"] = "audit_failed"
        return result
    cur = db.execute("DELETE FROM notification_log WHERE sent_at < ?", (cutoff,))
    deleted = int(getattr(cur, "rowcount", 0) or 0)
    if deleted > 0:
        logger.info("清理了 %d 条过期通知日志（保留 %d 天）", deleted, days)  # i18n-allow: 内部运维日志
    result.update(deleted=deleted, audit_id=int(audit_id))
    return result


# 主入口：保留期清理编排（审计先行）
def cleanup_audit_pipeline(
    db: Any,
    cfg: Any,
    *,
    dry_run: bool = False,
    audit_writer: Any = None,
) -> dict[str, Any]:
    """`audit_logs` / `pipeline_runs` 保留期清理：先写本轮审计，再删 `< cutoff`。

    顺序契约（0.274.17）：审计行 timestamp=now，必然晚于 cutoff，所以在随后
    `DELETE ... WHERE datetime(timestamp) < cutoff` 中**存活**；审计写失败则两张表都不删。
    时区：`audit_logs.timestamp` 是 UTC，`pipeline_runs.created_at` 是本地时间，两个 cutoff
    分别用 `datetime('now')` / `datetime('now','localtime')` 计算，不能共用。
    """
    writer = audit_writer or write_audit
    audit_days = int(cfg.get("audit.retention_days", 180) or 180)
    pipeline_days = int(cfg.get("pipeline.retention_days", 90) or 90)
    try:
        audit_cutoff, pipeline_cutoff, audit_preview, pipeline_preview = _preview_audit_pipeline(
            db, audit_days, pipeline_days
        )
        total = audit_preview["would_delete"] + pipeline_preview["would_delete"]
        time_range = merge_ranges(audit_preview["time_range"], pipeline_preview["time_range"])
        result = build_result(
            dry_run=dry_run,
            would_delete=total,
            time_range=time_range,
            audit_logs=audit_preview,
            pipeline_runs=pipeline_preview,
            audit_cutoff=audit_cutoff,
            pipeline_cutoff=pipeline_cutoff,
        )
        if dry_run or total == 0:
            return result
        detail = {**result, "audit_days": audit_days, "pipeline_days": pipeline_days}
        detail["deleted"] = total
        detail.pop("audit_id", None)
        try:
            audit_id = writer(
                action="RETENTION_CLEANUP",
                resource="audit_logs+pipeline_runs",
                detail=detail,
                db=db,
                strict=True,
            )
        except Exception:
            logger.exception("保留期审计写入失败，跳过删除")  # i18n-allow: 内部运维日志
            result["skipped_reason"] = "audit_failed"
            return result
        if not audit_id:
            result["skipped_reason"] = "audit_failed"
            return result
        audit_deleted, pipeline_deleted, validity_deleted = _delete_audit_pipeline(
            db, audit_cutoff, pipeline_cutoff, cfg
        )
        result.update(
            deleted=int(audit_deleted) + int(pipeline_deleted),
            audit_id=int(audit_id),
            audit_deleted=int(audit_deleted),
            pipeline_deleted=int(pipeline_deleted),
            validity_deleted=int(validity_deleted),
        )
        logger.info(
            "保留期清理完成: audit=%d（%d天） pipeline=%d（%d天） validity_log=%d",  # i18n-allow: 内部运维日志
            audit_deleted,
            audit_days,
            pipeline_deleted,
            pipeline_days,
            validity_deleted,
        )
        return result
    except Exception:
        logger.exception("保留期清理失败")  # i18n-allow: 内部运维日志
        return build_result(dry_run=dry_run, would_delete=0, skipped_reason="error")


# 时间戳换算：无效值留痕后返回空
def _iso_ts(value: Any) -> str | None:
    """epoch 秒 → 本地 ISO 时间；无效值返回 None（并留 warning，不静默）。"""
    try:
        return datetime.fromtimestamp(float(value)).isoformat(timespec="seconds")
    except (TypeError, ValueError, OSError, OverflowError) as exc:
        logger.warning("retention mtime invalid: %s (%s)", value, exc)
        return None


# 查询结果转统一时间范围
def _range(min_ts: Any, max_ts: Any) -> dict[str, str | None]:
    """SQL MIN/MAX 结果 → 统一 time_range；空值保持 None。"""
    return {
        "min": None if min_ts is None else str(min_ts),
        "max": None if max_ts is None else str(max_ts),
    }


__all__ = [
    "apply_id_statements",
    "build_result",
    "cleanup_audit_pipeline",
    "cleanup_notification_logs",
    "merge_ranges",
    "mtime_range",
    "preview_sql",
    "range_of",
    "split_by_existence",
]
