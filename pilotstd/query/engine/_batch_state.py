# 模块：项目/查询/引擎/批次状态审计
"""`batch_state` 持久化与读侧（从 `_batch_dispatcher` 拆出以守 G-010）。

**职责**：只负责一次批量查询的 `running → completed|failed` 审计行写入与按
`batch_id` 读取；不做分桶、调度或结果组装。拆出的直接原因：B1 补终态/原因码后
`_batch_dispatcher.py` 有效行超过 400 档，按 G-010 把「状态审计」独立成叶子模块。

**不是断点续跑**：本表只记录运行级状态与计数；服务重启由 `docker/app.py` 把遗留
`running/pending` 收敛为 `failed + reason_code=interrupted`，不会恢复任何查询。
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

from pilotstd.core.config.paths import get_db_path
from pilotstd.core.db import Database

logger = logging.getLogger(__name__)


def persist_batch_state(
    state: dict, n: int, completed: int, status: str = "completed", reason_code: str = ""
) -> None:
    """写入/覆盖一次批次状态行（`batch_id` 主键；失败只留痕，不阻断查询）。

    `state` 是分发器的内部状态字典（只用 `metrics` / `all_overflow` / `_rotator`）；
    `status` 取 `running/completed/failed`，`reason_code` 为稳定机器键（异常/重启中断）。
    """
    metrics = state.get("metrics")
    batch_id = metrics.batch_id if metrics else f"batch-legacy-{int(time.time())}"
    try:
        db = Database(get_db_path())
        # 溢出池只留前 200 条：这是审计快照，不是续跑数据，避免大 JSON 撑爆行
        overflow_json = json.dumps(
            [(idx, list(item)) for idx, item in state.get("all_overflow", [])[:200]],
            ensure_ascii=False,
        )
        # 配额快照用于复盘“当时各站点还剩多少额度”，取不到就写空对象
        snapshot_json = json.dumps(
            metrics.take_adapter_snapshot(state.get("_rotator"))
            if metrics and state.get("_rotator") else {},
            ensure_ascii=False,
        )
        # batch_id 是主键：同一批次 running 行会被 completed/failed 覆盖，不膨胀
        db.execute(
            """INSERT OR REPLACE INTO batch_state
               (batch_id, status, total_items, completed_items, failed_items,
                overflow_pool, adapter_quota_snapshot, reason_code, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
            (
                batch_id,
                status,
                n,
                completed,
                n - completed,
                overflow_json,
                snapshot_json,
                reason_code or "",
            ),
        )
        logger.info(
            "batch_state 已持久化: %s (status=%s completed=%d/%d)",  # i18n-allow: 内部运维日志
            batch_id,
            status,
            completed,
            n,
        )
    except Exception:
        logger.exception("batch_state 持久化失败（非阻断）")  # i18n-allow: 内部运维日志


def get_batch_state(batch_id: str, db: Any = None) -> dict[str, Any] | None:
    """读取一次批次的终态审计行；查不到返回 None（调用方据此 404）。"""
    target = db or Database(get_db_path())
    row = target.fetchone(
        "SELECT batch_id, status, total_items, completed_items, failed_items,"
        " reason_code, created_at, updated_at FROM batch_state WHERE batch_id=?",
        (batch_id,),
    )
    return dict(row) if row else None
