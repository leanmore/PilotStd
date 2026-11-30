#!/usr/bin/env python3
"""离线运维：数据完整性漂移修复（**默认干跑**；`--apply` 必须显式 `--yes`，单事务 + 审计）。

**薄壳**：核心修复逻辑在 `pilotstd/monitor/data_repair.py`，本脚本只负责
「参数解析 / 只读连接 / 人读输出 / JSON 落盘 / 退出码」，与 admin API 的
`data_repair` 维护操作**共用同一实现**（`pilotstd/monitor/maintenance_ops.py`）。

修复语义见 `pilotstd/monitor/data_repair.py` 模块文档（只改指到已存在对象，
不删行、不改 status、不动 `file_index`）；安全语义：

- 未加 `--apply` 一律**干跑**：只 SELECT + 打印计划，并以 `PRAGMA query_only=ON` 兜底；
- `--apply` 必须同时给 `--yes`，否则拒绝（退出码 2）；所有 UPDATE 在**单事务**
  （`BEGIN IMMEDIATE`）内执行，任一失败 `ROLLBACK`；每行 UPDATE 校验 `rowcount==1`；
- 每次 apply 写一条 `audit_logs`（action=`DATA_RECONCILE_REPAIR`，detail 含完整
  before/after 计划），并可用 `--json` 另存同内容文件作为回滚依据；
- 幂等：修复后的数据再次运行不会产生新变更（计划为空）；计划为空时不写审计。

用法：

  python scripts/ops/data_reconcile_repair.py --db-path /app/data/pilotstd.db            # 干跑（默认）
  python scripts/ops/data_reconcile_repair.py --db-path /app/data/pilotstd.db --apply --yes --json /tmp/plan.json
  python scripts/ops/data_reconcile_repair.py --category favorite_done_path,favorite_orphan_record

退出码：0 = 执行完成（有无漂移均 0）；1 = 执行异常/已回滚；2 = 参数错误或安全闸拒绝。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pilotstd.monitor import data_repair  # noqa: E402

# 兼容既有测试/调用方的旧名：常量与私有函数名在 0.236.0 抽核后由 data_repair 提供
AUDIT_ACTION = data_repair.AUDIT_ACTION
AUDIT_RESOURCE = data_repair.AUDIT_RESOURCE
CATEGORIES = data_repair.CATEGORIES
_apply_plan = data_repair.apply_plan
_build_plan = data_repair.build_plan
_open_connection = data_repair.open_connection

logger = logging.getLogger("pilotstd.ops.data_reconcile_repair")
# 注：本脚本不写 task_execution_history（离线运维工具，无调度上下文）；
# 远程 admin API 路径（`pilotstd/monitor/maintenance_ops.py`）才落任务执行历史。


def _print_summary(result: dict[str, Any], dry_run: bool) -> None:
    """打印人读摘要：类别计数 + 变更计划 + 未决 + 观察。"""
    mode = "DRY-RUN" if dry_run else "APPLY"
    print(f"[{mode}] 修复计划: {len(result['plans'])} 项，未决 {len(result['unresolved'])} 项")
    for item in result["plans"]:
        for update in item["updates"]:
            print(
                f"  * {item['category']}: {update['table']}.{update['column']}"
                f" id={update['row_id']}: {update['old']} -> {update['new']}"
            )
    for row in result["unresolved"]:
        print(f"  ! 未决[{row['category']}] {json.dumps(row, ensure_ascii=False)}")
    for category, observed in result["observed"].items():
        if not observed.get("available"):
            print(f"  ? 观察[{category}] 不可用: {observed.get('error')}")
            continue
        print(
            f"  ~ 观察[{category}] checked={observed['checked']} drift={observed['drift']}"
            f" samples={observed.get('samples', 0)}"
        )


# ── 结果落盘与命令行参数 ─────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    """命令行参数：默认干跑；`--apply` 与 `--yes` 双闸。"""
    parser = argparse.ArgumentParser(description="数据完整性漂移修复（默认干跑，apply 需显式确认）")
    parser.add_argument("--db-path", default="", help="数据库文件路径（默认取应用数据目录）")
    parser.add_argument("--dry-run", action="store_true", help="只输出计划，不写库（默认行为）")
    parser.add_argument("--apply", action="store_true", help="执行修复（必须同时给 --yes）")
    parser.add_argument("--yes", action="store_true", help="显式确认执行 --apply")
    parser.add_argument(
        "--category",
        default="all",
        help="按类别选择：all 或逗号分隔的 " + ", ".join(CATEGORIES),
    )
    parser.add_argument("--json", default="", help="把计划/结果写到该 JSON 路径（含 before/after，可作回滚依据）")
    return parser


def _parse_categories(raw: str) -> list[str]:
    """解析 `--category`：all / 逗号分隔；未知类别抛 ValueError。"""
    text = str(raw or "all").strip()
    if text == "all":
        return list(data_repair.CATEGORIES)
    chosen = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [part for part in chosen if part not in data_repair.CATEGORIES]
    if unknown:
        raise ValueError(f"未知类别: {', '.join(unknown)}")
    return chosen


def _write_json(path: str, payload: dict[str, Any]) -> None:
    """把计划/结果写成 JSON（父目录不存在则创建）。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"JSON 已写入: {target}")


def main(argv: list[str] | None = None) -> int:
    """入口：计划 →（干跑打印）或（apply 单事务 + 审计）；返回退出码。"""
    args = build_parser().parse_args(argv)
    # 双闸：干跑与执行互斥；执行必须显式确认（防误写生产库）
    if args.apply and args.dry_run:
        print("[FAIL] --apply 与 --dry-run 互斥", file=sys.stderr)
        return 2
    if args.apply and not args.yes:
        print("[FAIL] --apply 必须同时给 --yes（防误写生产库）", file=sys.stderr)
        return 2
    try:
        categories = _parse_categories(args.category)
    except ValueError as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 2
    db_path = args.db_path
    if not db_path:
        from pilotstd.core.config import get_db_path

        db_path = get_db_path()
    if not os.path.exists(db_path):
        print(f"[FAIL] 数据库不存在: {db_path}", file=sys.stderr)
        return 2
    dry_run = not args.apply
    try:
        conn = _open_connection(db_path, write=args.apply)
        try:
            data_repair.install_deadline(conn, data_repair.DEFAULT_TIMEOUT_SECONDS * 10)
            plan = _build_plan(conn, categories)
            plan["db_path"] = db_path
            plan["dry_run"] = dry_run
            _print_summary(plan, dry_run)
            if dry_run:
                if args.json:
                    _write_json(args.json, plan)
                return 0
            result = _apply_plan(conn, plan)
            plan["result"] = result
            print(f"  已应用 {result['applied_rows']} 行，审计 log id={result['audit_log_id']}")
            if args.json:
                _write_json(args.json, plan)
            return 0
        finally:
            data_repair.clear_deadline(conn)
            conn.close()
    except Exception as exc:  # noqa: BLE001 - CLI 边界：打印后返回非零，异常路径已在事务内回滚
        logger.exception("data reconcile repair failed: %s", exc)
        print(f"[FAIL] 执行失败（已回滚）: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
