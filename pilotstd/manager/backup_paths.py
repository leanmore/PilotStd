# 模块：管理器/备份运维—备份目录、命名与保留策略（定时备份与可恢复性演练共用）
"""备份路径与保留策略的**唯一来源**。

定时备份（`docker/scheduler.py`）与可恢复性演练（`pilotstd/manager/backup_drill.py`）
必须使用同一套目录/命名约定：否则演练可能"找不到"刚做好的备份，或把迁移前快照
（`pre_migration_*`）误当成可用备份。本模块只做路径推算与文件清理，**不打开数据库**。
"""

import logging
import os
from datetime import datetime
from typing import Any

from pilotstd.core.audit import write_audit
from pilotstd.core.retention import build_result, mtime_range
from pilotstd.core.retire import retire_path

logger = logging.getLogger(__name__)

# 备份目录与数据库文件同级（与历史约定一致，便于整目录搬迁与容量核查）
BACKUP_DIRNAME = "backups"
# 定时/手动备份的统一扩展名
BACKUP_SUFFIX = ".bak"
# 定时备份与手动备份共用前缀（`pilotstd_<时间戳>.bak` / `pilotstd_manual_<时间戳>.bak`）
SCHEDULED_PREFIX = "pilotstd_"
# 迁移前安全副本前缀：由迁移流程主动生成，**不是**定时备份，不参与保留裁剪
MIGRATION_PREFIX = "pre_migration_"
# 定时备份保留数量（2026-12-07 起：最近 5 个；第 6 个出现时删 mtime 最旧的那个）
BACKUP_KEEP = 5


def get_backup_dir(db_path: str) -> str:
    """返回数据库文件同级的备份目录路径（只推算，不创建目录）。"""
    return os.path.join(os.path.dirname(db_path), BACKUP_DIRNAME)


def is_scheduled_backup_name(name: str) -> bool:
    """判断文件名是否属于定时/手动备份（迁移快照 `pre_migration_*` 不算）。"""
    return name.startswith(SCHEDULED_PREFIX) and name.endswith(BACKUP_SUFFIX)


def _mtime(backup_dir: str, name: str) -> float:
    """取文件修改时间；取不到时返回 0（视为最旧）。"""
    try:
        return os.path.getmtime(os.path.join(backup_dir, name))
    except OSError:
        return 0.0


def list_scheduled_backups(backup_dir: str) -> list[str]:
    """按修改时间**倒序**返回定时/手动备份文件名；目录缺失或不可读时返回空列表。

    排序依据是 `mtime` 而不是文件名字典序：迁移快照的字典序大于定时备份
    （前缀里的 `r` 大于 `i`），历史缺陷曾因此把刚创建的备份当成"最旧"删掉。
    """
    try:
        entries = [f for f in os.listdir(backup_dir) if is_scheduled_backup_name(f)]
    except OSError as e:
        # 目录不可读属可观测性问题，不能静默当成"没有备份"
        logger.warning("backup dir unreadable, skip listing: %s (%s)", backup_dir, e)
        return []
    entries.sort(key=lambda name: _mtime(backup_dir, name), reverse=True)
    return entries


def latest_scheduled_backup(backup_dir: str) -> str | None:
    """返回最近一个定时/手动备份的完整路径；没有可用备份时返回 None。"""
    names = list_scheduled_backups(backup_dir)
    if not names:
        return None
    return os.path.join(backup_dir, names[0])


def _candidate_details(backup_dir: str, names: list[str]) -> list[dict[str, Any]]:
    """把待裁剪文件名补全为审计所需的 name/size/mtime（读不到 stat 的跳过并留痕）。"""
    details: list[dict[str, Any]] = []
    for name in names:
        path = os.path.join(backup_dir, name)
        try:
            stat = os.stat(path)
        except OSError as exc:
            logger.warning("旧备份 stat 失败，跳过该文件: %s (%s)", path, exc)  # i18n-allow: 内部运维日志
            continue
        details.append(
            {
                "file": name,
                "path": path,
                "size": int(stat.st_size),
                "mtime": float(stat.st_mtime),
                "mtime_iso": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }
        )
    return details


def _audit_candidate(
    backup_dir: str,
    item: dict[str, Any],
    *,
    keep: int,
    quarantine_root: str,
    audit_db: Any,
) -> int | None:
    """写单个候选的移除前审计（detail 含 file/size/mtime）；失败返回 None。"""
    detail = {
        "file": item["file"],
        "name": item["file"],
        "size": item["size"],
        "mtime": item["mtime"],
        "mtime_iso": item["mtime_iso"],
        "reason": "backup_retention",
        "keep": keep,
        "quarantine_root": quarantine_root,
    }
    try:
        audit_id = write_audit(
            action="BACKUP_RETENTION",
            resource=backup_dir,
            detail=detail,
            db=audit_db,
            strict=True,
        )
    except Exception:
        # 审计写失败 → 整组停止：任何文件都不移动（不留无痕移动）
        logger.exception("备份裁剪审计失败，停止本轮裁剪: %s", item["file"])  # i18n-allow: 内部运维日志
        return None
    if not audit_id:
        return None
    return int(audit_id)


