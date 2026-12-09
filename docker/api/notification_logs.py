# 容器//脚本—通知日志与已读状态接口（步 C：按职责自 notification.py 拆出）
"""通知日志与已读状态接口：GET/DELETE `/api/notification/logs`、POST `/api/notification/read`、
GET `/api/notification/unread-count`。

**端点路径与请求/响应 schema 与拆分前逐字一致**（约束 D-1/D-2）；本模块只做搬迁，不改逻辑。

**历史 vs 新数据统计口径（C-01，0.245.0）**：列表/分布接口优先读 `level` 落库列；
`level=` 只读筛选参数按落库列匹配（v79 起新行为真实级别，历史行为迁移保守回填值，
多级别事件一律 `info`），完整口径与只读 SQL 示例见
`docs/ops/2026-12-01-production-notification-30d-evidence.md` §11。
"""

import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pilotstd.core.notification._json_codec import loads_dict as _loads_dict
from pilotstd.core.notification._json_codec import loads_list as _loads_list
from pilotstd.core.notification.event_spec import EVENT_SPECS
from pilotstd.i18n import t

from ..auth import get_current_role, require_role
from .notification_deps import _get_notification_mgr, _get_user_id

logger = logging.getLogger(__name__)
# `tags` 由聚合模块 `notification.py` 在 include_router 时注入——
# 若此处也声明，同一路由会带上两个同名标签（OpenAPI 不再与拆分前一致）。
router = APIRouter()


class MarkReadRequest(BaseModel):
    id: int | None = None  # None 表示全部标记已读


class NotificationLogItem(BaseModel):
    """通知日志列表单行（失败明细只给条数，明细另由失败明细端点按需取）。"""

    id: int
    event_type: str
    channel: str
    title: str
    body: str
    standard_number: str | None = None
    status: str
    # 业务级别（info/warning/error）：安全告警、任务失败即使投递成功也要着色，
    # 必须在响应模型里声明，否则 FastAPI 会按 response_model 过滤掉该字段
    level: str
    error_msg: str | None = None
    # B2：投递失败稳定原因码（network/auth/timeout/...）；成功/历史行为空串
    reason_code: str = ""
    sent_at: str
    is_read: int
    failed_count: int
    notify_event: str
    task_context: dict[str, Any]


class NotificationLogPageResponse(BaseModel):
    """通知日志分页响应。"""

    total: int
    page: int
    page_size: int
    items: list[NotificationLogItem]


class LevelDistributionResponse(BaseModel):
    """通知日志 `event_type × level` 分布（G-43 取证用）。"""

    days: int
    total: int
    # level → 条数（level 口径与 /logs 列表完全一致，同一 _business_level 函数）
    by_level: dict[str, int]
    by_event_type: dict[str, int]
    # level 计算规则，便于运维核对口径（不必猜为什么某条算 warning）
    level_rule: dict[str, str]


class FailedNotificationItem(BaseModel):
    """失败明细单条（4 列固定口径，`error_message` 为服务端已脱敏文案）。"""

    standard_number: str
    standard_name: str
    error_type: str
    error_message: str


class FailedItemsPageResponse(BaseModel):
    """失败明细分页响应（服务端解析 JSON 后分页，`page_size` 上限 100）。"""

    total: int
    page: int
    page_size: int
    items: list[FailedNotificationItem]


class LogDiagnosticsResponse(BaseModel):
    """单条日志的完整诊断信息（仅管理员可见，含敏感字段原值）。"""

    id: int
    callback_data: str
    channel_message_ids: dict[str, Any]
    actions: list[dict[str, Any]]
    attachments: list[dict[str, Any]]


class MarkReadResponse(BaseModel):
    """标记已读结果（`count` 为本次标记条数；全部标记时按既有语义为 0）。"""

    ok: bool
    count: int
    message: str


class UnreadCountResponse(BaseModel):
    """未读通知数量。"""

    count: int


class DeleteLogsResponse(BaseModel):
    """通知日志清理结果（`deleted` 为实际删除条数）。"""

    ok: bool
    deleted: int




