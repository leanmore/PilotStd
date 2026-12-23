"""LLM 响应缓存：只存通过硬校验的 payload；cache_key 覆盖 prompt/basis/输入/模型配置。"""

# 约定：
# 一、cache_key 是 SHA-256 规范 JSON，不存原文；绝不含 api_key；换 base_url 时键会变。
# 二、缓存只存已通过结构化硬校验的模型输出 payload_json；不存 prompt 原文/变量/密钥。
# 三、命中后仍由 Service 复验；损坏/不兼容缓存按未命中驱逐，不能当合法输出。
# 四、cache_hit 不消耗双预算；Ttl 不在本批（键含版本/哈希/模型配置，变更即自然失效）。

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from typing import Any

from .models import LlmRequest

CACHE_KEY_SCHEMA = "llm_cache_key_v1"
logger = logging.getLogger(__name__)


def canonical_json(value: Any) -> str:
    """规范 JSON：排序键、紧凑分隔、保留中文，用于稳定哈希。"""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def input_material_hash(req: LlmRequest) -> str:
    """输入内容哈希：条款 ID + 全部 variables（含制度/依据文本），防止同 basis 不同条款碰撞。"""
    material = {
        "policy_clause_id": str(req.policy_clause_id or ""),
        "variables": {str(key): str(req.variables[key]) for key in sorted(req.variables)},
    }
    return hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()


def normalized_model_config(config: Mapping[str, Any]) -> dict[str, Any]:
    """模型配置指纹字段；只取影响输出的公开维度，显式丢弃 api_key/未知键。"""
    return {
        "provider": str(config.get("provider") or ""),
        "base_url": str(config.get("base_url") or ""),
        "model": str(config.get("model") or ""),
        "temperature": float(config.get("temperature", 0.0) or 0.0),
        "max_tokens": int(config.get("max_tokens", 4096) or 4096),
    }


def build_cache_key(req: LlmRequest, *, prompt_hash: str, model_config: Mapping[str, Any]) -> str:
    """构造缓存键：prompt 版本/哈希、schema、basis hash、输入 hash、模型配置缺一不可。"""
    material = {
        "schema": CACHE_KEY_SCHEMA,
        "prompt_key": req.prompt_key,
        "prompt_version": req.prompt_version,
        "prompt_hash": prompt_hash,
        "response_schema": req.response_schema,
        "basis_snapshot_hash": req.basis_snapshot_hash,
        "input_hash": input_material_hash(req),
        "model_config": normalized_model_config(model_config),
    }
    return hashlib.sha256(canonical_json(material).encode("utf-8")).hexdigest()


def get_cached_payload(db: Any, cache_key: str) -> dict[str, Any] | None:
    """读缓存 payload；不存在/损坏/非对象返回 None，由 Service 当未命中并最终复验。"""
    row = db.fetchone("SELECT payload_json FROM llm_cache WHERE cache_key=?", (cache_key,))
    # 缓存缺失是正常未命中，不报错也不伪造 payload。
    if row is None:
        return None
    try:
        payload = json.loads(str(row["payload_json"]))
    # 损坏的 payload_json 不可信，按未命中处理（Service 可驱逐）。
    except (TypeError, ValueError) as exc:
        logger.warning("llm_cache payload invalid, treat as miss: %s", type(exc).__name__)
        return None
    # 缓存顶层必须是对象；数组/标量不能进入结构化校验。
    if not isinstance(payload, dict):
        return None
    return payload


def put_cached_payload(
    db: Any,
    cache_key: str,
    payload: Mapping[str, Any],
    *,
    prompt_key: str,
    prompt_version: str,
    basis_snapshot_hash: str,
    provider: str,
    model: str,
    now: str,
) -> None:
    """写入已硬校验的 payload；同 key 覆盖为最新合法结果。"""
    db.execute(
        "INSERT INTO llm_cache (cache_key, prompt_key, prompt_version, basis_snapshot_hash, "
        "provider, model, payload_json, created_at, last_used_at, hit_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0) "
        "ON CONFLICT(cache_key) DO UPDATE SET payload_json=excluded.payload_json, "
        "last_used_at=excluded.last_used_at, provider=excluded.provider, model=excluded.model",
        (
            cache_key,
            prompt_key,
            prompt_version,
            basis_snapshot_hash,
            provider,
            model,
            canonical_json(dict(payload)),
            now,
            now,
        ),
    )


def touch_cache_hit(db: Any, cache_key: str, *, now: str) -> None:
    """命中计数/last_used_at 更新；只改缓存元数据，不写日志原文。"""
    db.execute(
        "UPDATE llm_cache SET last_used_at=?, hit_count=hit_count+1 WHERE cache_key=?",
        (now, cache_key),
    )


def evict_cache(db: Any, cache_key: str) -> None:
    """删除损坏/不兼容缓存项；不影响 LLM 日志与业务状态。"""
    db.execute("DELETE FROM llm_cache WHERE cache_key=?", (cache_key,))
