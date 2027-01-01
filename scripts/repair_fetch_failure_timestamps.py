#!/usr/bin/env python3
"""GOV-12：`fetch_failures.created_at` 时区语义一次性修复（默认 dry-run，可回滚）。

背景
----
`fetch_failures` 的三个写入点历史上都省略 `created_at`，由 SQLite `CURRENT_TIMESTAMP`
写入 `YYYY-MM-DD HH:MM:SS`（实际是 UTC 墙上时间、无偏移）。v73 迁移把所有无偏移
时间按运行机本地时区补了偏移，于是这些 UTC 墙上时间被误标成“本地时间”：
例如真实 `10:00 UTC` 被存成 `…T10:00:00+08:00`（显示成 10:00 本地，实际应为 18:00）。

现在三个写入点都显式写 `+00:00`；本脚本只修**历史行**，且必须先在副本库演练：

- `YYYY-MM-DD HH:MM:SS`（naive UTC）  → `YYYY-MM-DDTHH:MM:SS+00:00`（墙上时间不变，补显式 UTC）；
- `…T…+OFFSET` 且 OFFSET == `--v73-offset` → `…T…+00:00`（同一墙上时间，去掉 v73 误标偏移）；
- 显式 UTC（`+00:00` / `Z`）、无法解析/其它偏移的行**不改**，留给人工核对；
- 新的写入端已写 `+00:00`，不会再被本脚本命中（幂等）。

回滚
----
`--apply` 会先复制整库备份（`<db>.bak-<stamp>`）再写 manifest（`<db>.repair-<stamp>.json`）。
`--rollback <manifest>` 先校验每行当前值仍等于 manifest 的 new，全部吻合才恢复 old；
任一不吻合则整体拒绝、不写任何行（避免在已变化的数据上盲目回滚）。

用法::

    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --json C:/Temp/plan.json
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --v73-offset +08:00 --apply
    python scripts/repair_fetch_failure_timestamps.py --db data/pilotstd.db --rollback <manifest.json>

生产执行需窗口；本脚本不自动连接生产库、不设默认库路径。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

# SQLite CURRENT_TIMESTAMP 的 naive UTC 形态（补 +00:00，不改墙上时间）。
_NAIVE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})$")
# T 分隔带偏移：v73 追加的本地偏移或显式偏移，按偏移值区分是否可按 v73 误标修复。
_OFFSET_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})([+-]\d{2}:\d{2})$")
# 显式 UTC 的两种可接受写法（含小数秒与 Z），视为已正确、无需改写。
_EXPLICIT_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$")
# 操作者传入的 v73 运行机偏移，只接受 ±HH:MM，避免含糊时区名导致误判。
_OFFSET_ARG_RE = re.compile(r"^[+-](?:0\d|1[0-4]):[0-5]\d$")


@dataclass
class RowPlan:
    """一条历史时间行的分类与新值（new 为 None 表示不改写）。"""

    kind: str
    row_id: int
    old: str | None
    new: str | None


def _connect(db_path: str) -> sqlite3.Connection:
    """只读打开无需 commit；这里用普通连接，apply/rollback 才在事务内写。"""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def classify_value(value: Any, v73_offset: str | None) -> tuple[str, str | None]:
    """按取值形态分类；返回 (kind, 新值或 None)，不访问/不修改数据库。"""
    text = "" if value is None else str(value).strip()
    # 空值不参与修复，保持原样，避免把 NULL/空串改写成伪造时间。
    if not text:
        return "empty", None
    naive = _NAIVE_RE.match(text)
    if naive:
        # SQLite 写入的 UTC naive：只补显式 +00:00，墙上时间不变。
        return "naive_utc", f"{naive.group(1)}T{naive.group(2)}+00:00"
    off = _OFFSET_RE.match(text)
    if off:
        wall, offset = off.group(1), off.group(2)
        # 已是显式 UTC，无需改写（幂等）。
        if offset == "+00:00":
            return "explicit_utc", None
        # 仅当操作者确认 v73 运行机偏移时才按误标改写，避免误伤真实本地时间。
        if v73_offset is not None and offset == v73_offset:
            return "v73_mislabeled", f"{wall}+00:00"
        return "offset_needs_review", None
    if _EXPLICIT_UTC_RE.match(text):
        return "explicit_utc", None
    return "unparseable", None


def scan_plans(conn: sqlite3.Connection, v73_offset: str | None) -> list[RowPlan]:
    """只读扫描全表，返回每行分类与新值；不写库。"""
    rows = conn.execute("SELECT id, created_at FROM fetch_failures ORDER BY id").fetchall()
    plans: list[RowPlan] = []
    for row in rows:
        old = row["created_at"]
        kind, new = classify_value(old, v73_offset)
        plans.append(RowPlan(kind=kind, row_id=int(row["id"]), old=old, new=new))
    return plans


def summarize(plans: list[RowPlan]) -> tuple[dict[str, int], dict[str, int]]:
    """统计分类计数与非 UTC 偏移直方图（供操作者在窗口前核对）。"""
    counts: dict[str, int] = {}
    offsets: dict[str, int] = {}
    for plan in plans:
        counts[plan.kind] = counts.get(plan.kind, 0) + 1
        matched = _OFFSET_RE.match((plan.old or "").strip())
        # 只统计显式非 UTC 偏移，便于识别 v73 运行机偏移；+00:00 已正确不列入。
        if matched and matched.group(2) != "+00:00":
            offsets[matched.group(2)] = offsets.get(matched.group(2), 0) + 1
    return counts, dict(sorted(offsets.items()))


def apply_repairs(conn: sqlite3.Connection, plans: list[RowPlan]) -> int:
    """按计划改写；带旧值条件防并发变更，任一失败整体回滚（单事务）。"""
    todo = [p for p in plans if p.new is not None]
    # 无计划行直接返回，避免生成空备份/空事务；保持幂等。
    if not todo:
        return 0
    updated = 0
    try:
        for plan in todo:
            cur = conn.execute(
                "UPDATE fetch_failures SET created_at=? WHERE id=? AND created_at IS ?",
                (plan.new, plan.row_id, plan.old),
            )
            # 旧值不匹配说明扫描后有人改过该行：整体放弃，避免覆盖新数据。
            if cur.rowcount != 1:
                raise RuntimeError(f"row id={plan.row_id} changed since scan; abort")
            updated += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return updated


def rollback_repairs(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> int:
    """校验全部当前值等于 new 后再恢复 old；任一不符则整体拒绝、不写任何行。"""
    problems: list[str] = []
    for item in rows:
        current = conn.execute(
            "SELECT created_at FROM fetch_failures WHERE id=?", (int(item["id"]),)
        ).fetchone()
        value = None if current is None else current["created_at"]
        if current is None or value != item["new"]:
            problems.append(f"id={item['id']}: expected {item['new']!r}, found {value!r}")
    # 先全量校验再写：部分恢复会让数据落在半修复状态，代价高于直接拒绝。
    if problems:
        raise RuntimeError("manifest does not match current rows; nothing restored:\n" + "\n".join(problems[:20]))
    try:
        for item in rows:
            cur = conn.execute(
                "UPDATE fetch_failures SET created_at=? WHERE id=? AND created_at=?",
                (item["old"], int(item["id"]), item["new"]),
            )
            # 回滚时行已被并发改动：立即中止并整体回滚，避免用旧值覆盖新数据。
            if cur.rowcount != 1:
                raise RuntimeError(f"row id={item['id']} changed during rollback; abort")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return len(rows)


def _backup(db_path: str) -> str:
    """写库前复制整库；复制失败直接抛错，绝不在无备份时继续。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = f"{db_path}.bak-{stamp}"
    shutil.copy2(db_path, target)
    return target