def task_context_view(raw: str, cfg) -> dict:
    """按配置白名单裁剪 task_context（A-30；新增键只改配置，不改代码）。"""
    if not raw:
        return {}
    data = _loads_dict(raw)
    keys = cfg.get("notification.logs.task_context_whitelist", []) or []
    return {k: data[k] for k in keys if k in data}


# 事件声明里「级别唯一」的事件 ⇒ 该级别就是**真实级别**（多级别事件无法从日志表还原，
# 见 `_business_level` docstring；`levels` 是源事件的闭集，不是运行时分支结果）。
_UNIQUE_EVENT_LEVELS: dict[str, str] = {
    spec.key: spec.levels[0] for spec in EVENT_SPECS if len(spec.levels) == 1
}


def _business_level(event_type: str, notify_event: str = "") -> str:
    """业务级别的**兜底推导**：优先读 `level` 列，列缺失/为空时才用本函数。

    **修复背景（D7-3）**：旧实现只拿 `event_type` 与 `security_alert`/`task_failure`
    两个**类别名**比较，而非聚合行的 `event_type` 是**真实事件名**（如 `download_failed`）
    ⇒ level 恒 `info`，前端告警着色失效。现按三级口径判定：

    1. `event_type` 在事件声明中**级别唯一** ⇒ 直接取真实级别（最准）；
    2. 类别名映射（优先 `notify_event`；兼容旧行 `event_type` 本身就是类别名）；
    3. 其余 `info`。

    **N-01（2026-12-01）**：`notification_log.level` 列已随 v79 落库（写入端
    `NotificationOps.log` 落 `msg.level`），列表/分布接口优先读列（`_level_of`）。
    本函数仅用于**旧库（未迁移）/旧行为空**的兼容回退——多级别事件的历史行在列里是
    迁移时的保守值（见 `_migrate_v79_notification_log_level.py`），不再依赖本函数猜。
    """
    declared = _UNIQUE_EVENT_LEVELS.get(event_type or "")
    if declared:
        return declared
    for name in (notify_event or "", event_type or ""):
        if name in ("security_alert", "anomaly_alert"):
            return "warning"
        if name == "task_failure":
            return "error"
    return "info"


def _level_of(row: Any) -> str:
    """取一行的业务级别：**优先 `level` 列**（N-01），空/列缺失时回退事件规格派生。"""
    stored = str(row.get("level") or "").strip()
    if stored:
        return stored
    return _business_level(row.get("event_type") or "", row.get("notify_event") or "")


@router.get("/api/notification/logs", response_model=NotificationLogPageResponse)
def get_logs(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    channel: str | None = Query(None),
    status: str | None = Query(None),
    start_date: str | None = Query(None),
    end_date: str | None = Query(None),
    is_read: bool | None = Query(None),
    level: Literal["info", "warning", "error"] | None = Query(
        None,
        description="filter by stored level column (v79+; historical rows are conservative backfill)",
    ),
    all: bool = Query(False),
    user_id: int | None = Query(None),
    nmgr=Depends(_get_notification_mgr),
    current_user: int = Depends(_get_user_id),
):
    """查询通知发送日志（分页+筛选）；all=true 仅管理员可用。

    `level=`（C-01）是**只读**筛选：按落库 `level` 列精确匹配——新行是真实业务级别，
    v79 之前历史行是迁移保守回填值（多级别事件一律 info），不可当历史真值做统计断言。
    """
    if all and user_id is not None:
        raise HTTPException(400, "all and user_id are mutually exclusive")
    role = get_current_role(request)
    if all:
        if role != "admin":
            raise HTTPException(403, "admin only")
        filter_user = None
    elif user_id is None or role != "admin":
        # 普通用户（含 admin 未传 user_id）强制只看自己
        filter_user = current_user
    else:
        filter_user = user_id
    result = nmgr.ops.get_logs(
        page=page,
        size=page_size,
        channel=channel,
        status=status,
        start_date=start_date,
        end_date=end_date,
        is_read=is_read,
        level=level,
        user_id=filter_user,
        # 管理员默认看“自己 + 系统通知”；`all=true` 才是所有用户
        include_system=bool(role == "admin" and not all and user_id is None),
    )
    return {
        "total": result["total"],
        "page": result["page"],
        "page_size": result["size"],
        "items": [
            {
                "id": r["id"],
                "event_type": r["event_type"],
                "channel": r["channel"],
                "title": r["title"],
                "body": r["body"],
                "standard_number": r["standard_number"],
                "status": r["status"],
                # 投递状态与业务级别分开：安全告警/任务失败即使渠道投递成功也标 warning/error。
                # N-01：优先读落库列（`level`），旧库/旧行为空时才按事件规格派生（`_level_of`）。
                "level": _level_of(r),
                "error_msg": r["error_msg"],
                "reason_code": r.get("reason_code", "") or "",
                "sent_at": r["sent_at"],
                "is_read": r.get("is_read", 0),
                # P3：只给**条数**（前端据此决定是否显示"查看失败明细"入口）。
                # **不**把明细本体并进列表：一批次可能上千条 ⇒ 响应体爆炸（P3 风险 2）。
                # 解析只作用于**当前页**（≤100 行），成本可忽略；解析失败按 0 处理（防御式）。
                "failed_count": len(_loads_list(r.get("failed_items"))),
                # A-30：只读暴露；task_context 按配置白名单裁剪
                "notify_event": r.get("notify_event", ""),
                "task_context": task_context_view(r.get("task_context", ""), nmgr._cfg),
            }
            for r in result["items"]
        ],
    }


