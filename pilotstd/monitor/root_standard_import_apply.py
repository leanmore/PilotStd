# 模块：项目/监控/库根标准 PDF 导入—apply 与恢复（root_standard_import_apply）
"""`root_standard_import` 的 apply / 回滚 / 崩溃恢复实现。

事务与恢复边界（与 plan 模块的只读盘点分离，守 G-010）：
1. 先处理 `recover_intent`：按意图日志把“DB 未提交但文件已到目标”的文件移回源，
   写 `ROOT_STANDARD_IMPORT_RECOVER` 审计，再从日志移除；全程幂等。
2. 再在**单个** `BEGIN IMMEDIATE` 事务内重算 import 计划、写新意图、逐文件校验后
   移动并复验 sha256、更新 file_index + standards、写 `ROOT_STANDARD_IMPORT` 审计、
   COMMIT。任一失败：ROLLBACK DB + 按意图把已移动文件移回源，移除已回滚意图。
3. 崩溃在 COMMIT 前：DB 回滚、文件可能已在目标；日志仍在 → 下次 dry-run 出
   `recover_intent`，apply 回滚文件。崩溃在 COMMIT 后：DB 已提交、文件在目标，
   日志残留按 DB+文件状态判为 `committed`，dry-run 只计 `journal_resolved` 不报错。
4. 任何回移失败/文件状态与意图不符：不猜，保留日志条目并让 dry-run 报
   `needs_review`；`apply_plan` 开头发现 ambiguous 意图会拒绝继续导入。

不删除任何文件；不修改旧 standards 行的 id/code/name（replace_stale 原位更新
sha256/size/local_path/scan_status）；不手改 file_index（走与仓库 upsert 相同的字段/SQL）。
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from pilotstd.core.file_utils import hash_file_content
from pilotstd.core.time_utils import iso_now

from . import data_repair
from . import root_standard_import as plan_mod
from . import root_standard_import_journal as journal
from . import root_standard_import_ledger as ledger

logger = logging.getLogger("pilotstd.monitor.root_standard_import_apply")
AUDIT_RESOURCE = plan_mod.AUDIT_RESOURCE


def _stale_error(detail: str) -> Exception:
    """把事务内发现的数据漂移映射为框架的 409 `plan_stale`（延迟导入避免环）。"""
    from .maintenance_ops import PlanStaleError

    return PlanStaleError(detail)


def _validate_import_item(item: dict[str, Any]) -> None:
    """移动前校验源存在、目标空闲、目标目录在、源内容指纹未变；任一不符即计划过期。"""
    source = str(item.get("source") or "")
    target = str(item.get("target") or "")
    # 源文件缺失/变成符号链接：计划已过期，拒绝移动，避免把库外文件带进库
    if not os.path.isfile(source) or os.path.islink(source):
        raise _stale_error(f"source missing or not a regular file: {item.get('filename', '')}")
    # 目标在盘点后被抢占：绝不覆盖或合并，交人工重新 dry-run
    if os.path.exists(target) or os.path.islink(target):
        raise _stale_error(f"target appeared before move: {item.get('filename', '')}")
    # 目标目录必须仍存在：本 op 不新建分类目录，缺目录只拒绝不猜测
    if not os.path.isdir(os.path.dirname(target)):
        raise _stale_error(f"target directory missing: {item.get('filename', '')}")
    # 移动前复验源指纹：内容变了说明计划过期，避免按旧 hash 落账
    if hash_file_content(source) != item.get("sha256"):
        raise _stale_error(f"source hash changed: {item.get('filename', '')}")


def _move_verified(source: str, target: str, digest: str) -> None:
    """移动文件并在目标端复验指纹；只 move 不复制、不覆盖已有目标。"""
    # 移动底层再查一次源存在：调用链可能重叠，避免静默失败，宁可多一次 stat
    if not os.path.isfile(source):
        raise FileNotFoundError(source)
    # 目标已出现时直接失败：移动不覆盖，避免吃掉同名文件
    if os.path.exists(target):
        raise FileExistsError(target)
    # 移动前二次复验指纹：防止校验与移动之间文件被替换
    if hash_file_content(source) != digest:
        raise _stale_error(f"source hash changed before move: {os.path.basename(source)}")
    shutil.move(source, target)
    # 目标端必须存在且指纹一致：移动后立即验证，不一致按失败回滚
    if not os.path.isfile(target) or hash_file_content(target) != digest:
        raise OSError(f"moved file verification failed: {os.path.basename(target)}")


def _intent_for_item(item: dict[str, Any], plan_hash: str) -> dict[str, Any]:
    """由计划项生成意图日志条目（在移动前写入；含恢复所需的路径/指纹/账本期望）。"""
    return {
        "plan_hash": plan_hash,
        "action": item["action"],
        "filename": item["filename"],
        "source": item["source"],
        "target": item["target"],
        "sha256": item["sha256"],
        "size": int(item["size"]),
        "standard_id": int(item.get("standard_id") or 0),
        "expected": {"code": item["logical_code"], "name": item["std_name"], "size": int(item["size"])},
        "created_at": iso_now(),
    }


def _restore_files(
    conn: sqlite3.Connection,
    moved: list[tuple[dict[str, Any], dict[str, Any]]],
    intents: list[dict[str, Any]],
    data_dir: str,
    plan_hash: str,
    resource: str,
    user_id: int | None,
    failure: Exception,
) -> int:
    """apply 失败后按意图把已移动文件移回源；返回成功回移数（失败条目保留在日志）。

    DB 事务已 ROLLBACK；这里只回移文件并移除已回滚意图。回移失败的文件保留意图，
    下次 dry-run 会以 `recover_intent` / `needs_review` 呈现，不静默留半状态。
    """
    restored = 0
    failed: list[str] = []
    restored_keys: set[str] = set()
    for item, entry in reversed(moved):
        source = str(item.get("source") or "")
        target = str(item.get("target") or "")
        digest = str(item.get("sha256") or "")
        try:
            # 只回移“目标在、源不在且指纹一致”的文件；其余保持原样交日志暴露
            if os.path.isfile(target) and not os.path.exists(source) and hash_file_content(target) == digest:
                os.makedirs(os.path.dirname(source) or ".", exist_ok=True)
                shutil.move(target, source)
                # 回移后再验源端指纹：回移不完整就报错，避免把损坏文件当恢复成功
                if hash_file_content(source) != digest:
                    raise OSError("restored file hash mismatch")
                restored += 1
                restored_keys.add(journal.entry_key(entry))
            else:
                failed.append(str(item.get("filename") or ""))
        # 回移失败不影响其它条目继续回移，失败项留在日志里等下次盘点
        except Exception as exc:  # noqa: BLE001 - 逐条回移，失败必须留痕
            logger.error("导入失败后回移文件失败: %s -> %s: %s", target, source, exc)  # i18n-allow: 内部运维日志
            failed.append(str(item.get("filename") or ""))
    if restored_keys:
        intents[:] = [entry for entry in intents if journal.entry_key(entry) not in restored_keys]
    try:
        journal.save_intents(data_dir, intents)
    # 写日志失败不应掩盖原始 apply 错误；残留条目在下次盘点按 cleanup/committed 自动判定
    except OSError as exc:
        logger.error("写回回滚后的导入意图日志失败: %s", exc)  # i18n-allow: 内部运维日志
    detail = {
        "plan_hash": plan_hash,
        "outcome": "rolled_back_after_apply_failure",
        "restored": restored,
        "failed": failed,
        "error_type": type(failure).__name__,
    }
    try:
        ledger.insert_audit(conn, plan_mod.AUDIT_RECOVER_ACTION, detail, resource, user_id)
    # 审计失败不改变回滚结果，只留 error 日志
    except Exception as exc:  # noqa: BLE001 - 恢复审计旁路，失败留痕
        logger.error("写回滚审计失败: %s", exc)  # i18n-allow: 内部运维日志
    return restored


def _recover_items(
    conn: sqlite3.Connection,
    recover_items: list[dict[str, Any]],
    intents: list[dict[str, Any]],
    data_dir: str,
    plan_hash: str,
    resource: str,
    user_id: int | None,
) -> tuple[int, list[int]]:
    """逐个处理 recover_intent：校验意图仍为 rollback，文件移回源并复验，写审计后移除意图。"""
    by_key = {journal.entry_key(entry): entry for entry in intents}
    recovered = 0
    audit_ids: list[int] = []
    for item in recover_items:
        key = str((item.get("evidence") or {}).get("journal_intent") or "")
        entry = by_key.get(key)
        if entry is None:
            raise _stale_error("recovery intent disappeared; re-run dry-run")
        state = journal.classify_intents(conn, [entry])[0]
        # 意图状态必须仍是 rollback：若已被别的 apply/人工处理，避免重复移动
        if state["state"] != journal.STATE_ROLLBACK:
            raise _stale_error("recovery intent state changed; re-run dry-run")
        source = str(item.get("source") or "")
        target = str(item.get("target") or "")
        digest = str(item.get("sha256") or "")
        # 恢复前校验源存在、目标空、指纹一致：任一不符即状态漂移，交人工
        if not os.path.isfile(source) or os.path.exists(target) or hash_file_content(source) != digest:
            raise _stale_error("recovery file state changed; re-run dry-run")
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        shutil.move(source, target)
        # 恢复后复验源端指纹：确保文件完整回到库根，失败则保留意图供下次盘点
        if not os.path.isfile(target) or hash_file_content(target) != digest:
            raise RuntimeError(f"recovery move verification failed: {item.get('filename', '')}")
        detail = {
            "plan_hash": plan_hash,
            "outcome": "rolled_back",
            "action": plan_mod.ACTION_RECOVER,
            "filename": item.get("filename", ""),
            "reason": item.get("reason", ""),
            "file_move": True,
        }
        audit_ids.append(ledger.insert_audit(conn, plan_mod.AUDIT_RECOVER_ACTION, detail, resource, user_id))
        intents.remove(entry)
        recovered += 1
    return recovered, audit_ids


def _prepare_intents(
    conn: sqlite3.Connection,
    jdir: str,
    recover_items: list[dict[str, Any]],
    plan_hash: str,
    resource: str,
    user_id: int | None,
) -> tuple[list[dict[str, Any]], int, list[int]]:
    """读取并收敛意图日志：拒绝歧义 → 处理 recover_intent → 返回剩余意图/恢复数/审计 id。"""
    try:
        intents = journal.load_intents(jdir)
    except journal.JournalError as exc:
        raise RuntimeError(f"root standard import journal unreadable; refusing to apply: {exc}") from exc
    states = journal.classify_intents(conn, intents)
    # 存在无法自动判定的残留意图时拒绝任何导入，避免在半状态上继续叠加
    if any(state["state"] == journal.STATE_AMBIGUOUS for state in states):
        raise RuntimeError("unresolved root standard import journal entries require manual review; refusing to apply")
    settled = (journal.STATE_COMMITTED, journal.STATE_CLEANUP)
    intents = [state["entry"] for state in states if state["state"] not in settled]
    recovered = 0
    audit_ids: list[int] = []
    if recover_items:
        recovered, rec_audits = _recover_items(conn, recover_items, intents, jdir, plan_hash, resource, user_id)
        audit_ids.extend(rec_audits)
        try:
            journal.save_intents(jdir, intents)
        # 恢复文件已移回但日志写失败：中止后续导入，残留条目下次按 cleanup 自动清理
        except OSError as exc:
            raise RuntimeError(f"failed to persist import journal after recovery: {exc}") from exc
    return intents, recovered, audit_ids


def _run_import_txn(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    plan_hash: str,
    base: Path,
    jdir: str,
    intents: list[dict[str, Any]],
    recovered: int,
    resource: str,
    user_id: int | None,
) -> tuple[int, int]:
    """单事务导入：重算校验 → 写意图 → 移动复验 → 两本账 → 汇总审计 → COMMIT；失败回滚。"""
    moved: list[tuple[dict[str, Any], dict[str, Any]]] = []
    new_entries: list[dict[str, Any]] = []
    cur_items: list[dict[str, Any]] = []
    summary_id = 0
    journal_written = False
    conn.execute("BEGIN IMMEDIATE")
    try:
        current = plan_mod.build_plan(conn, root=str(base), data_dir=jdir)
        import_hash = plan_mod.canonical_plan_hash(plan, actions=plan_mod.IMPORT_ACTIONS)
        # 事务内重算 import 哈希：dry-run 后文件/账本变了就回滚，避免按过期计划移动
        if plan_mod.canonical_plan_hash(current, actions=plan_mod.IMPORT_ACTIONS) != import_hash:
            raise _stale_error("planned import items changed; re-run dry-run before apply")
        # 恢复项在事务外已处理完；若事务内又冒出 rollback 意图，说明状态漂移，不继续导入
        if any(item.get("action") == plan_mod.ACTION_RECOVER for item in current.get("items", [])):
            raise _stale_error("new recovery intent appeared; re-run dry-run before apply")
        cur_items = [item for item in current.get("items", []) if item.get("action") in plan_mod.IMPORT_ACTIONS]
        new_entries = [_intent_for_item(item, plan_hash) for item in cur_items]
        # 意图必须先于任何文件移动落盘：崩溃后靠它判“DB 未提交但文件已移动”
        journal.save_intents(jdir, [*intents, *new_entries])
        journal_written = True
        for item, entry in zip(cur_items, new_entries):
            _validate_import_item(item)
            _move_verified(item["source"], item["target"], item["sha256"])
            moved.append((item, entry))
        stamp = iso_now()
        applied: dict[str, int] = {plan_mod.ACTION_NEW: 0, plan_mod.ACTION_REPLACE: 0}
        rows: list[dict[str, Any]] = []
        for item in cur_items:
            row = ledger.write_ledger(conn, item, stamp)
            applied[item["action"]] += 1
            rows.append({"action": item["action"], "filename": item["filename"], **row})
        summary_id = ledger.insert_summary(conn, plan, plan_hash, applied, recovered, rows, resource, user_id)
        conn.execute("COMMIT")
    except Exception as exc:
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            # 回滚自身失败也不能掩盖原始错误，避免跳过后续文件回移
            except Exception as rollback_exc:  # noqa: BLE001 - 回滚失败必须留痕但不掩盖主错误
                logger.error("导入事务回滚失败: %s", rollback_exc)  # i18n-allow: 内部运维日志
        # 失败日志以“磁盘上实际存在的意图”为准：意图尚未落盘时不能把新条目写回去
        disk_intents = [*intents, *new_entries] if journal_written else list(intents)
        _restore_files(conn, moved, disk_intents, jdir, plan_hash, resource, user_id, exc)
        # 计划漂移保留 409 语义；其它异常统一受控失败（框架再包一层 apply_failed）
        if getattr(exc, "code", "") == "plan_stale":
            raise
        raise RuntimeError(f"root standard import apply failed: {type(exc).__name__}: {exc}") from exc
    committed_keys = {journal.entry_key(entry) for entry in new_entries}
    remaining = [entry for entry in intents if journal.entry_key(entry) not in committed_keys]
    try:
        journal.save_intents(jdir, remaining)
    # DB 已提交：日志清理失败不影响结果，残留条目由 DB 状态判定为 committed
    except OSError as exc:
        logger.warning("导入已提交但清理意图日志失败（残留按 DB 状态判定）: %s", exc)  # i18n-allow: 内部日志
    return len(cur_items) + recovered, summary_id


def apply_plan(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    root: str | None = None,
    data_dir: str | None = None,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """应用计划：恢复项 → 单事务导入（重算校验/移动/账本/审计）→ 清理意图日志。"""
    base = Path(root or plan.get("root") or plan_mod._library_root())
    jdir = data_dir if data_dir is not None else journal.data_dir_from_conn(conn)
    # 没有数据目录就无法写意图日志：拒绝 apply，避免无恢复锚点地移动文件
    if not str(jdir or ""):
        raise RuntimeError("root standard import journal data_dir is empty; refusing to apply")
    plan_hash = plan_mod.canonical_plan_hash(plan)
    items = list(plan.get("items", []))
    recover_items = [item for item in items if item.get("action") == plan_mod.ACTION_RECOVER]
    import_items = [item for item in items if item.get("action") in plan_mod.IMPORT_ACTIONS]
    # 没有可执行项直接空操作：不写审计、不碰文件，保持幂等
    if not recover_items and not import_items:
        return {"applied_rows": 0, "audit_log_id": 0, "audit_ids": []}
    intents, recovered, audit_ids = _prepare_intents(conn, jdir, recover_items, plan_hash, resource, user_id)
    if not import_items:
        # 只有恢复项：仍写一条汇总审计（与导入共用 ROOT_STANDARD_IMPORT 动作）
        conn.execute("BEGIN IMMEDIATE")
        try:
            summary_id = ledger.insert_summary(conn, plan, plan_hash, {}, recovered, [], resource, user_id)
            conn.execute("COMMIT")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        return {"applied_rows": recovered, "audit_log_id": summary_id, "audit_ids": [summary_id, *audit_ids]}
    applied_rows, summary_id = _run_import_txn(
        conn, plan, plan_hash, base, jdir, intents, recovered, resource, user_id
    )
    return {"applied_rows": applied_rows, "audit_log_id": summary_id, "audit_ids": [summary_id, *audit_ids]}


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = plan_mod.DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """框架 apply 入口：可写连接 + deadline；备份/令牌/包络审计由框架负责。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_plan(
            conn,
            plan,
            data_dir=journal.data_dir_from_db_path(db_path),
            user_id=user_id,
            resource=audit_resource or AUDIT_RESOURCE,
        )
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


__all__ = ["apply_plan", "apply_plan_from_db"]