def _manifest_path(db_path: str, stamp: str) -> str:
    """manifest 与库同目录，便于按库归档与回滚时定位。"""
    return f"{db_path}.repair-{stamp}.json"


def _print_plan(
    plans: list[RowPlan], counts: dict[str, int], offsets: dict[str, int], v73_offset: str | None
) -> None:
    """打印盘点与计划（前 20 条明细），作为人工窗口前的核对物。"""
    todo = [p for p in plans if p.new is not None]
    print(f"fetch_failures.created_at inventory: total={len(plans)}")
    print("  kinds: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    if offsets:
        print(f"  non-UTC offsets: {json.dumps(offsets, ensure_ascii=False)}")
    # 未给 v73 偏移时不猜测：提示操作者用 --v73-offset 明确确认，避免按错误偏移改写。
    if v73_offset is None and counts.get("offset_needs_review"):
        print("  note: pass --v73-offset <±HH:MM> to treat rows with that offset as v73-mislabeled")
    print(f"  planned updates: {len(todo)}")
    for plan in todo[:20]:
        print(f"  [{plan.kind}] id={plan.row_id}: {plan.old!r} -> {plan.new!r}")
    if len(todo) > 20:
        print(f"  ... and {len(todo) - 20} more (use --json for the full list)")


def _write_json(path: str, payload: dict[str, Any]) -> None:
    """输出 JSON 核对物；写失败会抛错，不静默丢计划。"""
    Path(path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_plan(conn: sqlite3.Connection, db_path: str, args: argparse.Namespace) -> int:
    """dry-run 盘点或 --apply 写库（备份 + manifest + 单事务）。"""
    plans = scan_plans(conn, args.v73_offset)
    counts, offsets = summarize(plans)
    _print_plan(plans, counts, offsets, args.v73_offset)
    todo = [p for p in plans if p.new is not None]
    if args.json_path:
        _write_json(
            args.json_path,
            {
                "db": Path(db_path).name,
                "v73_offset": args.v73_offset,
                "counts": counts,
                "offset_histogram": offsets,
                "planned": [
                    {"id": p.row_id, "old": p.old, "new": p.new, "kind": p.kind} for p in todo
                ],
                "needs_review": [
                    {"id": p.row_id, "old": p.old, "kind": p.kind}
                    for p in plans
                    if p.kind in ("offset_needs_review", "unparseable")
                ],
            },
        )
    # 默认只读：没有 --apply 时立即返回，绝不写库。
    if not args.apply:
        print("dry-run only; re-run with --apply to write")
        return 0
    # 没有可改行时不写备份/清单，避免制造空操作记录（保持幂等）。
    if not todo:
        print("nothing to apply")
        return 0
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = _backup(db_path)
    manifest_path = _manifest_path(db_path, stamp)
    payload = {
        "table": "fetch_failures",
        "column": "created_at",
        "db": Path(db_path).name,
        "v73_offset": args.v73_offset,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "rows": [{"id": p.row_id, "old": p.old, "new": p.new} for p in todo],
    }
    _write_json(manifest_path, payload)
    updated = apply_repairs(conn, plans)
    print(f"backup: {backup}")
    print(f"manifest: {manifest_path}")
    print(f"applied: {updated} rows")
    return 0


def _run_rollback(conn: sqlite3.Connection, db_path: str, manifest_path: str) -> int:
    """读取 manifest 并恢复；库名不符/当前值不匹配都拒绝执行。"""
    data = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    expected_db = data.get("db")
    # manifest 记录库文件名：防止把 A 库的清单误用到 B 库同类行。
    if expected_db and expected_db != Path(db_path).name:
        print(f"manifest belongs to {expected_db}, not {Path(db_path).name}", file=sys.stderr)
        return 2
    rows = data.get("rows", [])
    # 空 manifest 无行可恢复，直接返回，避免误报已回滚。
    if not rows:
        print("manifest has no rows; nothing to restore")
        return 0
    restored = rollback_repairs(conn, rows)
    print(f"restored: {restored} rows")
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
