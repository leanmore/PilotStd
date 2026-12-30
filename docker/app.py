# ruff: noqa: E402
# 容器/脚本—接口入口（模块组装+安全头+健康检查+请求体限制）
# ::402—_()必须在其他模块导入前执行
import json
import logging
import os
import sys
from contextlib import asynccontextmanager

from dotenv import load_dotenv

# 加载.文件（容器内路径//.，通过卷挂载注入）
load_dotenv(os.path.join(os.path.dirname(__file__) or ".", "..", ".env"))

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from pilotstd.services.favorite_chain_processor import process_chain

from .api.adapter import router as adapter_router
from .api.adapter_health import router as adapter_health_router
from .api.admin_db import router as admin_db_router
from .api.announce import router as announce_router
from .api.announce_detail import router as announce_detail_router
from .api.announce_lookup import router as announce_lookup_router
from .api.announcements import router as announcements_router
from .api.archive import router as archive_router
from .api.archive_pdf import router as archive_pdf_router
from .api.audit import router as audit_router
from .api.auth_register import router as auth_register_router
from .api.auto import router as auto_router
from .api.backup import router as backup_router
from .api.cache import router as cache_router
from .api.compliance import router as compliance_router
from .api.download import router as download_router
from .api.export import router as export_router
from .api.favorites import router as favorites_router
from .api.health import router as health_router
from .api.logs import router as logs_router
from .api.maintenance import router as maintenance_router
from .api.maintenance_upload import router as maintenance_upload_router
from .api.monitor import router as monitor_router
from .api.normalize import router as normalize_router
from .api.notification import router as notification_router
from .api.notification_callback import router as notification_callback_router
from .api.notification_menu import router as notification_menu_router
from .api.organize import router as organize_router
from .api.pending import router as pending_router
from .api.quality import router as quality_router
from .api.query import router as query_router
from .api.query_aggregate import router as query_aggregate_router
from .api.query_debug import router as query_debug_router
from .api.reconcile_actions import router as reconcile_actions_router
from .api.replay_stage import router as replay_stage_router
from .api.scan import router as scan_router
from .api.scheduler import router as scheduler_router
from .api.settings import router as settings_router
from .api.standards import router as standards_router
from .api.stats import router as stats_router
from .api.system import router as system_router
from .api.tasks import router as tasks_router
from .api.upload import router as upload_router
from .api.user import router as user_layout_router
from .api.users import router as users_router
from .api.validity import router as validity_router
from .api.wechat_ip import router as wechat_ip_router
from .auth import AuthMiddleware
from .auth import router as auth_router
from .middleware import (
    ForwardedPrefixMiddleware,
    RequestSizeLimitMiddleware,
    SecurityHeadersMiddleware,
    root_path_from_env,
)
from .scheduler import _backup_database, _run_backup_drill, register_job_func, start_scheduler, stop_scheduler

logger = logging.getLogger(__name__)


def _clean_zombie_tasks() -> None:
    """清理启动前遗留的僵尸抓取任务（status='running'/'pending' → failed）。"""
    try:
        from pilotstd.core.config import get_db_path
        from pilotstd.core.db import Database

        db = Database(get_db_path())
        db.execute(
            "UPDATE fetch_task SET status='failed', error_msg='任务被中断（服务重启）', "
            "reason_code='interrupted' WHERE status IN ('running', 'pending')"
        )
        # Web 五段式由前端驱动；服务重启后不可能继续，标记为可阶段级续跑
        db.execute(
            "UPDATE pipeline_runs SET status='interrupted', error_message='服务重启，任务中断', "
            "updated_at=datetime('now', 'localtime') WHERE status IN ('running','stopping')"
        )
        # B1：批量查询的批次状态同样没有进程内超时；重启后把非终态收敛为 failed，避免永远 running
        db.execute(
            "UPDATE batch_state SET status='failed', reason_code='interrupted', "
            "updated_at=datetime('now', 'localtime') WHERE status IN ('pending','running')"
        )
        # B2（HM-01）：逐条状态同样没有进程内超时。只收敛“正在阶段内”的 4 个瞬态，
        # `found/downloaded/normalized` 是阶段完成态，保留给前端续跑；不把 `pending` 误杀。
        db.execute(
            "UPDATE pipeline_items SET status='failed', reason_code='interrupted', "
            "reason='服务重启，任务中断', updated_at=datetime('now', 'localtime') "
            "WHERE status IN ('querying','downloading','normalizing','archiving')"
        )
        db.close()
    except Exception as e:
        # 清理失败不阻断启动，但必须可观测：否则 fetch_task 会永远停在 running/pending
        logger.warning("zombie task cleanup failed: %s", e, exc_info=True)


