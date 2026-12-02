# 模块：项目/桌面平台/本地操作者身份
"""DesktopOperator：Win 端本地操作者身份（Windows 账户 + 权限档位）。

架构约束（架构矩阵 §四 / §六 V4）：桌面端**没有 Web 用户/角色/RBAC**，身份即当前
登录的 Windows 用户；`privilege` 只用于 UI 提示与危险操作开关，不作为共享 Core 的
硬拦截（Core 不感知角色，避免与 Web RBAC 耦合）。本模块负责把身份注入审计：

- `actor`：Windows 用户名（`getpass.getuser()`，失败时退化为机器名）；
- `actor_domain`：机器名/域（诊断用）；
- `actor_source`：恒为 `windows_account`（与 Web 的 user_id 口径区分）；
- `actor_privilege`：`local_admin` / `standard_user`（`IsUserAnAdmin` 探测）。

注入方式：`install_actor_provider()` 调 `core.audit.configure_actor_provider()`，
`write_audit` 在 `user_id=NULL` 时把上述字段合并进 `detail`。Web 端不调用本模块。
"""

from __future__ import annotations

import getpass
import logging
import os
import socket
import sys
from dataclasses import dataclass

from pilotstd.core import audit

logger = logging.getLogger(__name__)

# 本模块是 Desktop 宿主层（允许依赖宿主细节）：身份探测只读取本机账户信息，
# 不碰网络/注册表写入；探测失败一律退化为 `standard_user`（最小权限），并写 warning。
# 注入点由 core.audit 提供（Core 只声明 ActorProvider 契约，不做身份探测）。

# 身份来源与权限档位：字符串常量集中声明，避免多处拼写漂移
ACTOR_SOURCE_WINDOWS = "windows_account"
PRIVILEGE_ADMIN = "local_admin"
PRIVILEGE_STANDARD = "standard_user"


@dataclass(frozen=True)
class DesktopOperator:
    """本地操作者身份快照（不可变，进程启动时探测一次即可）。"""

    actor: str
    domain: str = ""
    source: str = ACTOR_SOURCE_WINDOWS
    privilege: str = PRIVILEGE_STANDARD

    def audit_detail(self) -> dict[str, str]:
        """转换为要合并进 `audit_logs.detail` 的字段（不含任何凭据）。"""
        return {
            "actor": self.actor,
            "actor_domain": self.domain,
            "actor_source": self.source,
            "actor_privilege": self.privilege,
        }


def is_user_admin() -> bool:
    """探测当前进程是否为本地管理员（仅提示/开关用途，不做提权）。

    非 Windows 或探测失败一律按 `standard_user`（最小权限）处理并留痕。
    """
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception as e:
        logger.info("admin probe unavailable, fallback to standard_user: %s", e)  # i18n-allow: 内部诊断日志
        return False


def detect_operator() -> DesktopOperator:
    """探测当前 Windows 操作者（用户名 + 机器名 + 权限档位）。"""
    try:
        actor = getpass.getuser()
    except (OSError, KeyError) as e:
        logger.warning("getpass.getuser failed, fallback to env USERNAME: %s", e)
        actor = os.environ.get("USERNAME") or "unknown"
    try:
        domain = socket.gethostname()
    except OSError as e:
        logger.warning("hostname probe failed: %s", e)
        domain = ""
    privilege = PRIVILEGE_ADMIN if is_user_admin() else PRIVILEGE_STANDARD
    return DesktopOperator(actor=actor, domain=domain, privilege=privilege)


def install_actor_provider(operator: DesktopOperator | None = None) -> DesktopOperator:
    """探测（或使用注入的）操作者并注册为审计 actor provider。"""
    op = operator or detect_operator()
    audit.configure_actor_provider(op.audit_detail)
    logger.info(
        "desktop actor installed: actor=%s privilege=%s source=%s",
        op.actor,
        op.privilege,
        op.source,
    )
    return op
