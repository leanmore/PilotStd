# 容器/调度器脚本—定时任务调度器（含自动备份+优雅关闭+数据库互斥锁）
import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any, Optional, cast

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from pilotstd.core.audit import write_audit
from pilotstd.core.config import ConfigManager, get_db_path
from pilotstd.core.db import Database
from pilotstd.core.task_status import (
    capture_task_error,
    mark_task_failed,
    mark_task_skipped,
    observe_task_error,
)
from pilotstd.core.time_utils import iso_now, now, parse_iso
from pilotstd.platform.process_liveness import pid_is_alive as _pid_alive

logger = logging.getLogger(__name__)
scheduler = BackgroundScheduler()

# ✅#43:提取为模块级常量
_VALIDITY_JOB_ID = "validity_check"

# 调度器互斥锁：多工作者部署时，只有一个能抢到锁并启动调度器
# 心跳线程每 30 秒刷新一次 scheduler_lock.heartbeat_at；失联接管阈值 _STALE_TIMEOUT=90 约等于 3 个周期，
# 给心跳偶发写失败留出重试余量。
# 间隔太大崩溃后接管慢，太小则一次 DB 卡顿就可能让另一 worker 误判并抢锁，导致定时任务重复执行；取值依据待作者确认。
_HEARTBEAT_INTERVAL = 30  # 心跳间隔（秒）
# 90 秒只在旧 worker 的 PID 仍判活时才用来判“假死”：超过约 3 个心跳周期未更新才允许接管，避免一次心跳写失败就把健康
# worker 的锁抢走。
# 代价是 PID 仍存活但卡死的旧 worker 要被接管，至少要等心跳超过 90 秒且另有 worker 启动抢锁；取值依据待作者确认。
_STALE_TIMEOUT = 90  # 心跳超时（秒），超过则认为前 worker 已死
_heartbeat_stop = threading.Event()

# 已注册的任务执行函数表：_->
_job_funcs: dict[str, Callable] = {}

# 进程级数据库连接缓存，避免四个函数各自
_scheduler_db: Optional[Database] = None


def _get_db() -> Database:
    """返回 scheduler 复用的 Database 实例（惰性创建）。"""
    global _scheduler_db
    if _scheduler_db is None:
        _scheduler_db = Database(get_db_path())
    return _scheduler_db


# 不接入统一异常捕获的任务（已有独立异常处理链路）
_EXCLUDED_FROM_CAPTURE = {"validity_check", "auto_backup"}


def register_job_func(job_id: str, func: Callable):
    """注册定时任务执行函数。app.py 启动时调用，将业务函数与 job_id 绑定。
    所有任务统一记录执行历史：普通任务走 capture_task_error（含异常上报）；
    validity_check / auto_backup 保留独立异常处理链路，改用 observe_task_error
    （只落库、不重复通知、异常原样抛出），不再有任务游离在观测之外。
    公告类任务额外包装为独立线程执行，不占用调度器线程池。"""
    # 排除列表中的任务已有自己的通知/异常链路，只观测不接管
    func = (observe_task_error(job_id) if job_id in _EXCLUDED_FROM_CAPTURE else capture_task_error(job_id))(func)
    if "announce" in job_id:

        def _wrapped():
            t = threading.Thread(target=func, daemon=True, name=f"sched-{job_id}")
            t.start()

        _job_funcs[job_id] = _wrapped
    else:
        _job_funcs[job_id] = func


def _add_interval_job(job_id: str, interval_seconds: int):
    """向调度器添加 interval 定时任务（唤醒模式）。"""
    from apscheduler.triggers.interval import IntervalTrigger

    func = _job_funcs.get(job_id)
    if func:
        scheduler.add_job(func, IntervalTrigger(seconds=interval_seconds), id=job_id, replace_existing=True)


