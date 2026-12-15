# 模块：核心/保留期—隔离区、指标、批次与公告附件清理（0.274.21，P2-25）
"""保留期清理扩展组：隔离区到期移除、query_metrics/batch_state 过期清理、公告附件按体积。

不变量（与 0.274.17 五组一致）：
- 审计先行：写审计失败/无 id 的条目不移除、不删除；
- dry-run 只读：不写审计、不导出行、不移文件、不删行；
- 文件清理走 `retire_path`（移隔离）；隔离区本身到期条目已处于隔离态，按审计先行移除；
- 数据库行删除前把完整行导出到 `<data>/_quarantine/retention/<日期>/db/`，再写审计并删除。
"""

from __future__ import annotations

import json
import logging
import os
import stat
import time
from datetime import datetime
from typing import Any, Callable

from .audit import write_audit
from .retention import build_result, mtime_range, preview_sql

logger = logging.getLogger(__name__)

AUDIT_QUARANTINE = "RETENTION_QUARANTINE_PURGE"
AUDIT_QUERY_METRICS = "RETENTION_QUERY_METRICS"
AUDIT_BATCH_STATE = "RETENTION_BATCH_STATE"

AuditWriter = Callable[..., Any]


def _write_audit(writer: AuditWriter, action: str, resource: str, detail: dict, audit_db: Any) -> int | None:
    """写一条保留期审计；失败/无 id 返回 None（调用方据此跳过动作）。"""
    # 审计先行是硬约束：写不进去就必须让调用方放弃删除/移动
    try:
        audit_id = writer(
            action=action,
            resource=resource,
            detail=detail,
            db=audit_db,
            strict=True,
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败是受控降级，必须整组跳过
        logger.error("保留期审计写入失败，跳过动作: %s (%s)", action, exc)  # i18n-allow: 内部运维日志
        return None
    return int(audit_id) if audit_id else None


def _iso(mtime: float) -> str:
    """epoch 秒转本地 ISO 字符串（审计 detail 展示用）。"""
    # 审计里保留可读时间，排查时不必再反算 epoch
    return datetime.fromtimestamp(mtime).isoformat(timespec="seconds")


# ── 1. 隔离区到期移除 ────────────────────────────────────────
def _quarantine_candidates(root: str, cutoff: float) -> list[dict[str, Any]]:
    """扫描 `<root>/_quarantine` 下 mtime 早于 cutoff 的普通文件（不跟符号链接）。"""
    # 只扫隔离区、不跟符号链接，避免清理越界到库外
    base = os.path.join(root, "_quarantine")
    if not os.path.isdir(base):
        return []
    items: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
        # 目录名中的符号链接也不进入，防止链接把扫描带到库外
        dirnames[:] = [d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))]
        for name in filenames:
            path = os.path.join(dirpath, name)
            if os.path.islink(path):
                continue
            try:
                stat = os.stat(path)
            except OSError as exc:
                logger.warning("隔离区 stat 失败，跳过: %s (%s)", path, exc)  # i18n-allow: 内部运维日志
                continue
            if stat.st_mtime < cutoff:
                items.append({"path": path, "size": int(stat.st_size), "mtime": float(stat.st_mtime)})
    # 最旧优先，便于按保留期逐批收敛
    items.sort(key=lambda item: item["mtime"])
    return items


