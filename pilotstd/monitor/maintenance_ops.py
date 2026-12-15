# 模块：项目/监控/受控维护操作
"""受控远程维护操作框架（注册表 + 干跑计划令牌 + 单飞锁 + 自动备份 + 审计 + 观测）。

背景：0.234 的离线修复脚本只能在容器内 `python scripts/ops/...` 执行，运维方没有
SSH/Docker 通道时无法 apply。本模块把"修复"提升为**维护操作契约**，经 admin API 远程执行：

- **契约优先**：每个操作是注册表里的 `MaintenanceOp`（op_id / 风险 / 是否写库 /
  是否需备份 / 是否支持干跑 / 超时预算），不是散落的一次性端点；
- **安全包络**：
  1. admin + CSRF 由 API 层 `@require_role("admin")` 与既有中间件保证；
  2. **干跑计划令牌**：`apply` 必须携带 `dry_run` 返回的 `plan_token`；令牌绑定
     op_id + 计划哈希（sha256，只覆盖真实 UPDATE 项）+ TTL（默认 600s）+ 一次性；
  3. **apply 前重算计划**：哈希不匹配视为数据已变（`plan_stale`，409），拒绝执行；
  4. **单飞锁**：同一 op 同时只允许一个 apply（进程内线程锁；单容器部署足够，
     多副本部署需换 DB/文件锁，见 `docs/architecture/modules/maintenance.md` 的遗留风险）；
  5. **apply 前自动备份**：`backup_required` 的 op 先 `Database.backup()` 再改库；
  6. **审计**：`MAINTENANCE_OP_APPLY` / `MAINTENANCE_OP_APPLY_FAILED`，
     detail 只含 op_id / plan_hash / 计数 / 耗时 / 备份文件名，不含业务数据；
- **可观测**：每次真实 dry-run / apply 落 `task_execution_history`
  （`maintenance_op_dry_run` / `maintenance_op_apply`，`trigger=manual`，失败 status=error
  且 error_message 由 task_history 截断），`/monitor/tasks` 可见；不新增日志表；
- **幂等**：apply 返回 before/after 计数；after 由"应用后重新生成计划"得到，
  计划为空即已收敛（`already_clean=true`）。

与 CLI 的关系：`scripts/ops/data_reconcile_repair.py` 是本框架 `data_repair` 操作的
**离线同源薄壳**（共用 `pilotstd/monitor/data_repair.py`），但 CLI 不带令牌/备份包络。
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from pilotstd.core.audit import write_audit
from pilotstd.core.task_status import observe_task_run

from . import data_repair

# 审计 action（G-051：写端点必须留痕）
AUDIT_APPLY = "MAINTENANCE_OP_APPLY"
AUDIT_APPLY_FAILED = "MAINTENANCE_OP_APPLY_FAILED"

# task_execution_history 任务名（固定两条，便于 /monitor/tasks 聚合；op_id 见审计与响应）
TASK_DRY_RUN = "maintenance_op_dry_run"
TASK_APPLY = "maintenance_op_apply"

# 计划令牌 TTL（秒）与内存上限（超出按签发时间淘汰最旧）
PLAN_TOKEN_TTL_SECONDS = 600
MAX_PLAN_TOKENS = 128

# 风险级别（前端据此显示颜色/是否需要二次确认）
RISK_LOW = "low"
RISK_MEDIUM = "medium"
RISK_HIGH = "high"
RISK_LEVELS = (RISK_LOW, RISK_MEDIUM, RISK_HIGH)


class MaintenanceError(Exception):
    """维护操作的受控失败：`code` 供前端/测试分支，`status_code` 供 API 映射。"""

    def __init__(self, code: str, status_code: int, detail: str = "") -> None:
        super().__init__(detail or code)
        self.code = code
        self.status_code = status_code
        self.detail = detail or code


class PlanStaleError(MaintenanceError):
    """令牌绑定的计划哈希与当前库不一致（dry-run 之后数据变了）。"""

    def __init__(self, detail: str = "") -> None:
        super().__init__("plan_stale", 409, detail or "plan no longer matches current data")


@dataclass(frozen=True)
class MaintenanceOp:
    """一个可远程执行的维护操作契约。

    回调签名（框架以关键字调用，便于各 op 扩展）：
      - `plan_fn(db_path, timeout_seconds) -> dict`：生成**只读**计划（内部形状）；
      - `render_fn(plan) -> dict`：计划 → API 公开视图（含 `plan_hash` / `counts`）；
      - `apply_fn(db_path, plan, timeout_seconds, user_id, audit_resource) -> dict`：
        在单事务内应用计划并返回 `{applied_rows, audit_log_id}`。
    """

    op_id: str
    risk_level: str
    mutates_db: bool
    backup_required: bool
    dry_run_supported: bool
    timeout_seconds: int
    categories: tuple[str, ...] = ()
    plan_fn: Callable[..., dict[str, Any]] = field(default_factory=lambda: _unsupported)
    render_fn: Callable[..., dict[str, Any]] = field(default_factory=lambda: _unsupported)
    apply_fn: Callable[..., dict[str, Any]] = field(default_factory=lambda: _unsupported)

    def public_view(self) -> dict[str, Any]:
        """API 列表项视图（不含回调，可安全序列化）。"""
        return {
            "op_id": self.op_id,
            "risk_level": self.risk_level,
            "mutates_db": self.mutates_db,
            "backup_required": self.backup_required,
            "dry_run_supported": self.dry_run_supported,
            "timeout_seconds": self.timeout_seconds,
            "categories": list(self.categories),
        }


def _unsupported(**_kwargs: Any) -> dict[str, Any]:
    """未提供回调的占位：调用即明确失败，避免静默空实现。"""
    raise MaintenanceError("op_not_implemented", 500, "maintenance op has no handler")


# ── 注册表 ──────────────────────────────────────────────────
# 注册表是进程内字典：单容器部署一个后端进程即可满足；多副本需换成 DB/文件注册（见模块文档遗留风险）
_REGISTRY: dict[str, MaintenanceOp] = {}
_REGISTRY_LOCK = threading.Lock()


def register_op(op: MaintenanceOp, *, replace: bool = False) -> MaintenanceOp:
    """注册维护操作；重复 op_id 默认拒绝（防止同名操作互相覆盖）。"""
    with _REGISTRY_LOCK:
        if op.op_id in _REGISTRY and not replace:
            raise MaintenanceError("duplicate_op", 500, f"op already registered: {op.op_id}")
        if op.risk_level not in RISK_LEVELS:
            raise MaintenanceError("invalid_risk_level", 500, f"invalid risk: {op.risk_level}")
        _REGISTRY[op.op_id] = op
        return op


def unregister_op(op_id: str) -> None:
    """移除注册项（测试/灰度下线用）；不存在时静默。"""
    with _REGISTRY_LOCK:
        _REGISTRY.pop(op_id, None)


def get_op(op_id: str) -> MaintenanceOp:
    """按 op_id 取操作；未知 op_id 抛 404 语义错误。"""
    with _REGISTRY_LOCK:
        op = _REGISTRY.get(op_id)
    if op is None:
        raise MaintenanceError("op_not_found", 404, f"unknown maintenance op: {op_id}")
    return op


def list_ops() -> list[MaintenanceOp]:
    """按 op_id 排序返回全部注册操作。"""
    with _REGISTRY_LOCK:
        return [_REGISTRY[key] for key in sorted(_REGISTRY)]


def list_op_views() -> list[dict[str, Any]]:
    """API `GET /api/maintenance/ops` 的列表视图。"""
    return [op.public_view() for op in list_ops()]


# ── 计划令牌 ─────────────────────────────────────────────────
@dataclass
class PlanTokenRecord:
    """一次 dry-run 签发的计划令牌：绑定 op_id + 计划哈希 + TTL。"""

    token: str
    op_id: str
    plan_hash: str
    counts: dict[str, Any]
    expires_at: float


# 令牌内存表：TTL 淘汰 + 容量上限（`MAX_PLAN_TOKENS`），避免长期运行无限累积
_TOKENS: dict[str, PlanTokenRecord] = {}
_TOKEN_LOCK = threading.Lock()


def _prune_tokens_locked(now: float) -> None:
    """清理过期令牌；仍超上限则淘汰最早到期的（调用方需持 `_TOKEN_LOCK`）。"""
    expired = [key for key, rec in _TOKENS.items() if rec.expires_at <= now]
    for key in expired:
        _TOKENS.pop(key, None)
    if len(_TOKENS) > MAX_PLAN_TOKENS:
        keep = sorted(_TOKENS.values(), key=lambda rec: rec.expires_at)[-MAX_PLAN_TOKENS:]
        keep_tokens = {rec.token for rec in keep}
        for key in [key for key in _TOKENS if key not in keep_tokens]:
            _TOKENS.pop(key, None)


def _issue_token(op: MaintenanceOp, plan_hash: str, counts: dict[str, Any]) -> str:
    """签发一次性计划令牌（进程内存储；TTL 见 `PLAN_TOKEN_TTL_SECONDS`）。"""
    token = secrets.token_urlsafe(32)
    record = PlanTokenRecord(
        token=token,
        op_id=op.op_id,
        plan_hash=plan_hash,
        counts=counts,
        expires_at=time.monotonic() + PLAN_TOKEN_TTL_SECONDS,
    )
    with _TOKEN_LOCK:
        _prune_tokens_locked(time.monotonic())
        _TOKENS[token] = record
    return token


def _peek_token(plan_token: str, op_id: str) -> PlanTokenRecord:
    """校验令牌存在/归属/TTL（不消费）；错误按 409 语义抛出。"""
    with _TOKEN_LOCK:
        record = _TOKENS.get(plan_token or "")
    if record is None:
        raise MaintenanceError("plan_token_invalid", 409, "unknown or already used plan_token")
    if record.op_id != op_id:
        raise MaintenanceError("plan_token_mismatch", 409, "plan_token belongs to another op")
    if record.expires_at <= time.monotonic():
        raise MaintenanceError("plan_token_expired", 409, "plan_token expired, run dry-run again")
    return record


def _pop_token(record: PlanTokenRecord) -> PlanTokenRecord:
    """消费令牌（一次性）；并发重复提交时后到者拿不到 → 409。"""
    with _TOKEN_LOCK:
        current = _TOKENS.get(record.token)
        if current is None or current.op_id != record.op_id or current.expires_at <= time.monotonic():
            raise MaintenanceError("plan_token_invalid", 409, "plan_token already used or expired")
        _TOKENS.pop(record.token, None)
    return record


def reset_tokens() -> None:
    """清空令牌存储（测试用）。"""
    with _TOKEN_LOCK:
        _TOKENS.clear()


# ── 单飞锁 ───────────────────────────────────────────────────
# 每个 op 一把非阻塞线程锁：跨线程/请求有效；跨进程不生效（单容器部署的已知边界）
_OP_LOCKS: dict[str, threading.Lock] = {}
_OP_LOCKS_GUARD = threading.Lock()


def _acquire_op_lock(op_id: str) -> threading.Lock:
    """非阻塞获取 op 级单飞锁；已被占用 → 409 `op_locked`。"""
    with _OP_LOCKS_GUARD:
        lock = _OP_LOCKS.setdefault(op_id, threading.Lock())
    if not lock.acquire(blocking=False):
        raise MaintenanceError("op_locked", 409, f"another apply is running for op: {op_id}")
    return lock


# ── dry-run ──────────────────────────────────────────────────
def dry_run(op_id: str, db_path: str) -> dict[str, Any]:
    """生成计划并签发令牌（只读；落 task_execution_history）。"""
    op = get_op(op_id)
    if not op.dry_run_supported:
        raise MaintenanceError("dry_run_unsupported", 422, f"op does not support dry-run: {op_id}")
    if not db_path:
        raise MaintenanceError("database_unavailable", 500, "db path is empty")
    began = time.monotonic()
    try:
        # 维护 op 的互斥由 op 级锁承担（apply 见 `_acquire_op_lock`）；dry-run 只读。
        # 2026-12-06：显式关闭 `observe_task_run` 的全局任务单飞锁，避免同一任务名被
        # 二次加锁（不同 op 的 dry-run 允许并行，语义与改造前一致）。
        with observe_task_run(TASK_DRY_RUN, trigger="manual", single_flight=False):
            plan = op.plan_fn(db_path=db_path, timeout_seconds=op.timeout_seconds)
    except MaintenanceError:
        raise
    except FileNotFoundError as exc:
        raise MaintenanceError("database_unavailable", 500, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - 框架边界：统一转受控错误（原始异常已入 task history）
        raise MaintenanceError("dry_run_failed", 500, f"{type(exc).__name__}: {exc}") from exc
    view = op.render_fn(plan=plan)
    token = _issue_token(op, view["plan_hash"], view["counts"])
    view.update(
        {
            "op_id": op.op_id,
            "dry_run": True,
            "plan_token": token,
            "expires_in_seconds": PLAN_TOKEN_TTL_SECONDS,
            "duration_ms": int((time.monotonic() - began) * 1000),
        }
    )
    return view


# ── apply ────────────────────────────────────────────────────
# 包络审计：只放元信息（计数/哈希/备份文件名），计划明细留在事务内的域审计里
def _record_audit(
    action: str,
    op: MaintenanceOp,
    plan_hash: str,
    detail: dict[str, Any],
    user_id: int | None,
) -> None:
    """写一条包络审计（detail 只放元信息，不落业务数据/路径清单）。"""
    payload = {"op_id": op.op_id, "plan_hash": plan_hash, **detail}
    write_audit(action=action, resource=f"POST /api/maintenance/ops/{op.op_id}/apply", detail=payload, user_id=user_id)


def _execute_apply(
    op: MaintenanceOp,
    record: PlanTokenRecord,
    db_path: str,
    backup_fn: Callable[[], str] | None,
    user_id: int | None,
    audit_resource: str,
) -> dict[str, Any]:
    """重算计划 → 校验哈希 →（必要时）备份 → 单事务应用 → 重新计划验证。"""
    plan = op.plan_fn(db_path=db_path, timeout_seconds=op.timeout_seconds)
    view = op.render_fn(plan=plan)
    if view["plan_hash"] != record.plan_hash:
        raise PlanStaleError("plan changed after dry-run; re-run dry-run before apply")
    # 通用 op 用 planned_updates；root_relocation 的“可执行项”叫 relocatable，做兼容
    planned = int(view["counts"].get("planned_updates") or view["counts"].get("relocatable") or 0)
    if planned == 0:
        return {
            "applied_rows": 0,
            "already_clean": True,
            "audit_log_id": 0,
            "audit_ids": [],
            "after": view["counts"],
            "backup_file": "",
        }
    backup_file = ""
    if op.backup_required:
        if backup_fn is None:
            raise MaintenanceError("backup_unavailable", 500, "apply requires a backup but no backup_fn provided")
        backup_file = str(backup_fn() or "")
        if not backup_file:
            raise MaintenanceError("backup_failed", 500, "database backup failed; apply aborted")
    result = op.apply_fn(
        db_path=db_path,
        plan=plan,
        timeout_seconds=op.timeout_seconds,
        user_id=user_id,
        audit_resource=audit_resource,
    )
    after = op.render_fn(plan=op.plan_fn(db_path=db_path, timeout_seconds=op.timeout_seconds))
    return {
        "applied_rows": int(result.get("applied_rows") or 0),
        "already_clean": False,
        "audit_log_id": int(result.get("audit_log_id") or 0),
        # 一个 op 可能写多条域审计（如 repair_233 的 pending/favorite 两组）；单数 id 保留兼容
        "audit_ids": [int(item) for item in result.get("audit_ids") or []],
        "after": after["counts"],
        "backup_file": backup_file,
    }


def apply(
    op_id: str,
    plan_token: str,
    db_path: str,
    *,
    backup_fn: Callable[[], str] | None = None,
    user_id: int | None = None,
    audit_resource: str = "",
    audit_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """执行维护操作 apply（令牌校验 → 单飞锁 → 备份 → 单事务 → 审计 → 观测）。"""
    op = get_op(op_id)
    if not op.mutates_db:
        raise MaintenanceError("apply_not_supported", 422, f"op does not mutate db: {op_id}")
    record = _peek_token(plan_token, op.op_id)
    lock = _acquire_op_lock(op.op_id)
    began = time.monotonic()
    try:
        record = _pop_token(record)
        try:
            # 单飞由本模块 op 级锁 `_acquire_op_lock` 保证（不同 op 可并行）；此处显式关闭
            # `observe_task_run` 的全局任务单飞锁，不重复实现同一语义（2026-12-06）。
            with observe_task_run(TASK_APPLY, trigger="manual", single_flight=False):
                result = _execute_apply(op, record, db_path, backup_fn, user_id, audit_resource)
        except Exception as exc:  # noqa: BLE001 - 框架边界：审计后统一转受控错误
            elapsed_ms = int((time.monotonic() - began) * 1000)
            _record_audit(
                AUDIT_APPLY_FAILED,
                op,
                record.plan_hash,
                {
                    "outcome": "error",
                    "error_code": getattr(exc, "code", type(exc).__name__),
                    "duration_ms": elapsed_ms,
                    **(audit_extra or {}),
                },
                user_id,
            )
            if isinstance(exc, MaintenanceError):
                raise
            if isinstance(exc, data_repair.PlanTimeoutError):
                raise MaintenanceError("apply_timeout", 500, str(exc)) from exc
            if isinstance(exc, data_repair.PlanConflictError):
                raise MaintenanceError("plan_conflict", 409, str(exc)) from exc
            raise MaintenanceError("apply_failed", 500, f"{type(exc).__name__}: {exc}") from exc
        elapsed_ms = int((time.monotonic() - began) * 1000)
        _record_audit(
            AUDIT_APPLY,
            op,
            record.plan_hash,
            {
                "outcome": "noop" if result["already_clean"] else "applied",
                "applied_rows": result["applied_rows"],
                "before": record.counts,
                "after": result["after"],
                "duration_ms": elapsed_ms,
                "backup_file": result["backup_file"],
                **(audit_extra or {}),
            },
            user_id,
        )
        return {
            "op_id": op.op_id,
            "plan_hash": record.plan_hash,
            "before": record.counts,
            "after": result["after"],
            "applied_rows": result["applied_rows"],
            "already_clean": result["already_clean"],
            "audit_log_id": result["audit_log_id"],
            "audit_ids": result["audit_ids"],
            "backup_file": result["backup_file"],
            "duration_ms": elapsed_ms,
        }
    finally:
        lock.release()


# ── 本批唯一操作：数据修复（离线 CLI 的同源操作）────────────
def _data_repair_plan(db_path: str, timeout_seconds: int) -> dict[str, Any]:
    """数据修复计划：两类可修 + 公告类只观察。"""
    return data_repair.build_plan_from_db(db_path, list(data_repair.CATEGORIES), timeout_seconds)


def _data_repair_apply(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int,
    user_id: int | None,
    audit_resource: str,
) -> dict[str, Any]:
    """数据修复应用：域审计与 UPDATE 同事务（resource 指向 admin apply 端点）。"""
    return data_repair.apply_plan_from_db(
        db_path,
        plan,
        timeout_seconds,
        user_id=user_id,
        resource=audit_resource or data_repair.AUDIT_RESOURCE,
    )


# 本批唯一 op：data_repair（与离线 CLI 同源；写库 + 必须备份 + 支持干跑）
DATA_REPAIR_OP = MaintenanceOp(
    op_id="data_repair",
    risk_level=RISK_MEDIUM,
    mutates_db=True,
    backup_required=True,
    dry_run_supported=True,
    timeout_seconds=data_repair.DEFAULT_TIMEOUT_SECONDS,
    categories=data_repair.CATEGORIES,
    plan_fn=_data_repair_plan,
    render_fn=data_repair.public_plan_view,
    apply_fn=_data_repair_apply,
)
register_op(DATA_REPAIR_OP)

# 0.259.0 起的中风险数据库操作（pending_resolve / validity / archive / hash / 0.274.20 repair_233）。
# 实现均拆到子模块（守 G-010）；必须在本模块契约（MaintenanceOp/RISK_*）定义完成后导入并注册，
# 否则子模块无法取到框架类。合并导入到统一注册循环，避免逐个操作增加本文件有效行。
# fmt: off
from . import (archive_baseline_backfill, attachment_backfill_op, hash_trust, pending_resolve,  # noqa: E402, I001, F401
               announcement_reparse_op, repair_233_op, root_dirs_init, validity_dirty_cleanup)

for _medium_op in (
    archive_baseline_backfill, hash_trust, pending_resolve, repair_233_op, root_dirs_init, validity_dirty_cleanup,
):
    register_op(_medium_op.build_op(MaintenanceOp, RISK_MEDIUM))
# fmt: on

from .root_relocation import build_op as _root_b  # noqa: E402

register_op(_root_b(MaintenanceOp, RISK_HIGH))

from .root_consistency import build_op as _consistency_b  # noqa: E402

register_op(_consistency_b(MaintenanceOp, RISK_HIGH))

from .root_consistency_repair import build_op as _repair_b  # noqa: E402

register_op(_repair_b(MaintenanceOp, RISK_HIGH))

__all__ = [
    "AUDIT_APPLY",
    "AUDIT_APPLY_FAILED",
    "RISK_HIGH",
    "RISK_MEDIUM",
    "TASK_APPLY",
    "MaintenanceError",
    "MaintenanceOp",
    "PlanStaleError",
    "apply",
    "dry_run",
    "get_op",
    "list_op_views",
    "list_ops",
    "register_op",
    "reset_tokens",
    "unregister_op",
]
