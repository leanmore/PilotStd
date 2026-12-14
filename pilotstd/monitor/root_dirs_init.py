# 模块：监控/库根归位—目标目录初始化（0.274.21，P2-17）
"""建目录 op：幂等创建根归位映射需要的目标目录（不改文件、不写业务行）。

目录清单来自用户 0.274.21 映射：标准图集 / 工程资料 / 工程资料/图纸 / 征求意见稿 /
吊车性能 / 参考资料。dry-run 只列缺失目录；apply 逐目录 mkdir 并写 `ROOT_DIRS_INIT` 审计。
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from pilotstd.core.audit import write_audit
from pilotstd.core.config import ConfigManager, get_library_root
from pilotstd.core.db import Database

logger = logging.getLogger("pilotstd.monitor.root_dirs_init")

OP_ID = "root_dirs_init"
AUDIT_ACTION = "ROOT_DIRS_INIT"
AUDIT_RESOURCE = f"POST /api/maintenance/ops/{OP_ID}/apply"
DEFAULT_TIMEOUT_SECONDS = 600
REQUIRED_DIRS = (
    "标准图集",  # i18n-allow: 业务目录名（数据值）
    "工程资料",  # i18n-allow: 业务目录名（数据值）
    "工程资料/图纸",  # i18n-allow: 业务目录名（数据值）
    "征求意见稿",  # i18n-allow: 业务目录名（数据值）
    "吊车性能",  # i18n-allow: 业务目录名（数据值）
    "参考资料",  # i18n-allow: 业务目录名（数据值）
)  # i18n-allow: 业务目录名（数据值）


def _library_root() -> Path:
    """库根：与归档/扫描同源，测试可 monkeypatch。"""
    return Path(get_library_root(ConfigManager()))


def build_plan(db_path: str, timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS) -> dict[str, Any]:
    """只读计划：列出库根下缺失的目标目录（不创建）。"""
    del db_path, timeout_seconds  # 目录初始化不读库；保留框架签名
    # 只列缺失目录，dry-run 不会创建任何目录
    base = _library_root()
    missing = [str(base / d) for d in REQUIRED_DIRS if not (base / d).is_dir()]
    return {"root": str(base), "missing": missing, "counts": {"planned_updates": len(missing)}}


def canonical_plan_hash(plan: dict[str, Any]) -> str:
    """计划哈希绑定库根与缺失目录列表；目录列表变化即 stale。"""
    payload = {"root": plan.get("root", ""), "missing": list(plan.get("missing", []))}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def public_plan_view(plan: dict[str, Any]) -> dict[str, Any]:
    """API 公开视图：缺失目录清单 + 计数。"""
    return {
        "op_id": OP_ID,
        "plan_hash": canonical_plan_hash(plan),
        "root": plan.get("root", ""),
        "counts": dict(plan.get("counts", {})),
        "missing": list(plan.get("missing", [])),
    }


def apply_plan(
    conn: Any,
    plan: dict[str, Any],
    *,
    user_id: int | None = None,
    resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """创建计划中的目录并写审计；已存在目录跳过（幂等）。"""
    # 以计划记录为准创建；目录创建重复执行不会覆盖已有内容
    root = Path(str(plan.get("root") or _library_root()))
    created: list[str] = []
    audit_id = 0
    for folder in plan.get("missing", []):
        target = Path(str(folder))
        target.mkdir(parents=True, exist_ok=True)
        created.append(str(target))
    if created:
        # 审计只记实际新建的目录，便于证明幂等与追责
        audit_id = int(write_audit(
            action=AUDIT_ACTION,
            resource=resource or AUDIT_RESOURCE,
            detail={"root": str(root), "created": created},
            user_id=user_id,
            db=conn,
            strict=True,
        ) or 0)
    return {"applied_rows": len(created), "audit_log_id": audit_id}


def apply_plan_from_db(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    *,
    user_id: int | None = None,
    audit_resource: str = AUDIT_RESOURCE,
) -> dict[str, Any]:
    """框架 apply 入口：用数据库连接写审计；目录创建本身不受 DB 事务约束。"""
    # 目录创建不可用数据库事务回滚；失败由框架/审计留痕，重跑幂等
    del timeout_seconds
    db = Database(db_path)
    try:
        return apply_plan(db, plan, user_id=user_id, resource=audit_resource)
    finally:
        db.close_all()


def build_op(op_cls: type, risk_level: str) -> Any:
    """构造维护 op 契约（低风险；不写业务行、仅建目录 + 审计）。"""
    # 不要求 apply 前备份数据库：本 op 不改业务行，仅建目录与审计
    return op_cls(
        op_id=OP_ID,
        risk_level=risk_level,
        mutates_db=True,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=DEFAULT_TIMEOUT_SECONDS,
        categories=("planned_updates",),
        plan_fn=build_plan,
        render_fn=public_plan_view,
        apply_fn=apply_plan_from_db,
    )


__all__ = [
    "OP_ID",
    "REQUIRED_DIRS",
    "apply_plan",
    "apply_plan_from_db",
    "build_op",
    "build_plan",
    "canonical_plan_hash",
    "public_plan_view",
]
