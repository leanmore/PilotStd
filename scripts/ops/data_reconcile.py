#!/usr/bin/env python3
"""离线运维：数据完整性对账 + SQLite 增长体检（默认只读）。

与容器内周巡检（`docker/scheduler.py` 每周日 03:00 → `pilotstd/monitor/data_reconcile.py`）
使用**同一实现**，区别只在触发方式与落盘策略：

- `--dry-run`：**零写入**（不落报告、不做任何修复），只打印/输出报告；
- 默认（不加 `--dry-run`）：执行对账并把最近报告落 `cache_config` 的状态键
  `monitor_state.data_reconcile_report`，不改业务表；
- `--fix-safe`：显式打开可逆低风险修复（仅把"文件已丢失"的 pending 行标
  `reason='file_missing'`，不删行/不改 status）；与 `--dry-run` 互斥；
- `--vacuum`：手动 `VACUUM`（**唯一写库操作**，不在 cron 自动跑）。守卫：备份目录至少
  一个 `.bak`、能拿到写锁（无长事务）；不满足即拒绝并退出 1。

用法：
  python scripts/ops/data_reconcile.py --dry-run
  python scripts/ops/data_reconcile.py --dry-run --json /tmp/reconcile.json
  python scripts/ops/data_reconcile.py --db-path /app/data/pilotstd.db --fix-safe
  python scripts/ops/data_reconcile.py --db-path /app/data/pilotstd.db --vacuum

退出码：0 = 执行完成（漂移数量看报告，不作为失败）；1 = 执行异常或 VACUUM 守卫拒绝；
2 = 参数冲突（`--dry-run` 与 `--fix-safe` 同时给出）。
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 依赖应用包：与容器内周巡检共用同一实现，避免"离线脚本与容器行为不一致"。
# 只读路径（对账/体检）不写业务表；写路径仅 `--vacuum` 与报告落库（状态键，不是业务表）。
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.monitor.data_reconcile import (  # noqa: E402
    run_reconcile,
    store_report,
)
from pilotstd.monitor.db_health import vacuum_database  # noqa: E402

# 运维日志统一走 `stderr`（人读摘要走 `stdout`），便于 `--json` 输出被机器直接消费。
logger = logging.getLogger("pilotstd.ops.data_reconcile")


def build_parser() -> argparse.ArgumentParser:
    """构造命令行参数（运维手工执行，全部可选）。"""
    parser = argparse.ArgumentParser(description="数据完整性对账 + SQLite 增长体检（离线运维）")
    parser.add_argument("--db-path", default="", help="数据库文件路径（默认取应用数据目录）")
    parser.add_argument("--dry-run", action="store_true", help="零写入：不落报告、不做修复")
    parser.add_argument("--fix-safe", action="store_true", help="可逆低风险修复（默认关闭）")
    parser.add_argument("--vacuum", action="store_true", help="手动 VACUUM（需备份存在且无长事务）")
    parser.add_argument("--json", default="", help="把结构化报告写到该路径")
    return parser


def _resolve_db_path(explicit: str) -> str:
    """解析数据库路径：显式参数优先，否则取应用默认数据目录。"""
    if explicit:
        return explicit
    from pilotstd.core.config import get_db_path

    return get_db_path()


def _print_summary(report: dict) -> None:
    """打印人读摘要（组名 + 漂移数 + 样例）。"""
    print(
        "数据对账完成: drift_total={drift_total} severity={severity} duration={duration_ms}ms".format(
            drift_total=report.get("drift_total"),
            severity=report.get("severity"),
            duration_ms=report.get("duration_ms"),
        )
    )
    for group in report.get("groups", []):
        state = "SKIP" if group.get("skipped") else ("DRIFT" if group.get("drift") else "OK")
        print(
            "  [{state}] {group} ({relation}): checked={checked} drift={drift}{trunc}".format(
                state=state,
                group=group.get("group"),
                relation=group.get("relation"),
                checked=group.get("checked"),
                drift=group.get("drift"),
                trunc=" (truncated)" if group.get("truncated") else "",
            )
        )
        for sample in group.get("samples", []):
            print(f"    - {sample}")
    db_health = report.get("db_health") or {}
    print(
        "  db: {size} MB (warn={warn} / critical={critical}, level={level})".format(
            size=db_health.get("db_size_mb"),
            warn=db_health.get("warn_mb"),
            critical=db_health.get("critical_mb"),
            level=db_health.get("level"),
        )
    )
    for fix in report.get("fixes", []):
        print(f"  fix: {fix}")


def _write_json(path: str, report: dict) -> None:
    """把报告写成 JSON 文件（父目录不存在则创建）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"报告已写入: {target}")


def main(argv: list[str] | None = None) -> int:
    """入口：对账/体检/VACUUM 三选一，返回退出码。"""
    args = build_parser().parse_args(argv)
    if args.dry_run and args.fix_safe:
        print("[FAIL] --dry-run 与 --fix-safe 互斥（dry-run 不允许任何写入）", file=sys.stderr)
        return 2
    db_path = _resolve_db_path(args.db_path)
    db = Database(db_path)
    try:
        if args.vacuum:
            result = vacuum_database(db.path)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result.get("ok") else 1
        fix_safe = True if args.fix_safe else None
        report = run_reconcile(db=db, fix_safe=fix_safe)
        if not args.dry_run:
            report["stored"] = store_report(report, db=db)
        _print_summary(report)
        if args.json:
            _write_json(args.json, report)
        return 0
    except Exception as exc:  # noqa: BLE001 - CLI 边界：打印栈信息并返回非零，便于 cron/人工判读
        logger.exception("data reconcile offline run failed: %s", exc)
        print(f"[FAIL] 执行失败: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
