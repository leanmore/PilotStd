#!/usr/bin/env python3
"""GOV-12：`fetch_failures.created_at` 时区语义一次性修复（默认 dry-run，可回滚）。

本文件是**薄 CLI 壳**：分类/计划/apply/rollback 逻辑在
`pilotstd/monitor/fetch_failure_timestamps.py`（CLI 与 admin API 同源），这里只做参数解析、
整库备份、人读输出与退出码。生产执行前先 dry-run/副本库演练；生产窗口操作见
`docs/ops/repair-fetch-failure-timestamps.md`。

用法::

    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --json C:/Temp/plan.json
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --v73-offset +08:00 --apply
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --rollback <manifest.json>

默认只读；`--apply` 先复制整库备份再写 manifest + 单事务更新；`--rollback` 按 manifest 精确恢复。
不修改 schema/迁移版本或其它列/表；脚本不自动连接生产、无默认库路径。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pilotstd.monitor.fetch_failure_timestamps import (  # noqa: E402
    EXPLICIT_UTC_RE,
    NAIVE_RE,
    OFFSET_ARG_RE,
    OFFSET_RE,
    apply_plan,
    build_plan,
    next_manifest_path,
    normalize_v73_offset,
)
from pilotstd.monitor.fetch_failure_timestamps_rollback import (  # noqa: E402
    apply_rollback,
    build_rollback_plan,
    load_manifest,
)

# 保留旧模块级名称，避免历史调用方/测试因重构失去符号（值同源，不重复实现）。
_NAIVE_RE = NAIVE_RE
_OFFSET_RE = OFFSET_RE
_EXPLICIT_UTC_RE = EXPLICIT_UTC_RE
_OFFSET_ARG_RE = OFFSET_ARG_RE


def _connect(db_path: str) -> sqlite3.Connection:
    """只读/写都用的连接；apply/rollback 在 core 事务内提交。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _backup(db_path: str) -> str:
    """写库前复制整库；复制失败直接抛错，绝不在无备份时继续。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{db_path}.bak-{stamp}"
    shutil.copy2(db_path, target)
    return target


def _print_plan(plan: dict[str, Any]) -> None:
    """打印盘点与计划（前 20 条明细），作为人工窗口前的核对物。"""
    counts = plan.get("counts", {})
    offsets = plan.get("offset_histogram", {})
    items = plan.get("items", [])
    print(f"fetch_failures.created_at inventory: total={counts.get('total', 0)}")
    kinds = ", ".join(f"{k}={v}" for k, v in sorted(counts.items()) if k not in ("planned_updates", "total"))
    print("  kinds: " + kinds)
    if offsets:
        print(f"  non-UTC offsets: {json.dumps(offsets, ensure_ascii=False)}")
    # 未给 v73 偏移时不猜测：提示操作者用 --v73-offset 明确确认，避免按错误偏移改写。
    if plan.get("v73_offset") is None and counts.get("offset_needs_review"):
        print("  note: pass --v73-offset <±HH:MM> to treat rows with that offset as v73-mislabeled")
    print(f"  planned updates: {len(items)}")
    for item in items[:20]:
        print(f"  [{item['kind']}] id={item['id']}: {item['old']!r} -> {item['new']!r}")
    if len(items) > 20:
        print(f"  ... and {len(items) - 20} more (use --json for the full list)")


def _write_json(path: str, payload: dict[str, Any]) -> None:
    """输出 JSON 核对物；写失败会抛错，不静默丢计划。"""
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_plan(conn: sqlite3.Connection, db_path: str, args: argparse.Namespace) -> int:
    """dry-run 盘点或 --apply 写库（备份 + manifest + 单事务）。"""
    offset = normalize_v73_offset(args.v73_offset)
    plan = build_plan(conn, offset)
    plan["db_path"] = db_path
    _print_plan(plan)
    if args.json_path:
        _write_json(
            args.json_path,
            {
                "db": Path(db_path).name,
                "v73_offset": offset,
                "counts": plan["counts"],
                "offset_histogram": plan["offset_histogram"],
                "planned": [
                    {"id": item["id"], "old": item["old"], "new": item["new"], "kind": item["kind"]}
                    for item in plan["items"]
                ],
                "needs_review": plan["needs_review"],
            },
        )
    # 默认只读：没有 --apply 时立即返回，绝不写库。
    if not args.apply:
        print("dry-run only; re-run with --apply to write")
        return 0
    # 没有可改行时不写备份/清单，避免制造空操作记录（保持幂等）。
    if not plan["items"]:
        print("nothing to apply")
        return 0
    backup = _backup(db_path)
    manifest_path = next_manifest_path(db_path)
    result = apply_plan(
        conn,
        plan,
        audit_resource="CLI scripts/repair_fetch_failure_timestamps.py",
        manifest_path=manifest_path,
        write_audit=False,
    )
    print(f"backup: {backup}")
    print(f"manifest: {manifest_path}")
    print(f"applied: {result['applied_rows']} rows")
    return 0


def _run_rollback(conn: sqlite3.Connection, db_path: str, manifest_path: str) -> int:
    """读取 manifest 并恢复；库名不符/当前值不匹配都拒绝执行。"""
    name = Path(manifest_path).name
    _path, data = load_manifest(db_path, name)
    plan = build_rollback_plan(conn, name, data["rows"])
    result = apply_rollback(
        conn,
        plan,
        audit_resource="CLI scripts/repair_fetch_failure_timestamps.py --rollback",
        write_audit=False,
    )
    print(f"restored: {result['restored_rows']} rows")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：默认只读盘点；--apply 写库；--rollback manifest 恢复。"""
    parser = argparse.ArgumentParser(description="GOV-12 fetch_failures.created_at repair (dry-run default)")
    parser.add_argument("--db", required=True, help="path to pilotstd.db（显式必填，无默认库路径）")
    parser.add_argument("--apply", action="store_true", help="备份 + manifest 后写库（默认 dry-run）")
    parser.add_argument("--rollback", metavar="MANIFEST", help="按 manifest 精确回滚")
    parser.add_argument("--v73-offset", help="v73 运行机本地偏移（如 +08:00）；仅匹配该偏移才按误标修复")
    parser.add_argument("--json", dest="json_path", help="把盘点/计划写成 JSON")
    args = parser.parse_args(argv)
    db_path = str(Path(args.db).expanduser().resolve())
    # --db 必填真实路径：避免把生产库当成默认参数误操作。
    if not Path(db_path).exists():
        print(f"db not found: {db_path}", file=sys.stderr)
        return 2
    if args.apply and args.rollback:
        print("--apply and --rollback are mutually exclusive", file=sys.stderr)
        return 2
    # 偏移格式显式校验：含糊的时区名无法可靠匹配 v73 追加的偏移；非法即拒绝，避免误改。
    if args.v73_offset is not None and not _OFFSET_ARG_RE.match(args.v73_offset):
        print(f"invalid --v73-offset: {args.v73_offset!r} (expect ±HH:MM)", file=sys.stderr)
        return 2
    conn = _connect(db_path)
    try:
        if args.rollback:
            return _run_rollback(conn, db_path, args.rollback)
        return _run_plan(conn, db_path, args)
    # CLI 兜底：任何失败打印原因后以 2 退出，既不静默也不让半截写入当作成功。
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
