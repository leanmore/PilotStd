# 容器//脚本—系统配置读写接口+静态令牌管理
import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field

from docker.scheduler import update_job
from pilotstd.core.audit import write_audit
from pilotstd.core.config.secrets import apply_settings_payload, mask_secret, resolve_secret
from pilotstd.core.notification.security_notifier import client_ip, notify_security_event
from pilotstd.i18n import t
from pilotstd.query.adapters.registry import ALL_ADAPTERS

from .._static_token import get_static_token, refresh_static_token
from ..auth import get_current_user_id, require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)


def _build_site_labels() -> dict[str, str]:
    """从 registry 构建 name → 中文标签映射（实例化一次，进程级缓存）。"""
    labels: dict[str, str] = {}
    for _name, _cls in ALL_ADAPTERS.items():
        try:
            _label = _cls().site_label
            labels[_name] = _label if isinstance(_label, str) and _label.strip() else _name.title()
        except Exception:
            labels[_name] = _name.title()
    return labels


_SITE_LABELS = _build_site_labels()
router = APIRouter(tags=["settings"])


class SettingsTabItem(BaseModel):
    """设置页单个 Tab 的元数据：键名、权限分级、排序值与中文标签。"""

    key: str
    scope: str
    order: int
    label: str


class SettingsMetadataResponse(BaseModel):
    """设置页 Tab 元数据响应。"""

    tabs: list[SettingsTabItem]


class SystemSettingsResponse(BaseModel):
    """系统配置响应：版本号 + 各配置分区。

    各分区的值来自动态配置存储（类型随配置项而定），故分区内部保留为
    ``dict[str, Any]``；分区键与 GET /api/settings 的返回结构一一对应。
    """

    version: str
    storage: dict[str, Any]
    organize: dict[str, Any]
    file: dict[str, Any]
    network: dict[str, Any]
    scan: dict[str, Any]
    query: dict[str, Any]
    tasks: dict[str, Any]
    appearance: dict[str, Any]
    ocr: dict[str, Any]


class OkResponse(BaseModel):
    """仅返回 ok 的通用成功响应。"""

    ok: bool


class SiteConfigResponse(BaseModel):
    """单个查询适配器的站点配置（含配额、冷却与健康检查状态）。"""

    name: str
    label: str
    url: str
    priority: int
    maxRequests: int
    dailyLimit: int
    coolingSeconds: int
    requestInterval: float
    remainingQuota: int
    coolingRemaining: int
    last_health_check: str | None = None
    health_status: str | None = None


class SiteConfigListResponse(BaseModel):
    """站点配置列表响应。"""

    sites: list[SiteConfigResponse]


class SiteConfigUpdateResponse(BaseModel):
    """站点配置更新成功响应：success 标志与更新后的完整站点配置。"""

    success: bool
    site: SiteConfigResponse | None = None


class StaticTokenResponse(BaseModel):
    """静态 API 令牌响应。"""

    token: str


class StaticTokenRefreshResponse(BaseModel):
    """静态令牌刷新响应：新令牌、刷新时刻、落库结果与告警警告。"""

    token: str
    refreshed_at: str
    db_synced: bool
    warnings: list[str]


class SettingFieldSchema(BaseModel):
    """配置 Schema 中的单个字段定义（键、所属 Tab、控件类型、默认值等）。"""

    key: str
    tab: str
    field_type: str
    default: Any
    placeholder: str
    options: list[dict[str, Any]]
    help_text: str
    required: bool


class SettingsSchemaResponse(BaseModel):
    """配置 Schema 响应：按 Tab 分组的字段定义。"""

    tabs: dict[str, list[SettingFieldSchema]]

# ═══════════════════════════════════════════════════════════════ 分隔
# 版本三0:定义（单一数据源）
# ═══════════════════════════════════════════════════════════════ 分隔
TAB_SCOPES: dict[str, str] = {
    "ui": "user",
    "sites": "system-read",
    "validity": "system-read",
    "system": "system-read",
    "storage": "system-admin",
    "network": "system-admin",
    "query": "system-admin",
    "scan": "system-admin",
    "tasks": "system-admin",
    "ocr": "system-admin",
    "users": "system-admin",
    "token": "system-admin",
    "notification": "system-admin",
}

