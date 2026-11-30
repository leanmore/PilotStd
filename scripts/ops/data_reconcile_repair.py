#!/usr/bin/env python3
"""离线运维：数据完整性漂移修复（**默认干跑**；`--apply` 必须显式 `--yes`，单事务 + 审计）。

与周巡检（`pilotstd/monitor/data_reconcile.py`）的**只报告**互补：本脚本把
2026-11-30 生产告警的三类漂移做成"可核对、可回滚"的修复计划——

1. `favorite_done_path`：`favorite_downloads.status='done'` 但 `local_path` 悬空
   → 用「标准号 + 名称」在 `file_index` 找到**唯一**现存文件，改写 `local_path`；
2. `favorite_orphan_record`：`favorite_downloads.record_id` / `user_favorites.record_id`
   指向已删除的 `announcement_record` → 用标准号（归一化）找到**唯一**存活行改指；
3. `announcement_matched_without_file`：**只观察不修复**（公告匹配口径与 matcher 对齐后
   真正缺索引的行需人工确认为何索引行消失）。

安全语义：

- 未加 `--apply` 一律**干跑**：只 SELECT + 打印计划，并以 `PRAGMA query_only=ON` 兜底；
- `--apply` 必须同时给 `--yes`，否则拒绝（退出码 2）；所有 UPDATE 在**单事务**
  （`BEGIN IMMEDIATE`）内执行，任一失败 `ROLLBACK`；每行 UPDATE 校验 `rowcount==1`；
- 每次 apply 写一条 `audit_logs`（action=`DATA_RECONCILE_REPAIR`，detail 含完整
  before/after 计划），并可用 `--json` 另存同内容文件作为回滚依据；
- 幂等：修复后的数据再次运行不会产生新变更（计划为空）；只做"改指到已存在对象"，
  **不删除任何行**、不改 `status`、不动 `file_index`。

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
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pilotstd.core.std_utils import normalize_std_code, parse_std_number  # noqa: E402
from pilotstd.monitor.reconcile_checks import (  # noqa: E402
    GROUP_ANNOUNCE_MISSING_FILE,
    _norm_code,
    check_announce_missing_file,
)

logger = logging.getLogger("pilotstd.ops.data_reconcile_repair")

# ── 类别与常量 ────────────────────────────────────────────────
CATEGORY_FAVORITE_DONE = "favorite_done_path"
CATEGORY_FAVORITE_ORPHAN = "favorite_orphan_record"
CATEGORY_ANNOUNCEMENT = GROUP_ANNOUNCE_MISSING_FILE
CATEGORIES = (CATEGORY_FAVORITE_DONE, CATEGORY_FAVORITE_ORPHAN, CATEGORY_ANNOUNCEMENT)
APPLY_CATEGORIES = (CATEGORY_FAVORITE_DONE, CATEGORY_FAVORITE_ORPHAN)
# 公告观察类沿用周巡检默认窗口：与告警同口径，避免"脚本看到的和告警不是同一批"
ANNOUNCE_SETTINGS: dict[str, Any] = {
    "lookback_days": 30,
    "announce_scan_limit": 5000,
    "sample_limit": 20,
}
AUDIT_ACTION = "DATA_RECONCILE_REPAIR"
AUDIT_RESOURCE = "scripts/ops/data_reconcile_repair.py"
SAMPLE_LIMIT = 20


class _ConnDB:
    """把裸 sqlite3 连接适配成 `fetchall/fetchone` 返回 dict 的最小接口（复用周巡检组实现）。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        return [dict(row) for row in self._conn.execute(sql, params).fetchall()]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        """执行查询并返回单行 dict（无行返回 None）。"""
        row = self._conn.execute(sql, params).fetchone()
        return dict(row) if row is not None else None


