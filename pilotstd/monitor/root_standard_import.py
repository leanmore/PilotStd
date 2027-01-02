# 模块：项目/监控/库根标准 PDF 导入 op（root_standard_import）
"""受控把库根散落的标准 PDF 导入规范目录，并同步 file_index / standards。

背景（2026-12-08 只读核查 / 2027-01-02 用户口径）：`GB/T 713.7-2023` 等 PDF 落在
`/standards` 根，`file_index` 无行；`standards` 旧记录 `local_path` 已不存在且
`sha256` 与盘上不同，`scan_and_index` 四要素（含 hash）匹配不会自动修。本 op 只做
“只读盘点 → 人工确认 → 受控导入”，不假设生产当前盘/库状态。

安全语义：
- dry-run 只扫库根**直接文件**、只处理可解析的 `.pdf`（非 PDF/隐藏文件只计数）；
- 可执行动作只有 `new_import` / `replace_stale` / `recover_intent`；其余候选进
  `needs_review` / `skip`，apply 绝不触碰；
- `replace_stale` 的 `basis` 明示“同名同大小、旧路径缺失、root hash 与旧记录不同、
  standards 唯一、无其它副本”；任何歧义都进 `needs_review`；
- apply 由框架备份/令牌/单飞/审计包络；域内单事务写 file_index + standards + 审计；
- 文件移动与 DB 不在同一事务：先写文件意图日志（见 `root_standard_import_journal`），
  失败按意图回滚；崩溃残留由 dry-run 输出 `recover_intent`，再 apply 回滚文件；
- 分类/证据判定拆到 `root_standard_import_classify`，apply/恢复拆到
  `root_standard_import_apply`（守 G-010）。

与既有 op 的边界：
- `root_relocation`：按 900 文件分目录规则移动**已有账本登记**的散件；本 op 只导入
  标准 PDF，并负责“无登记/旧登记失效”的标准补齐两本账；
- `root_consistency`：处理根上正本替换库内**旧版**（旧版仍存在）；本 op 只在旧路径
  已缺失时更新旧记录，旧路径仍存在一律 `needs_review`；
- `scan_and_index`：四要素全命中才补行/修路径；本 op 对 hash 不一致给出可解释的
  `replace_stale` 证据，不直接改扫描口径。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.path_rules import is_hidden_or_temp, is_skipped_path
from pilotstd.organizer.industry_lookup import build_code_mapping
from pilotstd.scan.parser import StandardParser

from . import data_repair
from . import root_standard_import_journal as journal
from .root_standard_import_classify import (
    ACTION_NEW,
    ACTION_RECOVER,
    ACTION_REPLACE,
    ACTION_REVIEW,
    ACTION_SKIP,
    CATEGORIES,
    EXECUTABLE_ACTIONS,
    IMPORT_ACTIONS,
    base_item,
    classify_root_pdf,
)

logger = logging.getLogger("pilotstd.monitor.root_standard_import")
# 域审计只落元信息；计划哈希绑定可执行项（见 canonical_plan_hash），dry-run 与 apply 共用。

OP_ID = "root_standard_import"
AUDIT_ACTION = "ROOT_STANDARD_IMPORT"
AUDIT_RECOVER_ACTION = "ROOT_STANDARD_IMPORT_RECOVER"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
# 超时预算 300 秒：1.5MB 级文件的混合哈希与移动需要余量，超时由框架看门狗中止并回滚
DEFAULT_TIMEOUT_SECONDS = 300
# 公开明细截断到 500 条：仅影响展示，完整计划仍由令牌绑定哈希，避免响应被大清单撑爆
MAX_PUBLIC_ITEMS = 500

#: 计划哈希只绑定会改变文件/账本/恢复动作的字段，文件时间等易变字段不入哈希
HASH_KEYS = (
    "action",
    "source",
    "target",
    "sha256",
    "size",
    "file_move",
    "standard_id",
    "old_sha256",
    "old_local_path",
    "logical_code",
    "number",
    "year",
    "part",
    "std_name",
    "raw_number",
)


def _library_root() -> str:
    """库根：与归档/扫描同源，测试可用 STANDARD_ROOT 覆盖。"""
    return get_library_root(ConfigManager())


def _empty_counts() -> dict[str, int]:
    """计数口径（dry-run/apply 共用）：根文件分类互斥，计划哈希只覆盖可执行项。"""
    # 根文件计数与意图日志计数分开：日志恢复项不属于库根 PDF，避免把 standard_pdfs 口径搅乱
    return {
        "scanned_files": 0,
        "ignored_non_pdf": 0,
        "skipped_hidden": 0,
        "journal_covered_files": 0,
        "standard_pdfs": 0,
        "new_import": 0,
        "replace_stale": 0,
        "skipped": 0,
        "needs_review": 0,
        "recover_intent": 0,
        "planned_updates": 0,
        "journal_resolved": 0,
        "journal_needs_review": 0,
        "parse_failed": 0,
    }


def _load_ledger(conn: sqlite3.Connection) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """一次载入 file_index / standards；dry-run 连接只读，绝不写。"""
    # 候选判定在内存完成，避免逐文件 N+1 查询；库根标准 PDF 数量小，整表载入可接受
    file_rows = [dict(row) for row in conn.execute("SELECT * FROM file_index")]
    std_rows = [dict(row) for row in conn.execute("SELECT * FROM standards")]
    return file_rows, std_rows


def _recover_item(entry: dict[str, Any]) -> dict[str, Any]:
    """未提交但文件已在目标的意图 → 可执行恢复项：把文件从 target 移回 source。"""
    # 恢复项同样进入计划哈希：令牌只允许回滚这条意图指向的那一个文件
    source = str(entry.get("source") or "")
    item = base_item(
        source=str(entry.get("target") or ""),
        filename=str(entry.get("filename") or os.path.basename(source)),
        digest=str(entry.get("sha256") or ""),
        size=int(entry.get("size") or 0),
    )
    item.update(
        {
            "action": ACTION_RECOVER,
            "target": source,
            "reason": "uncommitted_import",
            "basis": ["journal_pending", "db_not_committed", "target_file_present"],
            "file_move": True,
            "evidence": {
                "journal_intent": journal.entry_key(entry),
                "original_action": str(entry.get("action") or ""),
            },
        }
    )
    return item


def _journal_review_item(entry: dict[str, Any], reason: str, state: str) -> dict[str, Any]:
    """无法自动回滚的意图残留 → needs_review（附意图键/状态，人工核对）。"""
    source = str(entry.get("source") or "")
    item = base_item(
        source=source,
        filename=str(entry.get("filename") or os.path.basename(source)),
        digest=str(entry.get("sha256") or ""),
        size=int(entry.get("size") or 0),
    )
    item.update(
        {
            "target": str(entry.get("target") or ""),
            "reason": reason,
            "basis": ["journal_pending"],
            "evidence": {
                "journal_state": state,
                "journal_intent": journal.entry_key(entry),
                "original_action": str(entry.get("action") or ""),
            },
        }
    )
    return item


def _corrupt_journal_item(exc: Exception) -> dict[str, Any]:
    """意图日志损坏时的合成 needs_review 项（apply 会拒绝写入）。"""
    item = base_item(source="", filename=journal.JOURNAL_REL_PATH.name, digest="", size=0)
    item.update({"reason": "journal_corrupt", "evidence": {"error": str(exc)[:500]}})
    return item


def _journal_items(
    conn: sqlite3.Connection,
    intents: list[dict[str, Any]],
    base: Path,
    counts: dict[str, int],
) -> tuple[list[dict[str, Any]], set[str]]:
    """把未决意图转成计划项：rollback→recover_intent；ambiguous→needs_review；已收敛只计数。"""
    items: list[dict[str, Any]] = []
    blocked: set[str] = set()
    base_norm = os.path.normcase(os.path.abspath(str(base)))
    for result in journal.classify_intents(conn, intents):
        entry = result["entry"]
        state = result["state"]
        if state in (journal.STATE_COMMITTED, journal.STATE_CLEANUP):
            counts["journal_resolved"] += 1
            continue
        if state == journal.STATE_ROLLBACK:
            items.append(_recover_item(entry))
            counts["recover_intent"] += 1
            continue
        source = str(entry.get("source") or "")
        # 源文件就在库根：让根扫描跳过它，由本 needs_review 项代表，避免同一文件出两个动作
        if source and os.path.normcase(os.path.abspath(os.path.dirname(source))) == base_norm:
            blocked.add(source)
        items.append(_journal_review_item(entry, result["reason"], state))
        counts["needs_review"] += 1
        counts["journal_needs_review"] += 1
    return items, blocked


def _bump(counts: dict[str, int], item: dict[str, Any]) -> None:
    """按根扫描项动作累加计数（dry-run/apply 同口径）。"""
    action = item.get("action")
    if action in (ACTION_NEW, ACTION_REPLACE):
        counts[action] += 1
    elif action == ACTION_SKIP:
        # counts 键沿用既有命名 skipped（与 root_relocation 的 skipped_by_rule 区分）
        counts["skipped"] += 1
    elif action == ACTION_REVIEW:
        counts["needs_review"] += 1
        if item.get("reason") == "parse_failed":
            counts["parse_failed"] += 1


def build_plan(conn: sqlite3.Connection, *, root: str | None = None, data_dir: str | None = None) -> dict[str, Any]:
    """只读生成导入计划；不移动文件、不写库（意图日志只读）。"""
    # 先读意图日志再扫库根：已写意图的文件先占位，根扫描不会把它重复计为可导入
    base = Path(root or _library_root())
    jdir = data_dir if data_dir is not None else journal.data_dir_from_conn(conn)
    parser = StandardParser(build_code_mapping())
    counts = _empty_counts()
    items: list[dict[str, Any]] = []
    blocked_sources: set[str] = set()
    file_rows, std_rows = _load_ledger(conn)
    try:
        intents = journal.load_intents(jdir)
    except journal.JournalError as exc:
        # 日志损坏时无法判断是否有未决意图：只读盘点仍给出，但 apply 入口会拒绝写入
        items.append(_corrupt_journal_item(exc))
        counts["needs_review"] += 1
        counts["journal_needs_review"] += 1
    else:
        journal_items, blocked_sources = _journal_items(conn, intents, base, counts)
        items.extend(journal_items)
    # 库根不存在时仍保留日志项（恢复不依赖根目录存在）；只读盘点不创建目录
    if base.is_dir():
        for entry in sorted(base.iterdir(), key=lambda path: path.name.lower()):
            # 只处理库根直接文件；目录/符号链接不进入计划
            if entry.is_symlink() or not entry.is_file():
                continue
            counts["scanned_files"] += 1
            if is_hidden_or_temp(entry.name) or is_skipped_path(str(entry)):
                counts["skipped_hidden"] += 1
                continue
            if os.path.splitext(entry.name)[1].lower() != ".pdf":
                counts["ignored_non_pdf"] += 1
                continue
            source = str(entry)
            if source in blocked_sources:
                counts["journal_covered_files"] += 1
                continue
            counts["standard_pdfs"] += 1
            item = classify_root_pdf(entry, base, parser, file_rows, std_rows)
            items.append(item)
            _bump(counts, item)
    counts["planned_updates"] = counts["new_import"] + counts["replace_stale"] + counts["recover_intent"]
    # 明细按文件名排序，展示稳定；哈希另有 sort_keys，条目顺序不影响令牌
    items.sort(
        key=lambda it: (str(it.get("filename") or "").lower(), str(it.get("action") or ""), str(it.get("source") or ""))
    )
    return {"items": items, "counts": counts, "root": str(base)}


def canonical_plan_hash(plan: dict[str, Any], actions: tuple[str, ...] = EXECUTABLE_ACTIONS) -> str:
    """计划哈希：只绑定可执行项动作/路径/指纹/账本字段（含旧记录值与 parsed 字段）。"""
    payload = [
        {key: item.get(key) for key in HASH_KEYS}
        for item in plan.get("items", [])
        if item.get("action") in actions
    ]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """dry-run 响应：计数 + needs_review 原因分布 + 截断明细（含 basis/evidence）。"""
    items = plan.get("items", [])
    reasons: dict[str, int] = {}
    for item in items:
        if item.get("action") == ACTION_REVIEW:
            key = str(item.get("reason") or "unknown")
            reasons[key] = reasons.get(key, 0) + 1
    # 通用 DryRunResponse 的 items 形状是 MaintenancePlanItem，放不下文件名/证据；把明细放入
    # 自由字段 observed（全量截断）与 unresolved（待人工项），确保 API 调用者能真正看到计划。
    review_items = [item for item in items if item.get("action") == ACTION_REVIEW]
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "counts": dict(plan.get("counts", {})),
        "root": plan.get("root", ""),
        "needs_review_reasons": reasons,
        "items": items[:MAX_PUBLIC_ITEMS],
        "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
        "unresolved": review_items[:MAX_PUBLIC_ITEMS],
        "unresolved_truncated": len(review_items) > MAX_PUBLIC_ITEMS,
        "observed": {
            "root": plan.get("root", ""),
            "needs_review_reasons": reasons,
            "items": items[:MAX_PUBLIC_ITEMS],
            "items_truncated": len(items) > MAX_PUBLIC_ITEMS,
        },
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """框架 dry-run 入口：只读连接 + deadline；不写库/不移动文件/不写日志。"""
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return build_plan(conn, data_dir=journal.data_dir_from_db_path(db_path))
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """apply 入口薄转发（实现拆到 root_standard_import_apply，便于单测/复用同一入口）。"""
    from .root_standard_import_apply import apply_plan_from_db as _apply

    return _apply(
        db_path,
        plan,
        timeout_seconds,
        user_id=user_id,
        audit_resource=audit_resource,
    )


def build_op(op_cls: type, risk_level: str) -> Any:
    """构造 root_standard_import 维护 op 契约（高风险、需备份、支持干跑、超时 300s）。"""
    # 文件移动不可用 DB 事务整体回滚：必须依赖框架备份 + 意图日志 + 移动后复验回退
    from .root_standard_import_apply import apply_plan_from_db as _apply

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
        apply_fn=_apply,
    )


__all__ = [
    "ACTION_NEW",
    "ACTION_RECOVER",
    "ACTION_REPLACE",
    "ACTION_REVIEW",
    "ACTION_SKIP",
    "AUDIT_ACTION",
    "AUDIT_RECOVER_ACTION",
    "CATEGORIES",
    "DEFAULT_TIMEOUT_SECONDS",
    "EXECUTABLE_ACTIONS",
    "IMPORT_ACTIONS",
    "OP_ID",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