TAB_LABELS: dict[str, str] = {
    "ui": "外观",
    "sites": "站点",
    "validity": "时效性",
    "system": "系统",
    "storage": "存储",
    "network": "网络",
    "query": "查询",
    "scan": "扫描",
    "tasks": "定时任务",
    "ocr": "OCR",
    "users": "用户",
    "token": "API 令牌",
    "notification": "通知",
}


@router.get("/api/settings/metadata", response_model=SettingsMetadataResponse)
@require_role("admin")
def get_settings_metadata(request: Request):
    """返回设置页 Tab 元数据：scope 分级 + order 排序。

    前端根据 scope 决定 Tab 可见性 + 写操作启用/禁用：
      - user:          所有已登录用户可见，可读写
      - system-read:   所有用户可见，仅可读
      - system-admin:  仅 admin 可见，可读写
    """
    tabs = []
    for idx, (key, scope) in enumerate(TAB_SCOPES.items()):
        tabs.append(
            {
                "key": key,
                "scope": scope,
                "order": (idx + 1) * 100,
                "label": TAB_LABELS.get(key, key),
            }
        )
    return {"tabs": tabs}


@router.get("/api/settings", response_model=SystemSettingsResponse)
@require_role("admin")
def get_settings(request: Request, mgr=Depends(get_manager_dep)):
    """读取当前系统配置，包括存储、扫描、查询、定时任务、外观（Windows 基线 + Docker 特有项）。"""
    from pilotstd import __version__

    cfg = mgr.cfg
    return {
        "version": __version__,
        "storage": {
            "root_dir": cfg.get("storage.root_dir", ""),
            "expire_folder": cfg.get("storage.expire_folder", "过期作废"),
            "downloads_dir": cfg.get("storage.downloads_dir", ""),
            "mirror_skipped_dirs": cfg.get("storage.mirror_skipped_dirs", True),
            "mirror_fallback": cfg.get("storage.mirror_fallback", True),
            "scan_paths": ["/inbox", "/standards"],
        },
        "organize": {"auto_clean_source": cfg.get("organize.auto_clean_source", False)},
        "file": {"clear_readonly": cfg.get("file.clear_readonly", True)},
        "network": {
            "proxy": cfg.get("network.proxy", ""),
            "ua_rotation": cfg.get("network.ua_rotation", True),
        },
        "scan": {
            "skip_folders": cfg.get("scan.skip_folders", []),
            "extensions": cfg.get("scan.extensions", []),
            "exclude_patterns": cfg.get("scan.exclude_patterns", []),
        },
        "query": {
            "site_order": cfg.get("query.site_order", []),
            "interval": (cfg.get("query.query_interval") or [0.5])[0],
            "query_interval": cfg.get("query.query_interval", [0.5, 1.5]),
            "use_cache": cfg.get("query.use_cache", True),
            # 读接口只回掩码：查询站点密钥（对端公告缓存 API Key）绝不回明文
            "announcement_api_key": mask_secret(resolve_secret(cfg, "query.announcement_api_key")),
        },
        "tasks": {
            "auto_scan_enabled": cfg.get("tasks.auto_scan_enabled", False),
            "auto_scan_cron": cfg.get("tasks.auto_scan_cron", "0 3 * * *"),
            "auto_announce_enabled": cfg.get("tasks.auto_announce_enabled", False),
            "auto_announce_cron": cfg.get("tasks.auto_announce_cron", "0 1 * * *"),
            "date_reminder_enabled": cfg.get("tasks.date_reminder_enabled", False),
            "date_reminder_cron": cfg.get("tasks.date_reminder_cron", "0 2 * * *"),
            "auto_health_check_enabled": cfg.get("tasks.auto_health_check_enabled", True),
            "auto_health_check_cron": cfg.get("tasks.auto_health_check_cron", "0 * * * *"),
            # 必须与 _SCHEDULED_JOBS 对齐：读侧漏键时前端只能拿组件默认值显示，
            # 保存时又把默认值回写，用户改过的值会被静默覆盖（读写成对才可控）。
            "auto_archive_retry_enabled": cfg.get("tasks.auto_archive_retry_enabled", True),
            "auto_archive_retry_cron": cfg.get("tasks.auto_archive_retry_cron", "0 4 * * *"),
        },
        "appearance": {
            "theme": cfg.get("appearance.theme", "经典白"),
            "language": cfg.get("appearance.language", "zh_CN"),
            "hyphen_style": cfg.get("appearance.hyphen_style", True),
            "icon_theme": cfg.get("appearance.icon_theme", "default"),
            "skip_welcome": cfg.get("appearance.skip_welcome", False),
            "column_visibility": cfg.get("appearance.column_visibility", [True] * 9),
            "login_bg": cfg.get("appearance.login_bg", ""),
        },
        "ocr": {
            "provider": cfg.get("ocr.provider", ""),
            "baidu_api_key": mask_secret(resolve_secret(cfg, "ocr.baidu_api_key")),
            "baidu_secret_key": mask_secret(resolve_secret(cfg, "ocr.baidu_secret_key")),
            "tencent_secret_id": mask_secret(resolve_secret(cfg, "ocr.tencent_secret_id")),
            "tencent_secret_key": mask_secret(resolve_secret(cfg, "ocr.tencent_secret_key")),
            "aliyun_access_key_id": mask_secret(resolve_secret(cfg, "ocr.aliyun_access_key_id")),
            "aliyun_access_key_secret": mask_secret(resolve_secret(cfg, "ocr.aliyun_access_key_secret")),
        },
    }


