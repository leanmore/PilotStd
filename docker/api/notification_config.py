# 容器//脚本—通知配置与渠道凭据接口（步 C：按职责自 notification.py 拆出）
"""通知配置与渠道凭据接口：GET/PUT `/api/notification/config`、GET `/api/notification/channels`、
GET `/api/notification/spec`（可订阅事件清单，D5 新增）。

**端点路径与请求/响应 schema 与拆分前逐字一致**（约束 D-1/D-2）；本模块只做搬迁，不改逻辑。
"""

import logging
from datetime import datetime
from typing import Any

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel

from pilotstd.core.audit import write_audit
from pilotstd.core.config.secrets import mask_secret
from pilotstd.core.notification import NotificationManager
from pilotstd.core.notification._credentials import CredentialHelper
from pilotstd.core.notification.channel_spec import (
    CHANNEL_SPECS,
    masked_field_names,
    spec_hash,
    spec_payload,
)
from pilotstd.core.notification.event_spec import EVENT_SPECS
from pilotstd.core.notification.events import ALL_EVENT_KEYS
from pilotstd.core.notification.security_notifier import client_ip, notify_credential_change
from pilotstd.i18n import t
from pilotstd.manager.facade import StandardManager

from ..auth import require_role
from ..manager import get_manager_dep
from .notification_deps import _get_user_id

logger = logging.getLogger(__name__)
# `tags` 由聚合模块 `notification.py` 在 include_router 时注入——
# 若此处也声明，同一路由会带上两个同名标签（OpenAPI 不再与拆分前一致）。
router = APIRouter()

# 需掩码的字段名（由 channel_spec 声明派生；实测等于既有硬编码四项）
_MASKED_FIELDS: frozenset[str] = masked_field_names()


class QuietHoursView(BaseModel):
    """静音时段只读回显（全局值，服务端抑制队列判定所用）。"""

    enabled: bool
    start: str
    end: str


class NotificationConfigResponse(BaseModel):
    """通知配置读响应：全局开关、静音时段、四渠道配置视图（凭证已掩码）与事件规则。

    `channels` 的内层键与 `rules` 的事件键均由 `channel_spec` / `event_spec` 声明**动态派生**，
    故用 `dict[str, Any]` 原样透传，避免新增渠道/事件时被模型静默裁剪。
    """

    enabled: bool
    quiet_hours: QuietHoursView
    # 站内访问地址（通知里的「查看详情」链接基址）；空 = 未配置（消息按降级文案处理）
    web_base_url: str = ""
    channels: dict[str, dict[str, Any]]
    rules: dict[str, Any]


class NotificationChannelsResponse(BaseModel):
    """渠道与通知层级结构元数据（不含任何凭证值；`spec_hash` 供前端做内容级缓存失效）。"""

    spec_hash: str
    channels: list[dict[str, Any]]
    notify_events: list[str]
    event_class_map: dict[str, str]


class NotificationSpecResponse(BaseModel):
    """可订阅事件清单（顺序即事件规格声明顺序）。"""

    events: list[str]


class QuietHoursUpdateResponse(BaseModel):
    """静音时段更新成功响应（回显落库后的生效值）。"""

    ok: bool
    enabled: bool
    start: str
    end: str


class NotificationConfigUpdateResponse(BaseModel):
    """通知配置保存成功响应（`warnings` 为凭证变更告警的失败提示）。"""

    ok: bool
    warnings: list[str]


def _find_masked_field(body: dict, cred_helper: CredentialHelper | None) -> str:
    """预校验：返回首个掩码占位符字段的报错文案，无违规返回空串。

    掩码值会被 CredentialHelper.set_channel 整体拒绝；提前拦下可保证落库循环不抛异常、
    且告警不会为一次注定失败的请求发出（避免误报"凭证已变更"）。
    """
    if cred_helper is None:
        return ""
    masked_values: set[str] = set(getattr(cred_helper, "MASKED_VALUES", set()))
    channels = body.get("channels")
    if not isinstance(channels, dict):
        return ""
    for ch_cfg in channels.values():
        if not isinstance(ch_cfg, dict):
            continue
        for field, field_value in ch_cfg.items():
            if isinstance(field_value, str) and field_value.strip() in masked_values:
                return t("notification.api.credential_masked_field").format(field=field)
    return ""


