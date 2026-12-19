# 容器//脚本—时效性检查配置与历史接口
# ///配置→读取时效性检查配置
# ///配置→更新时效性检查配置
# ///→立即执行一次检查
# ///→获取执行历史
# ///队列→将指定文件加入时效性检查队列
import logging
from typing import cast

from fastapi import Depends, Query, Request
from fastapi.responses import JSONResponse
from fastapi.routing import APIRouter
from pydantic import BaseModel, Field, validator

from ..auth import require_role
from ..manager import get_manager_dep

logger = logging.getLogger(__name__)
router = APIRouter(tags=["validity"])

_DEFAULT_CONFIG = {
    "batch_size": 50,
    "batch_interval": 5,
    "check_ratio": 25,
    "total_weeks": 4,
    "frequency_weeks": 1,
    "first_weekday": 1,
    "execute_time": "03:00",
}


# ✅#43:校验模型
class ValidityConfigUpdate(BaseModel):
    """时效性检查配置更新请求体，含前后端双重校验"""

    first_weekday: int = Field(..., ge=1, le=7, description="首次执行周几（1=周一, 7=周日）")
    execute_time: str = Field(..., pattern=r"^\d{2}:\d{2}$", description="执行时间（HH:MM）")
    total_weeks: int = Field(..., ge=4, description="总周期（周），≥4")
    frequency_weeks: int = Field(..., ge=1, description="执行频率（周），≥1")

    @validator("frequency_weeks")
    def frequency_weeks_le_total(cls, v, values):
        """校验执行频率不超过总周期"""
        total = values.get("total_weeks")
        if total and v > total:
            raise ValueError("执行频率不能超过总周期")
        return v


class ValidityConfigResponse(BaseModel):
    """时效性检查配置响应：周期、频率、执行时间与运行期状态。"""

    batch_size: int
    batch_interval: int
    check_ratio: int
    total_weeks: int
    frequency_weeks: int
    first_weekday: int
    execute_time: str
    first_execution: str | None
    next_run: str | None
    checked_count: int
    round_completed: bool
    frequency: str
    update_interval: int


class ValidityConfigUpdateResponse(BaseModel):
    """时效性检查配置更新结果：是否成功与提示信息。"""

    ok: bool
    message: str


class ValidityRunResponse(BaseModel):
    """立即执行时效性检查的结果：检查数量与变化数量。"""

    ok: bool
    checked: int
    changed: int


class ValidityHistoryItem(BaseModel):
    """单日时效性检查历史：日期、检查数、变化数与状态。"""

    check_date: str
    checked_count: int
    changed_count: int | None
    status: str


class ValidityHistoryResponse(BaseModel):
    """时效性检查历史分页响应：总数、页码、每页条数与记录。"""

    total: int
    page: int
    page_size: int
    items: list[ValidityHistoryItem]


class ValidityEnqueueResponse(BaseModel):
    """时效性检查入队结果：是否成功、已入队数量、提交总数与失败原因。"""

    ok: bool
    enqueued: int
    total: int
    error: str = ""


class ValidityNameBackfillRunResponse(BaseModel):
    """手动触发名称回填的结果：是否已在后台启动与跳过原因（进行中不带排队）。"""

    started: bool
    reason: str


@router.get("/api/validity/config", response_model=ValidityConfigResponse)
def get_validity_config(mgr=Depends(get_manager_dep)):
    """读取时效性检查配置，未设置时返回默认值。

    运行期键（next_run/checked_count/round_completed）由调度器与检查器写入磁盘，
    而 mgr.cfg 是进程启动时的内存快照且运行期从不 reload，读它会返回启动时的旧值
    （实测 API 返回 2026-09-02，而 09-09 的运行日志已写入 2026-09-16），
    故此端点新建实例读盘；next_run 再以调度器实时值优先，
    避免"改配置后 reschedule 生效但磁盘值要等下次运行才刷新"的滞后。
    """
    from pilotstd.core.config import ConfigManager

    cfg = ConfigManager()
    return {
        "batch_size": cfg.get("validity.batch_size") or _DEFAULT_CONFIG["batch_size"],
        "batch_interval": cfg.get("validity.batch_interval") or _DEFAULT_CONFIG["batch_interval"],
        "check_ratio": cfg.get("validity.check_ratio") or _DEFAULT_CONFIG["check_ratio"],
        "total_weeks": cfg.get("validity.total_weeks") or _DEFAULT_CONFIG["total_weeks"],
        # ✅ #43: 新增字段
        "frequency_weeks": cfg.get("validity.frequency_weeks") or _DEFAULT_CONFIG["frequency_weeks"],
        "first_weekday": cfg.get("validity.first_weekday") or _DEFAULT_CONFIG["first_weekday"],
        "execute_time": cfg.get("validity.execute_time") or _DEFAULT_CONFIG["execute_time"],
        "first_execution": cfg.get("validity.first_execution"),
        "next_run": _live_validity_next_run() or cfg.get("validity.next_run"),
        "checked_count": cfg.get("validity.checked_count", 0),
        "round_completed": cfg.get("validity.round_completed", False),
        # 已废弃字段（兼容旧前端）
        "frequency": cfg.get("validity.frequency") or "weekly",
        "update_interval": (cfg.get("validity.total_weeks") or _DEFAULT_CONFIG["total_weeks"]) * 7,
    }


