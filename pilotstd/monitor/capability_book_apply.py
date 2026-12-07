# 模块：项目/监控/能力书回写维护操作（capability_book_apply）
"""维护操作 `capability_book_apply`：把两轮实测结果按聚合规则写回 `site_capabilities.yaml`。

为什么是「文件型 op」
--------------------
能力书是**挂载卷里的 YAML 文件**（`./config:/app/config`），不是数据库。现有维护操作框架的
apply 路径以「写库 + `Database.backup()`」为前提（`mutates_db=False` 的 op 会被框架 apply
直接 422），因此本 op 按主控拍板口径实现为**文件型 op**：
`mutates_db=False`、`backup_required=False`，文件备份/写回/审计/热加载全部在 op 内完成；
框架继续提供**单飞锁 / 一次性 plan_token / 任务执行历史**原语（`maintenance_ops` 一行未改），
`docker/api/maintenance.py` 的通用端点按 `mutates_db` 分流到本模块。

执行契约（设计稿 P0）
--------------------
- **输入**：`rounds=[id1,id2]`，两个实测 JSON 标识，限定
  `<data_dir>/capability_measurements/<run_id>.json`；两轮顺序/间隔（≥6h）/结构校验见
  `capability_measurement.py`；
- **聚合**：两轮都 exact → exact/稳定；一 exact 一 semi（或都 semi）→ semi/不稳定；
  任一 miss → miss/不稳定；任一缺失该站 → **不写该站**；只写 `status.*` 测量字段
  （`measurement_status`/`measured_at`/`sample_size`/`measurement_a`/`measurement_b`/`aggregate`），
  **不改**路由字段与站点集，保留 a/b 原始块（run_id/started_at/finished_at/inferred/计数等）；
- **dry-run**：只读（不写盘、不 touch mtime、不写审计），返回 `plan_hash`/`plan_token`/
  `expires_in_seconds`/`sites_changed`/`sites_unchanged`/`unstable`/`diff`（按站点/字段
  before/after）；令牌 `counts` 绑定 `rounds`，apply 据此重算同一计划；
- **apply**（op 内，框架契约不变）：校验令牌归属/TTL → 单飞锁 → 消费令牌 → 重算计划并比对
  `plan_hash`（不一致 409 `plan_stale`）→ 文件备份 `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>`
  → 写回 `status.*` **并把顶层 `book_version` 更新为 `max(当前, 镜像)+1`**（同日 N 递增、
  跨日重置 N=1；取不到镜像时退回当前+1；镜像路径 `/app/config-defaults/`，可用
  `CAPABILITY_IMAGE_PATH` 覆盖）→ ruamel round-trip 写 `.tmp` → `os.replace` 原子替换 →
  调路由服务强制热加载 → 审计 `CAPABILITY_BOOK_APPLY`（plan_hash/站点数/备份路径/
  book_version 前后值/reload 结果）；**任一步失败自动用 `.bak` 恢复原文件并返回 5xx**
  （reload 失败还会回滚 reload，旧单例保持可用）；
- **不自动 apply**：先 dry-run 人工批准；不新增路由/不改前端。

回滚：响应 `backup_path` 即 apply 前文件备份；人工回滚 = 停服后用该 `.bak` 覆盖能力书
（容器内无需重启——`get_routing_service()` 下次调用按 mtime 自动重载）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML

from pilotstd.core.audit import get_db_path
from pilotstd.core.db import Database
from pilotstd.core.task_status import observe_task_run

from . import capability_book_writer as writer
from . import capability_measurement as measurement
from . import maintenance_ops
from .maintenance_ops import MaintenanceError, MaintenanceOp, PlanStaleError

logger = logging.getLogger("pilotstd.monitor.capability_book_apply")

OP_ID = "capability_book_apply"
AUDIT_ACTION = "CAPABILITY_BOOK_APPLY"
AUDIT_ACTION_FAILED = "CAPABILITY_BOOK_APPLY_FAILED"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
TIMEOUT_SECONDS = 300
#: 镜像能力书路径（容器内默认；与 docker/bootstrap_capabilities.py 比较的同一路径）
DEFAULT_IMAGE_CAPABILITIES_PATH = "/app/config-defaults/site_capabilities.yaml"
#: book_version 形态：`YYYYMMDD.N`（N≥1；与 check_site_capabilities / bootstrap 同一契约）
_BOOK_VERSION_RE = re.compile(r"^(\d{8})\.(\d+)$")
#: dry-run diff 明细上限（24 站点 × 6 字段 = 144，正常不会触发；防御性上限）
MAX_DIFF_ITEMS = 500
#: 参与 diff/写回的 status 字段（顺序即 diff 顺序；不改路由字段）
STATUS_FIELDS = (
    "measurement_status",
    "measured_at",
    "sample_size",
    "measurement_a",
    "measurement_b",
    "measurement_aggregate",
)


# ── 计划生成 ────────────────────────────────────────────────
def _jsonable(value: Any) -> Any:
    """把 YAML 解析值转 JSON 安全形态（date/datetime → ISO 字符串）。"""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _read_status_snapshot(config_yaml_path: str) -> dict[str, dict[str, Any]]:
    """读取能力书当前 status 快照（只读；缺失/损坏 → 500 `config_unavailable`）。"""
    try:
        payload = yaml.safe_load(Path(config_yaml_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise MaintenanceError("config_unavailable", 500, f"cannot read capability book: {exc}") from exc
    sites = payload.get("sites") if isinstance(payload, dict) else None
    if not isinstance(sites, list):
        raise MaintenanceError("config_invalid", 500, "capability book `sites` must be a list")
    snapshot: dict[str, dict[str, Any]] = {}
    for entry in sites:
        if not isinstance(entry, dict) or not entry.get("site_id"):
            continue
        status = entry.get("status")
        snapshot[str(entry["site_id"])] = dict(status) if isinstance(status, dict) else {}
    return snapshot


def _field_changed(before: Any, after: Any) -> bool:
    """字段是否变化：嵌套映射按「目标键子集」比较（保留旧测量里未提供的键，不误删）。"""
    if isinstance(after, dict):
        if not isinstance(before, dict):
            return True
        return any(before.get(key) != value for key, value in after.items())
    return bool(before != after)


def canonical_plan_hash(round_ids: list[str], writes: list[dict[str, Any]]) -> str:
    """计划哈希：rounds + 各站点目标字段（排序 JSON 的 sha256）；文件当前状态一变即失效。"""
    # 不把 yaml_path 纳入哈希：测试/容器内同一份能力书可能以相对/绝对两种路径出现；
    # 计划语义只由「用哪两轮实测 + 目标写什么」决定，路径变化不该让合法令牌失效。
    payload = {
        "rounds": [str(item) for item in round_ids],
        "writes": [{"site_id": str(item["site_id"]), "fields": item["fields"]} for item in writes],
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def build_plan(config_yaml_path: str, rounds: Any) -> dict[str, Any]:
    """生成只读计划：读两轮实测 + 当前能力书，产出待写站点/字段 diff/计划哈希。"""
    round_ids = measurement.normalize_round_identifiers(rounds)
    round1 = measurement.load_round(config_yaml_path, round_ids[0])
    round2 = measurement.load_round(config_yaml_path, round_ids[1])
    interval_seconds = measurement.validate_round_pair(round1, round2)
    aggregation = measurement.aggregate_rounds(round1, round2)
    snapshot = _read_status_snapshot(config_yaml_path)
    writes: list[dict[str, Any]] = []
    diff: list[dict[str, Any]] = []
    unchanged: list[str] = []
    unknown: list[str] = []
    for site_id in sorted(aggregation.targets):
        after = aggregation.targets[site_id]
        if site_id not in snapshot:
            unknown.append(site_id)
            continue
        before = snapshot[site_id]
        changed_fields = [name for name in STATUS_FIELDS if _field_changed(before.get(name), after[name])]
        if not changed_fields:
            unchanged.append(site_id)
            continue
        writes.append({"site_id": site_id, "fields": after})
        diff.extend(
            {
                "site_id": site_id,
                "field": name,
                "before": _jsonable(before.get(name)),
                "after": _jsonable(after[name]),
            }
            for name in changed_fields
        )
    counts: dict[str, Any] = {
        "planned_writes": len(writes),
        "sites_changed": len(writes),
        "sites_unchanged": len(unchanged),
        "unstable": len(aggregation.unstable),
        "missing": len(aggregation.missing),
        "unknown": len(unknown),
        "rounds": list(round_ids),
        "interval_seconds": int(interval_seconds),
        "round1_finished_at": round1.finished_at.isoformat(),
        "round2_finished_at": round2.finished_at.isoformat(),
    }
    # counts 里带 rounds：dry-run 令牌只存 plan_hash + counts（框架契约），apply 无入参，
    # 只能从令牌 counts 取回两轮标识重算计划；这也是「令牌与计划强绑定」的实现方式。
    return {
        "yaml_path": str(config_yaml_path),
        "round_ids": list(round_ids),
        "writes": writes,
        "diff": diff,
        "unchanged": unchanged,
        "unstable": aggregation.unstable,
        "missing": aggregation.missing,
        "unknown": unknown,
        "counts": counts,
        "plan_hash": canonical_plan_hash(list(round_ids), writes),
    }


def render_plan(plan: dict[str, Any]) -> dict[str, Any]:
    """内部计划 → API 安全视图（dry-run/apply 共用；`counts.rounds` 供 apply 重算）。"""
    counts = dict(plan["counts"])
    return {
        "plan_hash": str(plan["plan_hash"]),
        "counts": counts,
        "sites_changed": int(counts["sites_changed"]),
        "sites_unchanged": int(counts["sites_unchanged"]),
        "unstable": list(plan["unstable"]),
        "missing": list(plan["missing"]),
        "unknown": list(plan["unknown"]),
        "rounds": list(plan["round_ids"]),
        "diff": plan["diff"][:MAX_DIFF_ITEMS],
        "diff_truncated": len(plan["diff"]) > MAX_DIFF_ITEMS,
    }


# ── 审计 / 错误映射 ─────────────────────────────────────────
def _write_audit(action: str, detail: dict[str, Any], user_id: int | None, resource: str) -> int:
    """写一条 op 域审计并返回 audit_logs.id（失败只 warning，不阻断已完成的文件写）。"""
    try:
        database = Database(get_db_path())
        try:
            cursor = database.execute(
                "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
                (user_id, action, resource or AUDIT_RESOURCE, json.dumps(detail, ensure_ascii=False)),
            )
            return int(cursor.lastrowid or 0)
        finally:
            database.close()
    except Exception:  # noqa: BLE001 - 审计失败不掩盖主流程结果（与 core.audit 同口径）
        logger.warning("capability book audit write failed: action=%s", action, exc_info=True)
        return 0


def _map_error(exc: Exception) -> MaintenanceError:
    """域错误 → 框架受控错误（HTTP 映射在 `docker/api/maintenance.py`）。"""
    if isinstance(exc, MaintenanceError):
        return exc
    if isinstance(exc, measurement.MeasurementError):
        return MaintenanceError(exc.code, 422, exc.detail)
    if isinstance(exc, writer.WriterError):
        return MaintenanceError(exc.code, 500, exc.detail)
    return MaintenanceError("apply_failed", 500, f"{type(exc).__name__}: {exc}")


def _resolve_yaml_path(config_yaml_path: str | None) -> str:
    """解析能力书路径：显式入参优先（测试），否则 Docker 项目根 `config/site_capabilities.yaml`。"""
    if config_yaml_path:
        return str(config_yaml_path)
    from pilotstd.query.routing.router_v2 import default_capabilities_path

    return str(default_capabilities_path())


def _image_capabilities_path() -> str:
    """镜像能力书路径（容器内 `/app/config-defaults/...`；可用环境变量覆盖便于排障/测试）。"""
    return os.getenv("CAPABILITY_IMAGE_PATH", DEFAULT_IMAGE_CAPABILITIES_PATH)


def parse_book_version(value: Any) -> tuple[date, int] | None:
    """解析 `YYYYMMDD.N` 版本；非法/日期不存在/N<1 返回 None（调用方按缺失处理，不抛异常）。"""
    if not isinstance(value, str):
        return None
    match = _BOOK_VERSION_RE.match(value.strip())
    if not match:
        return None
    try:
        day = date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # i18n-allow: 内部运维日志（版本解析失败按缺失处理，不阻断）
        logger.info("book_version 日期非法（按缺失处理）: %r", value)
        return None
    number = int(match.group(2))
    return (day, number) if number >= 1 else None


def read_book_version(path: str | Path) -> str | None:
    """只读能力书顶层 `book_version` 原始字符串；缺失/解析失败/非字符串 → None。"""
    try:
        payload = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        # i18n-allow: 内部运维日志（版本解析失败按缺失处理，不阻断）
        logger.info("能力书版本读取失败（按缺失处理）: %s", path)
        return None
    if not isinstance(payload, dict):
        return None
    raw = payload.get("book_version")
    return raw if isinstance(raw, str) else None


def next_book_version(current: Any, image: Any, *, today: date | None = None) -> str:
    """计算回写后的 `book_version`：`max(当前,镜像)+1`（同日 N 递增；跨日/无基线 → 当日 .1）。

    取不到镜像版本时只以当前为基线（即「退回当前+1」口径）；两者都不可用 → 当日 `.1`。
    """
    day = today or date.today()
    candidates = [version for version in (parse_book_version(current), parse_book_version(image)) if version]
    if not candidates:
        return f"{day:%Y%m%d}.1"
    base_day, base_number = max(candidates)
    if base_day == day:
        return f"{day:%Y%m%d}.{base_number + 1}"
    return f"{day:%Y%m%d}.1"


def _reload(yaml_path: str) -> None:
    """强制重建路由服务单例（失败抛出，由 apply 回滚文件并映射 5xx）。"""
    from pilotstd.query.routing.router_v2 import reload_routing_service

    reload_routing_service(yaml_path, force=True)


# ── dry-run ─────────────────────────────────────────────────
def dry_run_op(rounds: Any, *, config_yaml_path: str | None = None, user_id: int | None = None) -> dict[str, Any]:
    """文件型 op 的 dry-run：只读生成计划 + 签发一次性 plan_token（复用框架令牌原语）。"""
    op = maintenance_ops.get_op(OP_ID)
    path = _resolve_yaml_path(config_yaml_path)
    began = time.monotonic()
    try:
        with observe_task_run(maintenance_ops.TASK_DRY_RUN, trigger="manual", single_flight=False):
            plan = build_plan(path, rounds)
    except Exception as exc:  # noqa: BLE001 - 统一转受控错误（原始异常已入任务历史）
        raise _map_error(exc) from exc
    view = render_plan(plan)
    token = maintenance_ops._issue_token(op, str(view["plan_hash"]), dict(view["counts"]))  # noqa: SLF001
    view.update(
        {
            "op_id": OP_ID,
            "dry_run": True,
            "plan_token": token,
            "expires_in_seconds": maintenance_ops.PLAN_TOKEN_TTL_SECONDS,
            "duration_ms": int((time.monotonic() - began) * 1000),
        }
    )
    return view


# ── apply ───────────────────────────────────────────────────
def _restore_or_raise(yaml_path: str, backup_path: str) -> None:
    """用备份自动恢复能力书；恢复失败升级为 500（优先暴露回滚失败，不静默）。"""
    try:
        writer.restore(yaml_path, backup_path)
    except writer.WriterError as exc:
        raise MaintenanceError("backup_restore_failed", 500, exc.detail) from exc


def _execute_apply(record: Any, yaml_path: str, user_id: int | None, from_ip: str) -> dict[str, Any]:
    """令牌内计划重算/比对 → 备份 → 原子写 → 热加载 → 审计；失败按需回滚。"""
    began = time.monotonic()
    rounds = record.counts.get("rounds") if isinstance(record.counts, dict) else None
    plan = build_plan(yaml_path, rounds)
    view = render_plan(plan)
    if view["plan_hash"] != record.plan_hash:
        raise PlanStaleError("capability book or measurement changed after dry-run; re-run dry-run")
    if not plan["writes"]:
        return {
            "op_id": OP_ID,
            "plan_hash": view["plan_hash"],
            "applied": False,
            "already_clean": True,
            "applied_rows": 0,
            "backup_path": "",
            "audit_id": 0,
            "reloaded": False,
            "before": dict(record.counts),
            "after": dict(plan["counts"]),
            "duration_ms": int((time.monotonic() - began) * 1000),
        }
    # 备份必须先于任何写盘动作：写失败/热加载失败都靠它恢复（备份本身失败即中止 apply）。
    backup_path = writer.backup_and_prune(yaml_path)
    book_version_before = read_book_version(yaml_path)
    book_version_after = next_book_version(book_version_before, read_book_version(_image_capabilities_path()))
    try:
        new_text = writer.apply_writes(
            writer.read_text(yaml_path),
            plan["writes"],
            top_level={"book_version": book_version_after},
        )
        writer.write_atomic(yaml_path, new_text)
    except Exception:
        _restore_or_raise(yaml_path, backup_path)
        raise
    try:
        _reload(yaml_path)
    except Exception as exc:  # noqa: BLE001 - 热加载失败必须回滚文件并回滚 reload
        logger.error("capability book reload failed after apply, rolling back: %s", exc)
        _restore_or_raise(yaml_path, backup_path)
        try:
            _reload(yaml_path)
        except Exception:  # noqa: BLE001 - 回滚 reload 失败时旧单例仍可服务（文件已恢复）
            logger.error("capability book rollback reload failed; previous routing instance kept", exc_info=True)
        raise MaintenanceError("reload_failed", 500, f"{type(exc).__name__}: {exc}") from exc
    elapsed_ms = int((time.monotonic() - began) * 1000)
    audit_id = _write_audit(
        AUDIT_ACTION,
        {
            "op_id": OP_ID,
            "plan_hash": view["plan_hash"],
            "sites_changed": plan["counts"]["sites_changed"],
            "unstable": plan["counts"]["unstable"],
            "rounds": list(plan["round_ids"]),
            "backup_path": backup_path,
            "reloaded": True,
            "book_version_before": book_version_before,
            "book_version_after": book_version_after,
            "outcome": "applied",
            "duration_ms": elapsed_ms,
            "from_ip": from_ip,
        },
        user_id,
        AUDIT_RESOURCE,
    )
    return {
        "op_id": OP_ID,
        "plan_hash": view["plan_hash"],
        "applied": True,
        "already_clean": False,
        "applied_rows": int(plan["counts"]["sites_changed"]),
        "backup_path": backup_path,
        "audit_id": audit_id,
        "reloaded": True,
        "book_version_before": book_version_before,
        "book_version_after": book_version_after,
        "before": dict(record.counts),
        "after": dict(plan["counts"]),
        "duration_ms": elapsed_ms,
    }


def apply_op(
    plan_token: str, *, config_yaml_path: str | None = None, user_id: int | None = None, from_ip: str = ""
) -> dict[str, Any]:
    """文件型 op 的 apply：复用框架令牌/单飞锁/任务历史，文件备份与回滚在 op 内。"""
    maintenance_ops.get_op(OP_ID)
    path = _resolve_yaml_path(config_yaml_path)
    # 复用框架的令牌/单飞原语（`maintenance_ops` 未改一行）：令牌由框架 dry_run 签发时
    # 必然带 op_id/plan_hash/counts，这里按同一真相源校验与消费，避免第二套令牌语义。
    record = maintenance_ops._peek_token(plan_token, OP_ID)  # noqa: SLF001
    lock = maintenance_ops._acquire_op_lock(OP_ID)  # noqa: SLF001
    began = time.monotonic()
    try:
        record = maintenance_ops._pop_token(record)  # noqa: SLF001
        try:
            with observe_task_run(maintenance_ops.TASK_APPLY, trigger="manual", single_flight=False):
                result = _execute_apply(record, path, user_id, from_ip)
        except Exception as exc:  # noqa: BLE001 - 失败也写 op 域审计后转受控错误
            _write_audit(
                AUDIT_ACTION_FAILED,
                {
                    "op_id": OP_ID,
                    "plan_hash": getattr(record, "plan_hash", ""),
                    "outcome": "error",
                    "error_code": getattr(exc, "code", type(exc).__name__),
                    "rounds": record.counts.get("rounds") if isinstance(record.counts, dict) else [],
                    "duration_ms": int((time.monotonic() - began) * 1000),
                    "from_ip": from_ip,
                },
                user_id,
                AUDIT_RESOURCE,
            )
            raise _map_error(exc) from exc
        return result
    finally:
        lock.release()


# ── 注册（lifespan 调用；幂等）──────────────────────────────
def _framework_plan_unsupported(**_kwargs: Any) -> dict[str, Any]:
    """框架通用 dry-run 入口不收 `rounds`：显式拒绝（避免用旧/空输入生成计划）。"""
    raise MaintenanceError("rounds_required", 422, f'{OP_ID} requires POST body {{"rounds": [id1, id2]}}')


def _framework_apply_unsupported(**_kwargs: Any) -> dict[str, Any]:
    """框架 apply 只支持写库 op；文件型 apply 由 `apply_op()` 承担（显式失败，不静默）。"""
    raise MaintenanceError("apply_not_supported", 422, f"{OP_ID} is a file op; use the file-op apply path")


def ensure_registered() -> MaintenanceOp:
    """注册 `capability_book_apply`（幂等）；失败由 lifespan 记 error 后继续启动。"""
    for existing in maintenance_ops.list_ops():
        if existing.op_id == OP_ID:
            return existing
    candidate = MaintenanceOp(
        op_id=OP_ID,
        risk_level=maintenance_ops.RISK_MEDIUM,
        mutates_db=False,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=TIMEOUT_SECONDS,
        categories=("measurement_a", "measurement_b", "measurement_aggregate"),
        plan_fn=_framework_plan_unsupported,
        render_fn=render_plan,
        apply_fn=_framework_apply_unsupported,
    )
    try:
        maintenance_ops.register_op(candidate)
    except MaintenanceError as exc:
        if exc.code != "duplicate_op":
            raise
    return maintenance_ops.get_op(OP_ID)


__all__ = [
    "AUDIT_ACTION",
    "AUDIT_ACTION_FAILED",
    "AUDIT_RESOURCE",
    "DEFAULT_IMAGE_CAPABILITIES_PATH",
    "MAX_DIFF_ITEMS",
    "OP_ID",
    "STATUS_FIELDS",
    "TIMEOUT_SECONDS",
    "apply_op",
    "build_plan",
    "canonical_plan_hash",
    "dry_run_op",
    "ensure_registered",
    "next_book_version",
    "parse_book_version",
    "read_book_version",
    "render_plan",
]