def _diff_credential_changes(
    body: dict, cred_helper: CredentialHelper | None, user_id: int
) -> tuple[dict[str, dict], dict[str, dict[str, str]], list[str], list[str]]:
    """读取待改渠道的旧凭证快照并计算差异。

    返回 ``(待写渠道配置, 旧凭证快照, 变更渠道列表, 变更字段列表)``。
    必须在 `set_channel` 落库**之前**调用：凭证为合并写入 + INSERT OR REPLACE，
    落库后旧值不可恢复，而告警必须用旧地址发送。
    差异口径沿用 `set_channel` 的合并语义——空串跳过不覆盖（不构成变更），
    `enabled` 归一化为 "true"/"false" 文本比较。
    """
    channel_updates: dict[str, dict] = {}
    channels = body.get("channels")
    if not (isinstance(channels, dict) and cred_helper is not None):
        return channel_updates, {}, [], []
    masked_values: set[str] = set(getattr(cred_helper, "MASKED_VALUES", set()))
    for ch_name, ch_cfg in channels.items():
        if isinstance(ch_cfg, dict):
            channel_updates[ch_name] = ch_cfg

    old_creds: dict[str, dict[str, str]] = {}
    changed_channels: list[str] = []
    changed_keys: list[str] = []
    for ch_name, ch_cfg in channel_updates.items():
        old = cred_helper.get_channel(user_id, ch_name) or {}
        old_creds[ch_name] = old
        for field, field_value in ch_cfg.items():
            if isinstance(field_value, str) and field_value.strip() in masked_values:
                continue
            if field == "enabled":
                normalized = "true" if field_value else "false"
                if old.get(field, "") == normalized:
                    continue
            elif isinstance(field_value, str) and field_value.strip() == "":
                # 可清空字段（代理/URL/标识）的空串是显式删除 ⇒ 旧值非空时算变更
                if not (
                    field in CredentialHelper.CLEARABLE_EMPTY_FIELDS and old.get(field, "")
                ):
                    continue
            elif old.get(field, "") == field_value:
                continue
            changed_channels.append(ch_name)
            if field not in changed_keys:
                changed_keys.append(field)
    return channel_updates, old_creds, changed_channels, changed_keys




