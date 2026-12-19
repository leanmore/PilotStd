# 模块：管理器/备份运维—生产备份恢复常量与错误（P2-24）
"""恢复入口的共享常量与受控错误类型（拆出以守 G-010 函数/文件规模）。"""

from __future__ import annotations

AUDIT_OK = "BACKUP_RESTORE"
AUDIT_FAILED = "BACKUP_RESTORE_FAILED"
AUDIT_ROLLBACK = "BACKUP_RESTORE_ROLLBACK"
AUDIT_RESOURCE = "POST /api/backup/restore/apply"
# 恢复预检令牌 600 秒后过期：给用户看清预检结果留出确认时间，又限制令牌留在进程内存的窗口；取值依据待作者确认。
PLAN_TOKEN_TTL_SECONDS = 600
SAFETY_PREFIX = "pilotstd_prerestore_"


class RestoreError(Exception):
    """恢复受控失败：`code` 供 API 映射状态码，`detail` 给运维看。"""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.detail = detail or code
