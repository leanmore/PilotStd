# 模块：项目/桌面平台/本地危险操作审计
"""本地危险操作审计接线：动作名与 Web 端点保持一致，`resource` 用 `desktop://` 区分来源。

对齐关系（权限解耦方案 §六 / 架构矩阵 §七）：
- 归档成功 → `ARCHIVE_MOVE`（Web: `POST /api/archive`，`docker/api/archive.py`）；
- 清理删除 → `CLEAN_EMPTY_DIRS`（Web: `POST /api/clean-empty`，`docker/api/organize.py`）；
  设计稿曾写作 `CLEANUP_DELETE`，实施按"与 Web 同名"原则采用 Web 实际动作名；
- 退出备份 → `BACKUP_CREATE` / `BACKUP_CREATE_FAILED`（Web: `POST /api/backup/create`）；
- 更新替换 → `UPDATE_REPLACE`（Web 无对应端点：服务端替换走镜像发布，本动作仅桌面自更新）。

身份字段（actor/actor_source/actor_privilege）由 `core/audit.write_audit()` 从
Desktop 注入的 actor provider 自动合并，本模块只负责 action/resource/detail 业务字段。
"""

from __future__ import annotations

import logging
from typing import Any

from pilotstd.core.audit import write_audit

logger = logging.getLogger(__name__)

# 资源标识前缀：与 Web 的 "METHOD /api/..." 区分，便于按来源汇总
_RESOURCE_ARCHIVE = "desktop://archive"
_RESOURCE_CLEANUP = "desktop://cleanup"
_RESOURCE_BACKUP = "desktop://backup/exit"
_RESOURCE_UPDATE = "desktop://update"


def _safe_write(action: str, resource: str, detail: dict[str, Any]) -> None:
    """写审计的薄包装：审计是旁路能力，任何异常都不能阻断危险操作本身。"""
    try:
        write_audit(action=action, resource=resource, detail=detail)
    except Exception as e:
        # write_audit 内部已吞错；此处兜住未来签名/导入变化，保证业务继续
        logger.warning("desktop audit write failed: action=%s (%s)", action, e)


def audit_archive_success(saved: int, failed: int, skipped: int) -> None:
    """归档完成（有成功条目时写一条 `ARCHIVE_MOVE` 汇总审计）。"""
    if saved <= 0:
        return
    _safe_write(
        "ARCHIVE_MOVE",
        _RESOURCE_ARCHIVE,
        {"saved": saved, "failed": failed, "skipped": skipped, "source": "desktop"},
    )


def audit_cleanup_deleted(deleted: int) -> None:
    """空目录/过期目录清理完成（`CLEAN_EMPTY_DIRS`，与 Web clean-empty 同名）。"""
    _safe_write(
        "CLEAN_EMPTY_DIRS",
        _RESOURCE_CLEANUP,
        {"deleted": deleted, "source": "desktop"},
    )


def audit_exit_backup(success: bool, backup_path: str = "") -> None:
    """退出时数据库备份结果：成功 `BACKUP_CREATE`，失败 `BACKUP_CREATE_FAILED`。"""
    if success:
        _safe_write("BACKUP_CREATE", _RESOURCE_BACKUP, {"result": "ok", "source": "desktop"})
    else:
        _safe_write(
            "BACKUP_CREATE_FAILED",
            _RESOURCE_BACKUP,
            {"result": "failed", "backup_path": backup_path, "source": "desktop"},
        )


def audit_update_replace(version: str = "", filename: str = "") -> None:
    """自更新替换程序（`UPDATE_REPLACE`；Web 无同名端点）。"""
    _safe_write(
        "UPDATE_REPLACE",
        _RESOURCE_UPDATE,
        {"version": version, "filename": filename, "source": "desktop"},
    )


def audit_update_failed(version: str = "", filename: str = "", error: str = "") -> None:
    """自更新失败（B5）：下载/目录不可写/替换启动失败都留痕，便于判断“为什么没更新”。"""
    _safe_write(
        "UPDATE_FAILED",
        _RESOURCE_UPDATE,
        {
            "version": version,
            "filename": filename,
            "error": (error or "")[:500],
            "source": "desktop",
        },
    )