def _migrate_user_settings_to_preferences(db) -> int:
    """将 user_settings 表 JSON 数据迁移到 user_preferences KV 表。

    在应用启动时自动执行，幂等：通过 _migration_v49_done 标记跳过已迁移实例。
    返回迁移的键值对数量，失败时返回 -1 并记录错误日志。
    """
    logger = logging.getLogger("pilotstd.startup")
    try:
        # 幂等检查
        row = db.fetchone("SELECT 1 FROM user_preferences WHERE user_id=0 AND preference_key='_migration_v49_done'")
        if row:
            logger.debug("user_settings → user_preferences 迁移已完成，跳过")
            return 0

        # 检查旧表是否存在且有数据
        exists = db.fetchone("SELECT name FROM sqlite_master WHERE type='table' AND name='user_settings'")
        # 旧 user_settings 表根本不存在时也写 _migration_v49_done 并按完成返回：确认没有旧数据后就永久关闭本次迁移，
        # 后续启动不再重复探测旧表。
        # 这是幂等守卫：没有旧数据的部署也记完成。
        if not exists:
            db.execute(
                "INSERT OR IGNORE INTO user_preferences (user_id, preference_key, preference_value) "
                "VALUES (0, '_migration_v49_done', '1')"
            )
            logger.info("user_settings 表不存在，跳过迁移")
            return 0

        rows = db.fetchall("SELECT user_id, settings FROM user_settings")
        # 旧 user_settings 表为空也写 _migration_v49_done 并返回 0：空表没有可迁数据，记录完成后后续启动直接短路，
        # 不再每次扫描空表。
        # 代价是迁移只跑一次：标记写入后再往旧表写的数据不会自动迁移。
        if not rows:
            db.execute(
                "INSERT OR IGNORE INTO user_preferences (user_id, preference_key, preference_value) "
                "VALUES (0, '_migration_v49_done', '1')"
            )
            logger.info("user_settings 表为空，跳过迁移")
            return 0

        migrated = 0
        for row_data in rows:
            try:
                settings = json.loads(row_data["settings"])
            # 某个用户的旧 settings JSON 写坏时只跳过该用户并继续，避免一条脏数据挡住其他用户的偏好迁移。
            # 最终仍会写入完成标记，被跳过的用户不会自动重试，升级后回到默认偏好，需按 warning 日志人工补迁。
            except (json.JSONDecodeError, TypeError):
                logger.warning("user_id=%s settings JSON 解析失败，跳过", row_data["user_id"])
                continue
            if not isinstance(settings, dict):
                continue
            for key, value in settings.items():
                try:
                    db.execute(
                        "INSERT OR REPLACE INTO user_preferences "
                        "(user_id, preference_key, preference_value, updated_at) "
                        "VALUES (?, ?, ?, datetime('now', 'localtime'))",
                        (row_data["user_id"], key, json.dumps(value, ensure_ascii=False)),
                    )
                    migrated += 1
                # 单个偏好 key 写入失败只记录并继续迁移其他 key，不因一条坏数据回滚整轮。
                # 但循环结束后完成标记仍会写入，失败 key 不会在下次启动自动重试，需按日志人工补迁。
                except Exception:
                    logger.exception("迁移偏好失败: user_id=%s, key=%s", row_data["user_id"], key)

        # 写入标记
        db.execute(
            "INSERT OR IGNORE INTO user_preferences (user_id, preference_key, preference_value) "
            "VALUES (0, '_migration_v49_done', '1')"
        )
        logger.info("user_settings → user_preferences 迁移完成，共迁移 %d 条记录", migrated)
        return migrated
    # 迁移过程中途抛异常（如 DB 读写失败）时返回 -1 并故意不写 _migration_v49_done，让下次启动重新跑一遍；已写入的 key
    # 由 INSERT OR REPLACE 覆盖，重跑幂等。
    # 调用方忽略返回值，重试语义完全依赖“异常路径不写标记”这个约定。
    except Exception:
        logger.exception("user_settings 自动迁移异常")
        return -1


