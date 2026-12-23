"""P5 只读适配：历史摘要、年度 due+scope 建议、健康状态；不写状态/不泄密。"""

# 约定：只读查询不改 review/snapshot/finding；不触发 LLM/调度/网络。
# 约定：输出只含安全摘要/公开配置/布尔，绝不包含制度原文、密钥、base_url 或内部路径。
# 约定：年度无历史 scope 时 has_scope=false，由入口要求用户填写，不用空 scope 冒充年审。

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pilotstd.core.db._constants import CURRENT_SCHEMA_VERSION

from . import events
from . import repository as repo


def list_reviews(db: Any, *, limit: int = 50) -> list[dict[str, Any]]:
    """历史列表：安全摘要 + finding 计数；无原文/密钥/路径。"""
    return [dict(row) for row in repo.list_review_summaries(db, limit=limit)]


def annual_due_entries(db: Any, *, now: str) -> list[dict[str, Any]]:
    """年度清单：既有 due + 最近 review scope 建议；无历史时 has_scope=false。"""
    entries = events.annual_review_due(db, now=now)
    result: list[dict[str, Any]] = []
    for entry in entries:
        latest = repo.latest_review_for_policy(db, int(entry["policy_document_id"]))
        scope: dict[str, Any] = {}
        # 无历史 review 时保持空 scope 并标 has_scope=false；不能拿空 scope 假装年度复核。
        if latest is not None:
            try:
                loaded = json.loads(str(latest["scope_json"] or "{}"))
                scope = loaded if isinstance(loaded, dict) else {}
            # 历史 scope 损坏时按空处理并要求用户重填，避免沿用坏范围。
            except (TypeError, ValueError):
                scope = {}
        has_scope = bool(any(scope.get(k) for k in ("industry", "region", "enterprise_type", "product", "business")))
        result.append(
            {
                **entry,
                "suggested_scope": scope,
                "has_scope": has_scope,
                "latest_review_id": int(latest["id"]) if latest is not None else None,
            }
        )
    return result


def build_status(llm: Any, llm_config: Any, storage_root: Any) -> dict[str, Any]:
    """健康就绪：只暴露公开配置/布尔；不创建目录、不写库、不回显敏感值。"""
    cfg = getattr(llm, "_cfg", None)
    source: Any = cfg if hasattr(cfg, "get") else llm_config
    # 非 mapping 配置按空处理，避免健康检查本身抛错或暴露内部对象。
    if not hasattr(source, "get"):
        source = {}
    root = Path(storage_root)
    # 只检查存储根可写，不在健康检查里创建目录/写入测试文件。
    storage_ready = root.exists() and os.access(root, os.W_OK)
    return {
        "api_ready": True,
        "schema_version": CURRENT_SCHEMA_VERSION,
        "llm_enabled": bool(source.get("llm.enabled", False)),
        "llm_provider": str(source.get("llm.provider", "") or ""),
        "llm_model": str(source.get("llm.model", "") or ""),
        "storage_ready": bool(storage_ready),
        "obligations_enabled": False,
        "scheduler_registered": False,
        "gold_set_status": "missing",
        "quality": "unverified",
    }