# 定时任务表：`tasks.*` 里**用户可管**的任务（`enabled` + `cron`），与
# docker/scheduler.py 的 start_scheduler() 注册表对应。漏一个就会出现"设置页改了
# 却不生效"（技术债 #20：auto_archive_retry 曾长期缺席，改配置只落盘不重排、
# 必须重启容器，且设置页里根本没有该任务）。
# 有意不在表内：auto_backup（固定周日备份、无 UI 开关）——该差异由
# tests/test_settings_scheduler_sync.py::test_scheduler_jobs_not_in_settings_are_intentional
# 直接解析 scheduler.py 锁定，防止"漏登记"与"有意排除"被混为一谈。
_SCHEDULED_JOBS: list[tuple[str, str]] = [
    ("auto_scan", "auto_scan_cron"),
    ("auto_announce", "auto_announce_cron"),
    ("date_reminder", "date_reminder_cron"),
    ("auto_health_check", "auto_health_check_cron"),
    ("auto_archive_retry", "auto_archive_retry_cron"),
]


def _sync_task_schedules(cfg: Any, tasks: dict) -> None:
    """把 `tasks.*` 配置同步到调度器：启用/改点立即生效（无需重启容器）。

    缺键时用**当前配置值**兜底（而非硬编码默认），否则前端漏发某个键会把该任务
    静默禁用或改点——收藏下载链（auto_archive_retry）默认启用且 04:00，
    被静默禁用等于链路停摆。
    """
    for job_id, cron_key in _SCHEDULED_JOBS:
        enabled_key = cron_key.replace("_cron", "_enabled")
        current_enabled = bool(cfg.get(f"tasks.{enabled_key}", job_id == "auto_health_check"))
        current_cron = cfg.get(f"tasks.{cron_key}", "0 * * * *" if job_id == "auto_health_check" else "0 0 * * *")
        enabled = tasks.get(enabled_key, current_enabled)
        cron = tasks.get(cron_key, current_cron)
        update_job(job_id, cron, enabled)


@router.put("/api/settings", response_model=OkResponse)
@require_role("admin")
def put_settings(request: Request, data: dict, mgr=Depends(get_manager_dep)):
    """保存系统配置并更新定时任务调度。"""
    cfg = mgr.cfg
    mappings = {
        "storage": "storage",
        "organize": "organize",
        "file": "file",
        "network": "network",
        "scan": "scan",
        "query": "query",
        "tasks": "tasks",
        "appearance": "appearance",
        "ocr": "ocr",
        "announcement": "announcement",
    }
    # 密钥字段：掩码/留空 = 不修改，null = 清除；明文只进内存、由 save() 加密落盘。
    # `storage.scan_paths` 只读：返回供前端展示，不允许通过回写配置。
    secret_report = apply_settings_payload(cfg, data, mappings, {"storage.scan_paths"})
    # 同步定时任务配置到调度器（任务表见 _SCHEDULED_JOBS）
    _sync_task_schedules(cfg, data.get("tasks", {}))
    cfg.save()
    # 版本三0:审计日志（密钥只记键名，绝不记值）
    try:
        from pilotstd.core.audit import write_audit

        write_audit(
            action="SETTINGS_SECRET_WRITE" if secret_report["secret_keys"] else "SETTINGS_WRITE",
            resource="PUT /api/settings",
            detail={
                "changed_categories": list(data.keys()) if isinstance(data, dict) else [],
                "changed_secret_keys": secret_report["secret_keys"],
                "from_ip": client_ip(request),
            },
        )
    except Exception as e:
        # 设置已落库；审计失败不改变响应，但必须可观测（安全审计缺失是告警信号）
        logger.error("settings audit write failed: %s", e, exc_info=True)
    return {"ok": True}