def _start_task_scheduler(_cron_mgr) -> None:
    """启动任务调度器并绑定队列；异常向上抛，由 lifespan 决定 fail-fast。"""
    from pilotstd.task.scheduler import get_scheduler as get_task_scheduler

    get_task_scheduler().set_queue(_cron_mgr.task_queue)
    get_task_scheduler().start()


def _start_all_schedulers(_cron_mgr) -> None:
    """注册定时任务并启动所有调度器（APScheduler + 任务调度器 + 监控 + 可信IP）。"""
    from pilotstd.core.config import ConfigManager
    from pilotstd.core.notification.progress_reporter import TaskProgressReporter

    # D-2：长任务周期进度汇报（每分钟扫描一次；实际汇报间隔 5~10 分钟）
    try:
        _progress_interval = int(ConfigManager().get("notification.progress_interval_minutes", 5) or 5)
    except (TypeError, ValueError):
        # 配置写坏时回落默认值，不能因此让整个服务启动失败
        _progress_interval = 5
    _progress_reporter = TaskProgressReporter(
        send_event=lambda event, data: _cron_mgr.notification_mgr.send_event(event, data),
        task_rows=lambda: (
            _cron_mgr.task_queue.get_all(status_filter="running") if getattr(_cron_mgr, "task_queue", None) else []
        ),
        pipeline_rows=lambda: (
            _cron_mgr.pipeline_store.list_running() if getattr(_cron_mgr, "pipeline_store", None) else []
        ),
        interval_seconds=_progress_interval * 60,
    )
    register_job_func("task_progress_report", _progress_reporter.tick)
    if getattr(_cron_mgr, "pipeline_store", None) is not None:
        _cron_mgr.pipeline_store.on_step_changed = _progress_reporter.notify_pipeline_step

    register_job_func("auto_scan", lambda: _cron_mgr.scan_and_index())
    register_job_func(
        "auto_announce",
        lambda: _cron_mgr._announce_svc.check_announce_scheduled(),
    )
    register_job_func("auto_backup", lambda: _backup_database(notification_mgr=_cron_mgr.notification_mgr))
    # 备份可恢复性演练：注入通知管理器，使结果走既有通知体系（`auto_backup` 事件的 drill 分支）
    register_job_func("backup_drill", lambda: _run_backup_drill(notification_mgr=_cron_mgr.notification_mgr))
    register_job_func(
        "auto_archive_retry",
        # 第五十四版：收藏下载链处理器（倒序批处理，替代旧的"待重试"任务）
        # 注入下载引擎：吞吐复用引擎节奏（批大小/最大工作线程数/长休间隔），
        # 不再自设"每天 N 条"上限
        lambda: process_chain(_cron_mgr.download_engine),
    )
    from .health_check_service import run_health_check

    register_job_func("auto_health_check", run_health_check)

    def _defense_probe_job() -> None:
        """抗造防线每日站点巡检（惰性导入，避免启动期加载网络栈）。"""
        from pilotstd.query.defense_probe import run_probe_and_notify

        run_probe_and_notify(notification_mgr=_cron_mgr.notification_mgr)

    register_job_func("defense_probe", _defense_probe_job)
    from .scheduler import _cleanup_notification_logs

    register_job_func(
        "notification_cleanup",
        lambda: _cleanup_notification_logs(notification_mgr=_cron_mgr.notification_mgr),
    )
    # 数据完整性周巡检（对账 + DB 体检；cron 注册在 docker/scheduler.py，默认周日 03:00）
    from pilotstd.monitor.data_reconcile import run_scheduled as _run_data_reconcile
    from pilotstd.monitor.data_reconcile import run_scheduled_daily as _run_data_reconcile_daily

    register_job_func(
        "data_reconcile",
        lambda: _run_data_reconcile(notification_mgr=_cron_mgr.notification_mgr),
    )
    register_job_func(
        "data_reconcile_daily",
        lambda: _run_data_reconcile_daily(notification_mgr=_cron_mgr.notification_mgr),
    )
    # 法规 P1/P2 注册与启用判断拆到 legal_scheduler，避免启动函数超 G-010 行数档位。
    from .legal_scheduler import register_legal_job_funcs

    register_legal_job_funcs(register_job_func)
    start_scheduler()

    # 任务调度器自动启动（失败必须 fail-fast：否则服务在线但任务永不执行）
    try:
        _start_task_scheduler(_cron_mgr)
    except Exception as e:
        logger.error("task scheduler failed to start: %s", e, exc_info=True)
        raise

    # 文件监控自动启动
    try:
        _cron_mgr.monitor_service.start_scheduler()
        # 初始化监控统计内存计数器，并从当天 monitor_stats 恢复（P1-05）
        from pilotstd.monitor.config import get_monitor_stats

        get_monitor_stats().load_today()
    # 这里的 try 包住 start_scheduler() 与 monitor_stats.load_today()：任一失败只告警不阻断容器启动（与上方任务调度器
    # fail-fast 不同），其余服务照常起来。
    # 若 start_scheduler() 失败，本进程的目录监控后台线程不会运行；若只是 load_today() 失败，
    # 线程可能已启动但当天的内存统计未从库里恢复，需按 warning 排查后重启。
    except Exception:
        logger.warning("文件监控启动失败", exc_info=True)

    # 企业微信可信自动更新（独立线程，不占用）
    try:
        # wechat_ip.enabled 默认 False，只有显式开启才启动可信 IP 定时更新：该后台任务会调用企业微信接口改写可信 IP
        # 列表并依赖已配置的凭证，默认不让部署产生外部写动作。
        # 关闭只是不启动该定时线程，不影响企业微信通知等其他功能。
        if _cron_mgr.cfg.get("wechat_ip.enabled", False):
            _cron_mgr.wechat_ip_service.start_scheduler()
            interval = int(_cron_mgr.cfg.get("wechat_ip.interval_hours", 6))
            logger.info("可信 IP 自动更新已启动 (间隔=%dh)", interval)
    # 已显式开启 wechat_ip 后启动定时线程失败仍只告警、继续启动其他服务。
    # 后果是后台自动更新不运行，企业微信出口 IP 变化后可信列表不会自动同步，相关通知可能被拒；需按 warning 排查并重启。
    except Exception as e:
        logger.warning("wechat_ip scheduler start failed: %s", e, exc_info=True)
    _start_archive_pdf_worker(_cron_mgr)


