# 模块：项目/任务/逐条状态存储脚本
"""`pipeline_items` 子表：一次管道运行（run_id）内**每条标准**的状态与阶段历史。

设计取舍（2026-11-30 颗粒度审计 D-01~D-06）：

- **复用 pipeline_runs 体系**：不新建第二套运行表；`pipeline_items.run_id` 逻辑外键指向
  `pipeline_runs.run_id`（SQLite 历史表未开 FOREIGN KEY 约束，与既有表一致不加，避免迁移期
  外键校验失败）。删 run 时由调用方按 run_id 清 items（`delete_run_items`）。
- **一标准一行**：唯一键 `(run_id, standard_number)`，状态推进用 UPSERT 覆盖；阶段历史
  `stage_history` 存 JSON 数组（每阶段 `stage/status/at/duration_ms`，最多保留 24 条），
  既满足"每阶段时间"又不会让行随阶段数膨胀。
- **写入绝不阻断主链路**：所有写方法失败只记 warning（与 `PipelineRunStore` 同款语义），
  状态可观测性不能反过来搞挂下载/归档。
"""

from __future__ import annotations

import json
import logging
from typing import Any, Iterable

from ..core.time_utils import iso_now
from .item_status import (
    ALL_ITEM_STATUSES,
    FAILURE_STATUSES,
    STATUS_PENDING,
    SUCCESS_STATUSES,
    batch_status,
    item_stage,
    normalize_status,
)

logger = logging.getLogger(__name__)

TABLE = "pipeline_items"
# 阶段历史最多保留条数：一条标准正常 5 阶段，留 24 条足够覆盖重试/续跑，避免无限膨胀
_MAX_HISTORY = 24

_CREATE_SQL = f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        standard_number TEXT NOT NULL,
        standard_name TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'pending',
        stage TEXT NOT NULL DEFAULT '',
        reason_code TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        duration_ms INTEGER NOT NULL DEFAULT 0,
        stage_history TEXT NOT NULL DEFAULT '[]',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        UNIQUE (run_id, standard_number)
    )
