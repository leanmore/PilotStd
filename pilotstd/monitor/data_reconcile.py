# 模块：项目/监控//对账脚本
"""数据完整性周巡检与自动对账（只读优先）。

## 对账四组关系（每组只报告**漂移**，不删/改业务数据；检查组实现在 `reconcile_checks.py`）

1. `file_index` ↔ 磁盘文件：索引行指向的文件已不存在（挂载异常时按既有保护跳过）；
2. `pending_lookup` ↔ `file_index`：待确认行已有索引文件却仍 `pending`（未闭环）/
   文件已丢失却未标 `reason='file_missing'`（可被 `fix_safe` 修复）；
3. `favorite_downloads` ↔ 终态：`done` 行缺 `local_path` 或路径悬空 / 孤儿公告引用 /
   `pending|failed` 行长期停滞；
4. `announcement_record` ↔ `file_index`（仅最近 `lookback_days` 天、最多
   `announce_scan_limit` 行）：`matched=1` 的标准在索引中已无对应（判据与写入 `matched` 的
   `announcement.matcher._find_in_file_index` **同口径**：代号归一 + 同编号，另含被代替号回退；
   分部号/新版年代号差异不算漂移）/ 标准号无法解析。

## 安全边界

- 默认**零业务写入**：只读 SQL + 只读文件系统探测；最近一次报告落 `cache_config`
  的状态键 `monitor_state.data_reconcile_report`（不是业务表），供
  `GET /api/monitor/data-reconcile/report` 只读返回；
- `fix_safe=True`（默认关闭，`--fix-safe` 显式打开）只做**可逆低风险**修复：复用
  `pilotstd.manager.pending_service.mark_missing_files` 把"文件已丢失"的 pending 行
  标 `reason='file_missing'`（**不删行、不改 status**，与每日巡检同一实现）；
- `VACUUM` 不在本模块：见 `pilotstd/monitor/db_health.py`，只经 admin 端点/脚本手动触发。

## 报告结构（`schema=2`）

`{schema, generated_at, duration_ms, drift_total, severity, groups[], guard_checks[], db_health, fixes[]}`；
每个 group 为 `{group, relation, checked, drift, samples[], skipped, reason, truncated}`。
`guard_checks` 为六项只读守护指标（0.274.22）：隔离区增长/附件一致性/目录环比/备份年龄/
缓存过期/外部终态；实现见 `guard_checks.py`，不改 drift/severity。
`severity` 三档：`ok`（无漂移且库体积正常）/ `warning`（有漂移或接近体积阈值）/
`error`（库体积超过 critical 阈值）。

## 归档管道 v2（本模块 = 读侧编排；写动作层在 `data_reconcile_ops.py`）

- 周巡检新增三组（`reconcile_checks.py`）：`duplicate_sha256`（两索引各自库内同 sha 多行；
  已排除 `_quarantine` 隔离区，隔离文件不登记）、
  `doc_index_missing_on_disk`（资料登记有盘上无）、`disk_orphan_unregistered`（盘上有两索引均无，
  跳过 `.recycle`/`_external`）；
- 写动作（外部孤儿送回 `inbox/_external/<日期>` + `SENT_TO_INBOX` 审计、每日五数报告、
  D1 缺件软删 + 30 天清理）全部拆到 `data_reconcile_ops.py`，本模块再导出保持 API 一致；
- 安全：库根不存在（未挂载）时写动作全跳过；整库大面积缺件命中挂载异常保护时不软删；
  每日 `apply=False` 只读。

## 配置键（`pilotstd/core/config/defaults.py` 同步登记）

`monitor.data_reconcile.enabled/cron/fix_safe/lookback_days/stale_days/sample_limit/
announce_scan_limit`；库体积阈值归 `monitor.db_size.*`（见 `db_health`）。
"""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from pilotstd.core.time_utils import iso_now
from pilotstd.monitor.data_reconcile_ops import (
    ACTION_MISSING_CONFIRMED,
    DAILY_SCHEMA,
    DAILY_THRESHOLDS,
    STATE_KEY_DAILY,
    cleanup_missing_registrations,
    locate_missing_evidence,
    mark_confirmed_missing,
    run_daily_report,
    run_scheduled_daily,
    send_external_orphans,
)
from pilotstd.monitor.db_health import coerce_bool, coerce_int, collect_db_health
from pilotstd.monitor.guard_checks import collect_guard_checks
from pilotstd.monitor.reconcile_checks import (
    GROUP_ANNOUNCE_MISSING_FILE,
    GROUP_ANNOUNCE_UNPARSABLE,
    GROUP_DISK_ORPHAN,
    GROUP_DOC_INDEX_MISSING,
    GROUP_DUPLICATE_SHA256,
    GROUP_FAVORITE_DONE_INVALID,
    GROUP_FAVORITE_ORPHAN,
    GROUP_FAVORITE_STALE,
    GROUP_FILE_INDEX_MISSING,
    GROUP_PENDING_MISSING_UNMARKED,
    GROUP_PENDING_NOT_CLOSED,
    build_group,
    run_all_checks,
)