@router.get("/api/notification/config", response_model=NotificationConfigResponse)
def get_config(request: Request, mgr=Depends(get_manager_dep), user_id: int = Depends(_get_user_id)):
    """读取当前用户的渠道凭证配置。"""
    nmgr = mgr.notification_mgr
    creds: dict[str, dict[str, str]] = {}
    if nmgr._cred_helper:
        creds = nmgr._cred_helper.get_all(user_id)

    # 构建每个渠道的配置视图，需掩码字段（由 channel_spec 声明）做掩码处理
    def build_channel(ch_name: str, defaults: dict) -> dict:
        """构建单个渠道的配置视图：合并用户凭证与默认参数，需掩码字段做掩码处理。"""
        ch = creds.get(ch_name) or {}
        result: dict[str, object] = {}
        for k in defaults:
            val = ch.get(k, "")
            if k in _MASKED_FIELDS:
                # URL 类凭据（webhook_url/proxy_url）保留 scheme://host，其余折叠为 ***；
                # 环境变量提供的值同样只出掩码（读接口不区分来源）。
                result[k] = mask_secret(str(val), url=(k.endswith("_url") or k == "proxy_url"))
            # 凭证/偏好持久化可能把布尔存成字符串；'false'、'0'、空串必须显式归 False，否则 bool('false') 为 True
            # 会把已关闭的渠道显示为开启。
            # 真正的 bool 原样保留，其余值按 bool(val) 处理。
            elif k == "enabled":
                if isinstance(val, bool):
                    result[k] = val
                elif isinstance(val, str) and val.lower() in ("false", "0", ""):
                    result[k] = False
                else:
                    result[k] = bool(val)
            else:
                result[k] = str(val)
        return result

    return {
        "enabled": nmgr.enabled,
        # 只读回显：静音时段实际值（B2 曾因无读取入口无法确认状态）
        "quiet_hours": {
            "enabled": bool(mgr.cfg.get("notification.quiet_hours_enabled", False)),
            "start": str(mgr.cfg.get("notification.quiet_hours_start", "22:00")),
            "end": str(mgr.cfg.get("notification.quiet_hours_end", "07:00")),
        },
        # 四渠道配置：字段与默认值全部由 channel_spec 声明派生
        "channels": {
            s.name: build_channel(
                s.name,
                {"enabled": s.enabled_default, **{f.name: "" for f in s.fields}},
            )
            for s in CHANNEL_SPECS
        },
        # 2026-11-26：站内访问地址此前**没有读取入口**（只在 config.json 里，UI/API 都拿不到），
        # 导致通知永远提示「未配置站内访问地址」。现随配置接口下发，设置页可读写。
        "web_base_url": str(mgr.cfg.get("notification.web_base_url", "") or ""),
        "rules": {ev: mgr.cfg.get(f"notification.rules.{ev}", []) for ev in ALL_EVENT_KEYS},
    }


@router.get("/api/notification/channels", response_model=NotificationChannelsResponse)
def get_notification_channels() -> dict:
    """渠道元数据（由 `channel_spec` 单一来源派生），供前端渲染渠道列表与配置表单。

    - 返回体含 **`spec_hash`**（对负载本体做规范化 JSON 的 SHA-256 前 16 位）：
      前端据此做**内容级缓存失效**（哈希变则重建表单），故无需 URL 版本号。
    - **不含** `ctor` / `ctor_required` / `cls_name` 等实现细节，也**不含任何凭证值**
      （凭证视图仍由 `GET /api/notification/config` 提供，两者职责分离）。
    - 每次现算、后端不缓存（微秒级），避免"缓存未失效"这一类缺陷。
    """
    payload = spec_payload()
    return {"spec_hash": spec_hash(payload), **payload}


@router.get("/api/notification/spec", response_model=NotificationSpecResponse)
def get_notification_spec() -> dict:
    """可订阅事件清单（**唯一来源＝事件规格**）：供前端渲染事件选项。

    前端不再硬编码事件清单（设计 §1.3 D5）：`subscribable=True` 的事件才可被用户订阅
    （系统/安全类自动事件除外），顺序即规格声明顺序。
    """
    return {"events": [s.key for s in EVENT_SPECS if s.subscribable]}


@router.put("/api/notification/quiet-hours", response_model=QuietHoursUpdateResponse)
@require_role("admin")
def update_quiet_hours(request: Request, body: dict, mgr=Depends(get_manager_dep)):
    """更新**全局**静音时段（服务端 `_suppression_queue` 判定所用）。

    背景：UI 的静音开关原先只写 `user_preferences`，服务端读 `config.json` 的
    `notification.quiet_hours_*`，两者不通（A-20）。本端点把这三个键落到
    `config.json`，使 UI 配置真正生效；按用户静音属另一立项（A-21）。
    """
    enabled = bool(body.get("enabled", False))
    start = str(body.get("start", "22:00"))
    end = str(body.get("end", "07:00"))
    for value in (start, end):
        try:
            datetime.strptime(value, "%H:%M")
        except ValueError:
            return JSONResponse(
                {"ok": False, "error": "invalid time format, expected HH:MM"}, status_code=400
            )
    mgr.cfg.set("notification.quiet_hours_enabled", enabled)
    mgr.cfg.set("notification.quiet_hours_start", start)
    mgr.cfg.set("notification.quiet_hours_end", end)
    return {"ok": True, "enabled": enabled, "start": start, "end": end}


