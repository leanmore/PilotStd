"""部委来源服务装配、CLI 构造与 APScheduler 调度入口（默认关闭）。"""

# 约定：
# 一、legal.ministry.enabled 与对应 incremental/reconcile 开关同时开启才调度。
# 二、每个来源独立 adapter/run/source_state；单个来源失败不影响其他来源。
# 三、调度仅运行已完成 full 的来源；无 full 的来源返回 skipped，不自动全量。
# 四、CLI 显式 --source 属人工触发，不受默认关闭的调度开关限制。

from __future__ import annotations

from datetime import date
from typing import Any

from .alerts import record_alert
from .repository import now_iso
from .source_sync import SourceSyncService
from .sources.registry import SOURCE_REGISTRY, build_adapter

LEGAL_SYNC_LOCK = "legal_flk_sync"


def build_ministry_service(
    db: Any,
    source_site: str,
    *,
    config: Any | None = None,
    http: Any | None = None,
    qps: float | None = None,
    daily_cap: int | None = None,
    page_size: int | None = None,
    max_retries: int | None = None,
    today_provider: Any = None,
    now_provider: Any = None,
    sleep: Any = None,
    max_jobs: int | None = None,
) -> SourceSyncService:
    """从配置构造某部委来源服务；显式参数优先（测试/调度注入）。"""
    cfg = config
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    adapter = build_adapter(
        db,
        source_site,
        http=http,
        qps=float(cfg.get("legal.ministry.qps", 1.0)) if qps is None else qps,
        daily_cap=int(cfg.get("legal.ministry.daily_cap", 5000)) if daily_cap is None else daily_cap,
        today_provider=today_provider,
        now_provider=now_provider,
        sleep=sleep,
        max_retries=int(cfg.get("legal.ministry.max_retries", 3)) if max_retries is None else max_retries,
    )
    return SourceSyncService(
        db,
        adapter,
        page_size=int(cfg.get("legal.ministry.page_size", 50)) if page_size is None else page_size,
        today_provider=today_provider or (lambda: date.today().isoformat()),
        now_provider=now_provider or now_iso,
        max_jobs=max_jobs,
    )


def _enabled_sources(cfg: Any) -> list[str]:
    raw = cfg.get("legal.ministry.enabled_sources", list(SOURCE_REGISTRY))
    # 非列表配置视为未配置来源，避免把字符串误迭代成逐字符来源。
    if not isinstance(raw, list):
        return []
    return [s for s in raw if s in SOURCE_REGISTRY]


def _run_scheduled(mode_key: str, method_name: str, db: Any, config: Any, **kwargs: Any) -> dict[str, Any] | None:
    cfg = config
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    # 总开关与模式开关任一关闭即不调度，避免默认部署自动发起法规抓取。
    if not bool(cfg.get("legal.ministry.enabled", False)) or not bool(cfg.get(mode_key, False)):
        return None
    from pilotstd.core.task_single_flight import acquire, release

    # 已有法规同步在跑时拒绝并发，避免同一来源重复入队与预算互相消耗。
    if not acquire(LEGAL_SYNC_LOCK):
        return {"status": "skipped_locked"}
    close_db = False
    try:
        if db is None:
            from pilotstd.core.config import get_db_path
            from pilotstd.core.db import Database

            db = Database(get_db_path())
            close_db = True
        summaries: dict[str, Any] = {}
        for source in _enabled_sources(cfg):
            try:
                service = build_ministry_service(db, source, config=cfg, **kwargs)
                summaries[source] = getattr(service, method_name)()
            # 单来源失败隔离：记录告警继续其它来源，不让一个站点拖垮整批部委调度。
            except Exception as exc:  # noqa: BLE001 — 调度隔离边界
                record_alert(db, source, "source_schedule_error", f"{type(exc).__name__}: {exc}")
                summaries[source] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
        return {"status": "completed", "sources": summaries}
    finally:
        if close_db:
            db.close()
        release(LEGAL_SYNC_LOCK)


def run_scheduled_ministry_incremental_job(db: Any = None, config: Any = None, **kwargs: Any) -> dict[str, Any] | None:
    """APScheduler 入口：legal.ministry.enabled + incremental.enabled 时逐个来源增量。"""
    return _run_scheduled("legal.ministry.incremental.enabled", "run_scheduled_incremental", db, config, **kwargs)


def run_scheduled_ministry_reconcile_job(db: Any = None, config: Any = None, **kwargs: Any) -> dict[str, Any] | None:
    """APScheduler 入口：legal.ministry.enabled + reconcile.enabled 时逐个来源对账。"""
    return _run_scheduled("legal.ministry.reconcile.enabled", "run_scheduled_reconcile", db, config, **kwargs)


def run_scheduled_ministry_validity_refresh_job(
    db: Any = None, config: Any = None, **kwargs: Any
) -> dict[str, Any] | None:
    """APScheduler 入口：定期重拉 SAMR 官方规章有效性目录并换代失效旧见证。"""
    cfg = config
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    # 总开关或有效性刷新开关关闭时不访问官网，默认部署不得自动发起目录抓取。
    if not bool(cfg.get("legal.ministry.enabled", False)) or not bool(
        cfg.get("legal.ministry.validity_refresh.enabled", False)
    ):
        return None
    from pilotstd.core.task_single_flight import acquire, release

    # 与其它法规任务共用 single-flight，避免目录刷新与同步并发写同一合法性台账。
    if not acquire(LEGAL_SYNC_LOCK):
        return {"status": "skipped_locked"}
    close_db = False
    try:
        if db is None:
            from pilotstd.core.config import get_db_path
            from pilotstd.core.db import Database

            db = Database(get_db_path())
            close_db = True
        from .sources.samr_validity import run_samr_rule_validity_enrichment

        result = run_samr_rule_validity_enrichment(db, config=cfg, **kwargs)
        return {"status": "completed", **result}
    # 定期目录刷新失败必须留告警并返回错误摘要，不能静默当“无变化”。
    except Exception as exc:  # noqa: BLE001 — 调度隔离边界
        record_alert(db, "samr_law_db", "validity_refresh_error", f"{type(exc).__name__}: {exc}")
        return {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
    finally:
        if close_db:
            db.close()
        release(LEGAL_SYNC_LOCK)