logger = logging.getLogger("pilotstd.monitor.data_reconcile")

# 最近报告落盘键：`monitor_state.*` 命名空间与用户配置 `monitor.*` 隔离
# （与 `pilotstd/monitor/config.py` 的 `watermark` 口径一致，避免把运行时状态混进用户配置）。
STATE_KEY = "monitor_state.data_reconcile_report"
REPORT_SCHEMA = 2

# 巡检配置默认值：全部可用 `monitor.data_reconcile.*` 覆盖；
# `enabled` 默认开（周巡检是"无漂移也静默"的低噪声能力），`fix_safe` 默认关（任何修复都必须显式打开）。
CONFIG_DEFAULTS: dict[str, Any] = {
    "monitor.data_reconcile.enabled": True,
    "monitor.data_reconcile.cron": "0 3 * * 0",
    "monitor.data_reconcile.fix_safe": False,
    "monitor.data_reconcile.lookback_days": 30,
    "monitor.data_reconcile.stale_days": 30,
    "monitor.data_reconcile.sample_limit": 10,
    "monitor.data_reconcile.announce_scan_limit": 5000,
}


def _db():
    """惰性打开默认数据库（脚本/API 未注入 db 时使用）。"""
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    return Database(get_db_path())


def load_config(cfg: Any = None) -> dict[str, Any]:
    """读取 `monitor.data_reconcile.*`（缺键/非法值走默认值，不抛错）。"""
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()

    def _get(key: str) -> Any:
        return cfg.get(key, CONFIG_DEFAULTS[key])

    return {
        "enabled": coerce_bool(_get("monitor.data_reconcile.enabled"), True),
        "cron": str(_get("monitor.data_reconcile.cron") or "0 3 * * 0"),
        "fix_safe": coerce_bool(_get("monitor.data_reconcile.fix_safe"), False),
        "lookback_days": max(1, coerce_int(_get("monitor.data_reconcile.lookback_days"), 30)),
        "stale_days": max(1, coerce_int(_get("monitor.data_reconcile.stale_days"), 30)),
        "sample_limit": max(1, coerce_int(_get("monitor.data_reconcile.sample_limit"), 10)),
        "announce_scan_limit": max(1, coerce_int(_get("monitor.data_reconcile.announce_scan_limit"), 5000)),
        # 归档管道 v2：孤儿扫描/外部送回需要库根与 inbox 根（只读解析，不创建目录）
        "library_root": str(cfg.get("storage.root_dir", "") or ""),
        "inbox_root": str(cfg.get("storage.inbox_dir", "") or ""),
        "announcement_raw_dir": str(cfg.get("announcement.raw_dir", "") or ""),
    }


