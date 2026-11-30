# 模块：项目/监控/数据修复
"""数据完整性漂移修复核心实现（干跑计划 + 单事务应用 + 域审计）。

本模块是 v0.234.0 `scripts/ops/data_reconcile_repair.py` 的**核心逻辑抽取**：
离线 CLI（`scripts/ops/data_reconcile_repair.py`）与受控维护操作 `data_repair`
（`pilotstd/monitor/maintenance_ops.py`）共用同一实现，杜绝"两套修复逻辑"。

修复语义（**只改指到已存在对象**，不删行、不改 status、不动 `file_index`）：

1. `favorite_done_path`：`favorite_downloads.status='done'` 但 `local_path` 悬空
   → 用「标准号 + 名称」在 `file_index` 找到**唯一**现存文件，改写 `local_path`；
2. `favorite_orphan_record`：`favorite_downloads.record_id` / `user_favorites.record_id`
   指向已删除的 `announcement_record` → 用标准号（归一化）找到**唯一**存活行改指；
3. `announcement_matched_without_file`：**只观察不修复**（公告匹配口径与 matcher 对齐后
   真正缺索引的行需人工确认）。

安全语义（与 CLI 一致）：

- 计划生成只读：连接用 `PRAGMA query_only=ON` 兜底，不写库；
- 应用在**单事务** `BEGIN IMMEDIATE` 内执行，逐行 `rowcount==1` 校验，任一失败 `ROLLBACK`；
- 域审计 `audit_logs`（action=`DATA_RECONCILE_REPAIR`）与 UPDATE 在**同一事务**，
  保证"审计行存在 ⇔ 修复已提交"；计划为空时不写审计、不开事务；
- 幂等：修复后再次生成计划为空；
- 计划哈希：只对**实际 UPDATE 项**做规范化哈希（不含未决/观察项），供维护操作令牌绑定。

超时：所有 SQL 都挂 `sqlite3` 进度处理器，超过预算即中止（抛 `sqlite3.OperationalError:
interrupted`），调用方按失败处理并回滚。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable

from pilotstd.monitor.data_repair_match import (
    _ConnDB,
    _find_surviving_record,
    _load_file_index,
    _match_done_path,
    _orphan_rows,
)
from pilotstd.monitor.reconcile_checks import (
    GROUP_ANNOUNCE_MISSING_FILE,
    check_announce_missing_file,
)

logger = logging.getLogger("pilotstd.monitor.data_repair")

# ── 类别与常量 ────────────────────────────────────────────────
CATEGORY_FAVORITE_DONE = "favorite_done_path"
CATEGORY_FAVORITE_ORPHAN = "favorite_orphan_record"
CATEGORY_ANNOUNCEMENT = GROUP_ANNOUNCE_MISSING_FILE
CATEGORIES = (CATEGORY_FAVORITE_DONE, CATEGORY_FAVORITE_ORPHAN, CATEGORY_ANNOUNCEMENT)
# 只读观察类不产生 UPDATE：维护操作默认只 apply 前两类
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
# 维护操作 dry-run 响应里回传的计划项上限（防超大库把响应撑爆；apply 内部不受此限）
MAX_PUBLIC_PLAN_ITEMS = 500
MAX_PUBLIC_UNRESOLVED = 50
DEFAULT_TIMEOUT_SECONDS = 120


class PlanTimeoutError(RuntimeError):
    """计划生成/应用超出时间预算（SQLite 进度处理器中止）。"""


class PlanConflictError(RuntimeError):
    """计划与实际数据不符（单事务内 `rowcount != 1`），已回滚。"""


# ── 超时：SQLite 进度处理器 ───────────────────────────────────
def _deadline_watchdog(deadline: float) -> Callable[[], int]:
    """返回进度处理器：超过 monotonic 截止时刻返回 1（让 SQLite 中止当前语句）。"""

    def _watchdog() -> int:
        return 1 if time.monotonic() > deadline else 0

    return _watchdog


def install_deadline(conn: sqlite3.Connection, timeout_seconds: int) -> float:
    """给连接挂上超时看门狗；返回截止时刻（monotonic）。每 1000 条 VM 指令检查一次。"""
    timeout = max(1, int(timeout_seconds or DEFAULT_TIMEOUT_SECONDS))
    deadline = time.monotonic() + timeout
    conn.set_progress_handler(_deadline_watchdog(deadline), 1000)
    return deadline


def clear_deadline(conn: sqlite3.Connection) -> None:
    """移除超时看门狗（连接复用/关闭前调用）。"""
    conn.set_progress_handler(None, 0)


# ── 连接：干跑只读兜底 ────────────────────────────────────────
def open_connection(db_path: str, write: bool) -> sqlite3.Connection:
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


# 名称/代号归一与候选匹配的实现见 `pilotstd/monitor/data_repair_match.py`
# （本模块只做计划编排与应用；拆分动机：守 G-010 ≤400 有效行）


def _plan_favorite_done(
    conn: sqlite3.Connection,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """计划 3a：done 行 local_path 悬空 → 改指唯一索引路径；返回 (计划, 未决, 检查数)。"""
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT id, favorite_id, standard_no, standard_name, local_path FROM favorite_downloads WHERE status='done'"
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
                    "candidate_count": len(candidates),
                }
            )
    return planned, unresolved, len(rows)


# ── 孤儿公告引用 ─────────────────────────────────────────────
# `_orphan_rows` / `_find_surviving_record` 在 `data_repair_match.py`


def _plan_favorite_orphan(
    conn: sqlite3.Connection,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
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
        "truncated": group["truncated"],
        "note": "observe_only",
    }


# ── 计划汇总（只读）与单事务应用 ─────────────────────────────
def build_plan(conn: sqlite3.Connection, categories: list[str]) -> dict[str, Any]:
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


def plan_updates(plan: dict[str, Any]) -> list[dict[str, Any]]:
    """摊平计划中的全部 UPDATE 项（table/row_id/column/old/new）。"""
    return [update for item in plan.get("plans", []) for update in item.get("updates", [])]


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：只覆盖实际 UPDATE 项（排序后 JSON 的 sha256），空计划 = 固定空哈希。

    **不含**未决/观察项：它们不由 apply 修改，且观察结果随时间窗口变化，
    纳入哈希会让合法令牌因无关数据变动而失效。
    """
    rows = [
        {
            "table": str(u.get("table") or ""),
            "row_id": int(u.get("row_id") or 0),
            "column": str(u.get("column") or ""),
            "old": u.get("old"),
            "new": u.get("new"),
        }
        for u in plan_updates(plan)
    ]
    rows.sort(key=lambda item: (item["table"], item["row_id"], item["column"]))
    blob = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def plan_counts(plan: dict[str, Any]) -> dict[str, Any]:
    """计划计数摘要（API/审计/前端共用；不含敏感路径）。"""
    updates = plan_updates(plan)
    by_category: dict[str, int] = {}
    for item in plan.get("plans", []):
        key = str(item.get("category") or "unknown")
        by_category[key] = by_category.get(key, 0) + 1
    return {
        "planned_items": len(plan.get("plans", [])),
        "planned_updates": len(updates),
        "unresolved": len(plan.get("unresolved", [])),
        "by_category": by_category,
        "checked": dict(plan.get("checked", {})),
    }


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """把内部计划转成 API 安全的公开视图（截断超长列表，保留哈希与计数）。"""
    items = plan.get("plans", [])
    unresolved = plan.get("unresolved", [])
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": plan_counts(plan),
        "items": items[:MAX_PUBLIC_PLAN_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_PLAN_ITEMS,
        "unresolved": unresolved[:MAX_PUBLIC_UNRESOLVED],
        "unresolved_truncated": len(unresolved) > MAX_PUBLIC_UNRESOLVED,
        "observed": plan.get("observed", {}),
    }