@router.get("/api/notification/logs/{log_id}/failed-items", response_model=FailedItemsPageResponse)
def get_failed_items(
    log_id: int,
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    nmgr=Depends(_get_notification_mgr),
    user_id: int = Depends(_get_user_id),
):
    """取某条通知日志的**失败明细**（按需加载 + 服务端分页 + 展示侧脱敏）。

    设计（P3）：
    · **不并入列表接口**：一批次的失败明细可能上千条，并进列表会让响应体爆炸 ⇒ 独立端点按需取；
    · **强制分页**：`page_size` 上限 100（与日志列表同口径），服务端解析 JSON 后分页；
    · **脱敏**：`error_message` 在透出前收敛（URL 查询串/绝对路径/长令牌/邮箱手机号），
      见 `pilotstd/core/notification/_redact.py`（落库存真、展示脱敏）；
    · **归属过滤**：按当前用户过滤（列存在时生效，与日志列表的鉴权口径一致）。
    """
    result = nmgr.ops.get_failed_items(log_id, page=page, size=page_size, user_id=user_id)
    return {
        "total": result["total"],
        "page": result["page"],
        "page_size": result["size"],
        "items": result["items"],
    }




@router.get("/api/notification/logs/{log_id}/diagnostics", response_model=LogDiagnosticsResponse)
@require_role("admin")
def get_log_diagnostics(
    log_id: int,
    request: Request,
    nmgr=Depends(_get_notification_mgr),
):
    """管理员诊断：按 id 返回完整敏感字段（字段清单固定，不额外多返回）。

    返回：`id` + `callback_data` / `channel_message_ids` / `actions` / `attachments`。
    """
    row = nmgr.ops.get_log_diagnostics(log_id)
    if not row:
        return JSONResponse({"error": "log not found"}, status_code=404)
    return {
        "id": row["id"],
        "callback_data": row.get("callback_data") or "",
        "channel_message_ids": _loads_dict(row.get("channel_message_ids")),
        "actions": _loads_list(row.get("actions")),
        "attachments": _loads_list(row.get("attachments")),
    }