@router.put("/api/notification/config", response_model=NotificationConfigUpdateResponse)
def update_config(
    request: Request,
    body: dict,
    mgr=Depends(get_manager_dep),
    user_id: int = Depends(_get_user_id),
):
    """更新通知配置（按用户隔离）。

    凭证变更的安全顺序（第 2 批安全审计闭环，见 docs/plans/batch2-security-audit-design.md）：
    E2 读旧凭证 → E3 预校验 → E4 **先向旧渠道发告警** → E5 才落库 → E9 审计。
    顺序不可调换：凭证落库后，旧 webhook 地址即不可恢复（合并写入 + INSERT OR REPLACE），
    而告警若晚于落库就会投递到新地址——正是要防的攻击场景。
    """
    nmgr = mgr.notification_mgr
    user_id_int = int(user_id)
    # 防御式取来源地址：测试替身（MagicMock）的属性访问会返回 Mock，
    # 直接放进审计 `detail` 会让 json.dumps 崩溃；只用于审计展示，取不到就留空。
    from_ip = client_ip(request)
    warnings: list[str] = []

    # ── E3 预校验 → E2 读旧凭证快照 + 差异计算（均在任何写入之前）──
    masked_error = _find_masked_field(body, nmgr._cred_helper)
    if masked_error:
        # 预校验失败也写审计（L2 出口覆盖）：请求载荷含**掩码占位符**（客户端回传了
        # `****` 形式的旧值）说明前端状态失真或有人在构造异常请求——失败尝试是比
        # 成功操作更有价值的信号。**只记字段名，绝不记凭证值**（与下方成功分支同口径）。
        write_audit(
            action="NOTIFICATION_CREDENTIAL_CHANGE_REJECTED",
            resource="PUT /api/notification/config",
            detail={"user_id": user_id_int, "from_ip": from_ip, "reason": masked_error},
            user_id=user_id_int,
        )
        return JSONResponse({"error": masked_error}, status_code=400)
    channel_updates, old_creds, changed_channels, changed_keys = _diff_credential_changes(
        body, nmgr._cred_helper, user_id_int
    )

    # `enabled` / `rules` 的变更判定同样前置：幂等保存（值未变）不应产生告警与审计噪声
    enabled_changed = "enabled" in body and bool(body["enabled"]) != bool(
        mgr.cfg.get("notification.enabled", False)
    )
    rules_changed = False
    if "rules" in body and isinstance(body["rules"], dict):
        for rule_name, channels in body["rules"].items():
            if mgr.cfg.get(f"notification.rules.{rule_name}") != channels:
                rules_changed = True
                break

    # ── E4 先通知旧渠道（使用 E2 的旧凭证快照；绝不走 manager.send_event）──
    if changed_channels or rules_changed or enabled_changed:
        sent, failed = notify_credential_change(
            notification_mgr=nmgr,
            cred_helper=nmgr._cred_helper,
            user_id=user_id_int,
            changed_channels=changed_channels,
            old_creds=old_creds,
            changed_keys=changed_keys,
            rules_changed=rules_changed,
            enabled_changed=enabled_changed,
            from_ip=from_ip,
        )
        if failed:
            warnings.append(t("notification.api.credential_notify_failed").format(channels=", ".join(failed)))
        elif not sent and changed_channels:
            warnings.append(t("notification.api.credential_notify_no_channel"))

    # ── E5 落库 + E9 审计（凭证告警已在 E4 完成，此处顺序不可前移）──
    write_error = _persist_config_and_audit(
        mgr=mgr,
        nmgr=nmgr,
        body=body,
        user_id=user_id,
        user_id_int=user_id_int,
        changed_channels=changed_channels,
        changed_keys=changed_keys,
        enabled_changed=enabled_changed,
        rules_changed=rules_changed,
        from_ip=from_ip,
        warnings=warnings,
    )
    if write_error is not None:
        return write_error
    return JSONResponse({"ok": True, "warnings": warnings})