def cleanup_quarantine(
    root: str,
    days: int,
    *,
    dry_run: bool = False,
    audit_db: Any = None,
    audit_writer: AuditWriter | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """隔离区按保留期清理：审计先行后移除到期文件（已在隔离区，不再二次移隔离）。"""
    writer = audit_writer or write_audit
    days = max(1, int(days))
    cutoff = (now if now is not None else time.time()) - days * 86400
    candidates = _quarantine_candidates(root, cutoff)
    result = build_result(
        dry_run=dry_run,
        would_delete=len(candidates),
        time_range=mtime_range(candidates),
        days=days,
        quarantine_root=os.path.join(root, "_quarantine"),
    )
    if dry_run or not candidates:
        return result
    deleted = 0
    audit_ids: list[int] = []
    failed: list[str] = []
    for item in candidates:
        # 每条文件先写审计再删除；审计失败立即停止本轮
        detail = {
            "path": item["path"],
            "size": item["size"],
            "mtime": item["mtime"],
            "mtime_iso": _iso(item["mtime"]),
            "days": days,
            "reason": "quarantine_retention",
        }
        audit_id = _write_audit(writer, AUDIT_QUARANTINE, "quarantine", detail, audit_db)
        if audit_id is None:
            result["skipped_reason"] = "audit_failed"
            break
        # 隔离区可能保存归档时的只读文件（尤其 Windows/SMB）；删除前补写位，失败仍继续尝试
        try:
            mode = os.stat(item["path"]).st_mode
            os.chmod(item["path"], mode | stat.S_IWRITE | stat.S_IREAD)
        except OSError as exc:
            logger.warning("隔离区到期文件清除只读属性失败: %s (%s)", item["path"], exc)  # i18n-allow: 内部运维日志
        try:
            os.unlink(item["path"])
        except OSError as exc:
            # 删除失败只记录该条，不中断其他条目；失败数会进返回值
            failed.append(item["path"])
            logger.warning("隔离区到期文件移除失败: %s (%s)", item["path"], exc)  # i18n-allow: 内部运维日志
            continue
        deleted += 1
        audit_ids.append(audit_id)
    result.update(
        deleted=deleted,
        audit_id=audit_ids[-1] if audit_ids else 0,
        audit_ids=audit_ids,
        failed=failed,
    )
    return result


# ── 2/3. query_metrics / batch_state 行清理 ──────────────────
def _export_rows(data_dir: str, table: str, rows: list[dict[str, Any]]) -> str:
    """把待删行完整导出到隔离 JSON（删除前可恢复证据）。"""
    # 行级删除不可逆：删除前先留下完整 JSON 证据，放到数据目录的隔离区
    folder = os.path.join(data_dir, "_quarantine", "retention", datetime.now().strftime("%Y%m%d"), "db")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{table}_{time.time_ns()}.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(rows, handle, ensure_ascii=False)
    return path


def _cleanup_rows(
    db: Any,
    *,
    table: str,
    time_col: str,
    days: int,
    data_dir: str,
    action: str,
    condition_extra: str = "",
    dry_run: bool = False,
    audit_writer: AuditWriter | None = None,
    audit_db: Any = None,
) -> dict[str, Any]:
    """通用行清理：预览 → 导出隔离 JSON → 审计先行 → DELETE；任何前置失败都不删行。"""
    # 预览与 apply 使用同一条件，保证 would_delete 与实际删除口径一致
    writer = audit_writer or write_audit
    days = max(1, int(days))
    params = (f"-{days} days",)
    condition = f"datetime({time_col}) < datetime('now', ?){condition_extra}"
    preview = preview_sql(
        db,
        f"SELECT COUNT(*) AS c, MIN({time_col}) AS min_ts, MAX({time_col}) AS max_ts "
        f"FROM {table} WHERE {condition}",
        params,
    )
    result = build_result(
        dry_run=dry_run,
        would_delete=preview["would_delete"],
        time_range=preview["time_range"],
        days=days,
    )
    if dry_run or preview["would_delete"] == 0:
        # dry-run 到此结束：不导出、不写审计、不删除
        return result
    rows = db.fetchall(f"SELECT * FROM {table} WHERE {condition}", params)
    try:
        export_path = _export_rows(data_dir, table, rows)
    except OSError as exc:
        result["skipped_reason"] = "export_failed"
        logger.error("保留期行导出失败，跳过删除: %s (%s)", table, exc)  # i18n-allow: 内部运维日志
        return result
    # 导出行证据已生成，接着写组审计；审计失败同样不删除
    audit_id = _write_audit(
        writer,
        action,
        table,
        {
            "days": days,
            "count": len(rows),
            "time_range": preview["time_range"],
            "quarantine_file": export_path,
            "reason": "retention",
        },
        audit_db,
    )
    if audit_id is None:
        result["skipped_reason"] = "audit_failed"
        result["quarantine_file"] = export_path
        return result
    cur = db.execute(f"DELETE FROM {table} WHERE {condition}", params)
    # rowcount 是真实删除数；并发变化时以它为准
    result.update(
        deleted=int(getattr(cur, "rowcount", 0) or 0),
        audit_id=audit_id,
        quarantine_file=export_path,
    )
    return result


def cleanup_query_metrics(
    db: Any,
    days: int,
    *,
    data_dir: str,
    dry_run: bool = False,
    audit_writer: AuditWriter | None = None,
    audit_db: Any = None,
) -> dict[str, Any]:
    """query_metrics 按 `recorded_at` 保留期清理（先导出并在删除前审计）。"""
    # 指标表按写入时间保留；批次表引用它，故调度顺序先指标后批次
    return _cleanup_rows(
        db,
        table="query_metrics",
        time_col="recorded_at",
        days=days,
        data_dir=data_dir,
        action=AUDIT_QUERY_METRICS,
        dry_run=dry_run,
        audit_writer=audit_writer,
        audit_db=audit_db,
    )


def cleanup_batch_state(
    db: Any,
    days: int,
    *,
    data_dir: str,
    dry_run: bool = False,
    audit_writer: AuditWriter | None = None,
    audit_db: Any = None,
) -> dict[str, Any]:
    """batch_state 按 `updated_at` 清理；仍被 query_metrics 引用的行跳过（待指标先清）。"""
    # 外键仍被指标引用时不能删批次；这类行跳过并单独计数，等指标先清
    days = max(1, int(days))
    no_metrics = " AND NOT EXISTS (SELECT 1 FROM query_metrics q WHERE q.batch_id = batch_state.batch_id)"
    result = _cleanup_rows(
        db,
        table="batch_state",
        time_col="updated_at",
        days=days,
        data_dir=data_dir,
        action=AUDIT_BATCH_STATE,
        condition_extra=no_metrics,
        dry_run=dry_run,
        audit_writer=audit_writer,
        audit_db=audit_db,
    )
    params = (f"-{days} days",)
    blocked = db.fetchone(
        "SELECT COUNT(*) AS c FROM batch_state WHERE datetime(updated_at) < datetime('now', ?) "
        "AND EXISTS (SELECT 1 FROM query_metrics q WHERE q.batch_id = batch_state.batch_id)",
        params,
    )
    result["skipped_with_metrics"] = int(blocked["c"] if blocked else 0)
    return result


# ── 统一入口：scheduler 调用 ─────────────────────────────────
def run_retention_groups(
    db: Any,
    cfg: Any,
    *,
    library_root: str,
    data_dir: str,
    dry_run: bool = False,
    audit_writer: AuditWriter | None = None,
    audit_db: Any = None,
    now: float | None = None,
) -> dict[str, Any]:
    """执行四个扩展保留期组，返回聚合计数与逐组结果。"""
    # 配置缺失/为 0 时回落安全默认值，避免一次配置错误把保留期变成 0 天
    writer = audit_writer or write_audit
    audit_target = audit_db if audit_db is not None else db
    quarantine_days = int(cfg.get("retention.quarantine_days", 90) or 90)
    metrics_days = int(cfg.get("retention.query_metrics_days", 90) or 90)
    batch_days = int(cfg.get("retention.batch_state_days", 180) or 180)
    max_gb = float(cfg.get("retention.announcement_max_gb", 5) or 5)
    min_ratio = float(cfg.get("retention.announcement_min_free_ratio", 0.2) or 0.2)
    raw_dir = str(cfg.get("announcement.raw_dir", "") or "") or os.path.join(data_dir, "announcements")
    # 延迟导入附件模块，避免两个模块顶层互相导入
    from .retention_attachments import cleanup_announcement_attachments

    groups = {
        "quarantine": cleanup_quarantine(
            library_root, quarantine_days, dry_run=dry_run, audit_db=audit_target,
            audit_writer=writer, now=now,
        ),
        "query_metrics": cleanup_query_metrics(
            db, metrics_days, data_dir=data_dir, dry_run=dry_run,
            audit_writer=writer, audit_db=audit_target,
        ),
        "batch_state": cleanup_batch_state(
            db, batch_days, data_dir=data_dir, dry_run=dry_run,
            audit_writer=writer, audit_db=audit_target,
        ),
        "announcement_attachments": cleanup_announcement_attachments(
            db, raw_dir, data_dir, max_bytes=int(max_gb * 1024**3),
            min_free_ratio=min_ratio, dry_run=dry_run, audit_db=audit_target,
            audit_writer=writer,
        ),
    }
    return {
        "would_delete": sum(int(g.get("would_delete") or 0) for g in groups.values()),
        "deleted": sum(int(g.get("deleted") or 0) for g in groups.values()),
        "audit_ids": [aid for g in groups.values() for aid in (g.get("audit_ids") or [])],
        "groups": groups,
    }


__all__ = [
    "cleanup_batch_state",
    "cleanup_query_metrics",
    "cleanup_quarantine",
    "run_retention_groups",
]
