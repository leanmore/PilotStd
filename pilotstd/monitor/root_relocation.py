# 模块：项目/监控/库根归位 op（root_relocation）
"""库根归位：把 `/standards` 根下的散件按现有映射归入分类目录，并同步两本账。

设计要点（0.274.9 / D）：

- dry-run 五类**互斥**：relocatable + skipped_by_rule + undecidable + conflict +
  dup_at_target = 库根文件数；apply 后库根 = 原数 − relocatable。
- 只移动库根**直接文件**；目标目录必须来自 `get_folder_name()` 且已存在，不新建。
- 目标同名不同内容 → conflict（不覆盖、留原处）；目标同 sha256 → dup_at_target
  （不移动，原文件按重复规则处置）；无法解析/无登记 → undecidable（不动，出清单）。
- 文件移动与账本更新不在一个 SQLite 事务里：先写 `root_relocation_intents`（pending），
  再移动、再改账、再标 done；失败按意图回退，崩后 recover 不猜。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Any

from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.path_rules import is_skipped_path
from pilotstd.core.time_utils import iso_now
from pilotstd.manager.organize.mirror_helpers import (
    REASON_EXCLUDE_PATTERN,
    rule_for,
    rules_snapshot,
)
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser

from . import data_repair
from .root_file_rules import pick_root_ledger, resolve_root_entry

logger = logging.getLogger("pilotstd.monitor.root_relocation")

OP_ID = "root_relocation"
AUDIT_ACTION = "ROOT_RELOCATION_APPLY"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
DEFAULT_TIMEOUT_SECONDS = 1800
# 2026-12-14 P2-17：900 条归位 dry-run 需完整列出 900 条去向（原先 500 截断）
MAX_PUBLIC_ITEMS = 1000

# 工程图号：45000CV-DP01-0002 / 45000CV-DW01-0001
# 解析器会把 DP01/DW01 当标准号（DP0/DW0），属于误判，不是可归位标准。
_DRAWING_NUMBER_RE = re.compile(r"^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}")

STATE_DONE = "done"
STATE_MOVED = "moved"
STATE_LEDGER_UPDATED = "ledger_updated"
STATE_PENDING = "pending"
STATE_ROLLED_BACK = "rolled_back"
STATE_FAILED = "failed"


def _library_root() -> str:
    """库根：与归档/扫描同源，测试可 monkeypatch。"""
    # 不缓存：ConfigManager 改 storage.root_dir 后立即生效
    return get_library_root(ConfigManager())


def _sha256(path: str) -> str:
    # 读失败返回空：归位计划按“无指纹”处理，不抛异常中断整批
    digest = ""
    try:
        digest = hash_file_content(path)
    except OSError:
        digest = ""
    return digest


def _registered_rows(conn: Any) -> tuple[dict[str, dict], dict[str, dict], dict[str, dict]]:
    """按源路径索引三本账的登记行（只读，不判活；判活由 plan 做）。"""
    # 三本账一次载入，后面逐文件只做内存命中，不 N+1 查询
    file_rows = {str(r["file_path"]): dict(r) for r in conn.execute("SELECT * FROM file_index")}
    doc_rows = {str(r["path"]): dict(r) for r in conn.execute("SELECT * FROM doc_index")}
    std_rows = {
        str(r["local_path"]): dict(r)
        for r in conn.execute("SELECT * FROM standards WHERE local_path IS NOT NULL AND local_path<>''")
    }
    return file_rows, doc_rows, std_rows


def _classify_counts() -> dict[str, int]:
    # 五类互斥；dry-run/apply 都以这组键为准，避免两边口径漂移
    return {
        "relocatable": 0,
        "skipped_by_rule": 0,
        "undecidable": 0,
        "conflict": 0,
        "dup_at_target": 0,
    }


def build_plan(conn: Any, *, root: str | None = None) -> dict[str, Any]:
    """只读生成归位计划；不移动文件、不写库。"""
    base = Path(root or _library_root())
    parser = StandardParser(build_code_mapping())
    rules = rules_snapshot(ConfigManager())
    file_rows, doc_rows, std_rows = _registered_rows(conn)
    counts = _classify_counts()
    items: list[dict[str, Any]] = []
    parse_misclass = 0
    if not base.is_dir():
        return {"items": [], "counts": counts, "root": str(base), "parse_misclass": 0}
    for entry in sorted(base.iterdir(), key=lambda p: p.name.lower()):
        # 只处理根直接文件；目录/符号链接不进入归位计划
        if not entry.is_file() or entry.is_symlink():
            continue
        if is_skipped_path(str(entry)):
            counts["skipped_by_rule"] += 1
            continue
        if _is_hidden_or_temp(entry.name):
            counts["skipped_by_rule"] += 1
            continue
        size = entry.stat().st_size
        digest = _sha256(str(entry))
        # 确定性规则/排除词/解析统一在 root_file_rules 决策；这里只做分类计数与落账
        folder, action, reason = resolve_root_entry(
            entry.name,
            size,
            base=base,
            parser=parser,
            excluded=rule_for("", entry.name, rules) == REASON_EXCLUDE_PATTERN,
            drawing_number=bool(_DRAWING_NUMBER_RE.match(entry.name)),
        )
        if reason == "exclude_pattern":
            counts["skipped_by_rule"] += 1
            continue
        if reason in ("parse_misclass", "parse_failed"):
            if reason == "parse_misclass":
                parse_misclass += 1
            counts["undecidable"] += 1
            items.append(_item(entry, "", "", digest, size, state="undecidable", reason=reason))
            continue
        if reason == "target_dir_missing":
            counts["skipped_by_rule"] += 1
            items.append(_item(entry, "", folder, digest, size, state="skipped_by_rule",
                               reason=reason, action=action))
            continue
        target = base / folder / entry.name
        if target.exists():
            if _sha256(str(target)) == digest:
                counts["dup_at_target"] += 1
                items.append(_item(entry, str(target), folder, digest, size, state="dup_at_target"))
            else:
                counts["conflict"] += 1
                items.append(_item(entry, str(target), folder, digest, size, state="conflict"))
            continue
        source = str(entry)
        ledger = pick_root_ledger(source, file_rows, doc_rows, std_rows)
        if ledger is None:
            counts["undecidable"] += 1
            items.append(_item(entry, str(target), folder, digest, size, state="undecidable", reason="no_ledger"))
            continue
        item = _item(entry, str(target), folder, digest, size, state="relocatable", action=action)
        item.update(ledger)
        counts["relocatable"] += 1
        items.append(item)
    return {
        "items": items,
        "counts": counts,
        "root": str(base),
        "parse_misclass": parse_misclass,
    }


def _is_hidden_or_temp(name: str) -> bool:
    # 隐藏/临时文件与共享 path_rules 的口径保持一致
    return name.startswith(".") or name.endswith((".tmp", ".partial"))


def _item(
    entry: Path,
    target: str,
    folder: str,
    digest: str,
    size: int,
    *,
    state: str,
    reason: str = "",
    action: str = "",
) -> dict[str, Any]:
    # 计划项只含审计/执行需要的字段，不含 parser 对象（不可 JSON 序列化）
    return {
        "source": str(entry),
        "target": target,
        "folder": folder,
        "sha256": digest,
        "size": size,
        "state": state,
        "reason": reason,
        "action": action,
    }


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    # 只覆盖可移动项；conflict/dup/undecidable 变化不影响 apply 令牌
    payload = [
        {k: item.get(k) for k in ("source", "target", "sha256", "size", "action")}
        for item in plan.get("items", [])
        if item.get("state") == "relocatable"
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    # 公开视图截断 500 条；完整清单由 plan_token 绑定，前端/人工可按计数判断
    items = plan.get("items", [])
    reasons: dict[str, int] = {}
    for item in items:
        if item.get("state") == "undecidable":
            key = str(item.get("reason") or "unknown")
            reasons[key] = reasons.get(key, 0) + 1
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "root": plan.get("root", ""),
        "parse_misclass": int(plan.get("parse_misclass", 0) or 0),
        "retire_count": sum(1 for item in items if item.get("action") == "retire"),
        "undecidable_reasons": reasons,
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    # 框架 dry-run 入口：只读连接 + deadline，绝不写库/移动文件
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def _insert_intent(conn: Any, plan_hash: str, item: dict[str, Any]) -> int:
    # 写意图后立即 commit：移动文件前必须已有持久回滚锚点
    cur = conn.execute(
        "INSERT INTO root_relocation_intents"
        " (plan_hash, source_path, target_path, ledger_kind, row_id, standard_id,"
        " sha256, size, state, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            plan_hash,
            item["source"],
            item["target"],
            item["ledger"],
            int(item["row_id"]),
            int(item.get("standard_id") or 0),
            item.get("sha256", ""),
            int(item.get("size", 0)),
            STATE_PENDING,
            iso_now(),
            iso_now(),
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def _set_state(conn: Any, intent_id: int, state: str, error: str = "") -> None:
    # 每次状态推进单独 commit：崩后按最后状态恢复
    conn.execute(
        "UPDATE root_relocation_intents SET state=?, error=?, updated_at=? WHERE id=?",
        (state, error[:1000], iso_now(), intent_id),
    )
    conn.commit()


def _update_ledger(conn: Any, item: dict[str, Any], new_path: str) -> None:
    # 标准行同时改 file_index 与 standards.local_path；资料行只改 doc_index
    if item.get("action") == "retire":
        # 0 字节 retire：移入隔离区后把登记标 missing（不改 path，隔离区不登记）
        now = iso_now()
        if item["ledger"] == "file_index":
            conn.execute(
                "UPDATE file_index SET file_status='missing', missing_at=? WHERE id=?",
                (now, int(item["row_id"])),
            )
        else:
            conn.execute(
                "UPDATE doc_index SET status='missing', missing_at=?, updated_at=? WHERE id=?",
                (now, now, int(item["row_id"])),
            )
        return
    if item["ledger"] == "file_index":
        conn.execute(
            "UPDATE file_index SET file_path=?, file_status='active', missing_at=NULL WHERE id=?",
            (new_path, int(item["row_id"])),
        )
        if int(item.get("standard_id") or 0):
            conn.execute(
                "UPDATE standards SET local_path=?, updated_at=CURRENT_TIMESTAMP WHERE id=?",
                (new_path, int(item["standard_id"])),
            )
    else:
        conn.execute(
            "UPDATE doc_index SET path=?, status='active', missing_at=NULL WHERE id=?",
            (new_path, int(item["row_id"])),
        )


def _move_file(item: dict[str, Any]) -> None:
    # 目标已存在直接失败；shutil.move 同卷 rename，不覆盖
    source, target = item["source"], item["target"]
    if not os.path.isfile(source):
        raise FileNotFoundError(source)
    if os.path.exists(target):
        raise FileExistsError(target)
    # 0 字节 retire 的目标日期目录可能尚不存在；apply 时才创建
    os.makedirs(os.path.dirname(target), exist_ok=True)
    shutil.move(source, target)


def _rollback_intent(conn: Any, intent: dict[str, Any]) -> None:
    """按意图把文件/账恢复；不删除任何文件。"""
    item = {
        "source": intent["source_path"],
        "target": intent["target_path"],
        "ledger": intent["ledger_kind"],
        "row_id": int(intent["row_id"]),
        "standard_id": int(intent.get("standard_id") or 0),
    }
    source, target = item["source"], item["target"]
    if os.path.isfile(target) and not os.path.exists(source):
        shutil.move(target, source)
    _update_ledger(conn, item, source)
    _set_state(conn, int(intent["id"]), STATE_ROLLED_BACK, "rollback")


def _recover(conn: Any) -> int:
    """apply 前恢复上次中断：pending/moved/ledger_updated 回退；文件位置不明则标 failed。"""
    rows = conn.execute(
        "SELECT * FROM root_relocation_intents WHERE state IN (?, ?, ?)",
        (STATE_PENDING, STATE_MOVED, STATE_LEDGER_UPDATED),
    ).fetchall()
    for row in rows:
        intent = dict(row)
        if os.path.isfile(intent["source_path"]) == os.path.isfile(intent["target_path"]):
            _set_state(conn, int(intent["id"]), STATE_FAILED, "ambiguous_file_state")
            continue
        _rollback_intent(conn, intent)
    return len(rows)


def apply_plan(
    conn: Any,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """逐文件应用：意图 pending → 移动 → 改账 → done；失败回退当前条。"""
    plan_hash = canonical_plan_hash(plan)
    items = [item for item in plan.get("items", []) if item.get("state") == "relocatable"]
    _recover(conn)
    applied = 0
    for item in items:
        intent_id = _insert_intent(conn, plan_hash, item)
        try:
            _move_file(item)
            _set_state(conn, intent_id, STATE_MOVED)
            conn.execute("BEGIN IMMEDIATE")
            _update_ledger(conn, item, item["target"])
            conn.execute("COMMIT")
            _set_state(conn, intent_id, STATE_LEDGER_UPDATED)
            _set_state(conn, intent_id, STATE_DONE)
            applied += 1
            logger.info(
                "归位: %s -> %s (ledger=%s)",  # i18n-allow: 内部操作日志
                item["source"],
                item["target"],
                item["ledger"],
            )
        except Exception as exc:  # noqa: BLE001 - 逐条补偿后继续/停止由调用方定
            try:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
            except Exception as rollback_exc:  # noqa: BLE001 - 回滚失败改变不了主错误，但要留痕
                logger.warning("归位事务回滚失败: %s", rollback_exc)  # i18n-allow: 内部诊断日志
            try:
                _rollback_intent(
                    conn,
                    {
                        "id": intent_id,
                        "source_path": item["source"],
                        "target_path": item["target"],
                        "ledger_kind": item["ledger"],
                        "row_id": item["row_id"],
                        "standard_id": item.get("standard_id", 0),
                    },
                )
            # 主流程已失败后 _rollback_intent 也失败：把该 intent 标 FAILED 并记下原始错误，再抛 RuntimeError
            # 终止后续条目，避免继续写乱现场。
            # FAILED 不在 _recover 的自动回滚状态里，文件和账本可能停在中间态，只能按 intent 表人工核对恢复。
            except Exception:
                _set_state(conn, intent_id, STATE_FAILED, str(exc))
            raise RuntimeError(f"{item['source']}: {exc}") from exc
    detail = {"plan_hash": plan_hash, "applied": applied, "rollback": "intents"}
    cur = conn.execute(
        "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
        (user_id, AUDIT_ACTION, resource or AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
    )
    conn.commit()
    return {"applied_rows": applied, "audit_log_id": int(cur.lastrowid or 0)}


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    # 框架 apply 入口：可写连接 + deadline；备份由框架在调用前完成
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(conn, plan, user_id=user_id, resource=audit_resource)
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def rollback_plan_from_db(db_path: str, plan_hash: str) -> int:
    """按 plan_hash 倒序回滚 done 意图（测试/人工；返回回滚条数）。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        rows = conn.execute(
            "SELECT * FROM root_relocation_intents WHERE plan_hash=? AND state=? ORDER BY id DESC",
            (plan_hash, STATE_DONE),
        ).fetchall()
        for row in rows:
            _rollback_intent(conn, dict(row))
        return len(rows)
    finally:
        conn.close()


def build_op(op_cls: type, risk_level: str) -> Any:
    # 高风险 + 需备份：移动文件不可用 DB 事务整体回滚
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=True,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("relocatable", "skipped_by_rule", "undecidable", "conflict", "dup_at_target"),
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