def _add_cron_job(job_id: str, cron_expr: str):
    """向调度器添加一个 cron 定时任务。若已存在则替换。"""
    func = _job_funcs.get(job_id)
    if func:
        scheduler.add_job(func, CronTrigger.from_crontab(cron_expr), id=job_id, replace_existing=True)


def _backup_database(notification_mgr=None):
    """每周自动备份数据库，保留最近 `backup_paths.BACKUP_KEEP`（5）个**定时**备份（迁移快照不受影响；
    第 6 个出现时删 mtime 最旧）。见 `backup_paths.prune_old_backups`：原保留逻辑会删掉刚创建的备份。
    """
    from pilotstd.manager.backup_paths import get_backup_dir, prune_old_backups

    db = _get_db()
    backup_dir = get_backup_dir(db.path)
    os.makedirs(backup_dir, exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    backup_path = os.path.join(backup_dir, f"pilotstd_{timestamp}.bak")
    result = db.backup(backup_path)
    if result:
        # 顺序要点（生产实测三条日志：九月十四日、二十一日、二十八日各一条）：
        # 原实现先做保留清理、后取备份文件大小；而清理逻辑有缺陷时会误删刚创建的那个文件，
        # 于是取大小抛"文件不存在"，又被下面的兜底吞掉，通知因此**从未发出**。
        # 故改为：先在文件必然存在时取大小，再做清理，使通知不受清理结果影响。
        try:
            size_mb = os.path.getsize(backup_path) / (1024 * 1024)
        except OSError:
            size_mb = 0.0
        prune_old_backups(backup_dir, audit_db=db)
        if notification_mgr:
            try:
                notification_mgr.send_event(
                    "auto_backup",
                    {
                        "success": True,
                        "backup_path": backup_path,
                        "size_mb": size_mb,
                    },
                )
            except Exception as e:
                logger.warning("自动备份成功通知发送失败: %s", e)
    else:
        # 备份返回 False 属业务失败（不抛异常）：置标记让观测装饰器落库 `error`
        mark_task_failed("backup returned false")
        if notification_mgr:
            try:
                notification_mgr.send_event(
                    "auto_backup",
                    {
                        "success": False,
                        "error": "数据库备份返回 False",
                    },
                )
            except Exception as e:
                logger.warning("自动备份失败通知发送失败: %s", e)


# 注册自动备份任务（每周日凌晨 3 点执行）
register_job_func("auto_backup", _backup_database)


def _run_backup_drill(notification_mgr=None):
    """备份可恢复性演练：从最近备份恢复到临时目录校验（只读生产库与备份）。"""
    from pilotstd.manager.backup_drill import run_backup_drill

    return run_backup_drill(_get_db().path, notification_mgr=notification_mgr)


register_job_func("backup_drill", _run_backup_drill)


from .notification_cleanup import cleanup_notification_logs as _cleanup_notification_logs  # noqa: E402

register_job_func("notification_cleanup", _cleanup_notification_logs)

# 阶段4:日期提醒
from pilotstd.tasks.date_reminder import run_date_reminder  # noqa: E402


def _date_reminder_wrapper(notification_mgr=None):
    """日期提醒定时任务包装器：从 notification_mgr 获取通知管理器后调用核心提醒逻辑。

    若未传入 notification_mgr，则通过 get_manager() 惰性获取。
    异常被捕获并记录日志，不中断调度器循环。
    """
    if notification_mgr is None:
        from .manager import get_manager

        notification_mgr = get_manager().notification_mgr
    try:
        run_date_reminder(notification_mgr=notification_mgr)
    except Exception:
        logger.exception("日期提醒任务异常")
        raise


register_job_func("date_reminder", _date_reminder_wrapper)


def _cleanup_retention(dry_run: bool = False) -> dict[str, Any]:
    """按保留期清理 `audit_logs` / `pipeline_runs`（D6-3，2026-11-04）。

    这两张表此前无任何清理机制（notification_log 有 30 天策略）：审计日志随每次
    拒绝/写操作增长、管道记录随每次五步流水线增长，长期会把库撑大。
    保留期可配置：`audit.retention_days`（默认 180）/ `pipeline.retention_days`（默认 90）。

    0.274.17 顺序契约：**先写本轮审计（timestamp=now）再删 `< cutoff`**。因此审计行
    必然晚于 cutoff、在自身清理中存活；审计写失败则整组跳过（不删任何一张表）。
    返回 dry-run/apply 统一结果（would_delete/time_range/deleted/audit_id）。
    """
    from pilotstd.core.retention import cleanup_audit_pipeline
    from pilotstd.core.retention_groups import run_retention_groups

    db = _get_db()
    cfg = ConfigManager()
    base = cleanup_audit_pipeline(db, cfg, dry_run=dry_run, audit_writer=write_audit)
    # 测试替身 cfg.get(..., "") 返回空串时只跑原有审计/管道组；生产库根来自配置/env
    candidate = os.environ.get("STANDARD_ROOT", "") or cfg.get("storage.root_dir", "")
    if not isinstance(candidate, str) or not candidate:
        return base
    from pilotstd.core.config import get_data_dir

    extra = run_retention_groups(
        db,
        cfg,
        library_root=os.path.abspath(os.path.expanduser(candidate)),
        data_dir=get_data_dir(),
        dry_run=dry_run,
        audit_writer=write_audit,
        audit_db=db,
    )
    base["groups"] = extra["groups"]
    base["would_delete"] = int(base.get("would_delete") or 0) + int(extra["would_delete"])
    base["deleted"] = int(base.get("deleted") or 0) + int(extra["deleted"])
    if extra.get("audit_ids"):
        base["audit_ids"] = extra["audit_ids"]
        base["audit_id"] = extra["audit_ids"][-1]
    return base


register_job_func("retention_cleanup", _cleanup_retention)


def _release_suppressed_notifications(notification_mgr=None):
    """每5分钟检查并补发静音时段暂存的通知。"""
    if notification_mgr is None:
        from .manager import get_manager

        notification_mgr = get_manager().notification_mgr
    try:
        count = notification_mgr.release_suppressed_notifications()
        if count > 0:
            logger.info("[release] 补发压制通知: %d 条", count)
    except Exception:
        logger.exception("[release] 补发压制通知失败")


register_job_func("release_suppressed", _release_suppressed_notifications)


def _acquire_scheduler_lock() -> bool:
    """尝试获取调度器互斥锁。返回 True=获取成功，False=已有其他 worker 在运行。"""
    db = _get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS scheduler_lock (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            pid INTEGER NOT NULL,
            started_at TEXT NOT NULL,
            heartbeat_at TEXT NOT NULL
        )
    """)
    pid = os.getpid()
    now_str = iso_now()
    try:
        db.execute(
            "INSERT INTO scheduler_lock (id, pid, started_at, heartbeat_at) VALUES (1, ?, ?, ?)",
            (pid, now_str, now_str),
        )
        logger.info("调度器互斥锁已获取 (PID=%d)", pid)
        return True
    # INSERT 锁行失败按“可能已被其他 worker 持有”处理，改读 pid 与 heartbeat_at：旧 PID 已退出，或仍判活但心跳超过
    # _STALE_TIMEOUT 才接管，否则本 worker 跳过。
    # 这样多实例下只有一个调度器在跑；读不到锁行或心跳不可解析时保守返回 False，不接管。
    except Exception:
        row = db.fetchone("SELECT pid, heartbeat_at FROM scheduler_lock WHERE id = 1")
        if row:
            if not _pid_alive(row["pid"]):
                db.execute(
                    "UPDATE scheduler_lock SET pid=?, started_at=?, heartbeat_at=? WHERE id=1",
                    (pid, now_str, now_str),
                )
                logger.warning("调度器互斥锁已接管（前 PID=%d 已退出）", row["pid"])
                return True
            try:
                heartbeat = parse_iso(row["heartbeat_at"])
                if heartbeat is None:
                    raise ValueError(f"无法解析心跳: {row['heartbeat_at']}")  # i18n-allow: 内部异常
                if (now() - heartbeat).total_seconds() > _STALE_TIMEOUT:
                    db.execute(
                        "UPDATE scheduler_lock SET pid=?, started_at=?, heartbeat_at=? WHERE id=1",
                        (pid, now_str, now_str),
                    )
                    logger.warning("调度器互斥锁已接管（前 PID=%d 心跳超时）", row["pid"])
                    return True
                else:
                    logger.info("调度器已在 PID=%d 运行，本 worker 跳过", row["pid"])
            except (ValueError, OSError) as e:
                # 心跳时间不可解析 ⇒ 无法判断是否超时，保守返回 False 并留痕
                logger.warning("scheduler lock heartbeat unparsable: %s", e)
        return False


def _heartbeat_loop() -> None:
    """心跳线程：定期更新 heartbeat_at 表示本 worker 存活。"""
    db = _get_db()
    while not _heartbeat_stop.wait(_HEARTBEAT_INTERVAL):
        try:
            result = db.execute(
                "UPDATE scheduler_lock SET heartbeat_at=? WHERE id=1",
                (iso_now(),),
            )
            if result.rowcount == 0:
                # 兜底：=1记录被_调度器清理后，重建并更新
                db.execute(
                    "INSERT OR IGNORE INTO scheduler_lock (id, pid, started_at, heartbeat_at) VALUES (1, 0, ?, ?)",
                    (iso_now(), iso_now()),
                )
                db.execute(
                    "UPDATE scheduler_lock SET heartbeat_at=? WHERE id=1",
                    (iso_now(),),
                )
        except Exception as e:
            # 心跳写失败说明 DB 不可用；继续循环等恢复，但必须可观测
            logger.warning("scheduler heartbeat update failed: %s", e)


from .scheduler_events import register_scheduler_listeners  # noqa: E402

# B3：错误通知 + 重叠/错过 skipped 历史统一由 scheduler_events 挂载
register_scheduler_listeners(scheduler)


def _drain_validity_queue():
    """消费“选中文件检查”队列；单条失败写回 error，不阻断后续行。"""
    from .manager import get_manager

    try:
        result = get_manager().validity_service.process_pending(limit=20)
        if result.get("processed"):
            logger.info(
                "[validity-queue] processed=%d success=%d failed=%d",
                result.get("processed", 0),
                result.get("success", 0),
                result.get("failed", 0),
            )
    except Exception:
        logger.exception("[validity-queue] 队列消费失败")


register_job_func("validity_queue_drain", _drain_validity_queue)


def _backfill_validity_names(trigger: str = "cron", *, lock_held: bool = False) -> None:
    """静默 L2 名称回填（默认每 6 小时）：只补 `std_name`，不改状态、不发通知。

    `trigger` 仅用于任务历史标注（`cron` / `manual`）：手动入口
    `docker/name_backfill_trigger.py` 复用本函数，避免两套选行/补名口径漂移。
    """
    from pilotstd.core.task_status import TASK_VALIDITY_NAME_BACKFILL, try_observe_task_run
    from pilotstd.core.validity_name_backfill import record_task_outcome, run_scheduled_backfill

    # lock_held：手动触发线程已持有同一把单飞锁（cron 与 manual 必须互斥），此处不再二次获取；
    # cron 路径拿不到锁时由 try_observe_task_run 落 skipped=locked 历史，且不执行本轮。
    def _run_round() -> None:
        # 执行一轮回填并把统计写入任务历史（只在持锁分支内被调用，不并发写）
        query_engine = None
        try:
            from .manager import get_manager

            query_engine = get_manager().query_engine
        except Exception:  # noqa: BLE001 — 依赖不可用时按无 L2 降级，仍记一次 skipped
            logger.warning("名称回填: 取查询引擎失败，本轮无 L2", exc_info=True)  # i18n-allow: 内部运维日志
        record_task_outcome(run_scheduled_backfill(_get_db(), query_engine=query_engine))

    try:
        try_observe_task_run(TASK_VALIDITY_NAME_BACKFILL, _run_round, trigger=trigger, lock_held=lock_held)
    except Exception:  # noqa: BLE001 — 静默边界：成败都不升级成通知
        logger.warning("名称回填任务异常（已静默降级，下一轮继续）", exc_info=True)  # i18n-allow: 内部运维日志


def _drain_download_retries():
    """消费下载失败重试队列：到期任务按 30s/2min/10min 退避重试（队列状态在 task_queue）。"""
    from pilotstd.download.failure_queue import drain_due_retries

    from .manager import get_manager

    try:
        count = drain_due_retries(get_manager().download_engine)
        if count:
            logger.info("[download-retry] 到期重试 %d 条", count)  # i18n-allow: 内部运维日志
    except Exception:
        logger.exception("[download-retry] 队列消费失败")


register_job_func("download_retry_drain", _drain_download_retries)


def start_scheduler():
    """启动调度器：获取互斥锁 → 注册定时任务 → 启动心跳线程。"""
    if not _acquire_scheduler_lock():
        return

    cfg = ConfigManager()
    for job_id, cron_key, enabled_key in [
        ("auto_scan", "tasks.auto_scan_cron", "tasks.auto_scan_enabled"),
        ("auto_announce", "tasks.auto_announce_cron", "tasks.auto_announce_enabled"),
        ("auto_backup", "tasks.auto_backup_cron", "tasks.auto_backup_enabled"),
        # 备份可恢复性演练（默认每月 1 日 05:00；monitor.backup_drill 默认开启、可关）
        ("backup_drill", "monitor.backup_drill.cron", "monitor.backup_drill.enabled"),
        ("date_reminder", "tasks.date_reminder_cron", "tasks.date_reminder_enabled"),
        ("auto_archive_retry", "tasks.auto_archive_retry_cron", "tasks.auto_archive_retry_enabled"),
        ("auto_health_check", "tasks.auto_health_check_cron", "tasks.auto_health_check_enabled"),
        # 数据完整性周巡检（对账 + DB 体检；默认开启、周日 03:00；`monitor.data_reconcile.*` 可关）
        ("data_reconcile", "monitor.data_reconcile.cron", "monitor.data_reconcile.enabled"),
        ("data_reconcile_daily", "monitor.data_reconcile.daily_cron", "monitor.data_reconcile.daily_enabled"),
    ]:
        default_on = ("auto_backup", "auto_health_check", "data_reconcile", "data_reconcile_daily")
        default_enabled = (job_id in default_on) or cfg.get(enabled_key, False)
        if cfg.get(enabled_key, default_enabled):
            _cron_defaults = {
                "auto_backup": "0 3 * * 0",
                "data_reconcile": "0 3 * * 0",
                "data_reconcile_daily": "30 4 * * *",
                "auto_archive_retry": "0 4 * * *",
                "auto_health_check": "0 * * * *",
                "auto_announce": "0 1 * * *",
            }
            _add_cron_job(job_id, cfg.get(cron_key, _cron_defaults.get(job_id, "0 0 * * *")))
    # 通知日志定期清理（从配置读取间隔）
    cleanup_interval = int(cfg.get("notification.log_cleanup_interval_hours", 24))
    _add_interval_job("notification_cleanup", cleanup_interval * 3600)
    # 审计日志 / 管道运行记录保留期清理（每天一次）
    _add_interval_job("retention_cleanup", 24 * 3600)
    # 静音时段补发：每 5 分钟检查一次
    _add_interval_job("release_suppressed", 300)
    # D-2：长任务周期进度汇报（每分钟扫描；实际按 5~10 分钟节流）
    _add_interval_job("task_progress_report", 60)
    # `pending` 缺失标记（A-46）：默认每天 03:30 UTC，可关；带挂载保护
    _add_cron_job("pending_missing_check", cfg.get("pending.mark_missing_cron", "30 3 * * *"))
    # 选中文件检查队列：每分钟消费一次；启动后立即补跑
    _add_interval_job("validity_queue_drain", 60)
    # 下载失败重试队列：每分钟消费到期任务（退避 30s/2min/10min，最多 3 次）
    _add_interval_job("download_retry_drain", 60)
    # 备份可恢复性演练（默认每月 1 日 05:00；配置可关，见 monitor.backup_drill）
    if bool(cfg.get("monitor.backup_drill.enabled", True)):
        _add_cron_job("backup_drill", cfg.get("monitor.backup_drill.cron", "0 5 1 * *"))

    _schedule_legal_jobs(cfg)

    # 抗造防线（2026-11-29）：每日巡检；实现拆到 defense_scheduler.py（守单文件上限）
    from .defense_scheduler import schedule_defense_probe as _schedule

    _schedule(cfg, _add_cron_job, _job_funcs)

    # ✅#43:注册时效性检查调度任务（走 _job_funcs 里的观测包装，避免绕过执行历史）
    v_kwargs = _get_validity_cron_kwargs()
    scheduler.add_job(
        _job_funcs.get(_VALIDITY_JOB_ID, _check_validity_schedule),
        trigger=CronTrigger(timezone=timezone.utc, **v_kwargs),
        id=_VALIDITY_JOB_ID,
        replace_existing=True,
    )
    logger.info(
        "已注册 validity_check: CronTrigger(day_of_week=%d, hour=%d, minute=%d UTC)",
        v_kwargs["day_of_week"],
        v_kwargs["hour"],
        v_kwargs["minute"],
    )

    # 适配器健康检查：每小时对 21 个适配器发固定探针（结果写日志 + /app/data）
    from apscheduler.triggers.interval import IntervalTrigger

    from pilotstd.query.health_probe import run_health_check as _run_adapter_health

    scheduler.add_job(
        observe_task_error("adapter_health")(_run_adapter_health),
        trigger=IntervalTrigger(hours=1),
        id="adapter_health",
        replace_existing=True,
    )

    # 有效性名称静默回填：默认每 6 小时；启动错峰 5 分钟，避开有效性与备份任务。
    if cfg.get("validity.name_backfill_enabled", True):
        scheduler.add_job(
            _backfill_validity_names,
            IntervalTrigger(
                hours=max(1, int(cfg.get("validity.name_backfill_interval_hours", 6) or 6)),
                start_date=datetime.now(timezone.utc) + timedelta(minutes=5),
            ),
            id="validity_name_backfill",
            replace_existing=True,
        )

    scheduler.start()
    _heartbeat_stop.clear()
    threading.Thread(target=_heartbeat_loop, daemon=True, name="scheduler-heartbeat").start()
    # 启动补跑：处理重启前遗留的 `pending`，不阻塞调度器启动
    threading.Thread(target=_drain_validity_queue, daemon=True, name="validity-queue-startup").start()
    threading.Thread(target=_retry_download_tasks, daemon=True, name="download-retry-startup").start()
    logger.info("APScheduler 已启动")


def _schedule_legal_jobs(cfg: Any) -> None:
    """按配置注册法规增量/对账调度；默认关闭，避免启动即发起网络全量/增量。"""
    specs = (("legal_flk_incremental", "incremental", "0 2 * * *"), ("legal_flk_reconcile", "reconcile", "0 3 * * 0"))
    for job_id, name, default_cron in specs:
        # 仅当对应开关启用才注册；默认关闭以免部署时意外发起法规网络请求。
        if bool(cfg.get(f"legal.{name}.enabled", False)):
            _add_cron_job(job_id, cfg.get(f"legal.{name}.cron", default_cron))


def _retry_download_tasks() -> None:
    """启动补跑：重试上次进程遗留的未完成下载任务（有次数上限）。"""
    try:
        from .manager import get_manager

        count = get_manager().download_engine.retry_pending()
        if count:
            logger.info("[download-retry] 已触发 %d 个未完成任务", count)  # i18n-allow: 内部运维日志
    except Exception as exc:
        logger.warning("下载任务启动补跑失败: %s", exc)  # i18n-allow: 内部运维日志


def _check_validity_schedule(notification_mgr=None, adapter_mgr=None, query_engine=None):
    """定时调度器定时触发器唤醒函数：直接执行时效性检查。

    第四十三号：使用定时触发器替代五分钟轮询与下次运行比较。
    调度频率由时间表达式（周几、时、分）控制，
    此函数每次被唤醒即执行一次检查。

    APScheduler 以**无参**方式调用本函数，故依赖必须在此惰性补齐；否则定时检查
    既没有通知出口、也没有 L2 适配器比对（2026-11-03 实测补齐）。
    """
    from pilotstd.core.validity_checker import run_validity_check

    # ✅#43:统一使用.
    config = ConfigManager()
    now_utc = datetime.now(timezone.utc)

    # 记录首次执行时间（如果未设置）
    first_execution = config.get("validity.first_execution")
    if first_execution is None:
        # 单键写入用 update()：本实例是任务开始时的快照，直接 save() 会整文件覆盖
        # 期间其他实例写入的键（2026-11-20：冲掉 wechat_ip.last_fail_key 致失败重复通知）
        config.update("validity.first_execution", now_utc.isoformat())

    if notification_mgr is None or adapter_mgr is None or query_engine is None:
        try:
            from .manager import get_manager

            mgr = get_manager()
            notification_mgr = notification_mgr or mgr.notification_mgr
            adapter_mgr = adapter_mgr or mgr.adapter_manager
            query_engine = query_engine or mgr.query_engine
        except Exception as exc:  # noqa: BLE001 — 依赖缺失时仍要跑检查，只降级
            logger.warning("validity: 运行期依赖补齐失败，按降级模式执行: %s", exc)  # i18n-allow: 内部运维日志

    run_validity_check(
        notification_mgr=notification_mgr,
        update_counters=True,
        adapter_mgr=adapter_mgr,
        query_engine=query_engine,
    )

    # 更新下次预计执行时间（日志展示用）
    next_job = scheduler.get_job(_VALIDITY_JOB_ID)
    if next_job:
        next_fire = next_job.next_run_time
        if next_fire:
            # 同上：任务可能跑了几分钟，必须用 update() 重读后再写，不能 save() 旧快照
            config.update("validity.next_run", next_fire.isoformat())
    logger.info("validity 检查完成，下次执行时间: %s", config.get("validity.next_run"))  # i18n-allow: 内部调度日志


# 注册时效性检查任务执行函数
register_job_func(_VALIDITY_JOB_ID, _check_validity_schedule)


def _check_pending_missing() -> None:
    """定时任务：标记“路径已不存在”的 pending 行（带挂载保护，不删行）。

    跳过条件与 `file_index.validate_paths` 同一条判据（≥50 行且缺失 ≥90%），
    避免 /standards 未挂载时把整表 pending 误标成文件缺失。
    """
    from pilotstd.manager.pending_service import mark_missing_files

    try:
        from .manager import get_manager

        stats = mark_missing_files(get_manager().db)
    except Exception as exc:  # noqa: BLE001 - 定时任务失败不拖垮调度器
        logger.warning("pending 缺失标记任务失败: %s", exc)  # i18n-allow: 内部运维日志
        return
    if stats.get("skipped"):
        # 挂载异常保护触发：本次没做任何事，记 `skipped` 而不是 `success`/`failed`
        mark_task_skipped("mount guard skipped")
        logger.warning(
            "pending 缺失标记已跳过（疑似挂载异常）：缺失 %d/%d",  # i18n-allow: 运维日志
            stats.get("missing"),
            stats.get("checked"),
        )
        return
    if stats.get("updated"):
        logger.info("pending 缺失标记完成: 更新 %d 条", stats["updated"])  # i18n-allow: 内部运维日志


register_job_func("pending_missing_check", _check_pending_missing)


def _get_validity_cron_kwargs():
    """从配置读取时效性检查的 CronTrigger 参数。"""
    config = ConfigManager()
    weekday_1_7 = int(config.get("validity.first_weekday", 1))
    # ✅#43:__:0=,6=；前端传入1=,7=
    day_of_week = max(0, min(6, weekday_1_7 - 1))
    execute_time = config.get("validity.execute_time", "03:00")
    try:
        hour, minute = map(int, execute_time.split(":"))
    # 配置的 validity.execute_time 解析失败时回退 03:00，不让一个坏格式把调度器启动/重排卡死。
    # 代价是用户设的执行时刻被忽略，时效检查改在凌晨 3 点跑且无告警提示，需要修正配置。
    except (ValueError, TypeError):
        hour, minute = 3, 0
    return {"day_of_week": day_of_week, "hour": hour, "minute": minute}


def reschedule_validity_job():
    """第四十三号：配置变更后更新调度器定时触发器。异常向上抛出，由调用方处理。"""
    kwargs = _get_validity_cron_kwargs()
    trigger = CronTrigger(timezone=timezone.utc, **kwargs)
    if scheduler.get_job(_VALIDITY_JOB_ID):
        scheduler.reschedule_job(_VALIDITY_JOB_ID, trigger=trigger)
    else:
        scheduler.add_job(
            _job_funcs.get(_VALIDITY_JOB_ID, _check_validity_schedule),
            trigger=trigger,
            id=_VALIDITY_JOB_ID,
            replace_existing=True,
        )
    logger.info(
        "validity 调度已更新: day_of_week=%d, %02d:%02d UTC",  # i18n-allow: 内部运维日志
        kwargs["day_of_week"],
        kwargs["hour"],
        kwargs["minute"],
    )


def get_validity_next_run() -> Optional[str]:
    """返回时效性检查的下次执行时间（ISO 字符串）。

    以调度器实时状态为准：/api/validity/config 原先读配置里的 validity.next_run，
    该键仅在任务执行时才刷新，改配置 reschedule 后会滞后；
    且配置读取走的是进程启动快照（见该端点说明），故此处直接问调度器。
    未注册或未调度时返回 None，调用方回退配置文件值。
    """
    job = scheduler.get_job(_VALIDITY_JOB_ID)
    if job is None or job.next_run_time is None:
        return None
    # 定时任务库无类型存根，任务的"下次执行时间"被推断为任意类型；显式强制转换以满足
    # G-038（静态类型门禁）的"返回任意类型"告警（返回值语义上就是字符串）
    return cast(str, job.next_run_time.isoformat())


def stop_scheduler():
    """优雅关闭调度器：停止心跳 → 等待任务完成 → 释放互斥锁。"""
    _heartbeat_stop.set()
    scheduler.shutdown(wait=True)
    try:
        _get_db().execute("DELETE FROM scheduler_lock WHERE id=1")
    except Exception as e:
        # 关停路径：锁残留会被下一进程按超时接管，但不能静默
        logger.warning("release scheduler lock failed: %s", e)
    logger.info("APScheduler 已停止")  # i18n-allow: 内部运维日志


def update_job(job_id: str, cron: str, enabled: bool):
    """根据启用状态动态更新定时任务：启用时添加/更新 cron，禁用时移除。"""
    if enabled and scheduler.get_job(job_id):
        scheduler.reschedule_job(job_id, trigger=CronTrigger.from_crontab(cron))
    elif enabled and not scheduler.get_job(job_id):
        _add_cron_job(job_id, cron)
    elif not enabled and scheduler.get_job(job_id):
        scheduler.remove_job(job_id)
