# 容器//脚本—用户管理接口
# 权限：用户管理接口需 admin 角色（@require_role）；改密为自助操作，仅需登录认证（裁决 D-3）
import logging

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd import SUPERUSER_USERNAME
from pilotstd.core.audit import get_current_user_id as audit_actor_id
from pilotstd.core.audit import write_audit
from pilotstd.core.notification.security_notifier import client_ip, notify_security_event
from pilotstd.i18n import t

from ..auth import get_current_user_id, require_role
from ..manager import get_manager_dep
from ..users import (
    _validate_password,
    add_user,
    change_password,
    delete_user,
    get_user_by_id,
    list_users,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])


class AddUserRequest(BaseModel):
    """添加用户请求体：用户名、密码和角色（默认 user）。"""

    username: str
    password: str
    role: str = "user"


# 修改密码请求体（独立于，避免权限混淆）
class ChangePasswordRequest(BaseModel):
    old_password: str
    new_password: str


class UserItem(BaseModel):
    """用户列表条目：用户 id、用户名、角色与创建时间。"""

    id: int
    username: str
    role: str
    created_at: str = ""


class UserListResponse(BaseModel):
    """用户列表响应：users 为全部用户条目。"""

    users: list[UserItem]


class OkResponse(BaseModel):
    """仅返回 ok 的通用成功响应。"""

    ok: bool


class ChangePasswordResponse(BaseModel):
    """修改密码成功响应：ok、本次撤销的会话数与告警发送过程中的警告。"""

    ok: bool
    sessions_revoked: int
    warnings: list[str]


@router.get("/api/users", response_model=UserListResponse)
@require_role("admin")
def api_list_users(request: Request):
    """列出所有用户（仅管理员）。"""
    return {"users": list_users()}


@router.post("/api/users", response_model=OkResponse)
@require_role("admin")
def api_add_user(request: Request, body: AddUserRequest):
    """添加用户（仅管理员）。

    全部出口（1 成功 + 5 失败）均写审计——L2 接线约定：产生状态变更/提权前置动作的
    端点，其失败尝试同样必须留痕（见 docs/governance/notification_coverage.md）。
    """
    actor_id = audit_actor_id()
    if not body.username or not body.password:
        _audit_user_management(
            "USER_ADD", request, actor_id, ok=False, reason="empty_credentials",
            target_username=body.username,
        )
        raise HTTPException(400, "用户名和密码不能为空")
    if len(body.username) < 2:
        _audit_user_management(
            "USER_ADD", request, actor_id, ok=False, reason="username_too_short",
            target_username=body.username,
        )
        raise HTTPException(400, "用户名至少2个字符")
    policy_error = _validate_password(body.password or "")
    if policy_error:
        _audit_user_management(
            "USER_ADD", request, actor_id, ok=False,
            # 仅长度不足归 password_too_short；长度够但缺字母/数字归 weak_password，避免审计原因混用。
            reason="password_too_short" if len(body.password or "") < 8 else "weak_password",
            target_username=body.username,
        )
        raise HTTPException(400, policy_error)
    try:
        if not add_user(body.username, body.password, body.role):
            _audit_user_management(
                "USER_ADD", request, actor_id, ok=False, reason="username_exists",
                target_username=body.username,
            )
            raise HTTPException(409, "用户名已存在")
    except ValueError as e:
        _audit_user_management(
            "USER_ADD", request, actor_id, ok=False, reason="invalid:{}".format(e),
            target_username=body.username,
        )
        raise HTTPException(400, str(e))
    _audit_user_management(
        "USER_ADD", request, actor_id, ok=True, reason="", target_username=body.username
    )
    return {"ok": True}


@router.delete("/api/users/{user_id}", response_model=OkResponse)
@require_role("admin")
def api_delete_user(request: Request, user_id: int, mgr=Depends(get_manager_dep)):
    """删除用户（仅管理员，admin 用户不可删除）。

    全部出口（1 成功 + 2 失败）均写审计——删除不可逆，失败尝试（删除 admin、
    删除不存在的用户）同样必须留痕。
    """
    actor_id = audit_actor_id()
    user = mgr.user_service.get_user_by_id(user_id)
    if user and user["username"] == SUPERUSER_USERNAME:
        _audit_user_management(
            "USER_DELETE", request, actor_id, ok=False, reason="target_is_superuser",
            target_user_id=user_id,
        )
        raise HTTPException(403, "admin 用户不可删除")
    if not delete_user(user_id):
        _audit_user_management(
            "USER_DELETE", request, actor_id, ok=False, reason="nonexistent_or_last_admin",
            target_user_id=user_id,
        )
        raise HTTPException(400, "无法删除（不存在或是最后的管理员）")
    _audit_user_management(
        "USER_DELETE", request, actor_id, ok=True, reason="", target_user_id=user_id
    )
    return {"ok": True}