def _persist_config_and_audit(
    *,
    mgr: StandardManager,
    nmgr: NotificationManager,
    body: dict,
    user_id: int,
    user_id_int: int,
    changed_channels: list[str],
    changed_keys: list[str],
    enabled_changed: bool,
    rules_changed: bool,
    from_ip: str,
    warnings: list[str],
) -> JSONResponse | None:
    """落库 + 审计；返回 None 表示成功，返回 JSONResponse 表示需回给调用方的错误。

    独立成函数的原因有二：① `update_config` 需守住 G-010 的逻辑行上限；
    ② 把"写"集中在一处，使"告警必须先于写"这一安全边界在阅读时一目了然。
    """
    for key, value in body.items():
        if key == "enabled":
            mgr.cfg.set("notification.enabled", bool(value))
            # 同步写入用户偏好表：数据库为权威来源，config.json 兜底
            try:
                mgr.user_service.save_preference(user_id, "notification.enabled", bool(value))
            # config.json 已先写入且本进程设置已生效，数据库偏好副本 save_preference 失败只告警不阻断保存。
            # 但数据库是读偏好的权威来源，写失败后重读可能仍是旧值（用户以为已保存），需按 warning 日志排查。
            except Exception as e:
                logger.warning(t("notification.api.log_pref_write_failed").format(error=e))
        elif key == "channels":
            # 凭据写入由凭据助手内部完成合并与掩码校验（P2-2：拒绝掩码占位符）
            for ch_name, ch_cfg in value.items():
                if isinstance(ch_cfg, dict) and nmgr._cred_helper:
                    try:
                        nmgr._cred_helper.set_channel(user_id, ch_name, ch_cfg)
                    except ValueError as e:
                        # 掩码占位符被拒绝 → 明确 400，避免前端误判"保存成功"
                        logger.warning(
                            t("notification.api.log_channel_config_rejected").format(
                                channel=ch_name, error=e
                            ),
                            extra={"source_type": "notification_api", "user_id": user_id},
                        )
                        return JSONResponse({"error": str(e)}, status_code=400)
        elif key == "web_base_url":
            # 校验口径与发送侧 `_links.resolve_web_base` 完全一致：必须是 http(s) 绝对地址且非回环，
            # 否则存进来也只会被发送侧忽略（等于"保存成功但永远不生效"）。
            from pilotstd.core.notification._links import resolve_web_base

            raw_value = str(value or "").strip()
            if raw_value:
                canonical = resolve_web_base({"notification.web_base_url": raw_value})
                if not canonical:
                    invalid = "invalid web_base_url (absolute http(s), non-loopback required)"
                    return JSONResponse({"error": invalid}, status_code=400)
                mgr.cfg.set("notification.web_base_url", canonical)
            else:
                mgr.cfg.set("notification.web_base_url", "")
        elif key == "rules":
            for rule_name, channels in value.items():
                mgr.cfg.set(f"notification.rules.{rule_name}", channels)
    mgr.cfg.save()
    mgr._init_notification()

    # 审计只记字段名与渠道，绝不记凭证值
    if changed_channels or changed_keys or enabled_changed or rules_changed:
        write_audit(
            action="NOTIFICATION_CREDENTIAL_CHANGE",
            resource="PUT /api/notification/config",
            detail={
                "user_id": user_id_int,
                "changed_channels": changed_channels,
                "changed_keys": changed_keys,
                "enabled_changed": enabled_changed,
                "rules_changed": rules_changed,
                "from_ip": from_ip,
                "notify_failed": warnings,
            },
            user_id=user_id_int,
        )
    return None


