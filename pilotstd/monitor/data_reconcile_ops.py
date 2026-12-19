# 模块：项目/监控/归档管道 v2 对账动作层（外部送回 / 每日五数 / D1 缺件生命周期）
"""归档管道 v2 的**写动作层**：外部孤儿送回、每日五数报告、D1 缺件软删/30 天清理。

拆出原因（G-010）：`data_reconcile.py` 是周巡检编排主模块，v2 动作层再放进去会 >500
有效代码行；本模块从主模块再导出，对外 API 与 `data_reconcile` 保持一致。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from typing import Any

from pilotstd.core.audit import write_audit
from pilotstd.core.file_index import _is_mass_delete_anomaly
from pilotstd.core.retention import apply_id_statements, build_result, range_of, split_by_existence
from pilotstd.core.time_utils import iso_now
from pilotstd.monitor.external_writes import (
    external_inbox_for,
    mark_self_write,
    record_sent_to_inbox,
    was_sent_to_inbox,
)
from pilotstd.monitor.reconcile_checks import (
    GROUP_DISK_ORPHAN,
    GROUP_DUPLICATE_SHA256,
    GROUP_FILE_INDEX_MISSING,
    collect_duplicate_groups,
    collect_missing_registrations,
    collect_orphans,
)

logger = logging.getLogger("pilotstd.monitor.data_reconcile")

# 每日五数报告独立状态键（与周巡检报告结构分开，互不覆盖）。
STATE_KEY_DAILY = "monitor_state.data_reconcile_daily_report"
DAILY_SCHEMA = 1

# 每日五数告警阈值：默认「有异常即报」；调度接线可传 thresholds 覆盖（不新增忽略开关）。
DAILY_THRESHOLDS: dict[str, int] = {
    "unregistered_files": 0,
    "duplicate_groups": 0,
    "missing_files": 0,
}
# 每日阈值 → 既有对账组名（复用 `data_reconcile_alert` 载荷与 i18n 组名，不新增事件）。
_DAILY_ALERT_GROUP = {
    "unregistered_files": GROUP_DISK_ORPHAN,
    "duplicate_groups": GROUP_DUPLICATE_SHA256,
    "missing_files": GROUP_FILE_INDEX_MISSING,
}
# D1 缺件生命周期审计动作（与 `external_writes.ACTION_SENT_TO_INBOX` 并列的域动作）。
ACTION_MISSING_CONFIRMED = "MISSING_CONFIRMED"


def _core() -> Any:
    """惰性取 `data_reconcile` 的共享服务（避免模块级循环导入）。"""
    from . import data_reconcile

    return data_reconcile


# ── 归档管道 v2：外部送回 / 每日五数 / D1 缺件生命周期 ────────────
# 写动作全部集中在本节；周巡检 `run_reconcile` 仍默认零业务写入。
# 所有动作都以 `tmp_path` 级临时库/临时目录可测；生产上库根不存在（未挂载）时一律跳过。
def _norm_path(path: str) -> str:
    """路径比较归一（Windows 大小写不敏感，与对账口径一致）。"""
    return os.path.normcase(os.path.abspath(path))


def _hash_matches(path: str, sha256: str, size: int) -> bool:
    """候选文件是否与登记同 hash（size>0 时先按大小过滤，避免无谓读全文）。"""
    if not sha256 or not os.path.isfile(path):
        return False
    try:
        if size > 0 and os.path.getsize(path) != size:
            return False
        from pilotstd.core.file_utils import hash_file_content

        return hash_file_content(path) == sha256
    except OSError as exc:
        # 候选文件读取失败（权限/占用）按「不匹配」处理，但必须留痕（G-050：不许降级为静默/调试）
        logger.warning("缺件核实读取候选失败（按不匹配处理）: %s: %s", path, exc)  # i18n-allow: 内部诊断日志
        return False


def _find_same_hash(root: str, sha256: str, size: int) -> str:
    """在目录树中找同 hash 文件（隔离区/回收站核实用）；找不到返回空串。"""
    if not root or not os.path.isdir(root) or not sha256:
        return ""
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            path = os.path.join(dirpath, name)
            if _hash_matches(path, sha256, size):
                return path
    return ""


def locate_missing_evidence(
    db: Any, entry: dict[str, Any], *, quarantine_root: str = "", recycle_root: str = ""
) -> dict[str, str]:
    """D1 核实顺序：隔离区同 hash → 回收站同 hash → 其他登记路径。

    返回 `{location: quarantine|recycle|registered|"", path}`；`location=""` 表示确认丢失。
    """
    sha = str(entry.get("sha256") or "")
    size = int(entry.get("size") or 0)
    for location, root in (("quarantine", quarantine_root), ("recycle", recycle_root)):
        found = _find_same_hash(str(root or ""), sha, size)
        if found:
            return {"location": location, "path": found}
    original = _norm_path(str(entry.get("path") or ""))
    for sql in (
        "SELECT file_path AS path, file_hash AS sha256 FROM file_index",
        "SELECT path, sha256 FROM doc_index",
    ):
        for row in db.fetchall(sql):
            path = str(row.get("path") or "")
            if not path or _norm_path(path) == original:
                continue
            if str(row.get("sha256") or "") != sha or not os.path.isfile(path):
                continue
            return {"location": "registered", "path": path}
    return {"location": "", "path": ""}


# 外部送回动作边界：只处理库根散件（at_root），分类目录孤儿的存量先人工定性、不自动搬。
def send_external_orphans(
    db: Any, orphans: list[dict[str, Any]], inbox_root: str, *, date: str | None = None, sent_at: str | None = None
) -> dict[str, int]:
    """库根外部孤儿 → `inbox/_external/<日期>`（只写审计、不写 doc_index；审计持久防重复）。

    只处理 `at_root=True` 的库根散件：分类目录里的存量（891）先定性，不自动搬。
    `was_sent_to_inbox` 以审计为持久事实，重启后同一原路径不会再搬第二次（D8）。
    """
    stats = {"moved": 0, "skipped": 0, "failed": 0}
    target_dir = external_inbox_for(inbox_root, date)
    for item in orphans:
        if not item.get("at_root"):
            continue
        src = str(item.get("path") or "")
        if not src or not os.path.isfile(src):
            continue
        if was_sent_to_inbox(db, src):
            stats["skipped"] += 1
            continue
        target = target_dir / os.path.basename(src)
        base, index = target, 1
        while target.exists():
            target = base.with_name(f"{base.stem}_{index}{base.suffix}")
            index += 1
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            mark_self_write(target)  # 自身写入事件忽略（正确性仍靠审计持久记录）
            shutil.move(src, str(target))
            record_sent_to_inbox(db, original_path=src, inbox_path=str(target), sent_at=sent_at)
            stats["moved"] += 1
        except OSError as exc:
            logger.warning("外部孤儿送回失败: %s: %s", src, exc)  # i18n-allow: 内部运维日志
            stats["failed"] += 1
    return stats


# D1 软删：核实顺序在 locate_missing_evidence；这里只落 status/missing_at + 审计，绝不删行/删文件。
def mark_confirmed_missing(
    db: Any,
    entries: list[dict[str, Any]] | None = None,
    *,
    now: str | None = None,
    quarantine_root: str = "",
    recycle_root: str = "",
) -> dict[str, int]:
    """D1 确认缺件 → 软删（file_index.file_status='missing' / doc_index.status='missing'）+ 审计。

    不删行、不删文件；核实到隔离区/回收站/其他登记路径时把证据写进审计 detail
    （内容未丢，仅库内登记路径失效），仍按缺件软删，等 30 天清理任务收尾。
    """
    stamp = now or iso_now()
    pending = collect_missing_registrations(db) if entries is None else entries
    stats = {"marked": 0, "skipped": 0, "evidence": 0}
    for entry in pending:
        source = str(entry.get("source") or "")
        entry_id = int(entry.get("id") or 0)
        path = str(entry.get("path") or "")
        evidence = locate_missing_evidence(
            db, entry, quarantine_root=quarantine_root, recycle_root=recycle_root
        )
        if source == "file_index":
            cursor = db.execute(
                "UPDATE file_index SET file_status='missing', missing_at=?, last_checked=datetime('now') "
                "WHERE id=? AND file_status<>'missing'",
                (stamp, entry_id),
            )
        else:
            cursor = db.execute(
                "UPDATE doc_index SET status='missing', missing_at=?, updated_at=? "
                "WHERE id=? AND status='active'",
                (stamp, stamp, entry_id),
            )
        if cursor.rowcount != 1:
            stats["skipped"] += 1
            continue
        if evidence["location"]:
            stats["evidence"] += 1
        detail = {
            "index": source,
            "sha256": str(entry.get("sha256") or ""),
            "evidence_location": evidence["location"],
            "evidence_path": evidence["path"],
        }
        db.execute(
            "INSERT INTO audit_logs(action, resource, detail, timestamp) VALUES (?, ?, ?, ?)",
            (ACTION_MISSING_CONFIRMED, path, json.dumps(detail, ensure_ascii=False), stamp),
        )
        stats["marked"] += 1
    return stats


# 30 天清理：先判文件是否回归（挂载恢复则恢复 active），否则只删登记行；文件系统永不动。
def cleanup_missing_registrations(
    db: Any,
    *,
    retention_days: int = 30,
    now: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """30 天清理：只清**软删登记**，不删正常文件；文件回归（挂载恢复）则恢复 active。

    0.274.17：候选只读分类 → 写审计 → 才 UPDATE/DELETE；审计失败整组跳过。
    `dry_run=True` 只返回 `would_delete`/`time_range`，不改库、不写审计。
    """
    stamp = now or iso_now()
    days = max(1, int(retention_days))
    cutoff = f"-{days} days"
    stale_std = db.fetchall(
        "SELECT id, file_path, missing_at FROM file_index"
        " WHERE file_status='missing' AND missing_at IS NOT NULL"
        " AND datetime(missing_at) < datetime(?, ?)",
        (stamp, cutoff),
    )
    stale_doc = db.fetchall(
        "SELECT id, path, missing_at FROM doc_index"
        " WHERE status='missing' AND missing_at IS NOT NULL"
        " AND datetime(missing_at) < datetime(?, ?)",
        (stamp, cutoff),
    )
    std_restore, std_delete = split_by_existence(stale_std, "file_path")
    doc_restore, doc_delete = split_by_existence(stale_doc, "path")
    deleting = [*std_delete, *doc_delete]
    time_range = range_of([row.get("missing_at") for row in deleting])
    result = build_result(
        dry_run=dry_run,
        would_delete=len(deleting),
        time_range=time_range,
        file_index_cleared=len(std_delete),
        doc_index_cleared=len(doc_delete),
        restored=len(std_restore) + len(doc_restore),
        retention_days=days,
    )
    if dry_run or not (deleting or std_restore or doc_restore):
        return result
    detail = {**result, "time_range": time_range}
    detail["deleted"] = result["would_delete"]
    try:
        audit_id = write_audit(
            action="MISSING_REGISTRATION_CLEANUP",
            resource="file_index+doc_index",
            detail=detail,
            db=db,
            strict=True,
        )
    except Exception:
        logger.exception("缺件清理审计失败，跳过清理")  # i18n-allow: 内部运维日志
        result["skipped_reason"] = "audit_failed"
        return result
    # write_audit(strict=True) 写失败会抛，但返回 0 也说明没写成审计行；缺件清理会删或恢复索引，必须先拿到 audit_id。
    # 拿不到就按 audit_failed 整组跳过，宁可不清理也不在无审计时动数据，返回给调用方的仍是未执行的计划。
    if not audit_id:
        result["skipped_reason"] = "audit_failed"
        return result
    apply_id_statements(
        db,
        [
            ("UPDATE file_index SET file_status='active', missing_at=NULL WHERE id=?", std_restore),
            ("UPDATE doc_index SET status='active', missing_at=NULL WHERE id=?", doc_restore),
            ("DELETE FROM file_index WHERE id=?", std_delete),
            ("DELETE FROM doc_index WHERE id=?", doc_delete),
        ],
    )
    result.update(
        deleted=len(std_delete) + len(doc_delete),
        audit_id=int(audit_id),
        file_index_cleared=len(std_delete),
        doc_index_cleared=len(doc_delete),
    )
    return result


def _scalar(db: Any, sql: str) -> int:
    """执行 `SELECT COUNT(*) AS c` 并返回整数。"""
    row = db.fetchone(sql)
    return int(row["c"]) if row and row.get("c") is not None else 0


# 五数口径：库内登记 / 库根直下文件 / 无登记孤儿 / 重复组 / 缺件（含已软删待清理）。
def _daily_counts(db: Any, root: str, settings: dict[str, Any]) -> dict[str, int]:
    """每日五数：库内文件 / 库根文件 / 无登记文件 / 重复组 / 缺件。"""
    top_level_files = 0
    if root and os.path.isdir(root):
        with os.scandir(root) as it:
            top_level_files = sum(1 for item in it if item.is_file() and not item.name.startswith("."))
    marked_missing = _scalar(db, "SELECT COUNT(*) AS c FROM file_index WHERE file_status='missing'") + _scalar(
        db, "SELECT COUNT(*) AS c FROM doc_index WHERE status='missing'"
    )
    return {
        "library_files": _scalar(db, "SELECT COUNT(*) AS c FROM file_index WHERE file_status<>'missing'"),
        "top_level_files": top_level_files,
        "unregistered_files": len(collect_orphans(db, settings)[1]),
        "duplicate_groups": len(collect_duplicate_groups(db)),
        "missing_files": len(collect_missing_registrations(db)) + marked_missing,
    }


def _apply_daily_actions(
    db: Any,
    settings: dict[str, Any],
    *,
    root: str,
    inbox: str,
    stamp: str,
    quarantine_root: str,
    recycle_root: str,
) -> tuple[dict[str, int], dict[str, Any], dict[str, int]]:
    """每日写动作：外部孤儿送回 → D1 软删（含挂载异常保护）→ 30 天清理。"""
    external = {"moved": 0, "skipped": 0, "failed": 0}
    missing_stats: dict[str, Any] = {"marked": 0, "skipped": 0, "evidence": 0}
    cleaned = {"file_index_cleared": 0, "doc_index_cleared": 0, "restored": 0}
    if not root or not os.path.isdir(root):
        return external, missing_stats, cleaned
    orphans = collect_orphans(db, settings)[1]
    if inbox:
        external = send_external_orphans(db, orphans, inbox, sent_at=stamp)
    entries = collect_missing_registrations(db)
    total_regs = _scalar(db, "SELECT COUNT(*) AS c FROM file_index") + _scalar(
        db, "SELECT COUNT(*) AS c FROM doc_index WHERE status<>'missing'"
    )
    if _is_mass_delete_anomaly(total_regs, len(entries)):
        # 挂载/根目录异常保护（与启动校验同判据）：整库大面积「缺件」时只报告不软删
        missing_stats = {"marked": 0, "skipped": len(entries), "evidence": 0, "guard": "mount_guard"}
    else:
        missing_stats = mark_confirmed_missing(
            db, entries, now=stamp, quarantine_root=quarantine_root, recycle_root=recycle_root
        )
    cleaned = cleanup_missing_registrations(db, now=stamp)
    return external, missing_stats, cleaned


def _daily_alert_report(exceeded: dict[str, int]) -> dict[str, Any]:
    """每日阈值 → 复用 `data_reconcile_alert` 的汇总载荷（结构与周巡检报告一致）。"""
    return {
        "drift_total": sum(exceeded.values()),
        "groups": [{"group": _DAILY_ALERT_GROUP.get(key, key), "drift": value} for key, value in exceeded.items()],
        "db_health": {},
    }


def run_daily_report(
    db: Any = None,
    cfg: Any = None,
    notification_mgr: Any = None,
    *,
    now: str | None = None,
    thresholds: dict[str, int] | None = None,
    library_root: str | None = None,
    inbox_root: str | None = None,
    quarantine_root: str | None = None,
    recycle_root: str | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    """每日五数报告 + 外部孤儿送回 + D1 缺件软删/清理（默认执行；`apply=False` 只读）。

    安全包络：库根不存在（未挂载）时跳过一切写动作，避免把「挂载失败」误判成整库缺件；
    告警复用既有 `data_reconcile_alert` 事件/报告结构，不新增「忽略告警」开关。
    """
    started = time.monotonic()
    stamp = now or iso_now()
    settings = _core().load_config(cfg)
    root = str(library_root if library_root is not None else settings.get("library_root") or "")
    settings["library_root"] = root
    inbox = str(inbox_root if inbox_root is not None else settings.get("inbox_root") or "")
    own_db = db is None
    target_db = _core()._db() if own_db else db
    if quarantine_root is None:
        from pilotstd.core.config.paths import get_data_dir

        quarantine_root = os.path.join(get_data_dir(), "_quarantine")
    if recycle_root is None:
        recycle_root = os.path.join(root, ".recycle") if root else ""
    external = {"moved": 0, "skipped": 0, "failed": 0}
    missing_stats: dict[str, Any] = {"marked": 0, "skipped": 0, "evidence": 0}
    cleaned = {"file_index_cleared": 0, "doc_index_cleared": 0, "restored": 0}
    try:
        if apply:
            external, missing_stats, cleaned = _apply_daily_actions(
                target_db,
                settings,
                root=root,
                inbox=inbox,
                stamp=stamp,
                quarantine_root=quarantine_root,
                recycle_root=recycle_root,
            )
        counts = _daily_counts(target_db, root, settings)
        threshold_map = dict(DAILY_THRESHOLDS if thresholds is None else thresholds)
        exceeded = {
            key: int(counts[key])
            for key, limit in threshold_map.items()
            if key in counts and int(counts[key]) > int(limit)
        }
        report: dict[str, Any] = {
            "schema": DAILY_SCHEMA,
            "kind": "daily",
            "generated_at": stamp,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "library_root": root,
            "counts": counts,
            "thresholds": threshold_map,
            "exceeded": exceeded,
            "external": external,
            "missing": missing_stats,
            "cleanup": cleaned,
        }
        alert_report = _daily_alert_report(exceeded) if exceeded else None
        report["alerted"] = (
            _core()._send_alert(notification_mgr, alert_report) if alert_report is not None else False
        )
        report["stored"] = _core().store_report(report, db=target_db, state_key=STATE_KEY_DAILY) if apply else False
        return report
    finally:
        if own_db:
            target_db.close()


def run_scheduled_daily(notification_mgr: Any = None, db: Any = None, cfg: Any = None) -> dict[str, Any]:
    """每日报告调度入口（由调度接线调用）：汇报五数/超阈值/送回/软删/清理摘要。"""
    report = run_daily_report(db=db, cfg=cfg, notification_mgr=notification_mgr, apply=False)
    return {
        "generated_at": report.get("generated_at"),
        "counts": report.get("counts", {}),
        "exceeded": report.get("exceeded", {}),
        "external": report.get("external", {}),
        "missing": report.get("missing", {}),
        "cleanup": report.get("cleanup", {}),
        "stored": report.get("stored", False),
        "alerted": report.get("alerted", False),
    }
