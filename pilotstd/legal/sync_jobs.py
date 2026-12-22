"""法规同步的配置装配与调度入口（从 sync.py 拆出守 G-010；保持原有公开入口）。"""

# 约定：
# 一、默认关闭：总开关与对应模式开关同时开启才注册网络作业。
# 二、同进程 single-flight 先拿锁再打开默认库；拿不到返回 skipped_locked。
# 三、测试可传 db/config/http/qps 等注入；不写生产库、不绕过门禁。

from __future__ import annotations

from typing import Any, cast


def _service_from_config(
    db: Any,
    cfg: Any,
    *,
    http: Any | None = None,
    qps: float | None = None,
    daily_cap: int | None = None,
    sleep: Any = None,
    max_retries: int | None = None,
    max_jobs: int | None = None,
    today_provider: Any = None,
    now_provider: Any = None,
    circuit_break_threshold: int | None = None,
) -> Any:
    """从配置构造同步服务；显式参数优先，默认值遵循 v6.4 §8。"""
    from .sync import LegalSyncService

    kwargs: dict[str, Any] = {
        "qps": float(cfg.get("legal.flk.qps", 1.0)) if qps is None else qps,
        "daily_cap": int(cfg.get("legal.flk.daily_cap", 5000)) if daily_cap is None else daily_cap,
        "page_size": int(cfg.get("legal.flk.page_size", 50)),
        "lookback_days": int(cfg.get("legal.incremental.lookback_days", 30)),
        "overlap_days": int(cfg.get("legal.incremental.overlap_days", 30)),
        "reconcile_period_days": int(cfg.get("legal.reconcile_period_days", 7)),
        "detail_rotation_days": int(cfg.get("legal.detail_rotation_days", 30)),
        "circuit_break_threshold": (
            int(cfg.get("legal.flk.circuit_break_threshold", 5))
            if circuit_break_threshold is None
            else circuit_break_threshold
        ),
        "max_jobs": max_jobs,
    }
    if http is not None:
        kwargs["http"] = http
    if sleep is not None:
        kwargs["sleep"] = sleep
    if max_retries is not None:
        kwargs["max_retries"] = max_retries
    if today_provider is not None:
        kwargs["today_provider"] = today_provider
    if now_provider is not None:
        kwargs["now_provider"] = now_provider
    return LegalSyncService(db, **kwargs)


def _run_scheduled_job(
    config_key: str, runner: str, *, db: Any = None, config: Any = None, **kwargs: Any
) -> dict[str, Any] | None:
    """调度包装：检查 enabled、进程单飞锁、打开临时/默认 db；runner 为服务方法名。"""
    from pilotstd.core.task_single_flight import acquire, release

    from .sync import LEGAL_SYNC_LOCK

    cfg = config
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    # 总开关与对应模式开关都启用才运行，默认关闭以免部署后自动发起网络请求。
    if not bool(cfg.get("legal.collector.enabled", True)) or not bool(cfg.get(config_key, False)):
        return None
    # 同进程内已有同步任务运行时明确跳过，避免网络请求与数据库写入重叠。
    if not acquire(LEGAL_SYNC_LOCK):
        return {"status": "skipped_locked"}
    close_db = False
    try:
        if db is None:
            from pilotstd.core.config import get_db_path
            from pilotstd.core.db import Database

            db = Database(get_db_path())
            close_db = True
        service = _service_from_config(db, cfg, **kwargs)
        return cast("dict[str, Any] | None", getattr(service, runner)())
    finally:
        if close_db:
            db.close()
        release(LEGAL_SYNC_LOCK)


def run_scheduled_incremental_job(db: Any = None, config: Any = None, **kwargs: Any) -> dict[str, Any] | None:
    """APScheduler 入口：legal.incremental.enabled 时执行增量（paused run 优先续跑）。"""
    return _run_scheduled_job("legal.incremental.enabled", "run_scheduled_incremental", db=db, config=config, **kwargs)


def run_scheduled_reconcile_job(db: Any = None, config: Any = None, **kwargs: Any) -> dict[str, Any] | None:
    """APScheduler 入口：legal.reconcile.enabled 时执行只补缺失 bbbs 的对账。"""
    return _run_scheduled_job("legal.reconcile.enabled", "run_scheduled_reconcile", db=db, config=config, **kwargs)