"""

_INDEXES = (
    f"CREATE INDEX IF NOT EXISTS idx_pipeline_items_run_status ON {TABLE} (run_id, status)",
    f"CREATE INDEX IF NOT EXISTS idx_pipeline_items_run_updated ON {TABLE} (run_id, updated_at)",
)

# 允许"空 name 不覆盖已有值"的 UPSERT（后续阶段通常拿得到更全的名称）；
# duration_ms 为 0 时保留旧值（未测量的阶段不得把已测耗时抹掉）
_UPSERT_SQL = f"""
    INSERT INTO {TABLE} (
        run_id, standard_number, standard_name, status, stage, reason_code, reason,
        duration_ms, stage_history, created_at, updated_at
    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT(run_id, standard_number) DO UPDATE SET
        standard_name = CASE WHEN excluded.standard_name <> '' THEN excluded.standard_name
                             ELSE {TABLE}.standard_name END,
        status = excluded.status,
        stage = excluded.stage,
        reason_code = excluded.reason_code,
        reason = excluded.reason,
        duration_ms = CASE WHEN excluded.duration_ms > 0 THEN excluded.duration_ms
                           ELSE {TABLE}.duration_ms END,
        stage_history = excluded.stage_history,
        updated_at = excluded.updated_at
"""


class PipelineItemStore:
    """逐条状态存储：UPSERT 推进 + 分页查询 + 批级汇总。"""

    def __init__(self, db: Any) -> None:
        self._db = db
        self._ensure_table()

    def _ensure_table(self) -> None:
        """幂等建表（实际创建依赖迁移 v79，此处仅做防御，便于单测最小库直接使用）。"""
        # 防御建表失败只记日志：最小测试库/只读库启动时不应因可观测性子系统崩掉
        try:
            self._db.execute(_CREATE_SQL)
            for statement in _INDEXES:
                self._db.execute(statement)
        except Exception as exc:  # pragma: no cover - 防御路径
            logger.warning("pipeline_items 建表失败: %s", exc)  # i18n-allow: 内部运维日志

    @staticmethod
    def _history_of(row: dict[str, Any] | None) -> list[dict[str, Any]]:
        """解析已有 stage_history；损坏/空值按空列表处理。"""
        if not row:
            return []
        try:
            data = json.loads(row.get("stage_history") or "[]")
        except (TypeError, ValueError):
            # 损坏历史不代表失败：按空历史处理，并按 warning 留痕（G-050 要求失败可见）
            logger.warning("pipeline item stage_history parse failed, fallback to empty history")
            return []
        return data if isinstance(data, list) else []

    def mark(
        self,
        run_id: str,
        standard_number: str,
        status: str,
        *,
        standard_name: str = "",
        reason_code: str = "",
        reason: str = "",
        duration_ms: int = 0,
        at: str | None = None,
    ) -> None:
        """推进单条标准状态（UPSERT）；失败只记日志，不向上抛。

        阶段历史追加一条 `{stage, status, at, duration_ms}`；成功态自动清空旧失败原因，
        避免"重试成功后仍显示失败原因"。
        """
        if not run_id or not standard_number:
            return
        try:
            now = at or iso_now()
            normalized = normalize_status(status)
            row = self._db.fetchone(
                f"SELECT stage_history FROM {TABLE} WHERE run_id=? AND standard_number=?",
                (run_id, standard_number),
            )
            history = self._history_of(dict(row) if row else None)
            history.append(
                {
                    "stage": item_stage(normalized),
                    "status": normalized,
                    "at": now,
                    "duration_ms": int(duration_ms or 0),
                }
            )
            # 调用方不传原因 = 进入成功/中间态，清空旧原因，避免"重试成功后仍显示上次失败"
            if not reason_code and not reason:
                reason_code = ""
                reason = ""
            self._db.execute(
                _UPSERT_SQL,
                (
                    run_id,
                    standard_number,
                    standard_name or "",
                    normalized,
                    item_stage(normalized),
                    reason_code or "",
                    (reason or "")[:500],
                    int(duration_ms or 0),
                    json.dumps(history[-_MAX_HISTORY:], ensure_ascii=False),
                    now,
                    now,
                ),
            )
        except Exception as exc:
            logger.warning(
                "pipeline item 状态写入失败 (run_id=%s, number=%s): %s",  # i18n-allow: 内部运维日志
                run_id,
                standard_number,
                exc,
            )

    def mark_many(self, run_id: str, entries: Iterable[dict[str, Any]]) -> int:
        """批量推进：每个 entry 字段同 `mark()`；返回成功写入条数。"""
        # 逐条 UPSERT 而非 executemany：需要读旧 stage_history 合并，且单条失败不拖垮整批
        written = 0
        for entry in entries:
            number = str(entry.get("standard_number") or entry.get("number") or "").strip()
            if not number:
                continue
            self.mark(
                run_id,
                number,
                str(entry.get("status") or STATUS_PENDING),
                standard_name=str(entry.get("standard_name") or entry.get("name") or ""),
                reason_code=str(entry.get("reason_code") or ""),
                reason=str(entry.get("reason") or ""),
                duration_ms=int(entry.get("duration_ms") or 0),
            )
            written += 1
        return written

    def list_items(
        self,
        run_id: str,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """分页查询逐条状态；`by_status`/`total` 始终是**整次运行**口径（不受 status 过滤影响）。

        返回分页契约：`{total, limit, offset, by_status, items}`。`total` 是过滤后的行数
        （分页用），整次运行总数见 `by_status` 各值之和（另给 `run_total` 便于前端展示）。
        """
        # 分页参数先夹逼：limit 上限 500（防一次拉爆内存），offset 不允许负数
        safe_limit = max(1, min(int(limit if limit is not None else 50), 500))
        safe_offset = max(0, int(offset or 0))
        by_status = self.by_status(run_id)
        where = "run_id=?"
        params: list[Any] = [run_id]
        if status:
            where += " AND status=?"
            params.append(status)
        try:
            row = self._db.fetchone(f"SELECT COUNT(*) AS cnt FROM {TABLE} WHERE {where}", tuple(params))
            total = int((row or {}).get("cnt") or 0)
            rows = self._db.fetchall(
                f"SELECT run_id, standard_number, standard_name, status, stage, reason_code, reason, "
                f"duration_ms, stage_history, created_at, updated_at FROM {TABLE} WHERE {where} "
                f"ORDER BY updated_at DESC, id DESC LIMIT ? OFFSET ?",
                (*params, safe_limit, safe_offset),
            )
        except Exception as exc:
            # 读路径同样降级：明细页打不开不应拖垮管道接口（与写路径同款语义）
            logger.warning("pipeline item 明细读取失败 (run_id=%s): %s", run_id, exc)  # i18n-allow
            total, rows = 0, []
        return {
            "total": total,
            "run_total": sum(by_status.values()),
            "limit": safe_limit,
            "offset": safe_offset,
            "by_status": by_status,
            "items": [self._row_to_item(r) for r in rows],
        }

    def by_status(self, run_id: str) -> dict[str, int]:
        """整次运行的状态分布：`{status: count}`（固定含全部枚举键，无则 0）。"""
        counts = {status: 0 for status in ALL_ITEM_STATUSES}
        try:
            rows = self._db.fetchall(
                f"SELECT status, COUNT(*) AS cnt FROM {TABLE} WHERE run_id=? GROUP BY status",
                (run_id,),
            )
        # 按状态统计查询失败时告警并返回全 0 的固定键结构，接口不会因统计读失败而报错。
        # 但 summary() 的总数、成功/失败计数和 batch_status 都从它派生，会显示成空分布、像没有条目一样，需凭 warning
        # 里的 run_id 回查。
        except Exception as exc:
            logger.warning("pipeline item 状态分布读取失败 (run_id=%s): %s", run_id, exc)  # i18n-allow
            return counts
        for row in rows:
            status = str(row.get("status") or "")
            if status in counts:
                counts[status] = int(row.get("cnt") or 0)
        return counts

    def summary(self, run_id: str) -> dict[str, Any]:
        """批级汇总：总数/成功/失败/跳过/未命中/待处理 + 派生 `batch_status`。"""
        counts = self.by_status(run_id)
        succeeded = sum(counts.get(status, 0) for status in SUCCESS_STATUSES)
        failed = sum(counts.get(status, 0) for status in FAILURE_STATUSES)
        return {
            "total": sum(counts.values()),
            "succeeded": succeeded,
            "failed": failed,
            "skipped": counts.get("skipped", 0),
            "not_found": counts.get("not_found", 0),
            "pending": counts.get("pending", 0),
            "by_status": counts,
            "batch_status": batch_status(counts),
        }

    def delete_run_items(self, run_id: str) -> int:
        """删除一次运行的逐条记录（仅供历史清理/测试用，无自动清理策略）。"""
        try:
            cur = self._db.execute(f"DELETE FROM {TABLE} WHERE run_id=?", (run_id,))
            return int(getattr(cur, "rowcount", 0) or 0)
        except Exception as exc:
            logger.warning("pipeline item 清理失败 (run_id=%s): %s", run_id, exc)  # i18n-allow
            return 0

    @staticmethod
    def _row_to_item(row: Any) -> dict[str, Any]:
        """DB 行 → API 条目（stage_history 解析为数组，容错损坏值）。"""
        data = dict(row)
        try:
            history = json.loads(data.get("stage_history") or "[]")
        except (TypeError, ValueError):
            history = []
        data["stage_history"] = history if isinstance(history, list) else []
        for key in ("duration_ms",):
            data[key] = int(data.get(key) or 0)
        return data