@router.put("/api/users/password", response_model=ChangePasswordResponse)
def api_change_password(request: Request, body: ChangePasswordRequest, mgr=Depends(get_manager_dep)):
    """修改当前登录用户的密码（自助操作，仅需登录认证）。

    裁决 D-3（2026-09-26）：原实现带 `@require_role("admin")`，而语义是"改**自己**的
    密码"——普通用户因此永远无法更换自己的弱密码，反而降低安全性，故移除。
    用户隔离由 `get_current_user_id(request)` 保证：只能改自己的。

    顺序与凭证变更相反：**先落库、后告警**。本端点改的是登录密码，与通知渠道凭证
    无关，不存在"告警流向新地址"的问题；反之若先告警后落库，写入失败会产生误报。

    已知限制（裁决 D-2）：改密后既有会话不失效——`SessionStore` 无按用户移除能力，
    本批不碰该模块。此限制在审计 detail 与告警文案中均显式标注为 `sessions_revoked=False`。

    **更新（L-03）**：上述 D-2 限制**已修复**——`users.change_password` 落库成功后调用
    `SessionStore.remove_by_user` 并**返回撤销数**。故本端点现在：
      - 响应与告警载荷的 `sessions_revoked` 是**真实撤销数**（原为硬编码 `False`）；
      - 审计 detail 不再写 `known_limitation=existing_sessions_not_revoked`（该限制已不存在）；
      - 成功后**当前会话一并失效**，用户需重新登录（裁决 A1）。
    """
    user_id = get_current_user_id(request)
    user = get_user_by_id(user_id)
    if not user:
        # 有意不写审计（L2 出口覆盖的唯一例外）：user_id 来自 get_current_user_id(request)
        # 的**已认证会话**，非攻击者可控输入——本分支只在"会话有效但 users 表无此 id"
        # 的数据完整性异常下可达，无外部探测语义。其余失败分支（:133 起）均写审计。
        raise HTTPException(400, "用户不存在")
    username = user["username"]
    from_ip = client_ip(request)

    # 前置校验改用与 change_password 同一套规则（users._validate_password），
    # 消除原实现"端点判 ≥4 位、底层判 ≥8 位+字母+数字"的口径分裂——
    # 该分裂会让边界内的密码落到 _validate_password 抛 ValueError，未经捕获即 500。
    if not body.new_password:
        _audit_password_change(username, from_ip, user_id, ok=False, reason="empty_password")
        raise HTTPException(400, "新密码不能为空")
    policy_error = _validate_password(body.new_password)
    if policy_error:
        _audit_password_change(username, from_ip, user_id, ok=False, reason="weak_password")
        raise HTTPException(400, policy_error)

    try:
        ok, sessions_revoked = change_password(username, body.old_password, body.new_password)
    except ValueError as e:
        # 双保险：底层规则未来若再收紧，也不得退化为 500
        _audit_password_change(username, from_ip, user_id, ok=False, reason="weak_password")
        raise HTTPException(400, str(e)) from e

    if not ok:
        _audit_password_change(username, from_ip, user_id, ok=False, reason="bad_old_password")
        raise HTTPException(400, "旧密码不正确")

    _audit_password_change(
        username,
        from_ip,
        user_id,
        ok=True,
        reason="",
        sessions_revoked=sessions_revoked,  # L-03：真实撤销数（原先硬编码 False）
    )

    # 先落库 → 后告警；告警失败只进 `warnings`，绝不回滚密码写入
    warnings: list[str] = []
    try:
        notification_mgr = mgr.notification_mgr
        sent, failed = notify_security_event(
            notification_mgr,
            getattr(notification_mgr, "_cred_helper", None),
            user_id,
            "security_password_changed",
            {
                "user_id": str(user_id),
                "from_ip": from_ip,
                "sessions_revoked": sessions_revoked,
            },
        )
        if failed:
            warnings.append(t("notification.api.security_notify_failed").format(channels=", ".join(failed)))
        elif not sent:
            warnings.append(t("notification.api.security_notify_no_channel"))
    except Exception as e:  # noqa: BLE001 - 告警绝不阻断改密
        logger.warning("密码变更告警发送失败: %s", e)
        warnings.append(t("notification.api.security_notify_error"))
    return {"ok": True, "sessions_revoked": sessions_revoked, "warnings": warnings}


def _audit_user_management(
    action: str,
    request: Request,
    user_id: int | None,
    *,
    ok: bool,
    reason: str,
    target_user_id: int | None = None,
    target_username: str = "",
) -> None:
    """写用户增删审计（成功与失败分别记录，失败尝试是提权探测的可观测信号）。

    与 `_audit_password_change` 同构：失败分支也必须留痕——新增账号是提权前置动作、
    删除用户不可逆，二者的失败尝试（重复用户名、删除最后管理员等）都是值得审计的信号。
    detail 只含用户名/来源/原因，**绝不记录任何密码或哈希**。
    """
    detail: dict[str, object] = {"from_ip": client_ip(request)}
    if target_user_id is not None:
        detail["target_user_id"] = target_user_id
    if target_username:
        detail["target_username"] = target_username
    if ok:
        detail["result"] = "ok"
    else:
        detail["reason"] = reason
    write_audit(
        action=action if ok else action + "_FAILED",
        resource=request.url.path,
        detail=detail,
        user_id=user_id,
    )


def _audit_password_change(
    username: str,
    from_ip: str,
    user_id: int,
    *,
    ok: bool,
    reason: str,
    sessions_revoked: int = 0,
) -> None:
    """写密码变更审计（成功与失败分别记录，失败尝试是暴力破解的可观测信号）。

    detail 只含用户名/来源/原因/会话状态，**绝不记录任何密码或哈希**。

    `sessions_revoked` 是**撤销的会话数**（L-03 后由 `change_password` 返回真实值）：
    原先硬编码 `False`，且失败时写入 `known_limitation=existing_sessions_not_revoked`
    ——该限制已由 L-03 修复，故不再声明（否则审计记录**陈述错误事实**）。
    """
    detail: dict[str, object] = {"username": username, "from_ip": from_ip}
    if ok:
        detail["sessions_revoked"] = sessions_revoked
    else:
        detail["reason"] = reason
    write_audit(
        action="PASSWORD_CHANGE" if ok else "PASSWORD_CHANGE_FAILED",
        resource="PUT /api/users/password",
        detail=detail,
        user_id=user_id,
    )
