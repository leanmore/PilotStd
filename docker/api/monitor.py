# 容器//脚本—文件监控接口
import logging
from typing import Any

from fastapi import Depends, HTTPException, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, field_validator

from pilotstd.core.audit import write_audit
from pilotstd.monitor.data_reconcile import load_latest_report, run_reconcile, store_report
from pilotstd.monitor.db_health import collect_db_health, vacuum_database
from pilotstd.monitor.scheduler import get_scheduler

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["monitor"])

# 响应模型：配置读写、运行状态、当日统计与启停结果


class MonitorConfigResponse(BaseModel):
    """文件监控配置响应：启用开关、监控路径、延迟与匹配规则。"""

    enabled: bool
    watch_path: str
    delay_seconds: int
    recursive: bool
    file_patterns: list[str]
    ignore_patterns: list[str]
    auto_archive: bool
    # 08#23：启动时补扫 `/inbox` 存量（默认 `true`；PUT /api/monitor/config 可关）
    scan_existing_on_start: bool


class MonitorOkResponse(BaseModel):
    """文件监控写操作结果：仅表示是否成功。"""

    ok: bool


class MonitorStatusResponse(BaseModel):
    """文件监控运行状态响应：运行标志、路径与今日统计。"""

    running: bool
    enabled: bool
    watch_path: str
    delay_seconds: int
    last_processed: str
    processed_today: int
    success_today: int
    failed_today: int

    @field_validator("watch_path", "last_processed", mode="before")
    @classmethod
    def _string_or_empty(cls, value):
        """非字符串按空串处理，避免单个字段异常拖垮状态接口。"""
        return value if isinstance(value, str) else ""


class MonitorStatsResponse(BaseModel):
    """文件监控当日统计响应：处理、成功与失败数量。"""

    date: str
    processed: int
    success: int
    failed: int


class MonitorStateResponse(BaseModel):
    """文件监控启停结果：是否成功及当前运行状态。"""

    ok: bool
    running: bool


