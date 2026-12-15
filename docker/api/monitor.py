# 容器//脚本—文件监控接口
import logging
from typing import Any

from fastapi import Depends, HTTPException, Query, Request
from fastapi.routing import APIRouter
from pydantic import BaseModel, field_validator

from pilotstd.core.audit import write_audit
from pilotstd.core.task_reason import reason_message_key, redact_error
from pilotstd.monitor.data_reconcile import load_latest_report, run_reconcile, store_report
from pilotstd.monitor.db_health import collect_db_health, vacuum_database
from pilotstd.monitor.scheduler import get_scheduler

from ..auth import require_role
from ..manager import get_manager_dep
from ._monitor_pipeline import router as pipeline_router

logger = logging.getLogger(__name__)
router = APIRouter(tags=["monitor"])
# 链路（管道运行）只读视图单独成文件（G-010 规模控制），共用本模块的 router 前缀与鉴权口径
router.include_router(pipeline_router)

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
    guard_checks: list[dict[str, Any]] = []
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


@router.get("/api/monitor/data-reconcile/preview", response_model=DataReconcileReportResponse)
@require_role("admin")
def get_data_reconcile_preview(request: Request, mgr=Depends(get_manager_dep)):
    """只读即时对账：不落报告、不写审计、不执行 fix_safe（C 批生产验收用）。"""
    return run_reconcile(db=mgr.db, fix_safe=False)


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

# ── 后台任务执行可观测性（只读）──────────────────────────────
# 响应模型：执行记录单条 / 历史分页 / 单任务健康摘要 / 全量健康报告
# 原始状态（`status`）保留历史值 `error`，`result` 是给前端归一后的展示值


class TaskRunCounts(BaseModel):
    """单次执行的处理计数（批次4新增；历史行全为 None 表示不可统计）。"""

    processed: int | None = None
    succeeded: int | None = None
    failed: int | None = None
    skipped: int | None = None


class TaskRunItem(BaseModel):
    """单条后台任务执行记录（原始状态 + 归一结果 + 批次4维度）。"""

    id: int
    task_id: str
    trigger: str
    started_at: str | None = None
    finished_at: str
    duration_ms: int | None = None
    status: str
    result: str
    error_summary: str | None = None
    reason_code: str | None = None
    reason_key: str | None = None
    summary: str | None = None
    counts: TaskRunCounts | None = None


class TaskRunsResponse(BaseModel):
    """任务执行历史分页响应（limit/offset 契约）。"""

    total: int
    limit: int
    offset: int
    items: list[TaskRunItem]


# 健康摘要字段口径：`reasons` 是结构化原因（前端按 message_key 翻译），
# `reason_codes` 保留旧前端可用的纯码列表（向后兼容）
class TaskHealthReason(BaseModel):
    """结构化停滞/异常原因：稳定码 + 三语 message_key + 可读 detail。"""

    code: str
    message_key: str
    detail: str = ""


class TaskHealthItem(BaseModel):
    """单任务健康摘要：最近状态、成功率、连续失败与停滞标记。"""

    task_id: str
    registered: bool
    expected_interval_seconds: int | None = None
    next_run_at: str | None = None
    last_run_at: str | None = None
    last_status: str | None = None
    last_error: str | None = None
    last_success_at: str | None = None
    last_failure_at: str | None = None
    last_failure_reason_code: str | None = None
    last_failure_reason_key: str | None = None
    last_failure_reason_detail: str | None = None
    total_runs: int
    success_count: int
    partial_count: int = 0
    failure_count: int
    skipped_count: int
    success_rate: float | None = None
    consecutive_failures: int
    avg_duration_ms: int | None = None
    overdue: bool
    stalled: bool
    reasons: list[TaskHealthReason]
    reason_codes: list[str] = []


class TaskHealthResponse(BaseModel):
    """全部任务健康度响应（只读报告，不含任何写操作）。"""

    generated_at: str
    overdue_factor: float
    failure_threshold: int
    window_days: int
    tasks: list[TaskHealthItem]


def _scheduler_snapshot() -> dict[str, dict]:
    """读取 APScheduler 已注册任务：预期周期 + 下次执行时间。

    调度器未启动（多进程时只有一个持有锁）时返回空表，健康度端点据此把任务标为
    `registered=false`，既不误报停滞、也不隐藏历史记录；不启动、不修改任何任务。
    """
    try:
        from docker.scheduler import scheduler

        jobs = scheduler.get_jobs()
    except Exception as exc:  # noqa: BLE001 - 调度器快照不可用不应让只读报告 500
        logger.warning("scheduler snapshot unavailable: %s", exc)
        return {}

    from pilotstd.monitor.task_health import expected_interval_from_trigger

    # 逐个任务推导真实周期（触发器采样），推导失败则由健康度模块回退默认表
    snapshot: dict[str, dict] = {}
    for job in jobs:
        next_run = getattr(job, "next_run_time", None)
        snapshot[job.id] = {
            "next_run_at": next_run.isoformat() if next_run else None,
            "expected_interval_seconds": expected_interval_from_trigger(job.trigger),
        }
    return snapshot


# 只读端点：沿用监控路由既有的管理员鉴权；不写审计、不触发任务
@router.get("/api/monitor/task-runs", response_model=TaskRunsResponse)
@require_role("admin")
def get_monitor_task_runs(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    task_id: str = Query(default="", max_length=64),
):
    """只读查询后台任务执行历史（可按 task_id 过滤，limit/offset 分页）。"""
    from pilotstd.core.task_history import get_task_runs as _get_task_runs
    from pilotstd.monitor.task_runs import to_task_run_item

    data = _get_task_runs(task_name=task_id.strip() or None, limit=limit, offset=offset)
    return {
        "total": data["total"],
        "limit": data["limit"],
        "offset": data["offset"],
        "items": [to_task_run_item(dict(row)) for row in data["items"]],
    }


@router.get("/api/monitor/task-health", response_model=TaskHealthResponse)
@require_role("admin")
def get_monitor_task_health(request: Request):
    """只读任务健康度报告：最近状态/成功率/连续失败/停滞标记与结构化原因。"""
    from pilotstd.core.task_history import get_recent_runs
    from pilotstd.monitor.task_health import analyze_task_health

    snapshot = _scheduler_snapshot()
    intervals = {task_id: info["expected_interval_seconds"] for task_id, info in snapshot.items()}
    report = analyze_task_health(
        get_recent_runs(),
        intervals=intervals,
        active_task_ids=set(snapshot),
    )
    for task in report["tasks"]:
        task["next_run_at"] = (snapshot.get(task["task_id"]) or {}).get("next_run_at")
        # T-03：reasons 结构化（{code, message_key, detail}），并保留纯码列表兼容旧前端；
        # last_error 与 detail 一律脱敏（落库存真、展示脱敏）
        details = task.pop("reason_details", [])
        task["reason_codes"] = [item["code"] for item in details]
        task["reasons"] = details
        if task.get("last_error"):
            task["last_error"] = redact_error(task["last_error"])
        if task.get("last_failure_reason_code") and not task.get("last_failure_reason_key"):
            task["last_failure_reason_key"] = reason_message_key(task["last_failure_reason_code"])
    return report
