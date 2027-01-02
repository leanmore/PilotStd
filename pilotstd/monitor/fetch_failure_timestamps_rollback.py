# 模块：项目/监控/`fetch_failures.created_at` 修复的 manifest 回滚（DEP-02）
"""`fetch_failure_timestamps` 的 manifest 精确回滚核心（API 与 CLI 同源）。

回滚前逐行校验当前值 == manifest 的 new；任一不符整体拒绝、不写任何行。
API 由路由层在回滚前做整库安全备份并写域审计；CLI 由脚本薄壳调用（不写审计）。
"""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from . import data_repair
from .fetch_failure_timestamps import AUDIT_ROLLBACK, COLUMN, DEFAULT_TIMEOUT_SECONDS, TABLE, _stale_error

# 单次回滚行数上限：防止异常 manifest 导致长时间占用。
MAX_MANIFEST_ROWS = 100000

# 回滚只认 DB 同目录的 manifest；resolve/load 拒绝任意路径与跨库，避免把 A 库清单用到 B 库。


# ── manifest 回滚（API 与 CLI 共用）──────────────────────────────
def manifest_basename_re(db_name: str) -> re.Pattern[str]:
    """合法 manifest 文件名（仅 DB 同目录 basename；拒绝分隔符/..）。"""
    return re.compile(rf"^{re.escape(db_name)}\.repair-\d{{8}}_\d{{6}}(?:_\d+)?\.json$")


def resolve_manifest_path(db_path: str, manifest: str) -> Path:
    """校验 manifest 为 DB 同目录的合法 basename，返回绝对路径；不合法抛 ValueError。"""
    name = str(manifest or "").strip()
    # 仅接受 basename；含路径分隔符/.. 的请求直接拒绝，避免路径穿越。
    if not name or Path(name).name != name or "/" in name or "\\" in name:
        raise ValueError("manifest must be a basename without path separators")
    db_name = Path(db_path).name
    # 只认本库命名格式，避免把其它库/其它文件的清单当回滚依据。
    if not manifest_basename_re(db_name).match(name):
        raise ValueError(f"manifest name does not match {db_name}.repair-<stamp>.json")
    return Path(db_path).resolve().parent / name


def load_manifest(db_path: str, manifest: str) -> tuple[Path, dict[str, Any]]:
    """读取并校验 manifest 结构；文件缺失/结构非法抛对应异常（FileNotFoundError/ValueError）。"""
    path = resolve_manifest_path(db_path, manifest)
    # 文件不存在必须拒绝，避免对空文件回滚。
    if not path.is_file():
        raise FileNotFoundError(str(path))
    data = json.loads(path.read_text(encoding="utf-8"))
    # 结构非法直接拒绝，避免对未知 JSON 做回滚。
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON object")
    # 只允许本表的 created_at 列，避免误回滚其它对象。
    if data.get("table") != TABLE or data.get("column") != COLUMN:
        raise ValueError("manifest table/column mismatch")
    # 跨库清单必须拒绝，避免把 A 库旧值写到 B 库。
    if data.get("db") and data.get("db") != Path(db_path).name:
        raise ValueError("manifest belongs to another db")
    rows = data.get("rows")
    # 行数上限与列表类型校验，避免超大/畸形 manifest。
    if not isinstance(rows, list) or len(rows) > MAX_MANIFEST_ROWS:
        raise ValueError("manifest rows invalid or too large")
    seen: set[int] = set()
    clean: list[dict[str, Any]] = []
    for row in rows:
        # 单行结构非法整体拒绝，避免部分回滚。
        if not isinstance(row, dict):
            raise ValueError("manifest row must be an object")
        try:
            row_id = int(str(row.get("id")))
        except (TypeError, ValueError):
            raise ValueError("manifest row id invalid") from None
        if row_id in seen:
            raise ValueError("manifest has duplicate row id")
        seen.add(row_id)
        old, new = row.get("old"), row.get("new")
        # old/new 必须是字符串，避免类型转换带来意外值。
        if not isinstance(old, str) or not isinstance(new, str):
            raise ValueError("manifest row old/new must be strings")
        clean.append({"id": row_id, "old": old, "new": new})
    return path, {"v73_offset": data.get("v73_offset"), "rows": clean, "plan_hash": data.get("plan_hash")}