@router.post("/api/notification/read", response_model=MarkReadResponse)
def mark_notification_read(
    body: MarkReadRequest,
    request: Request,
    nmgr=Depends(_get_notification_mgr),
    current_user: int = Depends(_get_user_id),
):
    """标记单条或全部通知为已读。id=None 表示当前用户的全部通知。"""
    try:
        ids = [body.id] if body.id is not None else None
        role = get_current_role(request)
        if body.id is not None:
            # 验证存在，且必须属于当前用户；管理员额外允许系统通知
            result = nmgr.ops.get_logs(
                page=1,
                size=1,
                start_date=None,
                end_date=None,
                user_id=current_user,
                include_system=role == "admin",
            )
            existing_ids = {r["id"] for r in result["items"]}
            if body.id not in existing_ids:
                return JSONResponse(
                    {"error": t("notification.api.mark_read_not_found").format(id=body.id)},
                    status_code=404,
                )
        count = nmgr.ops.mark_logs_read(ids, user_id=current_user, include_system=role == "admin")
        return {"ok": True, "count": count, "message": t("notification.api.mark_read_success")}
    except Exception as e:
        logger.exception(t("notification.api.log_mark_read_failed"))
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/api/notification/unread-count", response_model=UnreadCountResponse)
def get_unread_count(
    request: Request,
    nmgr=Depends(_get_notification_mgr),
    current_user: int = Depends(_get_user_id),
):
    """获取当前用户的未读通知数量（与日志列表同口径）。"""
    try:
        count = nmgr.ops.get_unread_count(
            current_user, include_system=get_current_role(request) == "admin"
        )
        return {"count": count}
    except Exception as e:
        logger.exception(t("notification.api.log_unread_count_failed"))
        return JSONResponse({"error": str(e)}, status_code=500)


@router.delete("/api/notification/logs", response_model=DeleteLogsResponse)
@require_role("admin")
def delete_notification_logs(
    request: Request,
    days: int = Query(30, ge=1, le=365),
    nmgr=Depends(_get_notification_mgr),
):
    """清理通知日志（仅管理员）。删除 days 天前的记录。"""
    try:
        deleted = nmgr.ops.cleanup_logs(days)
        return {"ok": True, "deleted": deleted}
    except Exception as e:
        logger.exception(t("notification.api.log_cleanup_failed"))
        return JSONResponse({"error": str(e)}, status_code=500)


@router.get("/api/notification/logs/stats/distribution", response_model=LevelDistributionResponse)
@require_role("admin")
def get_log_level_distribution(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    nmgr=Depends(_get_notification_mgr),
):
    """通知日志的 `event_type × level` 分布（仅管理员，**只读**）。

    ── 为什么需要这个端点（G-43，2026-11-24）──
    G-43 记录「`notification_log` 的 info/warning 计数口径是否偏差，待核实
    （缺两时点分布）」。此前只能靠手工 SQL 到生产库查，且 `level` 是**动态计算**
    的（`_business_level(event_type)`，非存储字段），手工算容易与代码口径不一致。

    本端点用**与列表接口完全相同**的 `_business_level()` 计算，保证口径一致；
    返回「近 N 天」的分布，运维可间隔取两次做对比（G-43 要求的两时点分布）。

    只读：仅 `SELECT`，不写库、不改状态。
    """
    try:
        from collections import Counter

        db = nmgr.ops._db  # noqa: SLF001 - ops 无公开的分布接口
        # N-01：优先读 `level` 列；旧库（v79 未迁移/测试最小库）没有列时回退旧查询，
        # 保持"列缺失 → 事件规格派生"的兼容口径（不得因缺列把整个端点打 500）。
        try:
            rows = db.fetchall(
                "SELECT event_type, notify_event, level FROM notification_log "
                "WHERE sent_at >= datetime('now', ?)",
                (f"-{days} days",),
            )
        except Exception:  # noqa: BLE001 - 老库缺 level 列属预期兼容分支
            rows = db.fetchall(
                "SELECT event_type, notify_event FROM notification_log "
                "WHERE sent_at >= datetime('now', ?)",
                (f"-{days} days",),
            )
        dist = Counter(_level_of(r) for r in rows)
        by_event = Counter(r["event_type"] for r in rows)
        return {
            "days": days,
            "total": len(rows),
            # level 口径与 /logs 列表完全一致（同一 `_level_of` 函数：列优先、规格派生兜底）
            "by_level": dict(sorted(dist.items())),
            "by_event_type": dict(by_event.most_common(50)),
            "level_rule": {
                "stored_level": "notification_log.level (v79+, real level written by producer)",
                "security_alert": "warning",
                "anomaly_alert": "warning",
                "task_failure": "error",
                "declared_unique_level": "event-declared unique level",
                "default": "info",
            },
        }
    except Exception as e:
        logger.exception(t("notification.api.log_unread_count_failed"))
        return JSONResponse({"error": str(e)}, status_code=500)


