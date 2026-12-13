# 模块：项目/监控/一致性收口 op（root_consistency）
"""P2-19 replace / P2-20 rename 的受控数据 op（0.274.13）。

- replace：根上正本替换库内同名旧版；旧版进隔离区，两本账保持/改指目标路径。
- rename：`T 未知行业(T)` → `T 团体标准`，目录改名 + file_index/doc_index/standards 路径同步。
- 每条写 `root_consistency_intents`（pending→done），支持逐条回滚；不复用 root_relocation 表。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
from pathlib import Path
from typing import Any

from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.time_utils import iso_now

from . import data_repair

logger = logging.getLogger("pilotstd.monitor.root_consistency")

OP_ID = "root_consistency"
AUDIT_ACTION = "ROOT_CONSISTENCY_APPLY"
DEFAULT_TIMEOUT_SECONDS = 1800
MAX_PUBLIC_ITEMS = 500
OLD_T_DIR = "T 未知行业(T)"  # i18n-allow: 旧目录名
NEW_T_DIR = "T 团体标准"  # i18n-allow: 新目录名
REPLACEMENTS = (
    ("GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf", "GB 国家标准"),  # i18n-allow: 文件名/目录
    ("AQ 6111-2023 个体防护装备安全管理规范.pdf", "AQ 安全生产"),  # i18n-allow: 文件名/目录
    ("GBT 29463-2023 管壳式热交换器用垫片.pdf", "GB 国家标准"),  # i18n-allow: 文件名/目录
)


def _root() -> Path:
    return Path(get_library_root(ConfigManager()))


def _sha(path: str) -> str:
    try:
        return hash_file_content(path)
    except OSError as exc:
        raise RuntimeError(f"hash failed: {path}") from exc


def build_plan(conn: Any, *, root: str | None = None) -> dict[str, Any]:
    """只读生成 replace/rename 计划。"""
    base = Path(root or _root())
    items: list[dict[str, Any]] = []
    for name, folder in REPLACEMENTS:
        source = base / name
        target = base / folder / name
        if not source.is_file() or not target.is_file():
            continue
        items.append(
            {
                "mode": "replace",
                "source": str(source),
                "target": str(target),
                "old_path": str(target),
                "quarantine": str(base / "_quarantine" / "root_consistency" / name),
                "ledger_kind": "file_index",
                "row_id": 0,
                "sha256": _sha(str(source)),
                "size": source.stat().st_size,
            }
        )
    old_dir, new_dir = base / OLD_T_DIR, base / NEW_T_DIR
    if old_dir.is_dir() and not new_dir.exists():
        items.append(
            {
                "mode": "rename",
                "source": str(old_dir),
                "target": str(new_dir),
                "old_path": str(old_dir),
                "quarantine": "",
                "ledger_kind": "directory",
                "row_id": 0,
                "sha256": "",
                "size": 0,
            }
        )
    counts = {
        "replace": sum(1 for item in items if item["mode"] == "replace"),
        "rename": sum(1 for item in items if item["mode"] == "rename"),
        "planned_updates": len(items),
    }
    return {"items": items, "counts": counts, "root": str(base)}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    # 只绑定可执行字段；展示字段变化不让令牌失效
    payload = [{k: item.get(k) for k in ("mode", "source", "target", "sha256")} for item in plan.get("items", [])]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    # 截断只影响展示；完整计划由令牌绑定
    items = plan.get("items", [])
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    # dry-run 只读连接 + deadline
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def _insert_intent(conn: Any, plan_hash: str, item: dict[str, Any]) -> int:
    # 先落 pending，再做文件动作；失败可人工按 id 回滚
    cur = conn.execute(
        "INSERT INTO root_consistency_intents"
        " (plan_hash, mode, source, target, old_path, quarantine, ledger_kind,"
        " row_id, sha256, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
        (
            plan_hash,
            item["mode"],
            item["source"],
            item["target"],
            item.get("old_path", ""),
            item.get("quarantine", ""),
            item.get("ledger_kind", ""),
            int(item.get("row_id") or 0),
            item.get("sha256", ""),
            iso_now(),
            iso_now(),
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def _set_done(conn: Any, intent_id: int, state: str = "done") -> None:
    # 状态迁移单独提交，便于崩溃后按 pending/done 恢复
    conn.execute(
        "UPDATE root_consistency_intents SET state=?, updated_at=? WHERE id=?",
        (state, iso_now(), intent_id),
    )
    conn.commit()


def _replace(conn: Any, item: dict[str, Any]) -> None:
    # replace 必须同时清根行/更新目标行/退役旧 standards/指向新 standards。
    source, target, quarantine = Path(item["source"]), Path(item["target"]), Path(item["quarantine"])
    if not target.is_file():
        raise FileNotFoundError(str(target))
    source_hash = _sha(str(source))
    size = source.stat().st_size
    root_fi = conn.execute("SELECT * FROM file_index WHERE file_path=?", (str(source),)).fetchone()
    target_fi = conn.execute("SELECT * FROM file_index WHERE file_path=?", (str(target),)).fetchone()
    # 隔离区是“移出库”的旧版，不应有 file_index 行；历史行在这里一并清掉，
    # 避免 target+quarantine 被下游 duplicate 检查算成库内重复。
    quarantine_fi = conn.execute("SELECT id FROM file_index WHERE file_path=?", (str(quarantine),)).fetchone()
    new_std = conn.execute(
        "SELECT id FROM standards WHERE sha256=? ORDER BY"
        " CASE WHEN local_path IS NULL THEN 0 ELSE 1 END, id DESC LIMIT 1",
        (source_hash,),
    ).fetchone()
    old_std = conn.execute("SELECT id FROM standards WHERE local_path=?", (str(target),)).fetchone()
    moved_old = False
    if target.exists():
        quarantine.parent.mkdir(parents=True, exist_ok=True)
        if quarantine.exists():
            raise FileExistsError(str(quarantine))
        shutil.move(str(target), str(quarantine))
        moved_old = True
    try:
        shutil.move(str(source), str(target))
        conn.execute("BEGIN IMMEDIATE")
        try:
            if root_fi is not None:
                conn.execute("DELETE FROM file_index WHERE id=?", (int(root_fi["id"]),))
            if quarantine_fi is not None:
                conn.execute("DELETE FROM file_index WHERE id=?", (int(quarantine_fi["id"]),))
            if target_fi is not None:
                conn.execute(
                    "UPDATE file_index SET file_hash=?, scanned_at=?, file_status='active', missing_at=NULL WHERE id=?",
                    (source_hash, iso_now(), int(target_fi["id"])),
                )
            elif root_fi is not None:
                # 目标行缺失时把根行改指目标，保留元数据；避免出现无登记
                conn.execute(
                    "UPDATE file_index SET file_path=?, file_hash=?, scanned_at=?,"
                    " file_status='active', missing_at=NULL WHERE id=?",
                    (str(target), source_hash, iso_now(), int(root_fi["id"])),
                )
            if new_std is not None:
                if old_std is not None and int(old_std["id"]) != int(new_std["id"]):
                    # standards 无 superseded 枚举；用 local_path=NULL + pending 表达不再指向文件
                    conn.execute(
                        "UPDATE standards SET local_path=NULL, scan_status='pending',"
                        " updated_at=CURRENT_TIMESTAMP WHERE id=?",
                        (int(old_std["id"]),),
                    )
                conn.execute(
                    "UPDATE standards SET local_path=?, scan_status='indexed', size=?,"
                    " updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (str(target), size, int(new_std["id"])),
                )
            elif old_std is not None:
                # 只有旧内容行时，直接把它更新为新文件（不删行）
                conn.execute(
                    "UPDATE standards SET sha256=?, size=?, local_path=?,"
                    " scan_status='indexed', updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (source_hash, size, str(target), int(old_std["id"])),
                )
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    except Exception:
        if target.is_file() and not source.exists():
            shutil.move(str(target), str(source))
        if moved_old and quarantine.is_file() and not target.exists():
            shutil.move(str(quarantine), str(target))
        raise


def _rename(conn: Any, item: dict[str, Any]) -> None:
    # 目录先改名；DB 三表同事务改前缀，失败把目录改回
    old, new = Path(item["source"]), Path(item["target"])
    if new.exists():
        raise FileExistsError(str(new))
    os.rename(old, new)
    old_prefix, new_prefix = str(old) + os.sep, str(new) + os.sep
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute(
            "UPDATE file_index SET file_path=REPLACE(file_path, ?, ?) WHERE file_path LIKE ?",
            (old_prefix, new_prefix, old_prefix + "%"),
        )
        conn.execute(
            "UPDATE doc_index SET path=REPLACE(path, ?, ?) WHERE path LIKE ?",
            (old_prefix, new_prefix, old_prefix + "%"),
        )
        conn.execute(
            "UPDATE standards SET local_path=REPLACE(local_path, ?, ?) WHERE local_path LIKE ?",
            (old_prefix, new_prefix, old_prefix + "%"),
        )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        os.rename(new, old)
        raise


def apply_plan(conn: Any, plan: dict[str, Any], *, user_id: int | None = None, resource: str = "") -> dict[str, Any]:
    # 逐条执行；失败即停，已 done 条目保留，可用 plan_hash 回滚
    plan_hash = canonical_plan_hash(plan)
    applied = 0
    for item in plan.get("items", []):
        intent_id = _insert_intent(conn, plan_hash, item)
        try:
            if item["mode"] == "replace":
                _replace(conn, item)
            elif item["mode"] == "rename":
                _rename(conn, item)
            else:
                raise ValueError(item["mode"])
            _set_done(conn, intent_id)
            applied += 1
        except Exception as exc:  # noqa: BLE001 - 逐条失败即停，意图留 pending
            logger.error("一致性收口失败: %s %s: %s", item["mode"], item["source"], exc)  # i18n-allow: 内部日志
            raise RuntimeError(f"{item['mode']} {item['source']}: {exc}") from exc
    detail = {"plan_hash": plan_hash, "applied": applied}
    cur = conn.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (
            user_id,
            AUDIT_ACTION,
            resource or f"POST /api/maintenance/ops/{OP_ID}/apply",
            json.dumps(detail, ensure_ascii=False),
        ),
    )
    conn.commit()
    return {"applied_rows": applied, "audit_log_id": int(cur.lastrowid or 0)}


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = "",
) -> dict[str, Any]:
    # apply 用可写连接；框架负责备份/令牌/审计外层
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id, resource=audit_resource)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def rollback_plan_from_db(db_path: str, plan_hash: str) -> int:
    """按 plan_hash 倒序回滚 done 意图（replace/rename 各自逆操作）。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        rows = conn.execute(
            "SELECT * FROM root_consistency_intents WHERE plan_hash=? AND state='done' ORDER BY id DESC",
            (plan_hash,),
        ).fetchall()
        for row in rows:
            row = dict(row)
            if row["mode"] == "replace":
                target, source, quarantine = Path(row["target"]), Path(row["source"]), Path(row["quarantine"])
                if target.is_file() and quarantine.is_file():
                    shutil.move(str(target), str(source))
                    shutil.move(str(quarantine), str(target))
            else:
                old, new = Path(row["source"]), Path(row["target"])
                if new.is_dir() and not old.exists():
                    os.rename(new, old)
                    old_prefix, new_prefix = str(old) + os.sep, str(new) + os.sep
                    conn.execute(
                        "UPDATE file_index SET file_path=REPLACE(file_path, ?, ?) WHERE file_path LIKE ?",
                        (new_prefix, old_prefix, new_prefix + "%"),
                    )
                    conn.execute(
                        "UPDATE doc_index SET path=REPLACE(path, ?, ?) WHERE path LIKE ?",
                        (new_prefix, old_prefix, new_prefix + "%"),
                    )
                    conn.execute(
                        "UPDATE standards SET local_path=REPLACE(local_path, ?, ?) WHERE local_path LIKE ?",
                        (new_prefix, old_prefix, new_prefix + "%"),
                    )
            _set_done(conn, int(row["id"]), "rolled_back")
        return len(rows)
    finally:
        conn.close()


def build_op(op_cls: type, risk_level: str) -> Any:
    # 注册到通用 maintenance 框架，复用 ops dry-run/apply 路由
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("replace", "rename"),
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
    "canonical_plan_hash",
    "public_plan_view",
    "rollback_plan_from_db",
]
