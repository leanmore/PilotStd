# 模块：项目/监控//数据库健康脚本
"""SQLite 增长治理：只读体检 + 手动 `VACUUM`（安全守卫）。

## 为什么需要

`notification_log` / `audit_logs` / `pipeline_runs` 等表随运行时间单调增长，库文件
会缓慢撑大；而 `VACUUM` 是一次**全库重写**（持有写锁、需要临时空间），既不能放进
每周 cron 自动跑，也不能在长事务/无备份时贸然执行。

## 本模块的边界

1. `collect_db_health()`：**只读**。统计库文件体积（主文件 + `-wal` + `-shm`）、
   各表行数 Top N、四类留存表的保留期概览，并按 `monitor.db_size.*` 阈值给
   `ok / warning / error` 三档告警级别。只发 SELECT / PRAGMA。
2. `vacuum_database()`：**唯一写操作**，但只由 admin 端点
   `POST /api/monitor/db-health/vacuum` 或运维脚本 `scripts/ops/data_reconcile.py --vacuum`
   手动触发；`docker/scheduler.py` **不**注册自动 VACUUM。执行前置守卫：
   - 备份存在（默认 `<db 目录>/backups/*.bak` 至少一个）；
   - 能拿到写锁（`BEGIN IMMEDIATE` 探测无长事务），否则以 `db_busy` 拒绝；
   - VACUUM 自身失败（如仍有读事务）以 `vacuum_failed:<类型>` 返回，不掩盖。

## 配置键（`pilotstd/core/config/defaults.py` 同步登记）

- `monitor.db_size.warn_mb`（默认 500）：超过即 `warning`；
- `monitor.db_size.critical_mb`（默认 1024）：超过即 `error`；
- `monitor.db_size.top_n`（默认 10）：行数 Top 表数量。
"""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from typing import Any

from pilotstd.core.time_utils import iso_now

logger = logging.getLogger("pilotstd.monitor.db_health")

CONFIG_DEFAULTS: dict[str, Any] = {
    "monitor.db_size.warn_mb": 500,
    "monitor.db_size.critical_mb": 1024,
    "monitor.db_size.top_n": 10,
}

# 留存概览：表名 → (时间列, 保留期配置键, 默认天数)。
# 时间列为空表示该表没有可判定的时间轴，只统计总行数（如按需创建的 query_metrics）。
# 保留天数与定时清理（`docker/scheduler.py::_cleanup_retention`）使用同一组配置键，
# 本模块只做**只读概览**，不触发任何清理（清理仍由既有 retention_cleanup 负责）。
RETENTION_SPECS: dict[str, tuple[str, str, int]] = {
    "notification_log": ("sent_at", "notification.log_retention_days", 30),
    "audit_logs": ("timestamp", "audit.retention_days", 180),
    "pipeline_runs": ("created_at", "pipeline.retention_days", 90),
    "query_metrics": ("", "", 0),
}

BACKUP_SUFFIX = ".bak"


def coerce_int(value: Any, default: int) -> int:
    """宽松转 int（配置可能被写成字符串）；非整数字面量回落默认值。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    try:
        return int(text)
    except ValueError:
        logger.warning("db health config not an int, fallback to %s: %r", default, value)
        return default


def coerce_float(value: Any, default: float) -> float:
    """宽松转 float；非数字字面量回落默认值。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value or "").strip()
    try:
        return float(text)
    except ValueError:
        logger.warning("db health config not a number, fallback to %s: %r", default, value)
        return default


def coerce_bool(value: Any, default: bool) -> bool:
    """宽松转 bool（接受 `true/false` 字符串，与 `cache_config` 的存储口径一致）。"""
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def load_db_config(cfg: Any = None) -> dict[str, Any]:
    """读取 `monitor.db_size.*`（缺键/非法值走默认值）。"""
    if cfg is None:
        from pilotstd.core.config import ConfigManager

        cfg = ConfigManager()
    warn_mb = coerce_float(cfg.get("monitor.db_size.warn_mb", CONFIG_DEFAULTS["monitor.db_size.warn_mb"]), 500.0)
    critical_mb = coerce_float(
        cfg.get("monitor.db_size.critical_mb", CONFIG_DEFAULTS["monitor.db_size.critical_mb"]), 1024.0
    )
    if critical_mb < warn_mb:
        critical_mb = warn_mb
    return {
        "warn_mb": warn_mb,
        "critical_mb": critical_mb,
        "top_n": max(1, coerce_int(cfg.get("monitor.db_size.top_n", CONFIG_DEFAULTS["monitor.db_size.top_n"]), 10)),
    }


