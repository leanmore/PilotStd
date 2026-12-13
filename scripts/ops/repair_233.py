#!/usr/bin/env python3
"""离线运维：233 漂移定点修复（**默认干跑**；`--apply` 才写库，先审计后更新）。

薄壳：核心逻辑在 `pilotstd/manager/repair_233.py`。两组目标与周巡检同口径：

- `pending_missing_unmarked`：`pending_lookup` 有 `file_path` 但文件已丢失、尚未标
  `reason='file_missing'` 的行（2026-12-09 部署对账 232 行）→ 只改 `reason`，不改状态、不删行；
- `favorite_stale_non_terminal`：目标收藏下载行（默认 `id=123`）→
  `status='abandoned'`、`reason_code='no_adapter_for_type'`，只改这一行。

安全语义：干跑只读（`PRAGMA query_only=ON` 兜底）；`--apply` 每组先写域审计再更新，
审计写失败立即中止且该组不更新；幂等（第二次应用计划为 0、不写审计）。

**必须在与周巡检相同的容器/挂载/工作目录下执行**：缺件判定用 `os.path.exists`，
路径口径与 `/api/monitor/data-reconcile` 必须一致，否则同一批数据会得出不同结论。
本脚本不自动运行，也不写 `task_execution_history`（离线运维无调度上下文）。

用法：

  python scripts/ops/repair_233.py                                   # 干跑（默认）
  python scripts/ops/repair_233.py --db /app/data/pilotstd.db --apply
  python scripts/ops/repair_233.py --favorite-id 123 --stale-days 30 --json

退出码：0 = 完成（干跑输出计划；应用后漂移为 0）；1 = 执行失败或应用后仍有漂移；
2 = 参数错误或数据库不存在。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# 修复核心在管理器层；本脚本只做参数解析、只读/写库连接与人读输出
from pilotstd.manager.repair_233 import (  # noqa: E402
    DEFAULT_FAVORITE_ID,
    DEFAULT_STALE_DAYS,
    DRIFT_KEYS,
    apply_233,
    preview_233,
)
from pilotstd.monitor.data_repair import (  # noqa: E402
    DEFAULT_TIMEOUT_SECONDS,
    clear_deadline,
    install_deadline,
    open_connection,
)


# ── 参数：默认干跑，写库必须显式 `--apply` ─────────────────────────
def build_parser() -> argparse.ArgumentParser:
    """命令行参数：默认干跑，`--apply` 显式写库。"""
    parser = argparse.ArgumentParser(description="233 漂移定点修复（默认干跑，--apply 才写库）")
    parser.add_argument("--db", default="", help="数据库文件路径（默认取应用数据目录）")
    parser.add_argument("--apply", action="store_true", help="执行修复（先写审计再更新）")
    parser.add_argument(
        "--favorite-id",
        type=int,
        default=DEFAULT_FAVORITE_ID,
        help=f"目标收藏下载行编号（默认 {DEFAULT_FAVORITE_ID}）",
    )
    parser.add_argument(
        "--stale-days",
        type=int,
        default=DEFAULT_STALE_DAYS,
        help=f"非终态停滞判定天数（默认 {DEFAULT_STALE_DAYS}，与周巡检默认值一致）",
    )
    parser.add_argument("--json", action="store_true", help="只输出单条 JSON（供自动化消费）")
    return parser


def _drift_line(label: str, drift: dict[str, int]) -> str:
    """把一组漂移计数排成一行（键名与周巡检报告同名，便于对照）。"""
    parts = [f"{key}={int(drift.get(key, 0))}" for key in DRIFT_KEYS]
    return f"{label}: " + " ".join(parts) + f" 合计={int(drift.get('total', 0))}"


def _print_summary(result: dict[str, Any], applied: bool) -> None:
    """打印人读摘要：两组计划/结果 + 修复前后漂移。"""
    mode = "APPLY" if applied else "DRY-RUN"
    pending = result["pending"]
    favorite = result["favorite"]
    actions = "、".join(result["audit"]["actions"]) or "无"
    print("=" * 64)
    print(f"233 漂移修复 [{mode}]  审计动作: {actions}")
    print("=" * 64)
    print(
        f"pending_lookup 待标记: 计划 {pending['would_update']} 行，实际更新 {pending['updated']} 行"
        f"（pending 总数 {pending['checked']}，reason={pending['reason']}）"
    )
    ids = pending["ids"]
    if ids:
        print(f"  目标编号区间: {ids[0]} ~ {ids[-1]}（共 {len(ids)} 个）")
    print(
        f"favorite_downloads id={favorite['id']}: 计划 {favorite['would_update']} 行，"
        f"实际更新 {favorite['updated']} 行 -> {favorite['status']}/{favorite['reason_code']}"
        f"（原状态 {favorite['previous_status']}）" + ("" if favorite["exists"] else "  [该行不存在]")
    )
    print(_drift_line("修复前漂移", result["drift_before"]))
    after_label = "修复后漂移" if applied else "修复后漂移（预测）"
    print(_drift_line(after_label, result["drift_after"]))
    if result["audit"]["ids"]:
        print(f"审计编号: {result['audit']['ids']}")
    if not applied:
        print("提示: 加 --apply 才写库（先审计，审计失败不更新）")


# ── 入口：只读路径与写库路径共用同一实现 ───────────────────────────
def main(argv: list[str] | None = None) -> int:
    """入口：干跑打印计划；`--apply` 执行并复核漂移；返回退出码。"""
    args = build_parser().parse_args(argv)
    db_path = args.db
    if not db_path:
        from pilotstd.core.config import get_db_path

        db_path = get_db_path()
    if not Path(db_path).is_file():
        print(f"[FAIL] 数据库不存在: {db_path}", file=sys.stderr)
        return 2
    try:
        # 干跑用只读连接（`query_only` 兜底），写库连接只在 `--apply` 时打开
        conn = open_connection(db_path, write=args.apply)
        try:
            install_deadline(conn, DEFAULT_TIMEOUT_SECONDS * 5)
            if args.apply:
                result = apply_233(conn, favorite_id=args.favorite_id, stale_days=args.stale_days)
            else:
                result = preview_233(conn, favorite_id=args.favorite_id, stale_days=args.stale_days)
        finally:
            clear_deadline(conn)
            conn.close()
    except Exception as exc:  # noqa: BLE001 - 命令行边界：打印失败原因并返回非零
        print(f"[FAIL] 执行失败: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_summary(result, applied=args.apply)
    # 应用后漂移未清零即非零退出，便于运维流水线判定
    if args.apply and int(result["drift_after"].get("total", 0)) > 0:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