def _start_archive_pdf_worker(_cron_mgr) -> None:
    """启动归档 PDF B 队列 worker；失败只告警，不影响 Web 服务其他能力。"""
    try:
        from pilotstd.archive_pdf.b_worker import start_queue_worker

        if start_queue_worker(_cron_mgr.db, getattr(_cron_mgr, "cfg", None)):
            # i18n-allow: 内部日志
            logger.info("archive_pdf B 队列 worker 已启动")
    except Exception:
        # B 索引是后置能力；worker 起不来时归档/检索其他功能仍可用，待排查后重启。
        # i18n-allow: 内部日志
        logger.warning("archive_pdf B 队列 worker 启动失败", exc_info=True)


def _shutdown_cleanup(_cron_mgr) -> None:
    """关闭时释放所有资源（调度器、服务、线程）。"""
    stop_scheduler()
    try:
        from pilotstd.archive_pdf.b_worker import stop_queue_worker

        stop_queue_worker()
    except Exception:
        # i18n-allow: 内部日志
        logger.warning("archive_pdf B 队列 worker 关闭失败", exc_info=True)
    _cron_mgr.shutdown()

    try:
        _cron_mgr.monitor_service.stop_scheduler()
        # 落盘监控统计数据
        from pilotstd.monitor.config import get_monitor_stats

        get_monitor_stats().flush_and_close()
    # 监控统计平时只在内存累加，关闭时由 flush_and_close 批量落库；这里失败只告警，避免退出流程被统计落盘卡住。
    # 代价是当天 monitor_stats 未能写入（内存脏计数丢失），重启后库里停在旧值或缺失当天行。
    except Exception:
        logger.warning("文件监控关闭失败", exc_info=True)

    try:
        _cron_mgr.wechat_ip_service.stop_scheduler()
    except Exception as e:
        logger.warning("wechat_ip scheduler stop failed: %s", e, exc_info=True)

    try:
        from pilotstd.task.scheduler import get_scheduler as get_task_scheduler

        get_task_scheduler().stop()
    except Exception as e:
        logger.warning("task scheduler stop failed: %s", e, exc_info=True)


