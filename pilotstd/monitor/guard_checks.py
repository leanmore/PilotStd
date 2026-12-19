# 模块：项目/监控/巡检守护检查（0.274.22）
"""巡检报表的六个只读守护指标。

只在 `run_reconcile` 报告里产出数值，不修数据、不发通知、不改业务表：
- quarantine_growth：库根 `_quarantine` 文件/字节总量与近 7 天增量；
- attachment_consistency：公告附件文件 vs `announcements.attachment_url` 的一致数；
- directory_wow：库目录/文件快照与近 7 天增量（可选对比上一份报告）；
- backup_age：最近一份 `pilotstd_*` 备份的年龄（小时）；
- cache_expiry：`standard_info_cache` 的总数/过期数/stale 数；
- external_terminal：`inbox/_external` 终态文件数与索引泄漏数。

所有数字都从当前只读状态算出；拿不到目录时明确标 `unavailable`，不伪造 0。
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any

from pilotstd.core.time_utils import ensure_aware, local_tz, parse_iso
from pilotstd.manager.backup_paths import get_backup_dir, latest_scheduled_backup
from pilotstd.query.cache import DEFAULT_ACTIVE_TTL_DAYS

logger = logging.getLogger("pilotstd.monitor.guard_checks")

GUARD_NAMES = (
    "quarantine_growth",
    "attachment_consistency",
    "directory_wow",
    "backup_age",
    "cache_expiry",
    "external_terminal",
)
_TERMINAL_DIRS = {"_quarantine", ".recycle", "_external"}
# 隔离区增长与目录环比共用的滑动窗口：按相对 now 往前 7×24 小时内的 mtime 统计新增，不是自然周。
# 改动会同时改变两处 new_*_7d/window_days 的口径并影响跨期可比性，历史报告要按新窗口重算。
_WINDOW_DAYS = 7
# auto_backup 固定每周日 03:00 执行；阈值按一周周期给 1 天余量（8 天），
# 避免周备份后在下一个周备份前出现 6 天 warning。
_BACKUP_AGE_WARN_HOURS = 8 * 24

_LABELS = {
    "quarantine_growth": "隔离区增长",  # i18n-allow: 巡检报表标签
    "attachment_consistency": "附件一致性",  # i18n-allow: 巡检报表标签
    "directory_wow": "目录环比",  # i18n-allow: 巡检报表标签
    "backup_age": "备份年龄",  # i18n-allow: 巡检报表标签
    "cache_expiry": "缓存过期",  # i18n-allow: 巡检报表标签
    "external_terminal": "外部终态",  # i18n-allow: 巡检报表标签
}


def _now_dt(now: Any) -> datetime:
    """把 ISO 字符串或 datetime 统一成带时区时间；缺省取当前本地时间。"""
    if isinstance(now, datetime):
        return ensure_aware(now)
    return parse_iso(now) or datetime.now(local_tz())


def _result(name: str, value: dict[str, Any], *, status: str = "ok", reason: str = "") -> dict[str, Any]:
    """构造单条守护检查结果（保持稳定 JSON 形状）。"""
    # status/reason 固定存在，前端和台账按同一形状读取，避免缺键分支
    return {"name": name, "label": _LABELS[name], "status": status, "value": value, "reason": reason}


def _prev_value(previous_report: dict[str, Any] | None, name: str) -> dict[str, Any]:
    """从上一份报告取同名守护检查的 value（旧报告无此字段时返回空）。"""
    # 旧版本报告没有 guard_checks，按空基线处理；不伪造 0 增长
    for item in (previous_report or {}).get("guard_checks") or []:
        if isinstance(item, dict) and item.get("name") == name:
            value = item.get("value")
            if isinstance(value, dict):
                return value
    return {}


def _scan_tree(root: str, *, skip_terminal: bool = False) -> dict[str, Any] | None:
    """只读遍历目录树；返回文件 (path,size,mtime)、递归目录数与顶层目录名。"""
    if not root or not os.path.isdir(root):
        return None
    root_abs = os.path.abspath(root)
    files: list[tuple[str, int, float]] = []
    dirs = 0
    top_dirs: list[str] = []
    try:
        for dirpath, dirnames, filenames in os.walk(root_abs):
            # 目录环/终态目录不进入库规模统计（隔离区和回收站另行报告）
            if skip_terminal:
                dirnames[:] = [d for d in dirnames if d not in _TERMINAL_DIRS]
            if os.path.abspath(dirpath) == root_abs:
                top_dirs = list(dirnames)
            dirs += len(dirnames)
            for name in filenames:
                path = os.path.join(dirpath, name)
                try:
                    stat = os.stat(path)
                except OSError as exc:
                    # 单个文件不可 stat：保留 warning，不静默跳过（G-050）
                    logger.warning("guard scan stat failed: %s (%s)", path, exc)
                    continue
                files.append((path, int(stat.st_size), float(stat.st_mtime)))
    except OSError as exc:  # noqa: BLE001 - 单目录不可读不拖垮整份报告
        logger.warning("guard tree scan failed: %s (%s)", root, exc)
        return None
    return {"files": files, "dirs": dirs, "top_dirs": top_dirs}


def _delta(value: dict[str, Any], previous: dict[str, Any], keys: tuple[str, ...]) -> None:
    """把上一份报告存在的数值差写进 value（缺键不带伪造 0）。"""
    # 上一报告缺字段或类型异常时不计算差值，避免把"无基线"伪装成增长 0
    for key in keys:
        if key in previous and isinstance(previous.get(key), (int, float)):
            value[f"delta_{key}_vs_previous"] = int(value.get(key) or 0) - int(previous[key])


def check_quarantine_growth(
    library_root: str, now: Any = None, previous_report: dict[str, Any] | None = None
) -> dict[str, Any]:
    """隔离区文件/字节总量、近 7 天增量和上一报告差。"""
    # 新 7 天窗口用 mtime 计算，与保留期清理的"文件年龄"口径一致
    base = os.path.join(library_root, "_quarantine") if library_root else ""
    tree = _scan_tree(base)
    if tree is None:
        return _result(
            "quarantine_growth",
            {"files": 0, "bytes": 0, "new_files_7d": 0, "new_bytes_7d": 0},
            status="unavailable",
            reason="quarantine_dir_missing",
        )
    cutoff = _now_dt(now).timestamp() - _WINDOW_DAYS * 86400
    files = tree["files"]
    # 只取 mtime 在窗口内的文件；新目录中的旧文件不计入本窗口增长
    new = [item for item in files if item[2] >= cutoff]
    value = {
        "files": len(files),
        "bytes": sum(item[1] for item in files),
        "new_files_7d": len(new),
        "new_bytes_7d": sum(item[1] for item in new),
        "window_days": _WINDOW_DAYS,
    }
    _delta(value, _prev_value(previous_report, "quarantine_growth"), ("files", "bytes"))
    return _result("quarantine_growth", value)


def check_attachment_consistency(
    db: Any, data_dir: str, now: Any = None, raw_dir: str = ""
) -> dict[str, Any]:
    """附件文件与 announcements.attachment_url 的现存/缺失/孤儿数。"""
    # .html 是公告正文，不算附件；.bin 保留在白名单外但纳入"非 HTML 附件"总数
    raw_path = raw_dir or (os.path.join(data_dir, "announcements") if data_dir else "")
    if not raw_path or not os.path.isdir(raw_path):
        return _result(
            "attachment_consistency",
            {
                "files": 0,
                "attachment_files": 0,
                "html_files": 0,
                "referenced_urls": 0,
                "missing_referenced": 0,
                "orphan_attachments": 0,
            },
            status="unavailable",
            reason="announcement_dir_missing",
        )
    try:
        rows = db.fetchall(
            "SELECT attachment_url FROM announcements WHERE attachment_url IS NOT NULL AND TRIM(attachment_url)<>''"
        )
    except Exception as exc:  # noqa: BLE001 - 只读诊断失败标 unavailable，不中断报告
        logger.warning("guard attachment query failed: %s", exc)
        return _result(
            "attachment_consistency",
            {"files": 0, "attachment_files": 0, "html_files": 0, "referenced_urls": 0,
             "missing_referenced": 0, "orphan_attachments": 0},
            status="unavailable",
            reason="announcements_unreadable",
        )
    all_files: list[str] = []
    html_files = 0
    # 一次遍历同时得到总文件/HTML/附件集合；只读，不打开文件内容
    for dirpath, _dirnames, filenames in os.walk(raw_path):
        for name in filenames:
            path = os.path.abspath(os.path.join(dirpath, name))
            all_files.append(path)
            if os.path.splitext(name)[1].lower() in {".html", ".htm"}:
                html_files += 1
    attachments = [p for p in all_files if os.path.splitext(p)[1].lower() not in {".html", ".htm"}]
    attachment_set = {os.path.normcase(p) for p in attachments}
    referenced: set[str] = set()
    missing = 0
    # url 可为相对路径（生产口径）；绝对路径按原值比对（兼容手工补录）
    for row in rows:
        url = str(row.get("attachment_url") or "").strip().replace("\\", "/")
        if not url:
            continue
        target = url if os.path.isabs(url) else os.path.join(raw_path, url)
        target_abs = os.path.abspath(target)
        key = os.path.normcase(target_abs)
        referenced.add(key)
        if not os.path.isfile(target_abs):
            missing += 1
    orphan = sum(1 for key in attachment_set if key not in referenced)
    # 缺失引用=坏链，孤儿文件=未纳管附件；任一非 0 均提示 warning，数字仍完整返回
    value = {
        "files": len(all_files),
        "attachment_files": len(attachments),
        "html_files": html_files,
        "referenced_urls": len(rows),
        "missing_referenced": missing,
        "orphan_attachments": orphan,
    }
    status = "warning" if (missing or orphan) else "ok"
    return _result("attachment_consistency", value, status=status)


def check_directory_wow(
    library_root: str, now: Any = None, previous_report: dict[str, Any] | None = None
) -> dict[str, Any]:
    """库目录/文件快照、近 7 天新增文件与上一报告差。"""
    # 目录环比以周为窗口；顶层目录数反映"新增分类目录"而不是文件总量
    tree = _scan_tree(library_root, skip_terminal=True)
    if tree is None:
        return _result(
            "directory_wow",
            {"files": 0, "dirs": 0, "top_level_dirs": 0, "new_files_7d": 0},
            status="unavailable",
            reason="library_root_missing",
        )
    files = tree["files"]
    cutoff = _now_dt(now).timestamp() - _WINDOW_DAYS * 86400
    # new_files_7d 是即时可比数；delta_* 只在有上一份报告时出现
    value = {
        "files": len(files),
        "dirs": int(tree["dirs"]),
        "top_level_dirs": len(tree["top_dirs"]),
        "new_files_7d": sum(1 for item in files if item[2] >= cutoff),
        "window_days": _WINDOW_DAYS,
    }
    _delta(value, _prev_value(previous_report, "directory_wow"), ("files", "dirs", "top_level_dirs"))
    return _result("directory_wow", value)


def check_backup_age(db_path: str, now: Any = None) -> dict[str, Any]:
    """最近一份定时/手动备份的年龄；超过 8 天报警告（auto_backup 每周一次）。"""
    # 只看 pilotstd_* 备份，不把 pre_migration_* 快照当作日常备份
    if not db_path:
        return _result(
            "backup_age",
            {"latest": "", "age_hours": None, "threshold_hours": _BACKUP_AGE_WARN_HOURS},
            status="unavailable",
            reason="db_path_missing",
        )
    backup_dir = get_backup_dir(db_path)
    latest = latest_scheduled_backup(backup_dir)
    if not latest:
        return _result(
            "backup_age",
            {"latest": "", "age_hours": None, "threshold_hours": _BACKUP_AGE_WARN_HOURS},
            status="warning",
            reason="no_scheduled_backup",
        )
    try:
        stat = os.stat(latest)
    except OSError as exc:
        logger.warning("guard backup stat failed: %s (%s)", latest, exc)
        return _result(
            "backup_age",
            {"latest": os.path.basename(latest), "age_hours": None,
             "threshold_hours": _BACKUP_AGE_WARN_HOURS},
            status="unavailable",
            reason="backup_unreadable",
        )
    age_hours = max(0.0, (_now_dt(now).timestamp() - float(stat.st_mtime)) / 3600.0)
    # 年龄取墙钟小时并向下取整到 2 位；超过 192h（8 天）才 warning
    value = {
        "latest": os.path.basename(latest),
        "age_hours": round(age_hours, 2),
        "size_bytes": int(stat.st_size),
        "threshold_hours": _BACKUP_AGE_WARN_HOURS,
    }
    status = "warning" if age_hours > _BACKUP_AGE_WARN_HOURS else "ok"
    return _result("backup_age", value, status=status)


def check_cache_expiry(db: Any, now: Any = None) -> dict[str, Any]:
    """standard_info_cache 总数、TTL 过期数、stale 数；表不存在标 unavailable。"""
    # 过期=stale 或 cached_at 超过 active TTL（默认 30 天，与查询缓存一致）
    try:
        rows = db.fetchall("SELECT cached_at, data_state FROM standard_info_cache")
    except Exception as exc:  # noqa: BLE001 - 未初始化/迁移库按不可用报告
        logger.info("guard cache query unavailable: %s", exc)
        return _result(
            "cache_expiry",
            {"total": 0, "expired": 0, "stale": 0, "ttl_days": DEFAULT_ACTIVE_TTL_DAYS},
            status="unavailable",
            reason="cache_table_unavailable",
        )
    now_dt = _now_dt(now)
    expired = 0
    stale = 0
    # 逐行判断数据态与时间，避免 SQLite datetime 对 ISO/T 字符串格式不一致造成漂移
    for row in rows:
        cached = parse_iso(row.get("cached_at"))
        is_stale = str(row.get("data_state") or "") == "stale"
        if is_stale:
            stale += 1
        if is_stale or (cached is not None and (now_dt - cached).total_seconds() >= DEFAULT_ACTIVE_TTL_DAYS * 86400):
            expired += 1
    value = {"total": len(rows), "expired": expired, "stale": stale, "ttl_days": DEFAULT_ACTIVE_TTL_DAYS}
    status = "warning" if expired else "ok"
    return _result("cache_expiry", value, status=status)


def check_external_terminal(db: Any, inbox_root: str, now: Any = None) -> dict[str, Any]:
    """inbox/_external 终态文件数与索引泄漏数（终态路径不应被索引）。"""
    # _external 是外部写入的单向终点；只统计，不清理，也不写任何索引
    if not inbox_root:
        return _result(
            "external_terminal",
            {"files": 0, "bytes": 0, "oldest_age_days": None, "registered": 0},
            status="unavailable",
            reason="inbox_root_missing",
        )
    base = os.path.join(inbox_root, "_external")
    tree = _scan_tree(base)
    files = tree["files"] if tree else []
    oldest_age = None
    if files:
        oldest = min(item[2] for item in files)
        oldest_age = round(max(0.0, (_now_dt(now).timestamp() - oldest) / 86400.0), 2)
    registered = 0
    # 索引泄漏用 LIKE 粗筛（路径大小写/分隔符由后端归一，不作为漂移样本）
    try:
        for sql in (
            "SELECT COUNT(*) AS c FROM file_index WHERE instr(file_path, '_external') > 0",
            "SELECT COUNT(*) AS c FROM doc_index WHERE instr(path, '_external') > 0",
        ):
            row = db.fetchone(sql)
            registered += int(row["c"]) if row else 0
    except Exception as exc:  # noqa: BLE001 - 索引读取失败只标不可用
        logger.info("guard external index query unavailable: %s", exc)
    value = {
        "files": len(files),
        "bytes": sum(item[1] for item in files),
        "oldest_age_days": oldest_age,
        "registered": registered,
    }
    if not os.path.isdir(base):
        return _result("external_terminal", value)
    status = "warning" if registered else "ok"
    return _result("external_terminal", value, status=status)


def collect_guard_checks(
    db: Any,
    *,
    library_root: str,
    inbox_root: str,
    data_dir: str,
    db_path: str,
    announcement_raw_dir: str = "",
    now: Any = None,
    previous_report: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """收集 6 项守护指标；单项异常转 unavailable，不阻断整份巡检报告。"""
    # 每项独立执行；单项异常只影响该项，报告继续产出其余数值
    results: list[dict[str, Any]] = []
    checks = (
        lambda: check_quarantine_growth(library_root, now, previous_report),
        lambda: check_attachment_consistency(db, data_dir, now, announcement_raw_dir),
        lambda: check_directory_wow(library_root, now, previous_report),
        lambda: check_backup_age(db_path, now),
        lambda: check_cache_expiry(db, now),
        lambda: check_external_terminal(db, inbox_root, now),
    )
    for name, fn in zip(GUARD_NAMES, checks, strict=True):
        try:
            results.append(fn())
        except Exception as exc:  # noqa: BLE001 - 巡检单项失败必须留痕且继续出其他数
            logger.warning("guard check %s failed: %s", name, exc)
            results.append(_result(name, {}, status="unavailable", reason="exception"))
    return results


__all__ = [
    "GUARD_NAMES",
    "check_attachment_consistency",
    "check_backup_age",
    "check_cache_expiry",
    "check_directory_wow",
    "check_external_terminal",
    "check_quarantine_growth",
    "collect_guard_checks",
]