def _apply_fix_safe(db: Any, settings: dict[str, Any], groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """可逆低风险修复（默认关闭）：仅标记 pending 的 `file_missing` reason，不删行。"""
    if not settings["fix_safe"]:
        return []
    drifted = {group["group"] for group in groups if group["drift"] > 0}
    if GROUP_PENDING_MISSING_UNMARKED not in drifted:
        return []
    from pilotstd.manager.pending_service import mark_missing_files

    try:
        stats = mark_missing_files(db)
    except Exception as exc:  # noqa: BLE001 - 修复失败要进报告，不阻断整份报告
        logger.warning("fix_safe mark_missing_files failed: %s", exc)
        return [{"action": "mark_missing_files", "ok": False, "reason": type(exc).__name__}]
    return [
        {
            "action": "mark_missing_files",
            "ok": True,
            "missing": int(stats.get("missing") or 0),
            "updated": int(stats.get("updated") or 0),
            "skipped": bool(stats.get("skipped")),
        }
    ]


def _severity(db_health: dict[str, Any], drift_total: int) -> str:
    """三档级别：库体积 error 最高，其次任意漂移/体积 warning。"""
    if db_health.get("level") == "error":
        return "error"
    if drift_total > 0 or db_health.get("level") == "warning":
        return "warning"
    return "ok"


def run_reconcile(
    db: Any = None, cfg: Any = None, now: str | None = None, fix_safe: bool | None = None
) -> dict[str, Any]:
    """执行四组对账并合并数据库体检，返回结构化报告（默认不写业务数据）。

    `fix_safe` 为 None 时按配置（`monitor.data_reconcile.fix_safe`，默认关闭）；
    显式传 True/False 可覆盖配置（离线脚本 `--fix-safe` 用）。
    """
    started = time.monotonic()
    settings = load_config(cfg)
    if fix_safe is not None:
        settings["fix_safe"] = bool(fix_safe)
    own_db = db is None
    target_db = _db() if own_db else db
    try:
        groups = run_all_checks(target_db, settings)
        db_health = collect_db_health(target_db, cfg)
        fixes = _apply_fix_safe(target_db, settings, groups)
        drift_total = sum(int(group["drift"]) for group in groups)
        db_path = str(getattr(target_db, "path", "") or "")
        data_dir = os.path.dirname(os.path.abspath(db_path)) if db_path else ""
        guard_checks = collect_guard_checks(
            target_db,
            library_root=str(settings.get("library_root") or ""),
            inbox_root=str(settings.get("inbox_root") or ""),
            data_dir=data_dir,
            db_path=db_path,
            announcement_raw_dir=str(settings.get("announcement_raw_dir") or ""),
            now=now,
            previous_report=load_latest_report(db=target_db),
        )
        return {
            "schema": REPORT_SCHEMA,
            "generated_at": now or iso_now(),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "drift_total": drift_total,
            "severity": _severity(db_health, drift_total),
            "groups": groups,
            "guard_checks": guard_checks,
            "db_health": db_health,
            "fixes": fixes,
        }
    finally:
        if own_db:
            target_db.close()


def store_report(report: dict[str, Any], db: Any = None, state_key: str = STATE_KEY) -> bool:
    """把报告 JSON 落到 `cache_config` 状态键（不是业务表）；失败返回 False 并留痕。"""
    own_db = db is None
    target_db = _db() if own_db else db
    try:
        payload = dict(report)
        payload["available"] = True
        target_db.execute(
            "INSERT OR REPLACE INTO cache_config (config_key, config_value, updated_at) "
            "VALUES (?, ?, datetime('now', 'localtime'))",
            (state_key, json.dumps(payload, ensure_ascii=False)),
        )
        return True
    except Exception as exc:  # noqa: BLE001 - 报告落盘失败不改变对账结论，但必须留痕
        logger.warning("data reconcile report save failed: %s", exc)
        return False
    finally:
        if own_db:
            target_db.close()


def load_latest_report(db: Any = None, state_key: str = STATE_KEY) -> dict[str, Any]:
    """读取最近一次报告；不存在/损坏返回 `{"available": False}`（API 只读入口）。"""
    own_db = db is None
    target_db = _db() if own_db else db
    try:
        row = target_db.fetchone("SELECT config_value FROM cache_config WHERE config_key=?", (state_key,))
    except Exception as exc:  # noqa: BLE001 - 只读接口降级为不可用，不抛给 admin 页面
        logger.warning("data reconcile report load failed: %s", exc)
        return {"available": False}
    finally:
        if own_db:
            target_db.close()
    if not row or not row.get("config_value"):
        return {"available": False}
    try:
        report = json.loads(str(row["config_value"]))
    except ValueError as exc:
        logger.warning("data reconcile report json invalid: %s", exc)
        return {"available": False}
    if not isinstance(report, dict):
        return {"available": False}
    report["available"] = True
    return report


def build_alert_payload(report: dict[str, Any]) -> dict[str, Any]:
    """从报告提取**一条汇总通知**的载荷（只含有漂移的组，最多 10 组）。"""
    groups = [
        {"key": str(group.get("group") or ""), "drift": int(group.get("drift") or 0)}
        for group in report.get("groups", [])
        if int(group.get("drift") or 0) > 0
    ][:10]
    db_health = report.get("db_health") or {}
    return {
        "drift_total": int(report.get("drift_total") or 0),
        "groups": groups,
        "db_size_mb": float(db_health.get("db_size_mb") or 0.0),
    }


def _send_alert(notification_mgr: Any, report: dict[str, Any]) -> bool:
    """经现有通知体系发 1 条汇总（`wechat` 为出厂默认渠道）；失败只留痕。"""
    if notification_mgr is None:
        return False
    db_health = report.get("db_health") or {}
    try:
        notification_mgr.send_event(
            "data_reconcile_alert",
            {
                "drift_total": int(report.get("drift_total") or 0),
                "groups": build_alert_payload(report)["groups"],
                "db_size_mb": float(db_health.get("db_size_mb") or 0.0),
            },
        )
        return True
    except Exception as exc:  # noqa: BLE001 - 通知失败不改变巡检结果，但不允许静默
        logger.warning("data reconcile alert send failed: %s", exc)
        return False


def run_scheduled(notification_mgr: Any = None, db: Any = None, cfg: Any = None) -> dict[str, Any]:
    """调度入口（每周日 03:00，必发汇总）：对账 → 落报告 → 有漂移/告警时发 1 条通知。"""
    report = run_reconcile(db=db, cfg=cfg)
    stored = store_report(report, db=db)
    alerted = False
    if report.get("severity") != "ok":
        alerted = _send_alert(notification_mgr, report)
    return {
        "generated_at": report.get("generated_at"),
        "drift_total": report.get("drift_total", 0),
        "severity": report.get("severity"),
        "stored": stored,
        "alerted": alerted,
    }


__all__ = [
    "ACTION_MISSING_CONFIRMED",
    "CONFIG_DEFAULTS",
    "DAILY_SCHEMA",
    "DAILY_THRESHOLDS",
    "GROUP_ANNOUNCE_MISSING_FILE",
    "GROUP_ANNOUNCE_UNPARSABLE",
    "GROUP_DISK_ORPHAN",
    "GROUP_DOC_INDEX_MISSING",
    "GROUP_DUPLICATE_SHA256",
    "GROUP_FAVORITE_DONE_INVALID",
    "GROUP_FAVORITE_ORPHAN",
    "GROUP_FAVORITE_STALE",
    "GROUP_FILE_INDEX_MISSING",
    "GROUP_PENDING_MISSING_UNMARKED",
    "GROUP_PENDING_NOT_CLOSED",
    "REPORT_SCHEMA",
    "STATE_KEY",
    "STATE_KEY_DAILY",
    "build_alert_payload",
    "build_group",
    "cleanup_missing_registrations",
    "load_config",
    "load_latest_report",
    "locate_missing_evidence",
    "mark_confirmed_missing",
    "run_daily_report",
    "run_reconcile",
    "run_scheduled",
    "run_scheduled_daily",
    "send_external_orphans",
    "store_report",
]