# ──站点配置管理（15）──────────────────────────────────────────


class SiteConfigUpdate(BaseModel):
    """站点限额配置更新请求体 — 窗口上限/日限额/冷却时间/请求间隔。"""

    max_requests: int = Field(ge=0, description="窗口查询限额")
    daily_limit: int = Field(ge=0, le=1000, description="日限额（上限1000）")
    cooling_seconds: int = Field(ge=0, description="冷却时间（秒）")
    request_interval: float = Field(ge=0.1, le=10.0, description="单次查询间隔（秒）")


def _build_site_config(name: str, mgr) -> dict | None:
    """聚合单个适配器的 9 字段配置。label 动态导入容错，单个适配器异常不影响整体。"""
    try:
        remaining_quota = mgr.adapter_manager._quota.get_remaining(name) if mgr.adapter_manager._quota else 0
        cooling_remaining = (
            mgr.adapter_manager._rotator.get_cooldown_remaining(name) if mgr.adapter_manager._rotator else 0
        )

        # 静态标签映射（避免 importlib 动态导入）
        label = _SITE_LABELS.get(name, name.title())

        # 从轮转器获取
        site_state = mgr.adapter_manager._rotator._sites.get(name) if mgr.adapter_manager._rotator else None
        url = site_state.active_url if site_state else ""
        priority = list(mgr.adapter_manager._rotator._sites.keys()).index(name) + 1 if site_state else 0
        max_requests = site_state.max_requests if site_state else 200
        cooling_seconds = site_state.cooldown_seconds if site_state else 600
        daily_limit = mgr.adapter_manager._quota._limits.get(name, 800) if mgr.adapter_manager._quota else 800
        request_interval = site_state.request_interval if site_state else 0.5

        return {
            "name": name,
            "label": label,
            "url": url,
            "priority": priority,
            "maxRequests": max_requests,
            "dailyLimit": daily_limit,
            "coolingSeconds": cooling_seconds,
            "requestInterval": request_interval,
            "remainingQuota": remaining_quota,
            "coolingRemaining": int(cooling_remaining),
        }
    except Exception:
        logger.warning("站点配置聚合失败: %s", name, exc_info=True)
        return None


@router.get("/api/settings/sites", response_model=SiteConfigListResponse)
@require_role("admin")
def get_sites(request: Request, mgr=Depends(get_manager_dep)):
    """返回全部查询适配器的站点配置（含健康检查状态），单站点异常不影响整体。"""
    names = mgr.adapter_manager.list_adapters()
    health_map = {r["adapter_name"]: r for r in mgr.adapter_manager.get_all_health()}
    sites = []
    for name in names:
        cfg = _build_site_config(name, mgr)
        if cfg:
            h = health_map.get(name, {})
            cfg["last_health_check"] = h.get("last_health_check")
            cfg["health_status"] = h.get("health_status")
            sites.append(cfg)
    return {"sites": sites}


