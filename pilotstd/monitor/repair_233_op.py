# 模块：项目/监控/233 漂移修复维护操作
"""维护操作 `repair_233`：把 0.274.17 的 233 漂移定点修复暴露为 admin API 可调 op。

核心实现仍是 `pilotstd/manager/repair_233.py`（与离线脚本 `scripts/ops/repair_233.py`
同源），本模块只做三件事，**不复制任何修复判据**：

1. `db_path` 适配：框架按路径调用，核心函数接受连接/`Database`；
2. 计划哈希：只覆盖真实 UPDATE 目标（pending 行号 + favorite 编号/可修性 + stale_days），
   同一数据重复 dry-run 稳定，数据一变即失效（409 `plan_stale`）；
3. 单事务包装：`BEGIN IMMEDIATE` 内二次校验计划，再调用 `apply_233`；任一组失败整体回滚。

语义（与核心模块一致，API 侧零新增）：

- pending 组：只把 `reason` 改为 `file_missing`，不改 `status`/`file_path`，不删行；
- favorite 组：仅目标编号（默认 123）→ `abandoned` + `no_adapter_for_type`，不动其它行；
- 审计由 `apply_233` 先写域审计再 UPDATE（`PENDING_MISSING_CONFIRMED` /
  `FAVORITE_UNSUPPORTED`），本模块**不重复写同一动作**；框架另写包络审计；
- 无 DELETE、无文件移动；第二次 apply 计划为空 → 框架短路 `already_clean`（不写域审计）。
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from typing import Any, cast

from pilotstd.manager import repair_233

from . import data_repair

OP_ID = "repair_233"
# 两组漂移与周巡检报告同名；同时作为运维操作列表的分类展示
CATEGORIES = repair_233.DRIFT_KEYS
DEFAULT_TIMEOUT_SECONDS = data_repair.DEFAULT_TIMEOUT_SECONDS
# 预演响应里待确认行号回传上限（防超大库把响应撑爆；应用内部用完整计划）
MAX_PUBLIC_IDS = 500


def _preview(conn: Any) -> dict[str, Any]:
    """按核心实现的默认目标（favorite_id=123、stale_days=30）生成只读计划。"""
    return cast("dict[str, Any]", repair_233.preview_233(conn))


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：只覆盖真实 UPDATE 目标（排序后的 pending 行号 + favorite 可修性 + 窗口）。"""
    pending = plan.get("pending") or {}
    favorite = plan.get("favorite") or {}
    payload = {
        "pending_ids": sorted(int(item) for item in pending.get("ids") or []),
        "favorite_id": int(favorite.get("id") or 0),
        "favorite_would_update": int(favorite.get("would_update") or 0),
        "stale_days": int(plan.get("stale_days") or 0),
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（只含行号/计数/状态，不含文件路径）。"""
    pending = plan.get("pending") or {}
    favorite = plan.get("favorite") or {}
    ids = [int(item) for item in pending.get("ids") or []]
    pending_would = int(pending.get("would_update") or 0)
    favorite_would = int(favorite.get("would_update") or 0)
    before = dict(plan.get("drift_before") or {})
    after = dict(plan.get("drift_after") or {})
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": {
            # 框架用 planned_updates==0 判「已收敛」
            "planned_updates": pending_would + favorite_would,
            "pending_would_update": pending_would,
            "favorite_would_update": favorite_would,
            "pending_checked": int(pending.get("checked") or 0),
            "favorite_id": int(favorite.get("id") or 0),
            "stale_days": int(plan.get("stale_days") or 0),
            "drift_before": before,
            "drift_after": after,
        },
        "pending": {
            "would_update": pending_would,
            "updated": int(pending.get("updated") or 0),
            "checked": int(pending.get("checked") or 0),
            "reason": str(pending.get("reason") or repair_233.PENDING_REASON),
            "ids": ids[:MAX_PUBLIC_IDS],
            "ids_truncated": len(ids) > MAX_PUBLIC_IDS,
        },
        "favorite": dict(favorite),
        "drift_before": before,
        "drift_after": after,
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """打开只读连接生成计划（dry-run 入口；只读连接 + SQL 超时看门狗）。"""
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return _preview(conn)
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def _stale_error(detail: str) -> Exception:
    """延迟导入 `PlanStaleError`（本模块被 maintenance_ops 反向导入，模块级导入会成环）。"""
    from .maintenance_ops import PlanStaleError

    return cast("Exception", PlanStaleError(detail))


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = "",
) -> dict[str, Any]:
    """单事务应用：二次校验计划 → `apply_233`（域审计先行）→ 返回计数与审计编号。

    `audit_resource` 仅为框架契约保留；域审计的 resource 由核心模块固定为
    `scripts/ops/repair_233.py`（与离线脚本同一实现），避免出现两份不同来源的审计。
    """
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        conn.execute("BEGIN IMMEDIATE")
        try:
            if canonical_plan_hash(_preview(conn)) != canonical_plan_hash(plan):
                raise _stale_error("repair_233 data changed inside apply transaction; rolled back")
            try:
                result = repair_233.apply_233(conn, user_id=user_id)
            except repair_233.RepairConflictError as exc:
                # 组内行数与计划不符属并发变更，框架按 409 plan_conflict 映射
                raise data_repair.PlanConflictError(str(exc)) from exc
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()
    audit_ids = [int(item) for item in result["audit"]["ids"]]
    updated = int(result["pending"]["updated"]) + int(result["favorite"]["updated"])
    return {
        "applied_rows": updated,
        "audit_log_id": max(audit_ids, default=0),
        "audit_ids": audit_ids,
        "drift_before": result["drift_before"],
        "drift_after": result["drift_after"],
        "updated": {
            "pending": int(result["pending"]["updated"]),
            "favorite": int(result["favorite"]["updated"]),
        },
    }


def build_op(op_cls: type, risk_level: str) -> Any:
    """构造并返回 `repair_233` 操作契约（框架类由 maintenance_ops 注入，避免循环导入）。"""
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=CATEGORIES,
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "CATEGORIES",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_PUBLIC_IDS",
    "OP_ID",
    "apply_plan_from_db",
    "build_op",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