def file_size_mb(db_path: str) -> float:
    """库文件占用（主文件 + WAL + SHM），单位 MB。路径不存在按 0 计。

    WAL 模式下刚写完的数据可能还只在 `-wal` 里，只看主文件会低估当前占用；
    `-shm` 是共享内存索引文件，通常很小但属于同一库的运行时占用，一并计入。
    """
    total = 0
    for suffix in ("", "-wal", "-shm"):
        candidate = f"{db_path}{suffix}"
        if os.path.isfile(candidate):
            total += os.path.getsize(candidate)
    return round(total / (1024 * 1024), 2)


def _quote_table(name: str) -> str:
    """把表名包成双引号标识符（名字来自 `sqlite_master`，仍做转义防御）。"""
    return '"' + name.replace('"', '""') + '"'


def _table_names(db: Any) -> list[str]:
    """列出业务表（排除 `sqlite_*` 内部表）。

    表名来自 `sqlite_master` 而非硬编码清单：新增迁移表自动纳入行数统计，
    不需要每次加表都改本模块（避免"统计口径随迁移漂移"）。
    """
    rows = db.fetchall(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
    return sorted(str(row["name"]) for row in rows)


# 行数查询对每张表都执行一次 `COUNT(*)`：周巡检可接受（一次约 1 秒级），
# 但不在 API 高频路径上调用；`GET /api/monitor/db-health` 也只在 admin 手动查看时触发。
def _table_counts(db: Any, top_n: int) -> dict[str, Any]:
    """统计每张表行数，返回 Top N / 表数量 / 总行数。"""
    counts: list[dict[str, Any]] = []
    for name in _table_names(db):
        row = db.fetchone(f"SELECT COUNT(*) AS c FROM {_quote_table(name)}")  # noqa: S608 - 表名来自 sqlite_master
        counts.append({"table": name, "rows": int(row["c"]) if row else 0})
    counts.sort(key=lambda item: int(item["rows"]), reverse=True)
    return {
        "top": counts[:top_n],
        "table_count": len(counts),
        "total_rows": sum(int(item["rows"]) for item in counts),
    }


def _retention_of_table(db: Any, name: str, spec: tuple[str, str, int], cfg: Any = None) -> dict[str, Any]:
    """单表留存概览：总行数 + 最早/最新时间 + 超保留期行数。"""
    column, days_key, default_days = spec
    total = db.fetchone(f"SELECT COUNT(*) AS c FROM {_quote_table(name)}")  # noqa: S608 - 表名来自白名单常量
    result: dict[str, Any] = {"table": name, "rows": int(total["c"]) if total else 0}
    if not column:
        return result
    if days_key:
        source = cfg
        if source is None:
            from pilotstd.core.config import ConfigManager

            source = ConfigManager()
        days = coerce_int(source.get(days_key, default_days), default_days)
    else:
        days = default_days
    bound = db.fetchone(
        f"SELECT MIN({column}) AS oldest, MAX({column}) AS newest FROM {_quote_table(name)}"  # noqa: S608
    )
    result.update(
        {
            "retention_days": days,
            "oldest": (bound or {}).get("oldest"),
            "newest": (bound or {}).get("newest"),
        }
    )
    if days > 0:
        over = db.fetchone(
            f"SELECT COUNT(*) AS c FROM {_quote_table(name)} "  # noqa: S608
            f"WHERE datetime({column}) < datetime('now', ?)",
            (f"-{days} days",),
        )
        result["over_retention"] = int(over["c"]) if over else 0
    return result


def _retention_overview(db: Any, cfg: Any = None) -> list[dict[str, Any]]:
    """四类留存表的保留期概览；缺表/缺列逐表降级为 `error` 条目（不静默）。"""
    existing = set(_table_names(db))
    overview: list[dict[str, Any]] = []
    for name, spec in RETENTION_SPECS.items():
        if name not in existing:
            overview.append({"table": name, "exists": False})
            continue
        try:
            entry = _retention_of_table(db, name, spec, cfg)
        except Exception as exc:  # noqa: BLE001 - 单表失败不拖垮整份体检，但必须留痕
            logger.warning("db retention check failed (%s): %s", name, exc)
            overview.append({"table": name, "exists": True, "error": type(exc).__name__})
            continue
        entry["exists"] = True
        overview.append(entry)
    return overview


def collect_db_health(db: Any, cfg: Any = None) -> dict[str, Any]:
    """只读数据库体检：体积 / 表行数 Top / 留存概览 / 阈值告警级别。

    阈值口径：`db_size_mb >= critical_mb` → `error`；`>= warn_mb` → `warning`；
    否则 `ok`。`db_size_mb` 含 WAL/SHM（只看主文件会低估运行期占用）。
    """
    settings = load_db_config(cfg)
    db_path = str(getattr(db, "path", "") or "")
    size_mb = file_size_mb(db_path) if db_path else 0.0
    if size_mb >= float(settings["critical_mb"]):
        level = "error"
    elif size_mb >= float(settings["warn_mb"]):
        level = "warning"
    else:
        level = "ok"
    return {
        "generated_at": iso_now(),
        "db_path": db_path,
        "db_size_mb": size_mb,
        "warn_mb": settings["warn_mb"],
        "critical_mb": settings["critical_mb"],
        "level": level,
        "tables": _table_counts(db, int(settings["top_n"])),
        "retention": _retention_overview(db, cfg),
    }


def _list_backups(backup_dir: str) -> list[str]:
    """列出备份目录下的 `.bak` 文件；目录不可读时告警并返回空（不静默）。"""
    if not os.path.isdir(backup_dir):
        return []
    try:
        names = os.listdir(backup_dir)
    except OSError as exc:
        logger.warning("backup dir unreadable: %s (%s)", backup_dir, exc)
        return []
    return sorted(name for name in names if name.endswith(BACKUP_SUFFIX))


def vacuum_database(
    db_path: str,
    backup_dir: str | None = None,
    lock_timeout_ms: int = 3000,
) -> dict[str, Any]:
    """手动 `VACUUM`（唯一写操作）；守卫不满足即拒绝，返回结构化结果。

    参数：`db_path` 数据库文件；`backup_dir` 备份目录（默认 `<db 目录>/backups`）；
    `lock_timeout_ms` 探测写锁的等待上限（测试可调小以验证 `db_busy`）。

    三步守卫（任一失败都不执行 VACUUM）：
    1. 文件存在；
    2. 备份目录至少一个 `.bak`（VACUUM 是全库重写，无备份不得执行）；
    3. `BEGIN IMMEDIATE` + `ROLLBACK` 能拿到写锁（说明无长事务/无并发写者）。
    VACUUM 自身失败（如仍有读事务）以 `vacuum_failed:<类型>` 返回，不伪装成功。
    """
    result: dict[str, Any] = {
        "ok": False,
        "reason": "",
        "db_path": db_path,
        "size_before_mb": 0.0,
        "size_after_mb": 0.0,
        "duration_ms": 0,
        "backup_dir": backup_dir or os.path.join(os.path.dirname(db_path), "backups"),
    }
    if not os.path.isfile(db_path):
        result["reason"] = "db_missing"
        return result
    backups = _list_backups(str(result["backup_dir"]))
    if not backups:
        result["reason"] = "backup_missing"
        return result
    result["backup_count"] = len(backups)
    result["newest_backup"] = backups[-1]
    result["size_before_mb"] = file_size_mb(db_path)
    conn = sqlite3.connect(db_path, timeout=max(0.05, lock_timeout_ms / 1000))
    try:
        conn.execute(f"PRAGMA busy_timeout={max(50, int(lock_timeout_ms))}")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError:
            result["reason"] = "db_busy"
            return result
        started = time.monotonic()
        conn.execute("VACUUM")
        conn.commit()
        result["size_after_mb"] = file_size_mb(db_path)
        result["duration_ms"] = int((time.monotonic() - started) * 1000)
        result["ok"] = True
    except sqlite3.Error as exc:
        logger.warning("VACUUM failed: %s", exc)
        result["reason"] = f"vacuum_failed:{type(exc).__name__}"
        return result
    finally:
        conn.close()
    return result


__all__ = [
    "CONFIG_DEFAULTS",
    "RETENTION_SPECS",
    "collect_db_health",
    "coerce_bool",
    "coerce_float",
    "coerce_int",
    "file_size_mb",
    "load_db_config",
    "vacuum_database",
]