def _retire_candidate(
    backup_dir: str,
    item: dict[str, Any],
    *,
    quarantine_root: str,
    ledger_entries: list[tuple[str, dict[str, Any]]],
) -> str:
    """把单个候选移入隔离区；返回 moved/missing/failed（审计已在移动前写好）。"""

    def _ledger(action: str, ledger_detail: dict[str, Any]) -> None:
        """retire_path 的 ledger 回调：记录移动事实（审计已在移动前写好）。"""
        ledger_entries.append((action, ledger_detail))

    try:
        retire_path(
            item["path"],
            root=backup_dir,
            quarantine_root=quarantine_root,
            reason="backup_retention",
            ledger=_ledger,
        )
    except FileNotFoundError:
        # 文件已被别的进程删掉（如并发清理），不算失败，但保留痕迹
        logger.info("待清理备份已不存在（并发删除？）: %s", item["file"])  # i18n-allow: 内部运维日志
        return "missing"
    except (OSError, ValueError) as exc:
        # 移动失败的旧备份必须留痕，否则备份目录只增不减而运维完全看不到
        logger.warning(  # i18n-allow: 内部运维日志
            "旧备份移入隔离区失败（磁盘可能只增不减）: %s (%s)", item["file"], exc
        )
        return "failed"
    logger.info("已把旧备份移入隔离区: %s -> %s", item["file"], quarantine_root)  # i18n-allow: 内部运维日志
    return "moved"


def prune_old_backups_report(
    backup_dir: str,
    keep: int = BACKUP_KEEP,
    *,
    dry_run: bool = False,
    audit_db: Any = None,
) -> dict[str, Any]:
    """裁剪旧的**定时**备份：审计先行 → `retire_path` 移入库内隔离区，返回 dry-run/apply 结果。

    与旧 `prune_old_backups` 的差异（0.274.17）：不再直接删除；每个候选经唯一移动原语
    `retire_path` 移入 `<backup_dir>/_quarantine/retention/<YYYYMMDD>/`；移动前先写审计
    （detail 含 file/size/mtime），审计失败即整组停止；`dry_run` 不做任何写操作。
    """
    try:
        entries = [f for f in os.listdir(backup_dir) if f.endswith(BACKUP_SUFFIX)]
    except OSError as e:
        # 目录不可读/不存在时无法裁剪：备份只增不减会撑满磁盘，属可观测性问题
        logger.warning("backup dir unreadable, skip retention prune: %s (%s)", backup_dir, e)
        return build_result(dry_run=dry_run, would_delete=0, skipped_reason="unreadable_dir")

    scheduled = [f for f in entries if not f.startswith(MIGRATION_PREFIX)]
    scheduled.sort(key=lambda name: _mtime(backup_dir, name), reverse=True)
    details = _candidate_details(backup_dir, scheduled[keep:])
    result = build_result(
        dry_run=dry_run,
        would_delete=len(details),
        time_range=mtime_range(details),
        files=[item["file"] for item in details],
        quarantine_root="",
    )
    if dry_run or not details:
        return result

    stamp = datetime.now().strftime("%Y%m%d")
    quarantine_root = os.path.join(backup_dir, "_quarantine", "retention", stamp)
    result["quarantine_root"] = quarantine_root
    # 第一阶段：先把所有候选的审计写完；任一失败则整组不移动
    audit_ids: list[int] = []
    for item in details:
        audit_id = _audit_candidate(
            backup_dir,
            item,
            keep=keep,
            quarantine_root=quarantine_root,
            audit_db=audit_db,
        )
        if audit_id is None:
            result.update(
                audit_ids=audit_ids,
                audit_id=audit_ids[-1] if audit_ids else 0,
                skipped_reason="audit_failed",
            )
            return result
        audit_ids.append(audit_id)
    result.update(audit_ids=audit_ids, audit_id=audit_ids[-1] if audit_ids else 0)
    # 第二阶段：审计全部成功后才移动文件
    moved: list[str] = []
    failed: list[str] = []
    ledger_entries: list[tuple[str, dict[str, Any]]] = []
    for item in details:
        status = _retire_candidate(
            backup_dir,
            item,
            quarantine_root=quarantine_root,
            ledger_entries=ledger_entries,
        )
        if status == "moved":
            moved.append(item["file"])
        elif status == "failed":
            failed.append(item["file"])

    result.update(
        deleted=len(moved),
        deleted_names=moved,
        failed=failed,
        ledger_entries=ledger_entries,
    )
    return result


def prune_old_backups(
    backup_dir: str,
    keep: int = BACKUP_KEEP,
    *,
    dry_run: bool = False,
    audit_db: Any = None,
) -> list[str] | dict[str, Any]:
    """清理旧的**定时**备份，只保留最近 `keep` 个（按 `mtime`）。

    三点与历史缺陷对应的约定：
    1. 只对定时/手动备份做数量裁剪，迁移快照不参与、不会被本函数删除；
    2. 排序用 `mtime`（时间语义），不依赖文件名字典序；
    3. 删除前重新确认文件仍在（并发删除不算失败，但留 `info` 痕迹）。

    返回契约（向后兼容）：默认返回被移动的文件名列表；`dry_run=True` 时返回
    `prune_old_backups_report()` 的完整结果（would_delete/time_range），便于预演与测试。
    """
    report = prune_old_backups_report(
        backup_dir, keep, dry_run=dry_run, audit_db=audit_db
    )
    if dry_run:
        return report
    return list(report.get("deleted_names") or [])
