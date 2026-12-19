"""抗造防线巡检的调度注册（从 `scheduler.py` 拆出，守 G-010 单文件上限）。

`start_scheduler()` 末尾惰性导入本模块并调用 `schedule_defense_probe(cfg)`。
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

DEFENSE_JOB_ID = "defense_probe"


def schedule_defense_probe(cfg, add_cron_job, job_funcs) -> bool:
    """注册每日巡检任务（默认 08:00；配置可关/可改）。

    - `monitor.defense_probe.enabled=False` ⇒ 不注册；
    - cron 非法 ⇒ 回退默认并留痕（一条坏配置不能让整个调度器启动失败）；
    - 执行函数未注册 ⇒ 告警留痕。
    """
    # 抗造防线巡检默认开启，只有显式配置 monitor.defense_probe.enabled=false 才不注册；部署后默认每日 08:00 跑只读 HTTP
    # 巡检，正常静默、异常或状态跃迁才告警。
    # 关闭它只停这一路巡检，不影响其他定时任务；默认开启的取舍依据待作者确认。
    if not bool(cfg.get("monitor.defense_probe.enabled", True)):
        logger.info("抗造防线巡检已关闭（monitor.defense_probe.enabled=false）")  # i18n-allow: 内部调度日志
        return False
    if DEFENSE_JOB_ID not in job_funcs:
        logger.warning("抗造防线任务函数未注册，跳过 cron 注册")  # i18n-allow: 内部调度日志
        return False
    cron_expr = str(cfg.get("monitor.defense_probe.cron", "0 8 * * *") or "0 8 * * *")
    try:
        add_cron_job(DEFENSE_JOB_ID, cron_expr)
    except (TypeError, ValueError) as exc:
        logger.warning("抗造防线 cron 表达式非法，回退 0 8 * * *: %s (%s)", cron_expr, exc)  # i18n-allow: 内部调度日志
        add_cron_job(DEFENSE_JOB_ID, "0 8 * * *")
    return True
