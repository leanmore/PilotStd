# 模块：项目/监控/归档基线回填维护 op（archive_baseline_backfill）
# 设计说明（实现细节，供维护者）：
# 1) dry-run 与 apply 共用 build_plan；apply 在事务内重算并比对 plan_hash，文件变化即回滚。
# 2) 已登记路径集合同时查 file_index 与 doc_index，保证重复执行不重复插入。
# 3) 分类只读设置与解析器：skip 规则/扩展名不支持/解析失败进 doc_index；解析成功进 file_index。
# 4) 无法读取/无法 stat 的文件单列 manual，不猜标准号、不自动登记。
# 5) 跳过 .recycle 与 _external：回收站 94 与外部终态不纳入回填。
# 6) 标准侧插入使用 Status.ACTIVE.value 与现行标准语义，不覆盖既有 status。
# 7) 资料侧 source=legacy、reason=parse_failed_existing/skip_rule，保留可审计来源。
# 8) 不移动文件、不改权限；回滚依赖框架 apply 前自动备份。
# 9) 计划项按 path 排序，保证 plan_hash 稳定、便于 dry-run/apply 对照。
# 10) 公共视图截断 500 项，完整计划仍由 plan_token 绑定哈希校验。
# 11) apply 写域审计 ARCHIVE_BASELINE_BACKFILL_APPLY，框架再写 MAINTENANCE_OP_APPLY。
# 12) 该 op 只服务一次基线回填；新文件继续走 scan_and_index/mirror 新规则。
# 13) 不在本 op 内修 pending/announcement 历史漂移，避免范围蔓延。
# 14) 不在本 op 内删除重复；重复处置由 mirror/对账负责。
# 15) 不把无法判定文件塞进“未识别”目录，保持位置不变。
# 16) 分类失败不阻断整批：单文件异常转 manual 并继续。
# 17) 全部路径使用绝对路径，避免容器/宿主路径混用。
# 18) 计划哈希只覆盖 path/kind/sha256/size，不覆盖时间戳等易变字段。
# 19) 数据库连接使用 data_repair 的只读/可写连接与 deadline 保护。
# 20) 回填完成后由调用方再跑对账三查询，本 op 不自行宣称归零。