def _register_file_maintenance_ops() -> None:
    """注册文件型维护操作（能力书回写）；失败只 logger.error，**不 fail-fast**（决策 2026-12-06）。

    为什么不在 `docker/api/maintenance.py` 导入期注册：路由模块会被测试/工具链单独 import，
    导入期注册会污染「未启动 lifespan 时注册表只有原 3 个 op」的既有契约。这里幂等：
    `ensure_registered()` 已注册时直接返回，重复调用无副作用。
    """
    try:
        from pilotstd.monitor.capability_book_apply import ensure_registered

        ensure_registered()
        logger.info("capability_book_apply maintenance op registered")
    except Exception:
        # 注册失败不阻断启动：op 列表少一项可观测，服务其余功能照常
        logger.error("capability_book_apply registration failed (continuing startup)", exc_info=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：延迟初始化业务模块 → 注册定时任务 → 启动调度器 → 关闭时停止。"""
    # ──启动校验（守卫从项目/____脚本迁移至此）──
    _su = os.getenv("SUPERUSER")
    if not _su:
        print("FATAL: SUPERUSER environment variable is not set", file=sys.stderr)
        sys.exit(1)
    if _su.lower() == "admin":
        print("FATAL: SUPERUSER cannot be 'admin', please use a different username", file=sys.stderr)
        sys.exit(1)

    # 日志持久化：容器需显式初始化（与图形界面对齐）
    from pilotstd.core.logger import LoggerManager

    LoggerManager(level=logging.INFO)

    # 文件型维护 op（能力书回写）：日志已初始化后注册，失败只记 error 不阻断启动
    _register_file_maintenance_ops()

    # 启动会话清理后台线程
    from .auth import _start_session_cleanup

    _start_session_cleanup()

    # 清理启动前遗留的僵尸抓取任务
    _clean_zombie_tasks()

    # 初始化较重（数据库连接/适配器加载），在内延迟执行
    from .manager import get_manager as _get_mgr

    _cron_mgr = _get_mgr()

    # Recover interrupted root-relocation intents before archive reconciliation.
    try:
        from pilotstd.monitor.root_relocation_recovery import recover_pending_from_db

        _recovered = recover_pending_from_db(_cron_mgr.db.path)
        if _recovered:
            logger.warning("root relocation recovered %d intent(s)", _recovered)
    # 根目录迁移的待完成意图恢复失败只记 exception 并继续启动，避免一条坏意图让整个服务起不来。
    # 代价是本轮没有重放恢复，中断迁移留下的半状态文件/意图未被处理，需按日志人工修复；随后仍会进入归档对账。
    except Exception:
        logger.exception("root relocation recovery failed (startup continues)")

    # 启动对账：修复“文件已移动、file_index 未更新”的悬空路径，清理过期目录孤儿
    # （`kill -9` 演练实测存在 1 条悬空 + 1 个孤儿；失败不阻断启动）
    try:
        from pilotstd.core.archive_reconcile import reconcile_archive

        _reconcile_stats = reconcile_archive(
            _cron_mgr.db,
            _cron_mgr.cfg.get("storage.root_dir"),
            _cron_mgr.cfg.get("storage.expire_folder", "过期作废"),
        )
        # i18n-allow: 内部日志/参数
        logger.info("归档对账完成: %s", _reconcile_stats)
    except Exception:
        logger.exception("归档对账失败（不阻断启动）")  # i18n-allow: 内部启动日志

    # v49: 将旧 user_settings JSON 数据自动迁移到 user_preferences KV 表
    _migrate_user_settings_to_preferences(_cron_mgr.db)

    # 注入系统通知钩子：`core` 内无 `manager` 引用的模块（公告熔断器等）据此发系统通知（D4-4）
    from pilotstd.core.notification import set_system_notifier

    set_system_notifier(lambda event_type, data: _cron_mgr.notification_mgr.send_event(event_type, data))

    _start_all_schedulers(_cron_mgr)

    yield
    # 优雅关闭：刷新聚合缓冲（防止通知丢失）
    if hasattr(_cron_mgr.notification_mgr, "shutdown"):
        _cron_mgr.notification_mgr.shutdown()
    # 关闭时释放资源
    _shutdown_cleanup(_cron_mgr)


from pilotstd import __version__ as _app_version  # noqa: E402


class HealthResponse(BaseModel):
    """容器健康检查响应。"""

    status: str
    version: str


app = FastAPI(title="PilotStd API", version=_app_version, lifespan=lifespan, root_path=root_path_from_env())


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """全局异常处理：捕获所有未处理异常，写日志 + 返回 500。"""
    # i18n-allow: 内部日志/占位提示
    logger.exception("未处理异常: %s %s", request.method, request.url.path)
    return JSONResponse({"error": "服务器内部错误", "detail": str(exc)}, status_code=500)  # i18n-allow: 内部 API 错误


# 中间件注册顺序：安全头 → 请求体限制 → 鉴权 → 反代前缀
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestSizeLimitMiddleware)
app.add_middleware(AuthMiddleware)
# #10：最后注册 = 最外层，保证先于鉴权/路由把 `scope["root_path"]` 设好（只影响 URL 生成）
app.add_middleware(ForwardedPrefixMiddleware)

# ── 鉴权与用户 ──
app.include_router(auth_router)
app.include_router(auth_register_router)
app.include_router(users_router)
app.include_router(user_layout_router)

# ── 核心业务 ──
app.include_router(query_router)
app.include_router(download_router)
app.include_router(scan_router)
app.include_router(organize_router)
app.include_router(archive_router)
app.include_router(standards_router)
app.include_router(stats_router)
app.include_router(normalize_router)

# ── 公告 ──
app.include_router(announce_router)
app.include_router(announce_detail_router)
app.include_router(announce_lookup_router)
app.include_router(announcements_router)

# ── 管理与配置 ──
app.include_router(settings_router)
app.include_router(notification_router)
app.include_router(notification_callback_router)
app.include_router(notification_menu_router)
app.include_router(adapter_router)
app.include_router(query_aggregate_router)
app.include_router(archive_pdf_router)
app.include_router(query_debug_router)
app.include_router(scheduler_router)
app.include_router(admin_db_router)
app.include_router(audit_router)
app.include_router(backup_router)
app.include_router(maintenance_router)
app.include_router(maintenance_upload_router)
app.include_router(export_router)
app.include_router(favorites_router)
app.include_router(quality_router)
app.include_router(pending_router)
app.include_router(validity_router)
app.include_router(wechat_ip_router)
app.include_router(cache_router)
app.include_router(compliance_router)

# ── 系统与监控 ──
app.include_router(system_router)
app.include_router(monitor_router)
app.include_router(reconcile_actions_router)
app.include_router(health_router)
app.include_router(logs_router)

# ── 文件与自动化 ──
app.include_router(upload_router)
app.include_router(adapter_health_router)
app.include_router(replay_stage_router)
app.include_router(tasks_router)
app.include_router(auto_router)


# 健康检查端点（使用）
# 挂载静态文件+回退
_DOCKER_DIR = os.path.dirname(os.path.abspath(__file__))  # docker/ 目录
_PROJ_ROOT = os.path.dirname(_DOCKER_DIR)  # 项目根目录
DIST = os.path.join(_PROJ_ROOT, "web", "dist")
if os.path.isdir(os.path.join(DIST, "assets")):
    app.mount("/assets", StaticFiles(directory=os.path.join(DIST, "assets")), name="assets")


@app.get("/{full_path:path}")
async def spa_fallback(full_path: str):
    """SPA 回退路由：非 API 路径优先返回静态文件，否则返回 index.html。"""
    if full_path.startswith("api/"):
        raise HTTPException(404)

    # 先检查目录中是否存在对应文件（.等根目录静态资源）
    file_path = os.path.normpath(os.path.join(DIST, full_path))
    # 防止路径遍历攻击
    if not file_path.startswith(os.path.normpath(DIST)):
        raise HTTPException(404)
    if os.path.isfile(file_path):
        return FileResponse(file_path)

    index = os.path.join(DIST, "index.html")
    # i18n-allow: 内部日志/占位提示
    return FileResponse(index) if os.path.exists(index) else {"message": "前端未构建"}
