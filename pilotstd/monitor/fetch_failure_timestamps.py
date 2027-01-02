# 模块：项目/监控/`fetch_failures.created_at` 历史时区修复（GOV-12 / DEP-02）
"""`fetch_failures.created_at` 历史时区修复的核心逻辑（CLI 与 admin API 同源）。

背景：三个写入点历史上省略 `created_at`，由 SQLite `CURRENT_TIMESTAMP` 写入 UTC naive；
v73 迁移按运行机本地偏移补了偏移，使 UTC 墙上时间被误标为本地时间。新写入点已显式写
`+00:00`；本模块只处理**历史行**，且必须由操作者显式给出 `--v73-offset`（不猜测偏移）。

安全边界：
- 只改 `fetch_failures.created_at` 这一列；不删行、不动其它列/表/schema；
- dry-run 只读；apply 在单事务内重建计划并比对 `plan_hash`，逐行 `WHERE id=? AND old IS ?`
  （旧值不匹配则整批回滚）；
- API 路径由路由层在 apply 前做整库备份并写 manifest；CLI 路径由脚本写整库备份 + manifest；
- manifest 可按 `--rollback` 精确恢复；当前值全部等于 manifest 的 new 才恢复，任一不符整批拒绝。

本模块不负责脚本/路由的备份、令牌、审计与任务历史；这些由各自入口承担（避免两套语义）。
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from . import data_repair

# SQLite CURRENT_TIMESTAMP 的 naive UTC 形态（补 +00:00，不改墙上时间）。
NAIVE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})$")
# T 分隔带偏移：v73 追加的本地偏移或显式偏移，按偏移值区分是否可按 v73 误标修复。
OFFSET_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})([+-]\d{2}:\d{2})$")
# 显式 UTC 的两种可接受写法（含小数秒与 Z），视为已正确、无需改写。
EXPLICIT_UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)$")
# 操作者传入的 v73 运行机偏移，只接受 ±HH:MM，避免含糊时区名导致误判。
OFFSET_ARG_RE = re.compile(r"^([+-])(?:0\d|1[0-4]):[0-5]\d$")

TABLE = "fetch_failures"
COLUMN = "created_at"
AUDIT_REPAIR = "FETCH_FAILURE_TIMESTAMPS_REPAIR"
AUDIT_ROLLBACK = "FETCH_FAILURE_TIMESTAMPS_ROLLBACK"
# 超时上限：只约束 SQL 看门狗，避免长事务无限占用维护请求。
DEFAULT_TIMEOUT_SECONDS = 120
# 明细截断上限：避免响应过大；完整计划仍由 plan_hash 约束。
MAX_PUBLIC_ITEMS = 200


@dataclass
class RowPlan:
    """一条历史时间行的分类与新值（new 为 None 表示不改写）。"""

    kind: str
    row_id: int
    old: str | None
    new: str | None


def normalize_v73_offset(value: str | None) -> str | None:
    """校验/规范化 v73 偏移：None/空串 → None；只接受 ±HH:MM。"""
    if value is None:
        return None
    text = str(value).strip()
    if text == "":
        return None
    # 仅接受 ±HH:MM；非法偏移直接拒绝，避免猜测错误偏移。
    if not OFFSET_ARG_RE.match(text):
        raise ValueError("invalid v73_offset (expect ±HH:MM)")
    return text


def classify_value(value: Any, v73_offset: str | None) -> tuple[str, str | None]:
    """按取值形态分类；返回 (kind, 新值或 None)，不访问/不修改数据库。"""
    text = "" if value is None else str(value).strip()
    # 空值不参与修复，保持原样，避免把 NULL/空串改写成伪造时间。
    if not text:
        return "empty", None
    naive = NAIVE_RE.match(text)
    if naive:
        # SQLite 写入的 UTC naive：只补显式 +00:00，墙上时间不变。
        return "naive_utc", f"{naive.group(1)}T{naive.group(2)}+00:00"
    off = OFFSET_RE.match(text)
    if off:
        wall, offset = off.group(1), off.group(2)
        # 已是显式 UTC，无需改写（幂等）。
        if offset == "+00:00":
            return "explicit_utc", None
        # 仅当操作者确认 v73 运行机偏移时才按误标改写，避免误伤真实本地时间。
        if v73_offset is not None and offset == v73_offset:
            return "v73_mislabeled", f"{wall}+00:00"
        return "offset_needs_review", None
    if EXPLICIT_UTC_RE.match(text):
        return "explicit_utc", None
    return "unparseable", None


def scan_plans(conn: sqlite3.Connection, v73_offset: str | None) -> list[RowPlan]:
    """只读扫描全表，返回每行分类与新值；不写库。"""
    rows = conn.execute(f"SELECT id, {COLUMN} FROM {TABLE} ORDER BY id").fetchall()
    plans: list[RowPlan] = []
    for row in rows:
        is_row = isinstance(row, sqlite3.Row)
        old = row[COLUMN] if is_row else row[1]
        row_id = row["id"] if is_row else row[0]
        kind, new = classify_value(old, v73_offset)
        plans.append(RowPlan(kind=kind, row_id=int(row_id), old=old, new=new))
    return plans


def summarize(plans: list[RowPlan]) -> tuple[dict[str, int], dict[str, int]]:
    """统计分类计数与非 UTC 偏移直方图（供操作者在窗口前核对）。"""
    counts: dict[str, int] = {}
    offsets: dict[str, int] = {}
    for plan in plans:
        counts[plan.kind] = counts.get(plan.kind, 0) + 1
        matched = OFFSET_RE.match((plan.old or "").strip())
        # 只统计显式非 UTC 偏移，便于识别 v73 运行机偏移；+00:00 已正确不列入。
        if matched and matched.group(2) != "+00:00":
            offsets[matched.group(2)] = offsets.get(matched.group(2), 0) + 1
    return counts, dict(sorted(offsets.items()))


def _items(plans: list[RowPlan]) -> list[dict[str, Any]]:
    """待改写项（确定性排序），同时作为 manifest 的 rows 来源。"""
    return [
        {"id": p.row_id, "old": p.old, "new": p.new, "kind": p.kind}
        for p in plans
        if p.new is not None
    ]


def _needs_review(plans: list[RowPlan]) -> list[dict[str, Any]]:
    """需人工核对的行（不自动改写）；只投影安全字段。"""
    return [
        {"id": p.row_id, "old": p.old, "kind": p.kind}
        for p in plans
        if p.kind in ("offset_needs_review", "unparseable")
    ]


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：覆盖 v73_offset + 待改写行的 (id, old, new, kind)，排序 JSON sha256。"""
    import hashlib

    rows = [
        {
            "id": int(item.get("id") or 0),
            "old": item.get("old"),
            "new": item.get("new"),
            "kind": str(item.get("kind") or ""),
        }
        for item in plan.get("items", [])
    ]
    rows.sort(key=lambda item: int(item["id"]))
    blob = json.dumps(
        {"v73_offset": plan.get("v73_offset"), "rows": rows},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_plan(conn: sqlite3.Connection, v73_offset: str | None = None) -> dict[str, Any]:
    """只读生成内部计划（items 全量；公开视图再截断）。"""
    normalized = normalize_v73_offset(v73_offset)
    plans = scan_plans(conn, normalized)
    counts, offsets = summarize(plans)
    items = _items(plans)
    counts["planned_updates"] = len(items)
    counts["total"] = len(plans)
    return {
        "v73_offset": normalized,
        "counts": counts,
        "offset_histogram": offsets,
        "items": items,
        "needs_review": _needs_review(plans),
    }


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（截断明细；plan_hash 覆盖全量）。"""
    items = list(plan.get("items") or [])
    review = list(plan.get("needs_review") or [])
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": plan.get("counts", {}),
        "offset_histogram": plan.get("offset_histogram", {}),
        "v73_offset": plan.get("v73_offset"),
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
        "needs_review": review[:MAX_PUBLIC_ITEMS],
        "needs_review_truncated": len(review) > MAX_PUBLIC_ITEMS,
    }


def build_plan_from_db(
    db_path: str,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    v73_offset: str | None = None,
) -> dict[str, Any]:
    """打开只读连接生成计划并关闭（dry-run 入口；只读连接 + 超时看门狗）。"""
    # 库不存在时必须显式报错，避免在错误路径上生成“空计划”。
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        plan = build_plan(conn, v73_offset)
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


def _write_manifest(path: str, plan: dict[str, Any], plan_hash: str) -> None:
    """原子写 manifest（先写临时文件再 os.replace），写失败抛错、不进入 UPDATE。"""
    payload = {
        "table": TABLE,
        "column": COLUMN,
        "db": Path(plan.get("db_path") or "").name if plan.get("db_path") else "",
        "v73_offset": plan.get("v73_offset"),
        "plan_hash": plan_hash,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "rows": [{"id": int(item["id"]), "old": item["old"], "new": item["new"]} for item in plan.get("items", [])],
    }
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        os.replace(tmp, target)
    except Exception:
        # 临时文件清理失败可忽略，但主错误不能丢。
        with suppress(OSError):
            os.unlink(tmp)
        raise


def next_manifest_path(db_path: str) -> str:
    """生成不与现有文件冲突的 manifest 路径（脚本/API 同一命名口径）。"""
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    base = f"{db_path}.repair-{stamp}"
    candidate = f"{base}.json"
    seq = 1
    while Path(candidate).exists():
        candidate = f"{base}_{seq}.json"
        seq += 1
    return candidate


def apply_plan(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    audit_action: str = AUDIT_REPAIR,
    audit_resource: str = "fetch_failure_timestamps",
    manifest_path: str | None = None,
    write_audit: bool = True,
) -> dict[str, Any]:
    """单事务应用计划；可写 manifest 与域审计。计划与事务内重算不一致 → 回滚拒绝。"""
    items = plan.get("items") or []
    # 空计划不备份/不写 manifest，确保幂等。
    if not items:
        return {"applied_rows": 0, "audit_log_id": 0, "manifest_file": ""}
    plan_hash = canonical_plan_hash(plan)
    v73_offset = plan.get("v73_offset")
    conn.execute("BEGIN IMMEDIATE")
    written_manifest = ""
    try:
        # 事务内再校验，防 dry-run 后行变化导致按旧计划改写。
        if canonical_plan_hash(build_plan(conn, v73_offset)) != plan_hash:
            raise _stale_error("fetch_failures rows changed inside apply transaction; rolled back")
        if manifest_path:
            _write_manifest(manifest_path, plan, plan_hash)
            written_manifest = os.path.basename(manifest_path)
        applied = 0
        for item in items:
            cur = conn.execute(
                f"UPDATE {TABLE} SET {COLUMN}=? WHERE id=? AND {COLUMN} IS ?",
                (item["new"], int(item["id"]), item["old"]),
            )
            # 旧值不匹配说明并发变更；整批回滚，避免部分写入。
            if cur.rowcount != 1:
                raise _stale_error(f"fetch_failures row changed inside apply transaction: id={item['id']}")
            applied += 1
        audit_log_id = 0
        if write_audit:
            detail = {
                "plan_hash": plan_hash,
                "v73_offset": v73_offset,
                "counts": plan.get("counts", {}),
                "manifest_file": written_manifest,
            }
            cur = conn.execute(
                "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
                (user_id, audit_action, audit_resource, json.dumps(detail, ensure_ascii=False)),
            )
            audit_log_id = int(cur.lastrowid or 0)
        conn.execute("COMMIT")
        return {"applied_rows": applied, "audit_log_id": audit_log_id, "manifest_file": written_manifest}
    except Exception:
        conn.execute("ROLLBACK")
        if written_manifest:
            # 清理 manifest 失败不影响回滚结果，避免掩盖主错误。
            with suppress(OSError):
                os.unlink(manifest_path)  # type: ignore[arg-type]
        raise


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_action: str = AUDIT_REPAIR,
    audit_resource: str = "fetch_failure_timestamps",
    manifest_path: str | None = None,
    write_audit: bool = True,
) -> dict[str, Any]:
    """打开可写连接执行计划并关闭（API apply 入口）。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(
            conn,
            plan,
            user_id=user_id,
            audit_action=audit_action,
            audit_resource=audit_resource,
            manifest_path=manifest_path,
            write_audit=write_audit,
        )
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()
__all__ = [
    "AUDIT_REPAIR",
    "AUDIT_ROLLBACK",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_PUBLIC_ITEMS",
    "RowPlan",
    "apply_plan",
    "apply_plan_from_db",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "classify_value",
    "next_manifest_path",
    "normalize_v73_offset",
    "public_plan_view",
    "scan_plans",
    "summarize",
]
