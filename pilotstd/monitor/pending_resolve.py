# 模块：项目/监控/待确认安全子集核销
"""待确认「本地已有」安全子集核销（维护操作 `pending_resolve_local` 的核心实现）。

背景（2026-12-03 生产实证，见 `docs/ops/2026-12-03-pending-drift-inventory.md`）：
`pending_lookup` 811 行 pending 中 719 行在 `file_index` 已有同号标准（读侧字段
`in_local_index`），但**不能整批核销**——大部分是「本地是旧版 / 待确认是未下载的新版」，
不是重复记录。本模块只把**安全子集**从 `pending` 改为 `resolved_local_index`：保留原始行、
不改 `reason`、不删行，`resolved_at` 落时间戳，可用一条 UPDATE 回滚（见运行手册）。

安全判据（与读侧 `pending_service.enrich_pending_items` 同口径，不另造归一化）：

- 标准号键 `(归一化代号, 编号)` 直接复用 `reconcile_checks._announce_match_key`
  （即 matcher `_find_in_file_index` 写入 `matched` 时的判据）；
- 索引键空间与行级年份/分部复用 `reconcile_checks._index_year_parts`
  （`_index_match_keys` 的同一实现底座）；
- 分类（按优先级，命中即停）：
  1. 标准号不可解析 / 键非法 → `unparsable`（排除）；
  2. 索引无同键行 → `no_index_match`（排除，即读侧 `in_local_index=false`）；
  3. 待确认年份缺失 → `pending_year_unknown`（排除）；
  4. 索引同年存在且分部相同 → `same_year_part_same`（**候选**）；
  5. 索引同年存在但分部不同 → `same_year_diff_part`（排除，留人工）；
  6. 无同年、索引最大年份 > 待确认年份 → `local_newer`（**候选**）；
  7. 无同年、索引最大年份 < 待确认年份 → `local_older_pending_newer`
     （**绝不核销**：核销后新版永远不再下载）；
  8. 索引行年份全缺失 → `index_year_unknown`（排除）；
- 再排除 `reason IN ('file_missing', 'archive_conflict')`（空 `reason` 视为 `pending` 可纳入）。

apply 语义（**全有或全无**）：单事务内用**同一实现**重算计划，任一行不再是 pending、或计划
集合/分类与 dry-run 不一致 → `PlanStaleError` 回滚（与框架 `plan_hash` 校验双保险）。域审计
`audit_logs`（action=`PENDING_RESOLVE_LOCAL`）与 UPDATE 同事务提交，detail 只放
`plan_hash` / 计数 / 分类，不落路径或业务明细。
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from typing import TYPE_CHECKING, Any

from pilotstd.core.name_resolution import resolve_name
from pilotstd.core.std_utils import parse_std_number
from pilotstd.core.time_utils import iso_now
from pilotstd.monitor.db_health import coerce_int

from . import data_repair
from .data_repair_match import _ConnDB
from .reconcile_checks import _announce_match_key, _index_year_parts

if TYPE_CHECKING:
    from .maintenance_ops import MaintenanceOp

# ── 分类常量（与生产清单 `pending_drift_classified.csv` 的 category 列同名）──────
CATEGORY_SAME_YEAR_PART_SAME = "same_year_part_same"
CATEGORY_LOCAL_NEWER = "local_newer"
CATEGORY_SAME_YEAR_DIFF_PART = "same_year_diff_part"
CATEGORY_LOCAL_OLDER_PENDING_NEWER = "local_older_pending_newer"
CATEGORY_PENDING_YEAR_UNKNOWN = "pending_year_unknown"
CATEGORY_INDEX_YEAR_UNKNOWN = "index_year_unknown"
CATEGORY_UNPARSABLE = "unparsable"
CATEGORY_NO_INDEX_MATCH = "no_index_match"

# 只有这两类进入计划；其余分类只计数不核销
CANDIDATE_CATEGORIES = (CATEGORY_SAME_YEAR_PART_SAME, CATEGORY_LOCAL_NEWER)
# 排除原因：文件已缺失 / 归档冲突的「本地已有」不代表真的已入库，核销会掩盖真实缺口
EXCLUDED_REASONS = frozenset({"file_missing", "archive_conflict"})

# 新增状态机字符串：不删行、不改 reason，只把流程状态推进到「本地索引已核销」
RESOLVED_STATUS = "resolved_local_index"

# 审计与契约
AUDIT_ACTION = "PENDING_RESOLVE_LOCAL"
AUDIT_RESOURCE = "POST /api/maintenance/ops/pending_resolve_local/apply"
DEFAULT_TIMEOUT_SECONDS = data_repair.DEFAULT_TIMEOUT_SECONDS
# 公开计划项的响应上限（防超大库把 dry-run 响应撑爆；apply 内部按完整计划执行）
MAX_PUBLIC_PLAN_ITEMS = 500

# 待确认行里参与计划/分类的列（不含 file_path 等路径，计划也不落路径）
_PENDING_COLUMNS = "id, standard_number, std_name, found_name, final_name, reason, source_site"


def _reason_key(reason: Any) -> str:
    """把 `reason` 归一成机器键：空串/空白按 `pending` 处理（可纳入计划）。"""
    return str(reason or "").strip() or "pending"


def _classify_year_part(pending_year: int, pending_part: int, entries: list[tuple[int, int]]) -> str:
    """按「年份 + 分部」给一行待确认分类（同一匹配键下的全部索引行参与比较）。

    `part=-1` 表示无分部（`file_index` 的默认值，`parse_std_number` 的 `None` 同样归一到 -1）。
    同年优先于新旧比较：本地同年同分部 = 同一版，比「本地有更新版本」更值得核销。
    """
    usable = [(year, part) for year, part in entries if year > 0]
    # 索引行年份全缺失或为 0 时无法比同年/新旧，只能归 index_year_unknown；它不在 CANDIDATE_CATEGORIES 里，
    # 不会被自动核销。
    # 待确认行留在 pending 等补全年份，避免把年份未知的本地记录误当同版或确认不存在。
    if not usable:
        return CATEGORY_INDEX_YEAR_UNKNOWN
    same_year = [part for year, part in usable if year == pending_year]
    if same_year:
        if pending_part in same_year:
            return CATEGORY_SAME_YEAR_PART_SAME
        return CATEGORY_SAME_YEAR_DIFF_PART
    newest = max(year for year, _part in usable)
    if newest > pending_year:
        return CATEGORY_LOCAL_NEWER
    return CATEGORY_LOCAL_OLDER_PENDING_NEWER


def _classify_row(row: dict[str, Any], index_parts: dict[tuple[str, int], list[tuple[int, int]]]) -> str:
    """单行待确认 → 分类（排除类也返回具体分类，供 counts 展示）。"""
    parsed = parse_std_number(str(row.get("standard_number") or ""))
    key = _announce_match_key(parsed) if parsed else None
    if key is None:
        return CATEGORY_UNPARSABLE
    entries = index_parts.get(key)
    if not entries:
        return CATEGORY_NO_INDEX_MATCH
    pending_year = coerce_int(parsed.get("year"), 0) if parsed else 0
    if pending_year <= 0:
        return CATEGORY_PENDING_YEAR_UNKNOWN
    pending_part = coerce_int(parsed.get("part"), -1) if parsed else -1
    return _classify_year_part(pending_year, pending_part, entries)


def _plan_item(row: dict[str, Any], category: str) -> dict[str, Any]:
    """构造内部计划项（`id` 供 apply 定位；名称取行内回退链，仅展示不参与判据）。"""
    return {
        "id": int(row["id"]),
        "standard_number": str(row.get("standard_number") or ""),
        "name": resolve_name(row.get("found_name"), row.get("std_name"), row.get("final_name")),
        "category": category,
        "reason": _reason_key(row.get("reason")),
        "source_site": str(row.get("source_site") or ""),
    }


def _pending_rows(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """读取全部 pending 行（固定按标准号 + id 排序，保证计划确定性）。"""
    rows = conn.execute(
        f"SELECT {_PENDING_COLUMNS} FROM pending_lookup"  # noqa: S608 - 列清单为模块内常量
        " WHERE status='pending' ORDER BY standard_number, id"
    ).fetchall()
    return [dict(row) for row in rows]


def build_plan(conn: sqlite3.Connection) -> dict[str, Any]:
    """生成完整内部计划（只读）：`{items, counts}`；dry-run 与应用事务内复核共用本函数。"""
    index_parts = _index_year_parts(_ConnDB(conn))
    items: list[dict[str, Any]] = []
    by_category: dict[str, int] = {}
    by_reason: dict[str, int] = {}
    excluded_by_category: dict[str, int] = {}
    excluded_by_reason: dict[str, int] = {}
    checked = 0
    for row in _pending_rows(conn):
        checked += 1
        category = _classify_row(row, index_parts)
        if category in CANDIDATE_CATEGORIES:
            reason = _reason_key(row.get("reason"))
            if reason in EXCLUDED_REASONS:
                excluded_by_reason[reason] = excluded_by_reason.get(reason, 0) + 1
                continue
            items.append(_plan_item(row, category))
            by_category[category] = by_category.get(category, 0) + 1
            by_reason[reason] = by_reason.get(reason, 0) + 1
        else:
            excluded_by_category[category] = excluded_by_category.get(category, 0) + 1
    counts: dict[str, Any] = {
        "planned_items": len(items),
        # 框架 `_execute_apply` 用 planned_updates==0 判「已收敛」，本 op 一行一次 UPDATE
        "planned_updates": len(items),
        "checked": checked,
        "by_category": by_category,
        "by_reason": by_reason,
        "excluded": {
            "by_category": excluded_by_category,
            "by_reason": excluded_by_reason,
            # 任务/文档要求显式可见：这 4 条一类绝不能被核销
            "local_older_pending_newer": excluded_by_category.get(CATEGORY_LOCAL_OLDER_PENDING_NEWER, 0),
        },
    }
    return {"items": items, "counts": counts}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：只覆盖真实 UPDATE 目标（`id` / 标准号 / 分类，排序后 JSON 的 sha256）。

    稳定前提：同一数据多次 dry-run 生成同一计划 → 同一哈希；数据一变（行消失/分类变化）
    哈希即变，框架据此判 `plan_stale`。
    """
    rows = [
        {
            "id": int(item.get("id") or 0),
            "standard_number": str(item.get("standard_number") or ""),
            "category": str(item.get("category") or ""),
        }
        for item in plan.get("items", [])
    ]
    rows.sort(key=lambda item: (item["standard_number"], item["id"]))
    blob = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（截断超长列表；只含标准号/名称/分类/原因/来源，无路径）。"""
    items = plan.get("items", [])
    public_items = [
        {
            "standard_number": item["standard_number"],
            "name": item["name"],
            "category": item["category"],
            "reason": item["reason"],
            "source_site": item["source_site"],
        }
        for item in items[:MAX_PUBLIC_PLAN_ITEMS]
    ]
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": plan.get("counts", {}),
        "items": public_items,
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
            raise _stale_error("pending data changed inside apply transaction; rolled back")
        resolved_at = iso_now()
        applied = 0
        for item in items:
            cur = conn.execute(
                "UPDATE pending_lookup SET status=?, resolved_at=? WHERE id=? AND status='pending'",
                (RESOLVED_STATUS, resolved_at, int(item["id"])),
            )
            if cur.rowcount != 1:
                raise _stale_error(f"pending row changed inside apply transaction: id={item['id']}")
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
    """打开可写连接执行计划并关闭（apply 入口；域审计与 UPDATE 同事务）。"""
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
    """构造并返回 `pending_resolve_local` 操作契约（框架类由 maintenance_ops 注入，避免循环导入）。"""
    return op_cls(
        op_id="pending_resolve_local",
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=CANDIDATE_CATEGORIES,
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "AUDIT_ACTION",
    "AUDIT_RESOURCE",
    "CANDIDATE_CATEGORIES",
    "CATEGORY_INDEX_YEAR_UNKNOWN",
    "CATEGORY_LOCAL_NEWER",
    "CATEGORY_LOCAL_OLDER_PENDING_NEWER",
    "CATEGORY_NO_INDEX_MATCH",
    "CATEGORY_PENDING_YEAR_UNKNOWN",
    "CATEGORY_SAME_YEAR_DIFF_PART",
    "CATEGORY_SAME_YEAR_PART_SAME",
    "CATEGORY_UNPARSABLE",
    "DEFAULT_TIMEOUT_SECONDS",
    "EXCLUDED_REASONS",
    "MAX_PUBLIC_PLAN_ITEMS",
    "RESOLVED_STATUS",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