# ── 连接：干跑只读兜底 ────────────────────────────────────────
def _open_connection(db_path: str, write: bool) -> sqlite3.Connection:
    """打开数据库连接；干跑优先 `mode=ro`，退化为普通连接 + `PRAGMA query_only=ON`。"""
    if not write:
        try:
            conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
            conn.execute("PRAGMA query_only=ON")
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as exc:  # WAL/-shm 不可只读打开时退化为"普通连接 + 禁写"
            logger.warning("read-only open failed, fallback to query_only: %s", exc)
    conn = sqlite3.connect(db_path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA query_only=ON" if not write else "PRAGMA query_only=OFF")
    conn.row_factory = sqlite3.Row
    return conn


# ── 名称/代号归一：唯一候选匹配判据 ──────────────────────────
def _name_key(value: Any) -> str:
    """名称比较键：NFKC（全角→半角）+ 去全部空白；空值返回空串。"""
    text = unicodedata.normalize("NFKC", str(value or ""))
    return re.sub(r"\s+", "", text)


def _code_compatible(left: str, right: str) -> bool:
    """代号兼容：归一后相等；`GB` ↔ `GB/T` 视为同族（索引行偶有丢 `/T` 的历史命名）。"""
    if left == right:
        return True
    return left in ("GB", "GBT") and right in ("GB", "GBT")


# ── 索引加载与终态路径匹配 ───────────────────────────────────
def _load_file_index(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """加载索引键与名称（`file_index` 规模小，一次载入内存后做 Python 匹配）。"""
    rows = conn.execute(
        "SELECT id, file_path, logical_code, number, year, std_name FROM file_index"
    ).fetchall()
    return [dict(row) for row in rows]


def _match_done_path(row: dict[str, Any], index_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """为一条 done 下载行找**唯一**索引候选：同编号（+同年/年份未知）+ 代号兼容 + 名称相等/松散后缀。"""
    parsed = parse_std_number(str(row.get("standard_no") or ""))
    if not parsed:
        return []
    number = int(parsed.get("number") or 0)
    year = int(parsed.get("year") or 0)
    code = _norm_code(parsed.get("raw_code") or parsed.get("code"))
    name = _name_key(row.get("standard_name"))
    candidates: list[dict[str, Any]] = []
    for idx_row in index_rows:
        if int(idx_row.get("number") or 0) != number:
            continue
        idx_year = int(idx_row.get("year") or 0)
        if year and idx_year not in (0, year):
            continue
        if not _code_compatible(code, _norm_code(idx_row.get("logical_code"))):
            continue
        idx_name = _name_key(idx_row.get("std_name"))
        suffix = idx_name.endswith(name) if name else False
        # 后缀匹配只接受"松散前缀"（纯编号/标点，如索引名残留的 `6 `），防止把 "第3部分" 误当同标准
        prefix = idx_name[: -len(name)] if suffix and name else "x"
        loose = all(ch.isdigit() or ch.isspace() or ch in ".-_()[]【】:：" for ch in prefix)
        if bool(name) and (idx_name == name or (suffix and loose)):
            candidates.append(idx_row)
    return candidates


def _plan_favorite_done(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """计划 3a：done 行 local_path 悬空 → 改指唯一索引路径；返回 (计划, 未决, 检查数)。"""
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, favorite_id, standard_no, standard_name, local_path"
            " FROM favorite_downloads WHERE status='done'"
        ).fetchall()
    ]
    index_rows = _load_file_index(conn)
    planned: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for row in rows:
        path = str(row.get("local_path") or "").strip()
        if path and os.path.exists(path):
            continue
        candidates = _match_done_path(row, index_rows)
        if len(candidates) == 1:
            planned.append(
                {
                    "category": CATEGORY_FAVORITE_DONE,
                    "reason": "done_path_invalid_unique_index_candidate",
                    "updates": [
                        {
                            "table": "favorite_downloads",
                            "row_id": int(row["id"]),
                            "column": "local_path",
                            "old": row.get("local_path"),
                            "new": candidates[0]["file_path"],
                        }
                    ],
                }
            )
        else:
            unresolved.append(
                {
                    "category": CATEGORY_FAVORITE_DONE,
                    "favorite_download_id": int(row["id"]),
                    "standard_no": row.get("standard_no"),
                    "local_path": row.get("local_path"),
                    "candidate_count": len(candidates),
                }
            )
    return planned, unresolved, len(rows)


# ── 孤儿公告引用 ─────────────────────────────────────────────
def _orphan_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """孤儿引用：`record_id` 非空但 `announcement_record` 已无该 id 的下载行（含收藏表同引用）。"""
    rows = conn.execute(
        "SELECT fd.id AS fd_id, fd.favorite_id, fd.record_id, fd.standard_no,"
        " uf.id AS uf_id, uf.record_id AS uf_record_id, uf.standard_number AS uf_number,"
        " uf.publish_date AS uf_publish_date"
        " FROM favorite_downloads fd LEFT JOIN user_favorites uf ON uf.id = fd.favorite_id"
        " WHERE fd.record_id IS NOT NULL AND NOT EXISTS"
        " (SELECT 1 FROM announcement_record ar WHERE ar.id = fd.record_id)"
    ).fetchall()
    return [dict(row) for row in rows]


def _find_surviving_record(conn: sqlite3.Connection, row: dict[str, Any]) -> list[dict[str, Any]]:
    """按归一标准号（+发布日期）找存活公告行；返回全部候选供"唯一性"判定。"""
    raw = row.get("uf_number") or row.get("standard_no") or ""
    target = normalize_std_code(str(raw))
    parsed = parse_std_number(target)
    if not parsed:
        return []
    like = f"%{int(parsed['number'])}%"
    candidates = conn.execute(
        "SELECT id, standard_number, publish_date FROM announcement_record"
        " WHERE standard_number LIKE ? ORDER BY id",
        (like,),
    ).fetchall()
    matched = [dict(c) for c in candidates if normalize_std_code(str(c["standard_number"])) == target]
    publish_date = str(row.get("uf_publish_date") or "").strip()
    if publish_date and len(matched) > 1:
        matched = [c for c in matched if str(c.get("publish_date") or "").strip() == publish_date]
    return matched


def _plan_favorite_orphan(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """计划 3b：孤儿 `record_id` → 改指唯一存活公告行（下载表 + 收藏表同事务改指）。"""
    rows = _orphan_rows(conn)
    planned: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for row in rows:
        candidates = _find_surviving_record(conn, row)
        if len(candidates) != 1:
            unresolved.append(
                {
                    "category": CATEGORY_FAVORITE_ORPHAN,
                    "favorite_download_id": int(row["fd_id"]),
                    "record_id": int(row["record_id"]),
                    "standard_number": row.get("uf_number") or row.get("standard_no"),
                    "candidate_count": len(candidates),
                }
            )
            continue
        new_id = int(candidates[0]["id"])
        updates = [
            {
                "table": "favorite_downloads",
                "row_id": int(row["fd_id"]),
                "column": "record_id",
                "old": int(row["record_id"]),
                "new": new_id,
            }
        ]
        if row.get("uf_id") is not None and int(row["uf_record_id"]) == int(row["record_id"]):
            updates.append(
                {
                    "table": "user_favorites",
                    "row_id": int(row["uf_id"]),
                    "column": "record_id",
                    "old": int(row["uf_record_id"]),
                    "new": new_id,
                }
            )
        planned.append(
            {
                "category": CATEGORY_FAVORITE_ORPHAN,
                "reason": "orphan_record_remapped_to_surviving_duplicate",
                "updates": updates,
            }
        )
    return planned, unresolved, len(rows)


# ── 公告类只观察：复用周巡检同一实现 ─────────────────────────
def _observe_announcement(conn: sqlite3.Connection) -> dict[str, Any]:
    """观察 4b：与周巡检**同一实现**（对齐 matcher 口径后的真正"索引无对应"行）。"""
    try:
        group = check_announce_missing_file(_ConnDB(conn), ANNOUNCE_SETTINGS, SAMPLE_LIMIT)
    except sqlite3.Error as exc:
        return {"available": False, "error": type(exc).__name__}
    return {
        "available": True,
        "group": group["group"],
        "checked": group["checked"],
        "drift": group["drift"],
        "samples": group["samples"],
        "truncated": group["truncated"],
        "note": "observe_only: 需人工确认索引行为何消失，脚本不自动修复",
    }


# ── 计划汇总（只读）与单事务应用 ─────────────────────────────
def _build_plan(conn: sqlite3.Connection, categories: list[str]) -> dict[str, Any]:
    """按所选类别生成完整计划（只读）；返回 {plans, unresolved, checked, observed}。"""
    plans: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    checked: dict[str, int] = {}
    observed: dict[str, Any] = {}
    if CATEGORY_FAVORITE_DONE in categories:
        items, missed, count = _plan_favorite_done(conn)
        plans.extend(items)
        unresolved.extend(missed)
        checked[CATEGORY_FAVORITE_DONE] = count
    if CATEGORY_FAVORITE_ORPHAN in categories:
        items, missed, count = _plan_favorite_orphan(conn)
        plans.extend(items)
        unresolved.extend(missed)
        checked[CATEGORY_FAVORITE_ORPHAN] = count
    if CATEGORY_ANNOUNCEMENT in categories:
        observed[CATEGORY_ANNOUNCEMENT] = _observe_announcement(conn)
    return {"plans": plans, "unresolved": unresolved, "checked": checked, "observed": observed}


def _apply_plan(conn: sqlite3.Connection, plan: dict[str, Any]) -> dict[str, Any]:
    """在单事务内执行计划并写审计；任一失败 ROLLBACK 并抛异常；计划为空时不写审计。"""
    updates = [update for item in plan["plans"] for update in item["updates"]]
    if not updates:
        return {"applied_rows": 0, "audit_log_id": 0}
    conn.execute("BEGIN IMMEDIATE")
    try:
        applied = 0
        for update in updates:
            sql = (
                f"UPDATE {update['table']} SET {update['column']} = ?"
                " WHERE id = ? AND " + update["column"] + " = ?"
            )
            cur = conn.execute(sql, (update["new"], update["row_id"], update["old"]))
            if cur.rowcount != 1:
                raise RuntimeError(
                    f"计划与实际不符（已回滚）: {update['table']}.{update['column']} id={update['row_id']}"
                )
            applied += 1
        detail = {"db_path": plan["db_path"], "checked": plan["checked"], "plans": plan["plans"]}
        cur = conn.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (NULL, ?, ?, ?)",
            (AUDIT_ACTION, AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
        )
        conn.execute("COMMIT")
        return {"applied_rows": applied, "audit_log_id": int(cur.lastrowid or 0)}
    except Exception:
        conn.execute("ROLLBACK")
        raise


# ── 输出与命令行入口 ─────────────────────────────────────────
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
            f" samples={observed['samples']}"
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
        return list(CATEGORIES)
    chosen = [part.strip() for part in text.split(",") if part.strip()]
    unknown = [part for part in chosen if part not in CATEGORIES]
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
            conn.close()
    except Exception as exc:  # noqa: BLE001 - CLI 边界：打印后返回非零，异常路径已在事务内回滚
        logger.exception("data reconcile repair failed: %s", exc)
        print(f"[FAIL] 执行失败（已回滚）: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
