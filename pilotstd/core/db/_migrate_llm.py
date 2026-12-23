# 模块：项目/核心/db—LLM 接口层台账/预算/缓存迁移（P3）
"""P3 LLM 接口层：调用日志、双预算台账、校验后响应缓存（只追加，不改 legal/标准表）。"""

from typing import Any

from ._constants import migration


@migration(99)
def _migrate_llm(db: Any) -> None:
    """新增 llm_call_log / llm_daily_budget / llm_cache；幂等且不动既有表语义。"""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_call_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            review_id INTEGER,
            review_item_id INTEGER,
            attempt INTEGER NOT NULL DEFAULT 1,
            provider TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            prompt_key TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            prompt_hash TEXT NOT NULL DEFAULT '',
            basis_snapshot_hash TEXT NOT NULL DEFAULT '',
            cache_key TEXT NOT NULL DEFAULT '',
            cached INTEGER NOT NULL DEFAULT 0,
            input_tokens INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            usage_source TEXT NOT NULL DEFAULT '',
            latency_ms INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL,
            error_code TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_llm_call_log_created_at ON llm_call_log(created_at)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_llm_call_log_review_item ON llm_call_log(review_id, review_item_id)")
    # 双预算台账：calls/tokens 同一行原子预占；scope 预留给后续按用途分池，当前只用 all。
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_daily_budget (
            day TEXT NOT NULL,
            scope TEXT NOT NULL DEFAULT 'all',
            calls_used INTEGER NOT NULL DEFAULT 0,
            tokens_used INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (day, scope)
        )
        """
    )
    # 只存通过结构化硬校验的模型输出；不存 prompt 原文、变量或密钥。
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS llm_cache (
            cache_key TEXT PRIMARY KEY,
            prompt_key TEXT NOT NULL DEFAULT '',
            prompt_version TEXT NOT NULL DEFAULT '',
            basis_snapshot_hash TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_used_at TEXT NOT NULL DEFAULT '',
            hit_count INTEGER NOT NULL DEFAULT 0
        )
        """
    )