# 路由：配置读写、状态查询、统计查询与启停控制
@router.get("/api/monitor/config", response_model=MonitorConfigResponse)
@require_role("admin")
def get_monitor_config(request: Request, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.get_config()


@router.put("/api/monitor/config", response_model=MonitorOkResponse)
@require_role("admin")
def put_monitor_config(request: Request, body: dict, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.set_config(body)


@router.get("/api/monitor/status", response_model=MonitorStatusResponse)
@require_role("admin")
def get_status(request: Request, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.get_status()


@router.get("/api/monitor/stats", response_model=MonitorStatsResponse)
@require_role("admin")
def get_stats(request: Request, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.get_stats()


@router.post("/api/monitor/start", response_model=MonitorStateResponse)
@require_role("admin")
def start_monitor(request: Request, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.start()


@router.post("/api/monitor/stop", response_model=MonitorStateResponse)
@require_role("admin")
def stop_monitor(request: Request, mgr=Depends(get_manager_dep)):
    return mgr.monitor_service.stop()

class CatchupResponse(BaseModel):
    """手动补扫触发结果：是否启动及原因。"""

    started: bool
    reason: str = ""


@router.post("/api/admin/monitor/catchup", response_model=CatchupResponse)
@require_role("admin")
def trigger_catchup(request: Request):
    """服务端触发一次启动补扫（与实时 monitor 共用目录去重；watermark 语义见 scheduler）。"""
    result = get_scheduler().trigger_catchup()
    try:
        write_audit(
            action="MONITOR_CATCHUP_TRIGGER",
            resource="POST /api/admin/monitor/catchup",
            detail={"started": result.get("started"), "reason": result.get("reason", "")},
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败不改变触发结果，但必须留痕
        logger.warning("monitor catchup audit failed: %s", exc)
    return {"started": bool(result.get("started")), "reason": str(result.get("reason") or "")}


# ── 数据完整性周巡检 + SQLite 增长治理（admin 只读优先；写端点仅手动维护）──────
# 设计约束：对账/体检本身只读；只有「手动触发」（POST）与「手动 VACUUM」是写端点，
# 且都必须显式 `@require_role("admin")` 并写审计（G-051 / G-043 口径）。
# 周巡检的自动触发不在本文件的端点里，而在 `docker/scheduler.py` 的 `cron` 注册表。


class ReconcileGroupResponse(BaseModel):
    """单个对账组结果：检查行数、漂移数、样例与跳过原因。"""

    group: str
    relation: str = ""
    checked: int = 0
    drift: int = 0
    samples: list[str] = []
    skipped: bool = False
    reason: str = ""
    truncated: bool = False


class DataReconcileReportResponse(BaseModel):
    """最近一次数据对账报告（含数据库体检子报告）。"""

    available: bool = False
    generated_at: str = ""
    duration_ms: int = 0
    drift_total: int = 0
    severity: str = ""
    groups: list[ReconcileGroupResponse] = []
    db_health: dict[str, Any] | None = None
    fixes: list[dict[str, Any]] = []


class DbHealthResponse(BaseModel):
    """数据库体检响应：体积、阈值、各表行数 Top 与留存概览。"""

    generated_at: str = ""
    db_path: str = ""
    db_size_mb: float = 0.0
    warn_mb: float = 0.0
    critical_mb: float = 0.0
    level: str = ""
    tables: dict[str, Any] = {}
    retention: list[dict[str, Any]] = []


class VacuumRequest(BaseModel):
    """手动 VACUUM 请求：必须显式 `confirm=true`（防误触）。"""

    confirm: bool = False


class VacuumResponse(BaseModel):
    """手动 VACUUM 结果：守卫拒绝原因、前后体积与耗时。"""

    ok: bool = False
    reason: str = ""
    db_path: str = ""
    size_before_mb: float = 0.0
    size_after_mb: float = 0.0
    duration_ms: int = 0
    backup_count: int = 0
    newest_backup: str = ""


@router.get("/api/monitor/data-reconcile/report", response_model=DataReconcileReportResponse)
@require_role("admin")
def get_data_reconcile_report(request: Request, mgr=Depends(get_manager_dep)):
    """只读返回最近一次周巡检报告（不触发实时对账，避免只读端点变重活）。"""
    return load_latest_report(mgr.db)


@router.post("/api/monitor/data-reconcile/run", response_model=DataReconcileReportResponse)
@require_role("admin")
def post_data_reconcile_run(request: Request, mgr=Depends(get_manager_dep)):
    """管理员手动触发一次对账并落报告（写端点必须显式 admin，G-051）。

    每周 cron 的自动汇总通知走 `run_scheduled`；本端点只返回结果、不额外发通知，
    避免"点一次按钮 = 一条群消息"的噪声。
    """
    report = run_reconcile(db=mgr.db)
    stored = store_report(report, db=mgr.db)
    try:
        write_audit(
            action="DATA_RECONCILE_RUN",
            resource="POST /api/monitor/data-reconcile/run",
            detail={
                "drift_total": report.get("drift_total"),
                "severity": report.get("severity"),
                "stored": stored,
            },
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败不改变对账结果，但必须留痕
        logger.warning("data reconcile audit failed: %s", exc)
    return report


@router.get("/api/monitor/db-health", response_model=DbHealthResponse)
@require_role("admin")
def get_db_health(request: Request, mgr=Depends(get_manager_dep)):
    """只读数据库体检（体积 / 表行数 Top / 留存概览），超阈值时 `level` 升 `warning/error`。"""
    return collect_db_health(mgr.db)


@router.post("/api/monitor/db-health/vacuum", response_model=VacuumResponse)
@require_role("admin")
def post_db_vacuum(request: Request, body: VacuumRequest, mgr=Depends(get_manager_dep)):
    """手动 `VACUUM`（不在 cron 自动跑）：需 `confirm=true` + 备份存在 + 无长事务。"""
    if not body.confirm:
        raise HTTPException(status_code=400, detail="confirm=true required")
    result = vacuum_database(mgr.db.path)
    try:
        write_audit(
            action="DB_VACUUM",
            resource="POST /api/monitor/db-health/vacuum",
            detail={
                "ok": result.get("ok"),
                "reason": result.get("reason"),
                "size_before_mb": result.get("size_before_mb"),
                "size_after_mb": result.get("size_after_mb"),
            },
        )
    except Exception as exc:  # noqa: BLE001 - 审计失败不改变 VACUUM 结果，但必须留痕
        logger.warning("db vacuum audit failed: %s", exc)
    return result

