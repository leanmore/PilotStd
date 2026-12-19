# 模块：项目/核心/脚本
"""审计日志写入/读取 — detail 用 json.dumps/loads 保证 SQLite TEXT 兼容。

用途与两端身份口径（架构矩阵 §二 AuditSinkPort / §六 V4）：

- **Web（Server Host）**：`user_id` 由请求上下文 ContextVar 提供（JWT/RBAC 在 API 层），
  审计行写 `user_id`；本模块不感知 HTTP，未设置 ContextVar 时 `user_id=NULL` 合法。
- **Win（Desktop Host）**：没有请求上下文与 Cookie，进程内直接调用；入口通过
  `configure_actor_provider()` 注入 Windows 账户信息（actor/actor_source/actor_privilege），
  写入时合并进 `detail`，`user_id` 保持 NULL。两端按 action 汇总，互不污染。
- **审计写失败不阻断业务**（与 Web 同口径）：warning 留痕，调用方继续。

用法::

    from pilotstd.core.audit import write_audit, read_audit

    write_audit(action="SETTINGS_WRITE", resource="PUT /api/settings",
                detail={"changed_keys": ["storage", "network"]})

    logs = read_audit(user_id=1, limit=50)
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from .config import paths as _config_paths
from .context import get_current_user_id
from .db import Database

logger = logging.getLogger(__name__)

# B4：审计写失败计数（Q3 可观测性）。审计是旁路，失败不阻断业务，
# 但必须能被健康检查/运维看到，而不是只留一条 warning 被淹没。
_audit_failure_count = 0


def get_audit_failure_count() -> int:
    """返回进程内审计写入失败累计次数（只增不减，供健康检查/诊断读取）。"""
    return _audit_failure_count


def get_db_path() -> str:
    """返回审计库路径（动态查路径端口：测试 patch `paths.get_db_path` 即时生效）。"""
    return _config_paths.get_db_path()

# `Actor provider` 契约：返回 detail 需要合并的键值（如 actor/actor_source/actor_privilege）。
# 返回 None 或空字典表示"本次无本地操作者信息"（Web 端不注入，语义不变）。
ActorProvider = Callable[[], dict[str, Any] | None]

_actor_provider: ActorProvider | None = None


def configure_actor_provider(provider: ActorProvider | None) -> None:
    """注入本地操作者来源（Desktop 入口调用）；传 None 取消注入。

    Web（docker）不调用本函数 → `write_audit` 行为与改造前逐字一致。
    """
    global _actor_provider
    _actor_provider = provider


def current_actor_detail() -> dict[str, Any]:
    """调用 provider 取本地操作者信息；provider 异常时返回空字典并留痕。

    审计是旁路能力，身份探测失败不能让业务调用失败，但必须可观测（warning）。
    """
    if _actor_provider is None:
        return {}
    try:
        detail = _actor_provider()
    # provider 只负责补充本地操作者归属；它抛错时返回空字典，审计正文照常写入，但这一条 detail 缺少操作者字段。
    # 代价是这条审计的操作者归属缺失，事后只能凭带堆栈的 warning 定位是哪次身份探测失败。
    except Exception:
        logger.warning("本地审计操作者解析失败", exc_info=True)  # i18n-allow: 内部诊断日志
        return {}
    return dict(detail or {})


def write_audit(
    action: str,
    resource: str = "",
    detail: dict[str, Any] | None = None,
    user_id: int | None = None,
    *,
    db: Database | None = None,
    strict: bool = False,
) -> int | None:
    """写入一条审计日志（旧签名兼容）。

    user_id 从 ContextVar 自动获取；传入则覆盖。
    未认证时为 None → SQLite NULL（无 FK 约束）。
    若注入了 actor provider，则把本地操作者字段合并进 detail（调用方已显式提供的键优先）。
    detail 用 json.dumps 序列化，跨数据库兼容。
    写入失败默认静默吞异常，不阻断业务（返回 None）。

    `db`：可选复用调用方连接（retention 组必须与删除同一事务上下文，且便于测试）；
    `strict=True`：写失败时 **重新抛出**，供「审计失败则整组跳过删除」的 retention 调用方
    在删除/移动前判定（默认 False 保持旁路语义不变）。返回 audit_logs.id（失败且非 strict
    时为 None）。
    """
    uid = user_id if user_id is not None else get_current_user_id()
    merged_detail: dict[str, Any] = dict(detail or {})
    for key, value in current_actor_detail().items():
        merged_detail.setdefault(key, value)
    # .保证嵌套结构在列中正确存取
    detail_json = json.dumps(merged_detail, ensure_ascii=False)

    created = db is None
    try:
        target = db if db is not None else Database(get_db_path())
        cursor = target.execute(
            "INSERT INTO audit_logs (user_id, action, resource, detail) VALUES (?, ?, ?, ?)",
            (uid, action, resource, detail_json),
        )
        audit_id = int(getattr(cursor, "lastrowid", 0) or 0)
        if created:
            target.close()
        return audit_id
    except Exception:
        global _audit_failure_count
        _audit_failure_count += 1
        logger.error(
            "审计写入失败: action=%s user=%s failures=%d",
            action,
            uid,
            _audit_failure_count,
            exc_info=True,
        )
        if strict:
            raise
        return None


def read_audit(
    user_id: int | None = None,
    action: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """读取审计日志，按时间倒序。

    可选按 user_id / action 过滤。detail 自动 json.loads 反序列化。
    """
    db = Database(get_db_path())
    sql = "SELECT id, user_id, action, resource, detail, timestamp FROM audit_logs WHERE 1=1"
    params: list[Any] = []

    if user_id is not None:
        sql += " AND user_id = ?"
        params.append(user_id)
    if action is not None:
        sql += " AND action = ?"
        params.append(action)

    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    rows = db.fetchall(sql, tuple(params))
    result = []
    for r in rows:
        item = dict(r)
        # .反序列化，失败时保留原字符串
        try:
            item["detail"] = json.loads(item["detail"])
        except (json.JSONDecodeError, TypeError) as e:
            # 保留原字符串，但非法 `detail` 本身说明写入侧有问题
            logger.debug("audit detail is not valid JSON (id=%s): %s", item.get("id"), e)
        result.append(item)

    db.close()
    return result