def canonical_rollback_hash(manifest_name: str, rows: list[dict[str, Any]]) -> str:
    """回滚计划哈希：manifest basename + 按 id 排序的 (id, old, new)。"""
    import hashlib

    ordered = sorted(
        [{"id": int(r["id"]), "old": r["old"], "new": r["new"]} for r in rows],
        key=lambda item: int(item["id"]),
    )
    blob = json.dumps(
        {"manifest": manifest_name, "rows": ordered},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def check_rollback_rows(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[str]:
    """逐行校验当前值 == manifest.new；返回冲突说明（空=全部可回滚）。"""
    # 先把全部冲突收集完再决定：部分恢复会让数据落在半回滚状态，代价高于整体拒绝。
    problems: list[str] = []
    for item in rows:
        current = conn.execute(f"SELECT {COLUMN} FROM {TABLE} WHERE id=?", (int(item["id"]),)).fetchone()
        value = None if current is None else (current[COLUMN] if isinstance(current, sqlite3.Row) else current[0])
        if current is None or value != item["new"]:
            problems.append(f"id={item['id']}: expected {item['new']!r}, found {value!r}")
    return problems


def build_rollback_plan(conn: sqlite3.Connection, manifest_name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    """只读校验 manifest 当前值，生成回滚计划（不可回滚时抛回滚冲突）。"""
    problems = check_rollback_rows(conn, rows)
    if problems:
        raise ValueError("rollback conflict: " + "; ".join(problems[:20]))
    return {
        "manifest": manifest_name,
        "rows": [{"id": int(r["id"]), "old": r["new"], "new": r["old"]} for r in rows],
        "plan_hash": canonical_rollback_hash(manifest_name, rows),
    }


def rollback_plan_from_db(
    db_path: str, manifest: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS
) -> dict[str, Any]:
    """API rollback dry-run：读取 manifest + 只读校验当前值（不写库）。"""
    # manifest 先过 basename/跨库校验，再只读连接逐行核对；dry-run 绝不签发令牌前写库。
    path, data = load_manifest(db_path, manifest)
    conn = data_repair.open_connection(db_path, write=False)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        plan = build_rollback_plan(conn, path.name, data["rows"])
        plan["manifest_file"] = path.name
        plan["v73_offset"] = data.get("v73_offset")
        plan["rows_to_restore"] = len(plan["rows"])
        return plan
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


def apply_rollback(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    audit_action: str = AUDIT_ROLLBACK,
    audit_resource: str = "fetch_failure_timestamps/rollback",
    write_audit: bool = True,
) -> dict[str, Any]:
    """单事务回滚：先校验全部当前值 == manifest.new，再恢复 old；任一不符整体拒绝。"""
    # rows 中 old=manifest.new、new=manifest.old；事务内先校验当前值仍等于 old，再改回 new。
    rows = plan.get("rows") or []
    # 空清单无需备份/写事务，保持幂等。
    if not rows:
        return {"restored_rows": 0, "audit_log_id": 0}
    conn.execute("BEGIN IMMEDIATE")
    try:
        # 事务内二次校验，防 dry-run→apply 之间行被并发修改；任一不符整批回滚。
        problems = check_rollback_rows(conn, [{"id": r["id"], "new": r["old"]} for r in rows])
        if problems:
            raise _stale_error("rollback conflict inside transaction: " + "; ".join(problems[:20]))
        restored = 0
        for item in rows:
            cur = conn.execute(
                f"UPDATE {TABLE} SET {COLUMN}=? WHERE id=? AND {COLUMN}=?",
                (item["new"], int(item["id"]), item["old"]),
            )
            # 行已被修改则整批回滚，避免覆盖新数据。
            if cur.rowcount != 1:
                raise _stale_error(f"fetch_failures row changed during rollback: id={item['id']}")
            restored += 1
        audit_log_id = 0
        if write_audit:
            detail = {
                "plan_hash": plan.get("plan_hash"),
                "manifest_file": plan.get("manifest_file") or plan.get("manifest"),
                "restored_rows": restored,
            }
            cur = conn.execute(
                "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
                (user_id, audit_action, audit_resource, json.dumps(detail, ensure_ascii=False)),
            )
            audit_log_id = int(cur.lastrowid or 0)
        conn.execute("COMMIT")
        return {"restored_rows": restored, "audit_log_id": audit_log_id}
    except Exception:
        conn.execute("ROLLBACK")
        raise


def apply_rollback_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = "fetch_failure_timestamps/rollback",
    write_audit: bool = True,
) -> dict[str, Any]:
    """打开可写连接执行回滚并关闭（API rollback apply 入口；备份/审计由路由层承担）。"""
    conn = data_repair.open_connection(db_path, write=True)
    try:
        data_repair.install_deadline(conn, timeout_seconds)
        return apply_rollback(
            conn,
            plan,
            user_id=user_id,
            audit_resource=audit_resource,
            write_audit=write_audit,
        )
    except sqlite3.OperationalError as exc:
        raise data_repair.PlanTimeoutError(str(exc)) from exc
    finally:
        data_repair.clear_deadline(conn)
        conn.close()


__all__ = [
    "AUDIT_ROLLBACK",
    "MAX_MANIFEST_ROWS",
    "apply_rollback",
    "apply_rollback_from_db",
    "build_rollback_plan",
    "canonical_rollback_hash",
    "check_rollback_rows",
    "load_manifest",
    "manifest_basename_re",
    "resolve_manifest_path",
    "rollback_plan_from_db",
]