def build_plan_from_db(
    db_path: str, categories: list[str], timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
) -> dict[str, Any]:
    """打开只读连接生成计划并关闭（对外入口；CLI 与维护操作共用）。"""
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = open_connection(db_path, write=False)
    try:
        install_deadline(conn, timeout_seconds)
        plan = build_plan(conn, categories)
        plan["db_path"] = db_path
        return plan
    except sqlite3.OperationalError as exc:
        raise PlanTimeoutError(str(exc)) from exc
    finally:
        clear_deadline(conn)
        conn.close()


def apply_plan(
    conn: sqlite3.Connection, plan: dict[str, Any], *, user_id: int | None = None, resource: str = AUDIT_RESOURCE
) -> dict[str, Any]:
    """在单事务内执行计划并写域审计；任一失败 ROLLBACK 并抛异常；计划为空时不写审计。"""
    updates = plan_updates(plan)
    if not updates:
        return {"applied_rows": 0, "audit_log_id": 0}
    conn.execute("BEGIN IMMEDIATE")
    try:
        applied = 0
        for update in updates:
            sql = f"UPDATE {update['table']} SET {update['column']} = ? WHERE id = ? AND " + update["column"] + " = ?"
            cur = conn.execute(sql, (update["new"], update["row_id"], update["old"]))
            if cur.rowcount != 1:
                raise PlanConflictError(
                    f"plan mismatch, rolled back: {update['table']}.{update['column']} id={update['row_id']}"
                )
            applied += 1
        detail = {"db_path": plan.get("db_path", ""), "checked": plan.get("checked", {}), "plans": plan["plans"]}
        cur = conn.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
            (user_id, AUDIT_ACTION, resource, json.dumps(detail, ensure_ascii=False)),
        )
        audit_log_id = int(cur.lastrowid or 0)
        conn.execute("COMMIT")
        return {"applied_rows": applied, "audit_log_id": audit_log_id}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """打开可写连接执行计划并关闭（对外入口；域审计与 UPDATE 同事务）。"""
    conn = open_connection(db_path, write=True)
    try:
        install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id, resource=resource)
    except sqlite3.OperationalError as exc:
        raise PlanTimeoutError(str(exc)) from exc
    finally:
        clear_deadline(conn)
        conn.close()


__all__ = [
    "APPLY_CATEGORIES",
    "AUDIT_ACTION",
    "AUDIT_RESOURCE",
    "CATEGORIES",
    "CATEGORY_ANNOUNCEMENT",
    "CATEGORY_FAVORITE_DONE",
    "CATEGORY_FAVORITE_ORPHAN",
    "DEFAULT_TIMEOUT_SECONDS",
    "PlanConflictError",
    "PlanTimeoutError",
    "apply_plan",
    "apply_plan_from_db",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "clear_deadline",
    "install_deadline",
    "open_connection",
    "plan_counts",
    "plan_updates",
    "public_plan_view",
]
