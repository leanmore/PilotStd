# 模块：项目/监控/标准有效性脏数据清洗（维护操作 `standard_validity_dirty_cleanup`）
"""`standard_validity` 已知损坏模式的受控清洗（维护操作，plan/apply，不自动执行）。

背景（2026-12-05 生产实证，v0.266.0）
------------------------------------
生产空名 12 条里有 3 条是**无意义脏记录**（不是「站点未收录」的标准号）：

| 原值 | 模式 |
|------|------|
| `" 19001-2020"` | 前导空格 + **代号缺失**（仅数字段） |
| `WORD 3503-2017` | 非法前缀 `WORD `（文件名文档属性词，不是标准代号） |
| `WORD 3543-2017` | 同上 |

用户拍板（2026-12-05）：**不猜标准号、不改其他行**——动作只有「删除该 `standard_validity`
行」（无意义脏记录）。清洗必须实现为维护 op：先把 plan 给用户看，批准后再 apply。

契约
----
- **plan（只读）**：扫描全表，按三类已知模式识别目标行，逐行返回 `id/原值/模式/动作`；
  同时统计 `scanned/clean/by_pattern`（证明**不会误伤正常行**：正常标准号不命中任何模式）；
- **apply**：单事务 `BEGIN IMMEDIATE` 内**重算计划并比对 plan_hash**（数据变了 → 409
  `plan_stale`，全有或全无），逐行 `DELETE ... WHERE id=? AND standard_number=?` 且
  `rowcount==1`，域审计 `STANDARD_VALIDITY_DIRTY_CLEANUP` 与 DELETE **同事务**提交；
- **自动备份**：由框架 `backup_required=True` 在 apply 前调用 `Database.backup()`；
- **不自动 apply**：dry-run 必须人工批准（运行手册见 `docs/ops/2026-12-05-name-backfill-ops-runbook.md`）；
- **幂等**：删除后再次 dry-run 计划为空（`already_clean`）。

回滚（人工，从 apply 前自动备份恢复）：

    # 备份文件在响应 backup_file 字段；恢复 = 停服后用备份替换库文件（框架既有流程）
    # 或按审计 detail 里记录的 id/原值逐行 INSERT 回去（不推荐手工改生产库）

安全边界：只 `DELETE standard_validity` 行，**不改** `file_index`/公告/下载/标准表；
不删正常行；不猜标准号。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
from typing import TYPE_CHECKING, Any

from . import data_repair

if TYPE_CHECKING:
    from .maintenance_ops import MaintenanceOp

# 模式分类（与生产清单/审计 detail 的 pattern 字段同名，稳定机器键）
PATTERN_WHITESPACE = "dirty_whitespace"
PATTERN_WORD_PREFIX = "dirty_word_prefix"
PATTERN_MISSING_CODE = "dirty_missing_code_only_digits"
PATTERNS = (PATTERN_WHITESPACE, PATTERN_WORD_PREFIX, PATTERN_MISSING_CODE)
# 动作只有一种：删除该无意义脏行（用户边界：不猜标准号、不改其他行）
ACTION_DELETE_ROW = "delete_row"

AUDIT_ACTION = "STANDARD_VALIDITY_DIRTY_CLEANUP"
AUDIT_RESOURCE = "POST /api/maintenance/ops/standard_validity_dirty_cleanup/apply"
DEFAULT_TIMEOUT_SECONDS = data_repair.DEFAULT_TIMEOUT_SECONDS
MAX_PUBLIC_PLAN_ITEMS = 500

_TABLE = "standard_validity"
# 非法前缀：`WORD 3503-2017`（文件名里的文档属性词被误当标准代号）
_WORD_PREFIX_RE = re.compile(r"^word\s+", re.IGNORECASE)
# 代号缺失且仅数字段：`19001-2020`（去掉空白后无任何字母/斜杠）
_DIGITS_ONLY_RE = re.compile(r"^[0-9][0-9.\s\-]*$")


def classify_dirty(standard_number: Any) -> str:
    """按已知损坏模式分类；正常标准号返回空串（不误伤）。

    优先级：前后空白 > `WORD ` 非法前缀 > 代号缺失（仅数字段）。三类都是「无意义脏记录」，
    共同判据是**去掉空白后仍不含可识别代号**（正常标准号如 `GB/T 713-2023` 一定带字母）。
    """
    raw = "" if standard_number is None else str(standard_number)
    stripped = raw.strip()
    if not stripped:
        return ""  # 空值不在本 op 范围（用户只拍板 3 条已知模式）
    if raw != stripped:
        # 前导/尾随空白：脏；且去掉空白后若「无代号」更明确，但统一个稳定模式便于复核
        return PATTERN_WHITESPACE
    if _WORD_PREFIX_RE.match(stripped):
        return PATTERN_WORD_PREFIX
    if _DIGITS_ONLY_RE.match(stripped):
        return PATTERN_MISSING_CODE
    return ""


def _plan_item(row: dict[str, Any]) -> dict[str, Any]:
    """内部计划项（`id` 供 apply 定位；原值原样保留，便于用户 dry-run 逐条确认）。"""
    return {
        "id": int(row["id"]),
        "standard_number": str(row.get("standard_number") or ""),
        "pattern": classify_dirty(row.get("standard_number")),
        "action": ACTION_DELETE_ROW,
    }


def build_plan(conn: sqlite3.Connection) -> dict[str, Any]:
    """生成完整内部计划（只读）：`{items, counts}`；dry-run 与 apply 事务内复核共用。"""
    rows = conn.execute(
        f"SELECT id, standard_number FROM {_TABLE} ORDER BY id"  # noqa: S608 - 表名为模块内常量
    ).fetchall()
    items: list[dict[str, Any]] = []
    by_pattern: dict[str, int] = {}
    clean = 0
    for row in rows:
        pattern = classify_dirty(row["standard_number"])
        if not pattern:
            clean += 1
            continue
        item = _plan_item(dict(row))
        items.append(item)
        by_pattern[pattern] = by_pattern.get(pattern, 0) + 1
    counts: dict[str, Any] = {
        "planned_deletes": len(items),
        # 框架 `_execute_apply` 用 planned_updates==0 判「已收敛」；本 op 一行一次 DELETE
        "planned_updates": len(items),
        "scanned": len(rows),
        "clean": clean,
        "by_pattern": by_pattern,
    }
    return {"items": items, "counts": counts}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：只覆盖真实 DELETE 目标（`id` / 原值 / 动作，排序后 JSON 的 sha256）。"""
    rows: list[dict[str, Any]] = [
        {
            "id": int(item.get("id") or 0),
            "standard_number": str(item.get("standard_number") or ""),
            "action": str(item.get("action") or ""),
        }
        for item in plan.get("items", [])
    ]
    rows.sort(key=lambda item: (int(item["id"]), str(item["standard_number"])))
    blob = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（含 plan_hash/计数；原值原样返回，供用户批准）。"""
    items = plan.get("items", [])
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": plan.get("counts", {}),
        "items": items[:MAX_PUBLIC_PLAN_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_PLAN_ITEMS,
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """打开只读连接生成计划并关闭（dry-run 入口；只读连接 + 超时看门狗）。"""
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        plan = build_plan(conn)
        plan["db_path"] = db_path
        return plan
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def _stale_error(detail: str) -> Exception:
    """延迟导入 `PlanStaleError`（本模块被 maintenance_ops 反向导入，模块级导入会形成环）。"""
    from .maintenance_ops import PlanStaleError

    return PlanStaleError(detail)


def apply_plan(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """单事务应用计划并写域审计；计划与事务内重算不一致 → `PlanStaleError` 回滚。"""
    items = plan.get("items") or []
    if not items:
        return {"applied_rows": 0, "audit_log_id": 0}
    plan_hash = canonical_plan_hash(plan)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if canonical_plan_hash(build_plan(conn)) != plan_hash:
            raise _stale_error("standard_validity dirty rows changed inside apply transaction; rolled back")
        applied = 0
        for item in items:
            cur = conn.execute(
                f"DELETE FROM {_TABLE} WHERE id=? AND standard_number=?",  # noqa: S608 - 表名为模块内常量
                (int(item["id"]), str(item["standard_number"])),
            )
            if cur.rowcount != 1:
                raise _stale_error(
                    f"standard_validity row changed inside apply transaction: id={item['id']}"
                )
            applied += 1
        detail = {"plan_hash": plan_hash, "counts": plan.get("counts", {})}
        cur = conn.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
            (user_id, AUDIT_ACTION, resource or AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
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
    audit_resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """打开可写连接执行计划并关闭（apply 入口；域审计与 DELETE 同事务）。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id, resource=audit_resource or AUDIT_RESOURCE)
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def build_op(op_cls: type[MaintenanceOp], risk_level: str) -> MaintenanceOp:
    """构造 `standard_validity_dirty_cleanup` 操作契约（框架类由 maintenance_ops 注入）。"""
    return op_cls(
        op_id="standard_validity_dirty_cleanup",
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=PATTERNS,
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "ACTION_DELETE_ROW",
    "AUDIT_ACTION",
    "AUDIT_RESOURCE",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_PUBLIC_PLAN_ITEMS",
    "PATTERNS",
    "PATTERN_MISSING_CODE",
    "PATTERN_WHITESPACE",
    "PATTERN_WORD_PREFIX",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "classify_dirty",
    "public_plan_view",
]
