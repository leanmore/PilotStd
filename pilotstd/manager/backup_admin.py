"""WG-08 Win受管备份：统一<data>/backups目录、手动/退出快照及预检后一次性令牌恢复。"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, cast

from pilotstd.manager.backup_restore import consume_restore_token, issue_restore_token, restore_backup
from pilotstd.manager.backup_restore_preflight import list_restore_points, preflight


class BackupAdminError(RuntimeError):
    """本地备份/恢复被拒或失败；message保留稳定reason_code供界面提示。"""


# 只允许受管子目录，避免旧根备份与手动/退出快照混在一处被误恢复。
def managed_backup_dir(db_path: str) -> str:
    """受管目录固定为数据库同目录的backups子目录，退出/手动/恢复都只在此目录。"""
    return os.path.join(os.path.dirname(os.path.abspath(db_path)), "backups")


# 旧根备份仅只读展示且明确不可恢复，避免误删或改名造成历史回滚点丢失。
def _legacy_root_entries(db_path: str) -> list[dict[str, Any]]:
    """旧根数据库旁.bak不删不改名：只读列出并明确restorable=False，不进入恢复候选。"""
    legacy = db_path + ".bak"
    # 仅旧根文件实际存在才只读列出，避免不存在文件被当成可恢复备份。
    if not os.path.isfile(legacy):
        return []
    stat = os.stat(legacy)
    return [
        {
            "name": os.path.basename(legacy),
            "path": legacy,
            "size": int(stat.st_size),
            "mtime": float(stat.st_mtime),
            "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "restorable": False,
            "kind": "legacy_root",
            "label_key": "backup.legacy_not_restorable",
        }
    ]


# 受管目录项才可恢复，旧根项单列以便界面标注旧版本不可直接恢复。
def list_managed_backups(db_path: str) -> list[dict[str, Any]]:
    """只把backups目录返回为可恢复项；旧根.bak单列只读提示且恢复函数拒绝。"""
    managed = []
    for point in list_restore_points(db_path):
        item = dict(point)
        item["restorable"] = True
        item["kind"] = "exit" if str(item.get("name", "")).startswith("pilotstd_exit_") else "managed"
        managed.append(item)
    return managed + _legacy_root_entries(db_path)


# 每次使用微秒唯命名，避免覆盖已有历史快照。
def _new_backup_path(db_path: str, prefix: str) -> str:
    """每次手动/退出使用唯一名称，不覆盖历史备份，也不触碰旧根.bak。"""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
    return os.path.join(managed_backup_dir(db_path), f"{prefix}{stamp}.bak")


# 底层空串失败必须升级异常，确保界面不会把失败伪报成成功。
def create_managed_backup(db: Any, prefix: str = "pilotstd_manual_") -> str:
    """在受管目录创建新快照；底层返回空串失败哨兵时抛错，确保界面不会伪报成功。"""
    db_path = str(getattr(db, "_db_path", ""))
    # 无数据库路径无法确定受管目录，拒绝并避免备份写到未知位置。
    if not db_path:
        raise BackupAdminError("backup_path_unknown")
    target = _new_backup_path(db_path, prefix)
    result = db.backup(target)
    # 底层空串是失败哨兵，必须转异常避免界面伪报成功。
    if not result or not os.path.isfile(result):
        raise BackupAdminError("backup_create_failed")
    return str(result)


# 退出自动快照和手动快照同目录但不同前缀，便于只读区分来源。
def create_exit_backup(db: Any) -> str:
    """退出路径专用命名；和手动备份进入同一受管目录，读取侧可识别来源。"""
    return create_managed_backup(db, prefix="pilotstd_exit_")


# 只接受受管项，旧根/路径穿越都拒绝；预检后一次性令牌防重复恢复。
def restore_managed_backup(db_path: str, name: str) -> dict[str, Any]:
    """只允许受管目录项；预检通过→一次性令牌→恢复（安全备份/失败回滚由既有内核负责）。"""
    # 只接受受管目录项，旧根/路径穿越/未知名称拒绝以免恢复非受管文件。
    if not any(p["name"] == name and p.get("restorable") for p in list_managed_backups(db_path)):
        raise BackupAdminError("legacy_or_unknown_backup_not_restorable")
    report = preflight(db_path, name)
    # 预检失败不签发令牌，防止不完整备份覆盖当前库。
    if not report.get("ok"):
        raise BackupAdminError(f"preflight_failed:{report.get('reason', '')}")
    token = issue_restore_token(report)
    consume_restore_token(token, name)
    return cast(
        "dict[str, Any]",
        restore_backup(db_path, name, preflight_report=report, extra_detail={"source": "win_local_admin"}),
    )