def _live_validity_next_run() -> str | None:
    """从调度器实时取时效性检查下次执行时间；未注册/不可用时返回 None。"""
    try:
        from docker.scheduler import get_validity_next_run

        return cast(str | None, get_validity_next_run())
    except Exception as e:
        logger.warning("读取时效性检查下次执行时间失败: %s", e)
        return None


@router.put("/api/validity/config", response_model=ValidityConfigUpdateResponse)
@require_role("admin")
def update_validity_config(request: Request, body: dict, mgr=Depends(get_manager_dep)):
    """更新时效性检查配置。

    保存后立即调用调度更新函数更新定时触发器。
    调度器实例与调度服务为同一全局单例。
    """
    errors: list[str] = []

    first_weekday = body.get("first_weekday")
    if first_weekday is not None:
        if not isinstance(first_weekday, int) or first_weekday < 1 or first_weekday > 7:
            errors.append("first_weekday 必须为 1-7 之间的整数")

    execute_time = body.get("execute_time")
    if execute_time is not None:
        import re

        if not isinstance(execute_time, str) or not re.match(r"^\d{2}:\d{2}$", execute_time):
            errors.append("execute_time 格式必须为 HH:MM")

    total_weeks = body.get("total_weeks")
    # 兼容旧前端：如果发的是_（天数），转换为_（周数）
    if total_weeks is None:
        raw_interval = body.get("update_interval")
        if raw_interval is not None and isinstance(raw_interval, (int, float)):
            total_weeks = max(1, int(raw_interval) // 7)
    # total_weeks 是覆盖全部标准的总周期，只接受 4–52 的整数（旧 update_interval 天数会换算成周）：周期太短会频繁复查，
    # 超过 52 周则同一标准可能一年以上才核对一次时效，越界直接拒绝保存。
    # 范围取值依据待作者确认。
    if total_weeks is not None and (not isinstance(total_weeks, int) or total_weeks < 4 or total_weeks > 52):
        errors.append("total_weeks 必须为 4-52 之间的整数")

    frequency_weeks = body.get("frequency_weeks")
    if frequency_weeks is not None:
        if not isinstance(frequency_weeks, int) or frequency_weeks < 1:
            errors.append("frequency_weeks 必须为 ≥1 的整数")
        elif total_weeks and frequency_weeks > total_weeks:
            errors.append("frequency_weeks 不能超过 total_weeks")

    # ✅#43:_校验（前后端双重拒绝）
    if total_weeks and frequency_weeks:
        exec_count = total_weeks / frequency_weeks
        # 要求 total_weeks / frequency_weeks 的有效周期内至少执行 4 次：次数太少会让标准在生效/失效后长期没被重新核验；
        # 不足时校验失败拒绝保存。
        # 4 次的取值依据待作者确认。
        if exec_count < 4:
            errors.append(f"执行次数为 {exec_count:.1f} 次，需 >= 4 次，请调整总周期或执行频率")

    first_execution = body.get("first_execution")
    if first_execution is not None:
        try:
            from datetime import datetime

            datetime.fromisoformat(str(first_execution))
        except (ValueError, TypeError):
            errors.append("first_execution 格式必须为 ISO datetime（如 2026-07-01T03:00:00）")

    batch_size = body.get("batch_size")
    if batch_size is not None and (not isinstance(batch_size, int) or batch_size < 1):
        errors.append("batch_size 必须为 >=1 的整数")

    batch_interval = body.get("batch_interval")
    if batch_interval is not None and (not isinstance(batch_interval, int) or batch_interval < 1):
        errors.append("batch_interval 必须为 >=1 的整数")

    check_ratio = body.get("check_ratio")
    if check_ratio is not None and (not isinstance(check_ratio, int) or check_ratio < 1 or check_ratio > 100):
        errors.append("check_ratio 必须为 1-100 之间的整数")

    if errors:
        return JSONResponse({"error": "参数校验失败", "details": errors}, status_code=400)

    field_map = {
        "first_execution": "validity.first_execution",
        "total_weeks": "validity.total_weeks",
        "frequency_weeks": "validity.frequency_weeks",
        "first_weekday": "validity.first_weekday",
        "execute_time": "validity.execute_time",
        "batch_size": "validity.batch_size",
        "batch_interval": "validity.batch_interval",
        "check_ratio": "validity.check_ratio",
    }
    try:
        for json_key, cfg_key in field_map.items():
            val = body.get(json_key)
            if val is not None:
                mgr.cfg.set(cfg_key, val)
        mgr.cfg.save()
        logger.info("时效性检查配置已保存")
    except Exception as e:
        logger.exception("时效性检查配置写入失败")
        return JSONResponse({"error": f"配置写入失败: {e}"}, status_code=500)

    # ✅#43:配置保存后立即更新调度器
    # 注意：必须在配置.()之后、网络响应返回之前调用
    try:
        from docker.scheduler import reschedule_validity_job

        reschedule_validity_job()
        logger.info("时效性检查调度已更新")
    except Exception:
        logger.exception("调度器更新失败，配置已保存但调度未生效")
        # 调度失败不阻断配置保存，仅记录日志

    return {"ok": True, "message": "配置已更新"}


@router.post("/api/validity/run", response_model=ValidityRunResponse)
@require_role("admin")
def run_validity_check(request: Request, mgr=Depends(get_manager_dep)):
    """立即触发时效性检查——调用底层 run_validity_check()。"""
    from pilotstd.core.validity_checker import run_validity_check as do_check

    result = do_check(
        notification_mgr=mgr.notification_mgr,
        db=mgr.db,
        adapter_mgr=mgr.adapter_manager,
        update_counters=True,
        query_engine=mgr.query_engine,
    )
    if result["ok"]:
        try:
            from pilotstd.core.cache_manager import CacheManager, DataSource

            CacheManager(mgr.db).invalidate_by_source(DataSource.VALIDITY)
        # 时效检查结果已落库并成功返回 ok，清 VALIDITY 缓存失败只告警，不把已完成检查改报失败。
        # CacheManager 无 TTL；invalidate_by_source 先提升 validity 版本，再把旧 standard_validity 行标 stale。
        # 当前读接口直接 SQL 查该表，不读 stale/版本标记；此次失败实际只影响标记未更新，其它消费方待确认。
        except Exception as e:
            logger.warning("缓存失效失败: %s", e)
        return {"ok": True, "checked": result["checked"], "changed": result["changed"]}
    else:
        return JSONResponse({"error": result.get("error", "执行失败")}, status_code=500)


@router.get("/api/validity/history", response_model=ValidityHistoryResponse)
def get_validity_history(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    mgr=Depends(get_manager_dep),
):
    """获取检查执行历史（按日期聚合 standard_validity 的 last_checked_at）。"""
    return mgr.validity_service.get_history(page, page_size)


@router.post("/api/validity/enqueue", response_model=ValidityEnqueueResponse)
@require_role("admin")
def enqueue_validity_check(request: Request, body: dict, mgr=Depends(get_manager_dep)):
    """将指定文件路径加入时效性检查队列。"""
    file_paths: list[str] = body.get("file_paths", []) if isinstance(body.get("file_paths"), list) else []
    if not file_paths:
        return JSONResponse({"error": "file_paths 不能为空"}, status_code=400)
    try:
        result = mgr.validity_service.enqueue_files(file_paths)
        return result
    except Exception as e:
        logger.exception("时效性检查入队失败")
        return JSONResponse({"error": f"入队失败: {e}"}, status_code=500)


@router.post("/api/validity/name-backfill/run", response_model=ValidityNameBackfillRunResponse)
@require_role("admin")
def run_name_backfill_now(request: Request):
    """立即触发一轮名称回填（后台单飞）——运维不必等默认 6 小时的下一个调度轮。

    与定时任务 `validity_name_backfill` 同一执行口径（`docker.scheduler._backfill_validity_names`），
    结果写任务历史（`trigger=manual`），不阻塞 HTTP 响应；已有一轮在跑时返回
    `{"started": false, "reason": "already_running"}`，不并发、不排队。
    """
    from docker.name_backfill_trigger import trigger_name_backfill_now

    return trigger_name_backfill_now()
