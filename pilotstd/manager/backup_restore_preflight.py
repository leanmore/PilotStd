# 模块：管理器/备份运维—恢复预检与恢复点列表（P2-24）
"""恢复前只读预检：备份可读/完整性/关键表/版本一致/空间；以及恢复点列表。"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
from datetime import datetime
from typing import Any, Callable

from pilotstd.core.file_utils import hash_file_content

from .backup_drill import (
    _SQLITE_HEADER,
    CRITICAL_TABLES,
    _integrity_check,
    _read_header,
    probe_metadata,
)
from .backup_paths import get_backup_dir
from .backup_restore_common import RestoreError

logger = logging.getLogger(__name__)

# 预检项登记回调：name/ok/detail，返回 ok（便于链式早停）
AddCheck = Callable[..., bool]


def list_restore_points(db_path: str) -> list[dict[str, Any]]:
    """列出可恢复的备份点（只读）。"""
    backup_dir = get_backup_dir(db_path)
    try:
        names = os.listdir(backup_dir)
    except OSError as exc:
        # 备份目录不可读不是“没有备份”：留痕后按空列表返回
        logger.warning("恢复点目录不可读: %s (%s)", backup_dir, exc)  # i18n-allow: 内部运维日志
        return []
    points: list[dict[str, Any]] = []
    for name in sorted(names):
        if name.startswith(".") or not name.lower().endswith((".bak", ".db")):
            continue
        path = os.path.join(backup_dir, name)
        try:
            stat = os.stat(path)
        except OSError as exc:
            # 单个文件 stat 失败（并发清理等）跳过，但保留痕迹
            logger.warning("恢复点 stat 失败，跳过: %s (%s)", path, exc)  # i18n-allow: 内部运维日志
            continue
        points.append(
            {
                "name": name,
                "size": int(stat.st_size),
                "mtime": float(stat.st_mtime),
                "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }
        )
    points.sort(key=lambda item: item["mtime"], reverse=True)
    return points


def _resolve_backup(db_path: str, name: str) -> str:
    """把备份文件名解析为 `backups/` 内的真实路径；非法/不存在抛 RestoreError。"""
    if (
        not name
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or os.path.basename(name) != name
        or not name.lower().endswith((".bak", ".db"))
    ):
        raise RestoreError("invalid_backup_name", f"非法备份文件名: {name}")  # i18n-allow: 内部错误
    backup_dir = os.path.realpath(get_backup_dir(db_path))
    target = os.path.realpath(os.path.join(backup_dir, name))
    if not target.startswith(backup_dir + os.sep) or not os.path.isfile(target):
        raise RestoreError("backup_not_found", f"备份文件不存在: {name}")  # i18n-allow: 内部错误
    return target


def _plan_hash(db_path: str, backup_name: str, backup_path: str) -> str:
    """计划哈希绑定当前库路径 + 备份文件内容/大小；备份变了 apply 即 stale。"""
    try:
        digest = hash_file_content(backup_path)
    except OSError as exc:
        raise RestoreError("backup_unreadable", str(exc)) from exc
    payload = {
        "db_path": os.path.abspath(db_path),
        "backup_name": backup_name,
        "backup_sha256": digest,
        "backup_size": os.path.getsize(backup_path),
    }
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _check_backup(report: dict[str, Any], backup_name: str, add: AddCheck) -> str:
    """检查候选备份文件；返回空串表示通过，否则返回失败原因码。"""
    try:
        backup_path = _resolve_backup(str(report["db_path"]), backup_name)
    except RestoreError as exc:
        add("backup_path", False, exc.detail)
        return exc.code
    add("backup_path", True)
    try:
        report["backup"] = {
            "path": backup_path,
            "name": backup_name,
            "size": os.path.getsize(backup_path),
            "mtime": os.path.getmtime(backup_path),
        }
    except OSError as exc:
        add("backup_stat", False, str(exc))
        return "backup_unreadable"
    add("backup_stat", True)
    try:
        header = _read_header(backup_path)
    except OSError as exc:
        add("sqlite_header", False, str(exc))
        return "backup_unreadable"
    if header != _SQLITE_HEADER:
        add("sqlite_header", False, f"header={header!r}")
        return "not_sqlite"
    add("sqlite_header", True)
    try:
        meta = probe_metadata(backup_path)
        integrity = _integrity_check(backup_path)
    except (sqlite3.DatabaseError, OSError) as exc:
        add("backup_readable", False, str(exc))
        return "backup_unreadable"
    if integrity.strip() != "ok":
        add("backup_integrity", False, integrity[:300])
        return "backup_integrity_failed"
    add("backup_integrity", True)
    missing = [table for table in CRITICAL_TABLES if table not in meta["tables"]]
    if missing:
        add("backup_tables", False, f"missing={missing}")
        return "backup_missing_tables"
    add("backup_tables", True)
    report["backup"].update(
        {
            "sha256": hash_file_content(backup_path),
            "user_version": meta["user_version"],
            "schema_version": meta.get("schema_version", meta["user_version"]),
            "table_count": meta["table_count"],
            "key_row_counts": meta["key_row_counts"],
        }
    )
    return ""


def _check_current(db_path: str, report: dict[str, Any], add: AddCheck) -> str:
    """检查当前库可读且完整；返回空串表示通过。"""
    if not os.path.isfile(db_path):
        add("current_db", False, f"当前库不存在: {db_path}")  # i18n-allow: 内部检查详情
        return "current_db_missing"
    try:
        meta = probe_metadata(db_path)
        integrity = _integrity_check(db_path)
    except (sqlite3.DatabaseError, OSError) as exc:
        add("current_db", False, str(exc))
        return "current_db_unreadable"
    if integrity.strip() != "ok":
        add("current_db", False, integrity[:300])
        return "current_db_integrity_failed"
    add("current_db", True)
    report["current"] = {
        "path": db_path,
        "size": os.path.getsize(db_path),
        "user_version": meta["user_version"],
        "schema_version": meta.get("schema_version", meta["user_version"]),
        "table_count": meta["table_count"],
        "key_row_counts": meta["key_row_counts"],
    }
    return ""


def preflight(db_path: str, backup_name: str) -> dict[str, Any]:
    """只读预检：备份可读/完整/表齐、当前库可读、版本一致、磁盘空间足够。"""
    # 检查项逐条追加，便于 API 原样返回人工核对
    checks: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "ok": False,
        "reason": "",
        "db_path": db_path,
        "backup_name": backup_name,
        "checks": checks,
        "plan_hash": "",
        "backup": {},
        "current": {},
    }

    def add(name: str, ok: bool, detail: str = "") -> bool:
        """追加一条预检结果并返回 ok（调用方据此决定是否早停）。"""
        checks.append({"name": name, "ok": bool(ok), "detail": detail})
        return ok

    # 先备份、后当前库；任一步失败都不继续后续检查
    reason = _check_backup(report, backup_name, add)
    if not reason:
        reason = _check_current(db_path, report, add)
    if not reason:
        backup_version = int(report["backup"].get("schema_version", report["backup"]["user_version"]))
        current_version = int(report["current"].get("schema_version", report["current"]["user_version"]))
        if backup_version != current_version:
            # 版本不一致时禁止恢复：运行中的当前版本能否读旧 schema 无法保证
            reason = "schema_version_mismatch"
            add(
                "schema_version",
                False,
                f"backup={backup_version} current={current_version}; "
                "cross-schema rollback: see docs/ops/release-rollback.md section 4 "
                "(stop writes + pre_migration backup + old image)",
            )
        else:
            add("schema_version", True)
    if not reason:
        try:
            free = shutil.disk_usage(os.path.dirname(os.path.abspath(db_path))).free
        except OSError as exc:
            reason = "disk_unavailable"
            add("free_space", False, str(exc))
        else:
            needed = int(report["current"]["size"])
            # 安全备份需要与当前库等量的空间；不足时不让恢复开始
            if free < needed:
                reason = "insufficient_space"
                add("free_space", False, f"free={free} needed>={needed}")
            else:
                add("free_space", True, f"free={free}")
    if not reason:
        # 计划哈希绑定备份内容，dry-run 后备份被改则 apply 判 stale
        report["plan_hash"] = _plan_hash(db_path, backup_name, str(report["backup"]["path"]))
    report["reason"] = reason
    report["ok"] = not reason and all(item["ok"] for item in checks)
    return report


__all__ = ["_plan_hash", "_resolve_backup", "list_restore_points", "preflight"]
