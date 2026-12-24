"""法规调度注册（flk 与部委）：默认关闭，按配置启用才挂 cron。"""

# 约定：
# 一、flk 与部委各自独立开关/cron；默认全部关闭，部署不自动发起法规网络请求。
# 二、部委总开关 legal.ministry.enabled 与模式开关同时开启才注册；不改既有任务时间。

from __future__ import annotations

from typing import Any, Callable


def register_legal_job_funcs(register_job_func: Callable[[str, Any], None]) -> None:
    """注册法规调度函数（flk P1 + 部委 P2）；是否启用由 scheduler 读配置决定。"""
    from pilotstd.legal.source_jobs import (
        run_scheduled_ministry_incremental_job,
        run_scheduled_ministry_reconcile_job,
        run_scheduled_ministry_validity_refresh_job,
    )
    from pilotstd.legal.sync import run_scheduled_incremental_job, run_scheduled_reconcile_job

    register_job_func("legal_flk_incremental", run_scheduled_incremental_job)
    register_job_func("legal_flk_reconcile", run_scheduled_reconcile_job)
    register_job_func("legal_ministry_incremental", run_scheduled_ministry_incremental_job)
    register_job_func("legal_ministry_reconcile", run_scheduled_ministry_reconcile_job)
    register_job_func("legal_ministry_validity_refresh", run_scheduled_ministry_validity_refresh_job)


def schedule_legal_jobs(cfg: Any, add_cron_job: Callable) -> None:
    """按配置注册 flk 与部委的增量/对账 cron 任务。"""
    specs = (
        ("legal_flk_incremental", "incremental", "0 2 * * *"),
        ("legal_flk_reconcile", "reconcile", "0 3 * * 0"),
    )
    for job_id, name, default_cron in specs:
        # 仅当对应开关启用才注册；默认关闭以免部署时意外发起法规网络请求。
        if bool(cfg.get(f"legal.{name}.enabled", False)):
            add_cron_job(job_id, cfg.get(f"legal.{name}.cron", default_cron))
    # 部委总开关与模式开关同时开启才注册；单个来源由 source_jobs 内 registry 控制。
    if bool(cfg.get("legal.ministry.enabled", False)):
        # 仅增量模式开关启用才注册增量任务，避免默认部署就发起来源请求。
        if bool(cfg.get("legal.ministry.incremental.enabled", False)):
            add_cron_job("legal_ministry_incremental", cfg.get("legal.ministry.incremental.cron", "0 3 * * *"))
        # 仅对账模式开关启用才注册对账任务，防止默认开启后台抓取。
        if bool(cfg.get("legal.ministry.reconcile.enabled", False)):
            add_cron_job("legal_ministry_reconcile", cfg.get("legal.ministry.reconcile.cron", "0 4 * * 0"))
        # 仅有效性目录定期重跑开关启用才挂 cron，避免默认部署访问官方法规库。
        if bool(cfg.get("legal.ministry.validity_refresh.enabled", False)):
            add_cron_job(
                "legal_ministry_validity_refresh",
                cfg.get("legal.ministry.validity_refresh.cron", "0 5 * * 1"),
            )