@router.put("/api/settings/sites/{name}", response_model=SiteConfigUpdateResponse)
@require_role("admin")
def put_site(request: Request, name: str, data: SiteConfigUpdate, mgr=Depends(get_manager_dep)):
    """更新站点限额配置，持久化 + 内存热更新。"""
    if name not in mgr.adapter_manager.list_adapters():
        raise HTTPException(status_code=404, detail=f"适配器 {name} 不存在")

    cfg = mgr.cfg
    rotator = mgr.adapter_manager._rotator
    quota = mgr.adapter_manager._quota

    # 1.持久化（先写，失败则不更新内存）
    try:
        cfg.set(f"query.sites.{name}.window_limit", data.max_requests)
        cfg.set(f"query.sites.{name}.daily_limit", data.daily_limit)
        cfg.set(f"query.sites.{name}.cooling_seconds", data.cooling_seconds)
        cfg.set(f"query.sites.{name}.request_interval", data.request_interval)
        cfg.save(audit=True)
    except Exception as e:
        logger.exception("站点配置持久化失败: %s", name)
        raise HTTPException(status_code=500, detail=f"配置保存失败: {e}")

    # 2. 内存热更新（原子：任一失败则回滚已更新的部分）
    old_rotator = None
    old_quota = None
    try:
        if rotator and name in rotator._sites:
            old_rotator = (
                rotator._sites[name].max_requests,
                rotator._sites[name].cooldown_seconds,
                rotator._sites[name].request_interval,
            )
            rotator._sites[name].max_requests = data.max_requests
            rotator._sites[name].cooldown_seconds = data.cooling_seconds
            rotator._sites[name].request_interval = data.request_interval
        if quota and name in quota._limits:
            old_quota = quota._limits[name]
            quota._limits[name] = min(data.daily_limit, 1000)
    except Exception as e:
        # 回滚内存
        if old_rotator and rotator:
            rotator._sites[name].max_requests = old_rotator[0]
            rotator._sites[name].cooldown_seconds = old_rotator[1]
            rotator._sites[name].request_interval = old_rotator[2]
        if old_quota is not None and quota:
            quota._limits[name] = old_quota
        logger.exception("站点内存热更新失败: %s", name)
        raise HTTPException(status_code=500, detail=f"热更新失败: {e}")

    # 返回更新后的完整配置
    updated = _build_site_config(name, mgr)
    return {"success": True, "site": updated}


# ── 静态令牌管理 ──────────────────────────────────────────────────


@router.get("/api/settings/token", response_model=StaticTokenResponse)
@require_role("admin")
def get_token(request: Request):
    """返回当前静态 API 令牌值（仅管理员）。"""
    return {"token": get_static_token()}


@router.post("/api/settings/token/refresh", response_model=StaticTokenRefreshResponse)
@require_role("admin")
def refresh_token(request: Request, mgr=Depends(get_manager_dep)):
    """重新生成静态令牌（立即生效，旧令牌立即失效）。

    刷新后刷新数据库 api_keys 表的 pst_static 记录 +
    内存缓存 + 环境变量 PILOTSTD_API_TOKEN。

    顺序（第 2 批安全审计闭环）：**先落库、后告警**。静态令牌与通知渠道凭证相互
    独立，不存在"告警流向新地址"的问题；但若先告警后落库，写入失败会产生误报。
    审计与告警载荷**绝不含令牌值**——轮换告警只需让用户知道"被换了、何时、来自哪"。
    """
    new_token, db_synced = refresh_static_token()
    now_iso = datetime.now(timezone.utc).isoformat()
    from_ip = client_ip(request)
    logger.info("静态令牌已刷新")

    write_audit(
        action="STATIC_TOKEN_REFRESH",
        resource="POST /api/settings/token/refresh",
        detail={"rotated_at": now_iso, "from_ip": from_ip, "db_synced": db_synced},
    )

    warnings: list[str] = []
    if not db_synced:
        warnings.append(t("notification.api.token_db_unsynced"))
    try:
        notification_mgr = mgr.notification_mgr
        sent, failed = notify_security_event(
            notification_mgr,
            getattr(notification_mgr, "_cred_helper", None),
            get_current_user_id(request),
            "security_token_refreshed",
            {"rotated_at": now_iso, "from_ip": from_ip, "db_synced": db_synced},
        )
        if failed:
            warnings.append(t("notification.api.security_notify_failed").format(channels=", ".join(failed)))
        elif not sent:
            warnings.append(t("notification.api.security_notify_no_channel"))
    except Exception as e:  # noqa: BLE001 - 告警绝不阻断令牌刷新（刷新已不可逆）
        logger.warning("静态令牌轮换告警发送失败: %s", e)
        warnings.append(t("notification.api.security_notify_error"))

    return {"token": new_token, "refreshed_at": now_iso, "db_synced": db_synced, "warnings": warnings}


# ──配置（单一数据源）─────────────────────────────────────


@router.get("/api/settings/schema", response_model=SettingsSchemaResponse)
@require_role("admin")
def get_schema(request: Request):
    """返回配置 Schema——按 Tab 分组的完整字段定义。

    前端可据此动态渲染表单，无需手写每个 Tab 组件。
    """
    from pilotstd.core.config.settings_schema import get_schema_by_tab

    return {"tabs": get_schema_by_tab()}
