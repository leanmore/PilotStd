# 模块：项目/监控/迁移列级备份表清理（维护操作 `announcement_backup_table_cleanup`）
"""迁移列级备份表的受控清理（维护操作，plan/apply，不自动执行）。

背景（DEP-04，2027-01-02 数据维护通道分析）
-------------------------------------------
`superseded_by` 方向迁移留下了两张**迁移列级备份表**：

| 表 | 生产行数（2026-12-16 快照） | 用途 |
|----|------------------------------|------|
| `announcement_record_bak_20261120` | 232,668 | 上一轮迁移的列级备份 |
| `announcement_record_bak_20261125` | 233,933 | 批次 12 的列级备份 |

用户已同意：先只读盘点/看 dry-run；若批准删除，只删上述两张表，**保留** 3 张小型
`_bak_*` 表（`_bak_20261125_file_index_status` / `_bak_20261125_pending` /
`_bak_20261125_notification_user`）。删除会失去迁移回滚依据，故本 op 只准备通道，
**不自动 apply**：窗口期 dry-run → 用户确认 → 带 `plan_token` + `confirm=true` apply。

契约
----
- **固定白名单**：只有 `ALLOWED_TABLES` 里两张表可被 DROP；客户端不能传表名（op 无任何
  表名参数），计划项里的表名也必须在白名单内，否则拒绝执行；
- **dry-run（只读）**：查 `sqlite_master` 判断白名单表是否存在，对存在表 `COUNT(*)`；
  返回 `counts`（`planned_tables` / `planned_updates`（= 待删表数，框架据此判非空）/
  `rows_total` / `tables`（name/rows/action=drop_table）/ `db_size_mb` / `free_pages`）
  与 `preserved_tables`（3 张小表的只读盘点，永不删除）；两张表都不存在时
  `planned_updates=0`（已清理），不报错；
- **apply**：框架先重算计划比对 `plan_hash`；进入 `BEGIN IMMEDIATE` 后再重算比对一次
  （TOCTOU 双保险）；只 `DROP TABLE` 白名单内且存在于计划的表；域审计
  `BACKUP_TABLE_CLEANUP` 与 DROP **同事务**；`applied_rows` = 删除表的总行数；
- **自动备份**：由框架 `backup_required=True` 在 apply 前调用 `Database.backup()`；
  失败即中止，备份文件在响应 `backup_file`；
- **幂等**：删除后再次 dry-run 计划为空（`already_clean`），空计划 apply 不备份不写审计。

回滚（人工，从 apply 前自动备份恢复）：

    # 备份文件在响应 backup_file 字段；恢复 = 停服后用备份替换库文件（框架既有流程）
    # DROP TABLE 不可逆，域审计只记 plan_hash/计数/表名/行数，不存行数据

安全边界：只删白名单两张表，**不碰** 3 张 `_bak_*` 小表、公告/索引/审计等其它表；
不提供任意表名参数；不执行 VACUUM（DROP 后空间进 freelist，磁盘回收另行处理）。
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

OP_ID = "announcement_backup_table_cleanup"
# 计划项动作：只支持 DROP TABLE（白名单内）；保留表盘点动作 keep 仅展示、不参与哈希
ACTION_DROP_TABLE = "drop_table"
ACTION_KEEP_TABLE = "keep"
# 固定白名单：只有这两张迁移列级备份表允许清理（用户 2027-01-02 确认的边界）
ALLOWED_TABLES = (
    "announcement_record_bak_20261120",
    "announcement_record_bak_20261125",
)
# 用户明确保留的 3 张小型 _bak_* 表：只读盘点展示，任何分支都不 DROP
PRESERVED_TABLES = (
    "_bak_20261125_file_index_status",
    "_bak_20261125_pending",
    "_bak_20261125_notification_user",
)
# 操作覆盖的数据类别（与计划项 action 同名，稳定机器键）
CATEGORIES = (ACTION_DROP_TABLE,)
AUDIT_ACTION = "BACKUP_TABLE_CLEANUP"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
DEFAULT_TIMEOUT_SECONDS = data_repair.DEFAULT_TIMEOUT_SECONDS
# 公开计划项上限：本 op 固定只有 2 张表，10 是防御性余量（避免日后白名单扩展把响应撑爆）
MAX_PUBLIC_PLAN_ITEMS = 10
# 白名单是 SQL 标识符拼接的唯一来源：只允许普通标识符，避免任何表名把 SQL 带偏
_SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# 导入期校验：白名单必须全是安全标识符，否则拒绝加载（避免把带偏的 SQL 带进 DDL）
if not all(_SAFE_IDENTIFIER_RE.match(name) for name in ALLOWED_TABLES + PRESERVED_TABLES):
    raise RuntimeError("backup table whitelist contains unsafe identifier")
# 防御：保留表绝不能同时出现在删除白名单（两份名单必须互斥，否则会误删用户要保留的表）
if set(ALLOWED_TABLES) & set(PRESERVED_TABLES):
    raise RuntimeError("backup table whitelist overlaps preserved tables")


def _quote_identifier(name: str) -> str:
    """给白名单表名加双引号；不在固定名单或含非法字符直接拒绝（SQL 标识符唯一入口）。"""
    # 白名单外/含非法字符的表名一律拒绝，避免把请求输入拼进 DDL
    if name not in ALLOWED_TABLES and name not in PRESERVED_TABLES:
        raise ValueError(f"table not in fixed whitelist: {name}")
    # 名单内也必须是普通标识符，否则拒绝（避免异常名称拼进 DDL）
    if not _SAFE_IDENTIFIER_RE.match(name):
        raise ValueError(f"unsafe table identifier: {name}")
    return f'"{name}"'


def _existing_tables(conn: sqlite3.Connection) -> set[str]:
    """只读查询 `sqlite_master`：返回白名单/保留表中当前存在的表名集合。"""
    watched = tuple(sorted(set(ALLOWED_TABLES) | set(PRESERVED_TABLES)))
    placeholders = ",".join("?" for _ in watched)
    rows = conn.execute(
        f"SELECT name FROM sqlite_master WHERE type='table' AND name IN ({placeholders})",  # noqa: S608 - 占位符由常量个数生成
        watched,
    ).fetchall()
    return {str(row[0]) for row in rows}


def _first_int(row: Any) -> int:
    """取查询首列整数值；缺行/NULL 按 0（仅用于计数与 PRAGMA 只读展示）。"""
    value = row[0] if row is not None else None
    return int(value) if value is not None else 0


def _table_rows(conn: sqlite3.Connection, name: str) -> int:
    """统计单表行数（表名来自固定白名单，只读）；表不存在时不调用。"""
    row = conn.execute(f"SELECT COUNT(*) FROM {_quote_identifier(name)}").fetchone()  # noqa: S608 - 白名单表名
    return _first_int(row)


def _file_size(path: str) -> int:
    """取文件字节数；文件不存在（如 WAL 未生成/内存库）按 0 计，只用于展示。"""
    return os.path.getsize(path) if path and os.path.exists(path) else 0


def _db_size_mb(conn: sqlite3.Connection) -> float:
    """主库 + WAL 的实际文件大小（MB，两位小数）；只读展示，不参与 plan_hash。"""
    row = conn.execute("PRAGMA database_list").fetchone()
    path = str(row[2] or "") if row else ""
    # WAL 里的已提交页也算库占用：只统计主文件会低估窗口期的真实体积
    total = _file_size(path) + _file_size(path + "-wal") if path else 0
    return round(total / (1024 * 1024), 2)


def _freelist_pages(conn: sqlite3.Connection) -> int:
    """SQLite freelist 页数：DROP 后上升；磁盘文件不自动缩小，回收需 VACUUM（不在本 op）。"""
    return _first_int(conn.execute("PRAGMA freelist_count").fetchone())


def build_plan(conn: sqlite3.Connection) -> dict[str, Any]:
    """生成完整内部计划（只读）：`{items, counts}`；dry-run 与 apply 事务内复核共用。"""
    existing = _existing_tables(conn)
    tables: list[dict[str, Any]] = [
        {"name": name, "rows": _table_rows(conn, name), "action": ACTION_DROP_TABLE}
        for name in ALLOWED_TABLES
        if name in existing
    ]
    preserved: list[dict[str, Any]] = [
        {"name": name, "rows": _table_rows(conn, name), "action": ACTION_KEEP_TABLE}
        for name in PRESERVED_TABLES
        if name in existing
    ]
    rows_total = sum(int(item["rows"]) for item in tables)
    counts: dict[str, Any] = {
        "planned_tables": len(tables),
        # 框架 `_execute_apply` 用 planned_updates==0 判「已收敛」；本 op 一张表一次 DROP
        "planned_updates": len(tables),
        "rows_total": rows_total,
        "db_size_mb": _db_size_mb(conn),
        "free_pages": _freelist_pages(conn),
        "tables": tables,
        "preserved_tables": preserved,
        "preserved_rows_total": sum(int(item["rows"]) for item in preserved),
    }
    return {"items": tables, "counts": counts}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希：只覆盖真实 DROP 目标（表名/行数/动作，按表名排序 JSON 的 sha256）。"""
    rows: list[dict[str, Any]] = [
        {
            "name": str(item.get("name") or ""),
            "rows": int(item.get("rows") or 0),
            "action": str(item.get("action") or ""),
        }
        for item in plan.get("items", [])
    ]
    rows.sort(key=lambda item: str(item["name"]))
    blob = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（含 plan_hash/counts；表名与行数只在 counts.tables 展示）。"""
    items = plan.get("items", [])
    # 通用响应模型沿用 MaintenancePlanItem（category/reason/updates），本 op 的表清单由 counts.tables 承载，
    # 以便 API 原样返回表名/行数；items 同步保留，供直接调用 plan_fn 的调用方使用。
    return {
        "plan_hash": canonical_plan_hash(plan),
        "counts": plan.get("counts", {}),
        "items": items[:MAX_PUBLIC_PLAN_ITEMS],
    }


def build_plan_from_db(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """打开只读连接生成计划并关闭（dry-run 入口；只读连接 + 超时看门狗）。"""
    # 库文件缺失按框架 database_unavailable 处理，不创建空库（避免把缺库误判成已清理）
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


def _planned_rows(items: list[dict[str, Any]]) -> dict[str, int]:
    """从计划项取「白名单表 -> 行数」；出现白名单外/动作不符项即拒绝（不执行任意 DROP）。"""
    planned: dict[str, int] = {}
    for item in items:
        name = str(item.get("name") or "")
        action = str(item.get("action") or "")
        # 白名单外/动作不符的计划项一律拒绝（不执行任意 DROP，避免误删其它表）
        if name not in ALLOWED_TABLES or action != ACTION_DROP_TABLE:
            raise _stale_error(f"plan item outside fixed drop whitelist: {name or '<empty>'}/{action or '<none>'}")
        planned[name] = int(item.get("rows") or 0)
    return planned


def apply_plan(
    conn: sqlite3.Connection,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """单事务应用计划并写域审计；计划与事务内重算不一致 → `PlanStaleError` 回滚。"""
    items = plan.get("items") or []
    # 空计划由框架判 already_clean（不备份/不写审计）；直接调用时同样只返回零结果，避免空事务
    if not items:
        return {"applied_rows": 0, "audit_log_id": 0}
    plan_hash = canonical_plan_hash(plan)
    planned = _planned_rows(items)
    conn.execute("BEGIN IMMEDIATE")
    try:
        # 事务内重算并比对哈希：覆盖 dry-run→备份→事务之间的 TOCTOU（表被增删/行数变化）；
        # 不一致即回滚，避免按过期计划删表
        if canonical_plan_hash(build_plan(conn)) != plan_hash:
            raise _stale_error("backup tables changed inside apply transaction; rolled back")
        applied = 0
        dropped: list[dict[str, Any]] = []
        # 按固定白名单顺序 DROP（计划内才删）：表名只来自模块常量，绝不拼接请求输入
        for name in ALLOWED_TABLES:
            if name not in planned:
                continue
            rows = planned[name]
            conn.execute(f"DROP TABLE {_quote_identifier(name)}")
            applied += rows
            dropped.append({"name": name, "rows": rows, "action": ACTION_DROP_TABLE})
        detail = {"plan_hash": plan_hash, "counts": plan.get("counts", {}), "tables": dropped}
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
    """打开可写连接执行计划并关闭（apply 入口；域审计与 DROP 同事务）。"""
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
    """构造 `announcement_backup_table_cleanup` 操作契约（框架类由 maintenance_ops 注入）。"""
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
    "ACTION_DROP_TABLE",
    "ACTION_KEEP_TABLE",
    "ALLOWED_TABLES",
    "AUDIT_ACTION",
    "AUDIT_RESOURCE",
    "CATEGORIES",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_PUBLIC_PLAN_ITEMS",
    "OP_ID",
    "PRESERVED_TABLES",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "build_plan_from_db",
    "canonical_plan_hash",
    "public_plan_view",
]
