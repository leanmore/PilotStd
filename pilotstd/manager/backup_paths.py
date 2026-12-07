# 模块：管理器/备份运维—备份目录、命名与保留策略（定时备份与可恢复性演练共用）
"""备份路径与保留策略的**唯一来源**。

定时备份（`docker/scheduler.py`）与可恢复性演练（`pilotstd/manager/backup_drill.py`）
必须使用同一套目录/命名约定：否则演练可能"找不到"刚做好的备份，或把迁移前快照
（`pre_migration_*`）误当成可用备份。本模块只做路径推算与文件清理，**不打开数据库**。
"""

import logging
import os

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


def prune_old_backups(backup_dir: str, keep: int = BACKUP_KEEP) -> list[str]:
    """清理旧的**定时**备份，只保留最近 `keep` 个（按 `mtime`），返回被删文件名。

    三点与历史缺陷对应的约定：
    1. 只对定时/手动备份做数量裁剪，迁移快照不参与、不会被本函数删除；
    2. 排序用 `mtime`（时间语义），不依赖文件名字典序；
    3. 删除前重新确认文件仍在（并发删除不算失败，但留 `info` 痕迹）。
    """
    try:
        entries = [f for f in os.listdir(backup_dir) if f.endswith(BACKUP_SUFFIX)]
    except OSError as e:
        # 目录不可读/不存在时无法裁剪：备份只增不减会撑满磁盘，属可观测性问题
        logger.warning("backup dir unreadable, skip retention prune: %s (%s)", backup_dir, e)
        return []

    scheduled = [f for f in entries if not f.startswith(MIGRATION_PREFIX)]
    scheduled.sort(key=lambda name: _mtime(backup_dir, name), reverse=True)

    removed: list[str] = []
    for old in scheduled[keep:]:
        try:
            os.remove(os.path.join(backup_dir, old))
        except FileNotFoundError:
            # 文件已被别的进程删掉（如并发清理），不算失败，但保留痕迹
            logger.info("待清理备份已不存在（并发删除？）: %s", old)  # i18n-allow: 内部运维日志
            continue
        except OSError as e:
            # 删除失败的旧备份必须留痕，否则备份目录只增不减而运维完全看不到
            logger.warning("删除旧备份失败（磁盘可能只增不减）: %s (%s)", old, e)  # i18n-allow: 内部运维日志
            continue
        removed.append(old)
        logger.info("已清理旧备份: %s", old)  # i18n-allow: 内部运维日志
    return removed