"""把库内既有文件按解析能力补登记到标准索引 / doc_index，不移动任何文件。

- 只读 dry-run：输出 标准 / 资料 / 无法判定 三类计数 + 计划项；
- apply：框架自动备份 + 计划令牌 + 审计；幂等（已登记路径跳过）；
- 不碰 `.recycle` / `_external`；不改文件、不改权限。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.status import Status
from pilotstd.core.time_utils import iso_now
from pilotstd.manager.organize.mirror_helpers import rule_for, rules_snapshot
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser

from . import data_repair

if TYPE_CHECKING:
    from .maintenance_ops import MaintenanceOp

OP_ID = "archive_baseline_backfill"
AUDIT_ACTION = "ARCHIVE_BASELINE_BACKFILL_APPLY"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
DEFAULT_TIMEOUT_SECONDS = data_repair.DEFAULT_TIMEOUT_SECONDS
MAX_PUBLIC_PLAN_ITEMS = 500
SKIP_DIRS = {
    ".recycle",
    "@recycle",
    "#recycle",
    "_external",
    "_quarantine",
    "@eadir",
    ".@__thumb",
    ".temporaryitems",
}
BASELINE_MANIFEST = Path(__file__).resolve().parent.parent / "data" / "archive_baseline_manifest_2522.csv"


def _library_root() -> str:
    from pilotstd.core.config import get_library_root
    from pilotstd.core.config.manager import ConfigManager

    return get_library_root(ConfigManager())


def _baseline_rels() -> set[str]:
    """清理基准 2,522 相对路径集合（包内 CSV；缺失时返回空，不阻塞）。"""
    if not BASELINE_MANIFEST.is_file():
        return set()
    with BASELINE_MANIFEST.open(encoding="utf-8", newline="") as fh:
        return {row["rel_path"] for row in csv.DictReader(fh) if row.get("rel_path")}


def _registered(conn: sqlite3.Connection) -> set[str]:
    # 只算“路径仍存在”的登记；死账不进入已登记集合，避免挡住重新登记
    from pilotstd.core.registration_validity import (
        TABLE_DOC_INDEX,
        TABLE_FILE_INDEX,
        is_live_registration,
    )

    file_rows = [dict(r) for r in conn.execute("SELECT * FROM file_index")]
    doc_rows = [dict(r) for r in conn.execute("SELECT * FROM doc_index")]
    paths = {str(r["file_path"]) for r in file_rows if is_live_registration(r, TABLE_FILE_INDEX)}
    paths |= {str(r["path"]) for r in doc_rows if is_live_registration(r, TABLE_DOC_INDEX)}
    return paths


def _classify(path: Path, root: Path, rules: dict[str, Any], parser: StandardParser) -> tuple[str, str, Any]:
    """返回 (kind, reason, parsed)；kind ∈ standard/doc/manual。"""
    try:
        rel = str(path.relative_to(root))
    # 正常 os.walk(root) 的路径都在库根下；仅路径不在 root 下或形态不同（如跨盘）才会走到这，退回文件名会让 rule_for
    # 丢失目录段、skip_folders 失效。
    # 分类依据因此变弱、本应跳过的目录内文件可能被登记；异常为何需要这层兜底待作者确认。
    except Exception:
        rel = path.name
    if rule_for(rel, path.name, rules):
        return "doc", "skip_rule", None
    try:
        parsed = parser.parse(path.name)
    # 解析器自身抛异常也被当成解析不出文件名，按存量 parse_failed_existing 归入 doc_index；这样单条坏文件名不阻断回填。
    # 代价是解析器 bug 或映射缺失会被记成资料、标准可能漏登记，排障需另行查看解析错误。
    except Exception:
        parsed = None
    if parsed is not None:
        return "standard", "parse_ok", parsed
    # 支持扩展名但解析不出：新规则留 inbox；存量按 legacy 进 doc_index
    return "doc", "parse_failed_existing", None


def build_plan(conn: sqlite3.Connection) -> dict[str, Any]:
    """只读生成回填计划；不写库、不移动文件。"""
    root = Path(_library_root())
    rules = rules_snapshot(_Settings())
    parser = StandardParser(build_code_mapping())
    registered = _registered(conn)
    baseline = {rel.replace("/", os.sep) for rel in _baseline_rels()}
    items: list[dict[str, Any]] = []
    counts = {
        "disk_files": 0,
        "already_registered": 0,
        "recycle_skipped": 0,
        "metadata_skipped": 0,
        "manual": 0,
        "standard": 0,
        "doc": 0,
        "top_level_files": 0,
        "extra_files": 0,
    }
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        kept_dirs: list[str] = []
        for dirname in dirnames:
            if dirname.lower() in SKIP_DIRS:
                counts["metadata_skipped"] += 1
            else:
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs
        if Path(dirpath) == root:
            counts["top_level_files"] = sum(1 for name in filenames if (Path(dirpath) / name).is_file())
        for name in filenames:
            path = Path(dirpath) / name
            if any(part.lower() in SKIP_DIRS for part in path.parts) or path.is_symlink():
                counts["metadata_skipped"] += 1
                continue
            counts["disk_files"] += 1
            sp = str(path)
            if sp in registered:
                counts["already_registered"] += 1
                continue
            try:
                digest = hash_file_content(sp)
                size = path.stat().st_size
            # 哈希或 stat 失败（权限/占用/已删）时不猜能否解析，记 manual/unreadable 且不自动登记，保证整批继续；
            # 这些路径只列为计划的 manual 项，本轮不会回填
            except OSError:
                counts["manual"] += 1
                items.append({"path": sp, "kind": "manual", "reason": "unreadable", "sha256": "", "size": 0})
                continue
            rel = str(path.relative_to(root))
            is_extra = rel not in baseline
            if is_extra:
                counts["extra_files"] += 1
            kind, reason, parsed = _classify(path, root, rules, parser)
            if kind == "manual":
                counts["manual"] += 1
            else:
                counts[kind] += 1
            items.append(
                {
                    "path": sp,
                    "kind": kind,
                    "reason": reason,
                    "sha256": digest,
                    "size": size,
                    "logical_code": str(getattr(parsed, "logical_code", "") or ""),
                    "number": int(getattr(parsed, "number", 0) or 0),
                    "year": int(getattr(parsed, "year", 0) or 0),
                    "part": int(getattr(parsed, "part", -1) or -1),
                    "std_name": str(getattr(parsed, "std_name", "") or ""),
                    "rel": rel,
                    "is_extra": is_extra,
                    "mtime": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
                }
            )
    counts["planned_inserts"] = counts["standard"] + counts["doc"]
    counts["planned_updates"] = counts["planned_inserts"]
    items.sort(key=lambda item: item["path"].lower())
    return {"items": items, "counts": counts, "observed": _build_observed(items, counts, baseline)}


class _Settings:
    """轻量 settings 读取器：复用 ConfigManager 的 scan.* 点分键。"""

    def __init__(self) -> None:
        from pilotstd.core.config.manager import ConfigManager

        self._cfg = ConfigManager()

    def get(self, key: str, default: Any = None) -> Any:
        return self._cfg.get(key, default)



def _build_observed(items: list[dict[str, Any]], counts: dict[str, Any], baseline: set[str]) -> dict[str, Any]:
    """dry-run 观测：基准/顶层/差异文件数 + 159 差异路径 + mtime 分组。"""
    extra = [item for item in items if item.get("is_extra")]
    mtime_groups: dict[str, int] = {}
    for item in extra:
        day = str(item.get("mtime", ""))[:10]
        mtime_groups[day] = mtime_groups.get(day, 0) + 1
    return {
        "baseline_files": len(baseline),
        "top_level_files": counts["top_level_files"],
        "extra_files": counts["extra_files"],
        "extra_paths": [
            {k: item.get(k) for k in ("rel", "kind", "reason", "is_extra", "mtime")}
            for item in extra
        ],
        "extra_mtime_groups": dict(sorted(mtime_groups.items())),
    }


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希覆盖真实插入目标（path/kind/sha256/size）。"""
    payload = [
        {k: item.get(k) for k in ("path", "kind", "sha256", "size")}
        for item in plan.get("items", [])
        if item.get("kind") in ("standard", "doc")
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """dry-run 响应：三类计数 + 截断计划项（人工判定单独列）。"""
    items = plan.get("items", [])
    counts = dict(plan.get("counts", {}))
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": counts,
        "items": items[:MAX_PUBLIC_PLAN_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_PLAN_ITEMS,
        "manual_items": [item for item in items if item.get("kind") == "manual"][:MAX_PUBLIC_PLAN_ITEMS],
        "observed": plan.get("observed", {}),
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """打开只读连接生成回填计划（dry-run 入口；不写库/不移动）。"""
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
    from .maintenance_ops import PlanStaleError

    return PlanStaleError(detail)


def _insert_item(conn: sqlite3.Connection, item: dict[str, Any], stamp: str) -> bool:
    """幂等插入一条登记；已存在返回 False。"""
    kind = item.get("kind")
    if kind == "standard":
        if conn.execute("SELECT 1 FROM file_index WHERE file_path=?", (item["path"],)).fetchone():
            return False
        if conn.execute("SELECT 1 FROM doc_index WHERE path=?", (item["path"],)).fetchone():
            return False
        conn.execute(
            "INSERT INTO file_index(file_path, logical_code, number, year, part, std_name, file_hash, "
            "status, scanned_at, file_status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')",
            (
                item["path"],
                item.get("logical_code", ""),
                int(item.get("number", 0)),
                int(item.get("year", 0)),
                int(item.get("part", -1)),
                item.get("std_name", ""),
                item.get("sha256", ""),
                Status.ACTIVE.value,
                stamp,
            ),
        )
        return True
    if kind == "doc":
        if conn.execute("SELECT 1 FROM file_index WHERE file_path=?", (item["path"],)).fetchone():
            return False
        if conn.execute("SELECT 1 FROM doc_index WHERE path=?", (item["path"],)).fetchone():
            return False
        conn.execute(
            "INSERT INTO doc_index(path, sha256, size, source, reason, status, created_at, updated_at) "
            "VALUES (?, ?, ?, 'legacy', ?, 'active', ?, ?)",
            (item["path"], item.get("sha256", ""), int(item.get("size", 0)), item.get("reason", ""), stamp, stamp),
        )
        return True
    return False


def apply_plan(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """单事务应用计划；计划变化则 stale 回滚；审计记录插入数与哈希。"""
    items = [item for item in plan.get("items", []) if item.get("kind") in ("standard", "doc")]
    plan_hash = canonical_plan_hash(plan)
    stamp = iso_now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if canonical_plan_hash(build_plan(conn)) != plan_hash:
            raise _stale_error("archive baseline files changed inside apply transaction; rolled back")
        inserted = 0
        for item in items:
            if _insert_item(conn, item, stamp):
                inserted += 1
        detail = {
            "plan_hash": plan_hash,
            "counts": plan.get("counts", {}),
            "inserted": inserted,
            "rollback": "db_auto_backup_restore; files untouched",
        }
        cur = conn.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
            (user_id, AUDIT_ACTION, resource or AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
        )
        conn.execute("COMMIT")
        return {"applied_rows": inserted, "audit_log_id": int(cur.lastrowid or 0)}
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
    """打开可写连接应用回填计划（框架已备份；事务见 apply_plan）。"""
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
    """构造 archive_baseline_backfill 维护 op 契约（只补登记，不移动文件）。"""
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("standard", "doc", "manual"),
        plan_fn=build_plan_from_db,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "OP_ID",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "public_plan_view",
]
