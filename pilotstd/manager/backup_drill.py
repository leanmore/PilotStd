# 模块：管理器/备份运维—备份可恢复性演练（临时目录恢复 + 隔离校验 + 报告）
"""备份可恢复性演练：把"每周有备份"升级为"备份真的能恢复"。

演练**只读**生产侧两类对象，绝不修改它们：

1. 最近一个定时/手动备份文件（`.bak`，与数据库同级的 `backups/` 目录）；
2. 备份文件的元数据（表数 / `_schema_version` 应用 schema 版本 / `PRAGMA user_version` /
   关键表行数 / 页数）。

恢复目标固定写在 `tempfile.mkdtemp()` 创建的临时目录里，校验完成后整目录删除；
生产数据库文件自始至终不会被打开。校验项：

- 文件头是否为 SQLite 格式（识别"损坏/根本不是数据库"的备份）；
- 用 SQLite 在线备份 API 恢复到隔离文件（识别"能打开但恢复失败"的备份）；
- 恢复库的 `PRAGMA integrity_check` 必须为 `ok`；
- 关键表（`file_index` / `standards` / `notification_log`）必须存在；
- 恢复库的表数 / 版本号 / 关键表行数 / 页数必须与备份文件元数据一致（缺表或元数据不符）；
- 关键表抽样若干行，关键字段不得为空。

结果落盘为 JSON 报告（默认与数据库同级的 `backup_drill_report.json`），并通过既有
通知体系发送一条结果通知（复用 `auto_backup` 事件，载荷 `mode="drill"`）。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import datetime

from pilotstd.core.time_utils import iso_now

from .backup_paths import get_backup_dir, latest_scheduled_backup

logger = logging.getLogger(__name__)

# 演练报告的落盘文件名（与数据库同级，属运维产物，不是备份文件）
REPORT_FILENAME = "backup_drill_report.json"
# 报告结构版本：字段增删时递增，消费方据此兼容旧报告
REPORT_SCHEMA_VERSION = 1
# SQLite 文件头的固定 16 字节
_SQLITE_HEADER = b"SQLite format 3\x00"
# 关键表 → 必须存在的表（行数一致性另由元数据比对覆盖）
CRITICAL_TABLES: dict[str, tuple[str, ...]] = {
    "file_index": ("file_path",),
    "standards": ("code", "name"),
    "notification_log": ("event_type",),
}
# 抽样校验只看**结构上必须非空**的字段，不做数据质量判定：
# `standards.code/name` 在生产可合法为空（714 行空 code / 14 行空 name，名称回填/历史数据），
# 若把空值判为备份损坏，正常备份会永远 sample_invalid（2026-12-01 生产报告即此）。
SAMPLE_FIELDS: dict[str, tuple[str, ...]] = {
    "file_index": ("file_path",),
    "notification_log": ("event_type",),
}
# 每张关键表一条静态 COUNT 语句（拆开写，避免动态拼接表名影响 SQL 结构门禁）
_TABLE_COUNT_SQL: dict[str, str] = {
    "file_index": "SELECT COUNT(*) FROM file_index",
    "standards": "SELECT COUNT(*) FROM standards",
    "notification_log": "SELECT COUNT(*) FROM notification_log",
}
# 抽样语句：字段固定，行数由参数传入（与 SAMPLE_FIELDS 同集合）
_TABLE_SAMPLE_SQL: dict[str, str] = {
    "file_index": "SELECT file_path FROM file_index LIMIT ?",
    "notification_log": "SELECT event_type FROM notification_log LIMIT ?",
}
# 失败原因码（写进报告 JSON 与通知载荷；通知侧由 i18n 翻译为三语可读文案）
REASON_OK = "ok"
REASON_NO_BACKUP = "no_backup"
REASON_CORRUPTED = "corrupted"
REASON_RESTORE_FAILED = "restore_failed"
REASON_INTEGRITY_FAILED = "integrity_check_failed"
REASON_MISSING_TABLES = "missing_tables"
REASON_METADATA_MISMATCH = "metadata_mismatch"
REASON_SAMPLE_INVALID = "sample_invalid"
REASON_UNEXPECTED = "unexpected_error"


def default_report_path(db_path: str) -> str:
    """返回演练报告的默认落盘路径（与数据库同级）。"""
    return os.path.join(os.path.dirname(db_path), REPORT_FILENAME)


def _connect_readonly(db_path: str) -> sqlite3.Connection:
    """以只读 URI 打开 SQLite 文件（备份文件绝不会被写）。"""
    return sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)


def _read_header(path: str) -> bytes:
    """读取文件头 16 字节（不解析 SQLite，可用性判断在后续步骤）。"""
    with open(path, "rb") as f:
        return f.read(len(_SQLITE_HEADER))


def probe_metadata(db_path: str) -> dict:
    """只读探测一个 SQLite 文件的结构元数据（表/版本/关键表行数/页数）。

    该函数被调用两次：一次针对备份文件、一次针对恢复后的隔离文件；
    两者逐字段相等才说明"恢复过程没有丢表/丢数据"。
    """
    conn = _connect_readonly(db_path)
    try:
        user_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        tables = sorted(str(row[0]) for row in rows if not str(row[0]).startswith("sqlite_"))
        # 应用 schema 版本在 `_schema_version`（PRAGMA user_version 恒为 0，不能作为版本判据）
        schema_version = user_version
        if "_schema_version" in tables:
            row = conn.execute("SELECT MAX(version) FROM _schema_version").fetchone()
            schema_version = int(row[0] or 0) if row else 0
        key_rows: dict[str, int] = {}
        for table in CRITICAL_TABLES:
            if table in tables:
                key_rows[table] = int(conn.execute(_TABLE_COUNT_SQL[table]).fetchone()[0])
    finally:
        conn.close()
    return {
        "user_version": user_version,
        "schema_version": schema_version,
        "page_count": page_count,
        "table_count": len(tables),
        "tables": tables,
        "key_row_counts": key_rows,
    }


def _restore_backup(backup_path: str, target_path: str) -> None:
    """用 SQLite 在线备份 API 把备份恢复到目标文件（目标必须在临时目录）。"""
    src = _connect_readonly(backup_path)
    dst = sqlite3.connect(target_path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def _integrity_check(db_path: str) -> str:
    """执行 `PRAGMA integrity_check`，返回原始结果（正常为 `ok`）。"""
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()
    return "; ".join(str(row[0]) for row in rows) if rows else "empty"


def _sample_rows(db_path: str, sample_rows: int) -> list[dict]:
    """对关键表抽样，统计结构上必须非空的字段为空的行数（空表不算失败）。"""
    conn = sqlite3.connect(db_path)
    try:
        results: list[dict] = []
        for table in SAMPLE_FIELDS:
            rows = conn.execute(_TABLE_SAMPLE_SQL[table], (sample_rows,)).fetchall()
            invalid = sum(1 for row in rows if any(v is None or str(v).strip() == "" for v in row))
            results.append({"table": table, "sampled": len(rows), "invalid": invalid})
    finally:
        conn.close()
    return results


def _metadata_problems(backup_meta: dict, restored_meta: dict) -> list[str]:
    """比较备份与恢复库的元数据，返回差异描述（空列表表示完全一致）。"""
    problems: list[str] = []
    for field in ("user_version", "schema_version", "page_count", "table_count"):
        if backup_meta[field] != restored_meta[field]:
            problems.append(f"{field}: backup={backup_meta[field]} restored={restored_meta[field]}")
    if backup_meta["key_row_counts"] != restored_meta["key_row_counts"]:
        problems.append(
            f"key_row_counts: backup={backup_meta['key_row_counts']} restored={restored_meta['key_row_counts']}"
        )
    return problems


def _write_report(report: dict, report_path: str) -> None:
    """原子写入报告 JSON（先写临时文件再替换，避免读到半截文件）。"""
    directory = os.path.dirname(os.path.abspath(report_path))
    os.makedirs(directory, exist_ok=True)
    tmp_path = report_path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, report_path)


def read_last_report(report_path: str) -> dict | None:
    """读取最近一次演练报告；文件不存在或内容损坏时返回 None（并留 warning）。"""
    if not os.path.isfile(report_path):
        return None
    try:
        with open(report_path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        logger.warning("backup drill report unreadable: %s (%s)", report_path, e)
        return None
    return data if isinstance(data, dict) else None


def _send_notification(notification_mgr, report: dict) -> None:
    """通过既有通知体系发送演练结果（复用 `auto_backup` 事件，`mode=drill` 分支）。"""
    if notification_mgr is None:
        return
    payload = {
        "mode": "drill",
        "success": bool(report.get("ok")),
        "backup_path": report.get("backup_file", ""),
        "size_mb": round(int(report.get("backup_size_bytes", 0)) / (1024 * 1024), 2),
        "error": "" if report.get("ok") else report.get("reason", REASON_UNEXPECTED),
    }
    try:
        notification_mgr.send_event("auto_backup", payload)
    except Exception as e:
        # 通知失败不能反过来让演练结果丢失：报告已落盘，这里只留痕
        logger.warning("备份演练结果通知发送失败: %s", e)  # i18n-allow: 内部运维日志


def _new_report(trigger: str, started_at: str) -> dict:
    """构造报告骨架（各校验项逐步填充）。"""
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "ok": False,
        "reason": REASON_UNEXPECTED,
        "reason_detail": "",
        "trigger": trigger,
        "started_at": started_at,
        "finished_at": "",
        "elapsed_ms": 0,
        "backup_file": "",
        "backup_size_bytes": 0,
        "backup_created_at": "",
        "integrity_check": "",
        "table_count": 0,
        "key_row_counts": {},
        "samples": [],
        "checks": [],
    }


def _finish(report: dict, started: float, reason: str, detail: str = "") -> dict:
    """收尾报告：写入结束时间/耗时/原因，返回同一份报告。"""
    report["reason"] = reason
    report["reason_detail"] = detail
    report["ok"] = reason == REASON_OK
    report["finished_at"] = iso_now()
    report["elapsed_ms"] = int((time.monotonic() - started) * 1000)
    return report


def _add_check(report: dict, name: str, ok: bool, detail: str = "") -> None:
    """追加一条校验项结果。"""
    report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})


def _verify_restored(report: dict, backup_meta: dict, restored_path: str, sample_rows: int) -> str:
    """对恢复库做完整性/缺表/元数据/抽样校验，返回失败原因码（通过返回 `ok`）。"""
    integrity = _integrity_check(restored_path)
    report["integrity_check"] = integrity
    if integrity.strip() != "ok":
        _add_check(report, "integrity_check", False, integrity[:500])
        return REASON_INTEGRITY_FAILED
    _add_check(report, "integrity_check", True)

    restored_meta = probe_metadata(restored_path)
    report["table_count"] = restored_meta["table_count"]
    report["key_row_counts"] = restored_meta["key_row_counts"]

    missing = [table for table in CRITICAL_TABLES if table not in restored_meta["tables"]]
    if missing:
        _add_check(report, "critical_tables", False, f"missing={missing}")
        return REASON_MISSING_TABLES
    _add_check(report, "critical_tables", True, f"tables={sorted(CRITICAL_TABLES)}")

    problems = _metadata_problems(backup_meta, restored_meta)
    if problems:
        _add_check(report, "metadata_consistency", False, "; ".join(problems)[:500])
        return REASON_METADATA_MISMATCH
    _add_check(report, "metadata_consistency", True)

    samples = _sample_rows(restored_path, sample_rows)
    report["samples"] = samples
    bad = [s for s in samples if s["invalid"] > 0]
    if bad:
        _add_check(report, "sample_rows", False, f"invalid={bad}")
        return REASON_SAMPLE_INVALID
    _add_check(report, "sample_rows", True)
    return REASON_OK


def run_backup_drill(
    db_path: str,
    notification_mgr=None,
    report_path: str | None = None,
    trigger: str = "scheduled",
    sample_rows: int = 5,
) -> dict:
    """执行一次备份可恢复性演练，返回并落盘报告。

    `db_path` 只用于推算备份目录与报告路径，**不会打开生产数据库**；
    恢复目标位于 `tempfile.mkdtemp()` 的临时目录，函数结束前删除。
    """
    started = time.monotonic()
    report = _new_report(trigger, iso_now())
    target_report = report_path or default_report_path(db_path)

    backup_dir = get_backup_dir(db_path)
    backup_path = latest_scheduled_backup(backup_dir)
    if backup_path is None:
        _add_check(report, "backup_found", False, f"backup_dir={backup_dir}")
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_NO_BACKUP)
    report["backup_file"] = backup_path
    try:
        stat = os.stat(backup_path)
        report["backup_size_bytes"] = int(stat.st_size)
        report["backup_created_at"] = datetime.fromtimestamp(stat.st_mtime).isoformat()
    except OSError as e:
        _add_check(report, "backup_found", False, str(e))
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_CORRUPTED, str(e))
    _add_check(report, "backup_found", True)

    try:
        header = _read_header(backup_path)
    except OSError as e:
        _add_check(report, "sqlite_header", False, str(e))
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_CORRUPTED, str(e))
    if header != _SQLITE_HEADER:
        _add_check(report, "sqlite_header", False, f"header={header!r}")
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_CORRUPTED, "not a sqlite file")
    _add_check(report, "sqlite_header", True)

    try:
        backup_meta = probe_metadata(backup_path)
    except (sqlite3.DatabaseError, OSError) as e:
        _add_check(report, "backup_readable", False, str(e))
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_CORRUPTED, str(e))
    _add_check(report, "backup_readable", True)

    temp_dir = tempfile.mkdtemp(prefix="pilotstd_backup_drill_")
    try:
        restored_path = os.path.join(temp_dir, "restored.db")
        try:
            _restore_backup(backup_path, restored_path)
        except (sqlite3.DatabaseError, OSError) as e:
            _add_check(report, "restore", False, str(e))
            return _finalize_drill(report, started, target_report, notification_mgr, REASON_RESTORE_FAILED, str(e))
        _add_check(report, "restore", True, f"restored_size={os.path.getsize(restored_path)}")
        reason = _verify_restored(report, backup_meta, restored_path, sample_rows)
        return _finalize_drill(report, started, target_report, notification_mgr, reason)
    except Exception as e:
        # 兜底：任何未预期异常都必须转成报告里的可读原因，而不是抛给调度器吞掉
        logger.warning("backup drill unexpected error: %s", e)
        _add_check(report, "unexpected", False, str(e)[:500])
        return _finalize_drill(report, started, target_report, notification_mgr, REASON_UNEXPECTED, str(e))
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _finalize_drill(
    report: dict,
    started: float,
    report_path: str,
    notification_mgr,
    reason: str,
    detail: str = "",
) -> dict:
    """收尾：写报告 → 发通知 → 返回报告（报告落盘失败不影响返回结果）。"""
    _finish(report, started, reason, detail)
    try:
        _write_report(report, report_path)
    except OSError as e:
        logger.warning("backup drill report write failed: %s (%s)", report_path, e)
    _send_notification(notification_mgr, report)
    return report
