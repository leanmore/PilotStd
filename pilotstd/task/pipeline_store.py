# 模块：项目//流水线_脚本
# 流水线_表封装
"""`pipeline_runs` 存储：run 级终态 + 每阶段耗时/计数（颗粒度审计批次4 T-02）。

v81 起新增四列（由迁移 `_migrate_v81_task_chain_metrics` 补齐）：

- `stage_metrics`：`{step: {status, started_at, finished_at, duration_ms, counts, error}}` JSON；
- `outcome`：run 终态（`success/partial/failed/stopped/interrupted`，历史行为空串=unknown）；
- `finished_at`：run 结束时间；
- `trigger`：`web/auto/manual`。

`update_step` 保持既有调用签名不变：进入阶段（status=running）自动记开始时间，
完成/失败时自动算耗时并把 `step_results` 里的数字摘成阶段计数——四个 Web 端点无需
改动即获得链路指标；自动管道由 `pilotstd/task/pipeline_metrics.py` 显式创建/结束 run。
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from pilotstd.core.db import Database

from .pipeline_items import PipelineItemStore

logger = logging.getLogger(__name__)

# 阶段计数最多保留的键数（防止把超大 step_results 摘成失控 JSON）
_MAX_STAGE_COUNTS = 16
# 阶段错误摘要截断（与执行历史口径分离：这里只给链路视图定位阶段，不给排障全文）
_MAX_STAGE_ERROR_LEN = 500
# 老库兜底补列（CREATE TABLE IF NOT EXISTS 不会改已存在的表）
_NEW_COLUMNS = (
    ("stage_metrics", "TEXT NOT NULL DEFAULT '{}'"),
    ("outcome", "TEXT NOT NULL DEFAULT ''"),
    ("finished_at", "TEXT"),
    ("trigger", "TEXT NOT NULL DEFAULT ''"),
)
# run 终态 → 旧 `status` 列的展示值（旧消费方仍按 step 状态理解，保留兼容）
_OUTCOME_TO_STATUS = {
    "success": "completed",
    "partial": "completed",
    "failed": "failed",
    "stopped": "stopped",
    "interrupted": "interrupted",
}


class PipelineRunStore:
    """管道运行追踪存储。

    `items` 是同一次运行的逐条状态子存储（`pipeline_items` 表，D-01~D-06）：
    阶段推进/失败分类写 `items`，本类只保留运行级汇总与步骤状态。
    """

    def __init__(self, db: Database) -> None:
        self._db = db
        self._ensure_table()
        self.items = PipelineItemStore(db)
        # D-2：阶段切换即时回调（由 `app` 注入进度汇报器；None 表示未接线）
        self.on_step_changed: Callable[[str, str], None] | None = None

    def _ensure_table(self) -> None:
        """幂等建表 + 老库补列（实际创建依赖迁移 v26；此处仅做防御）。"""
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS pipeline_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id TEXT NOT NULL UNIQUE,
                current_step TEXT NOT NULL DEFAULT 'scan',
                status TEXT NOT NULL DEFAULT 'running',
                progress INTEGER DEFAULT 0,
                step_results TEXT DEFAULT '{}',
                error_message TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                stage_metrics TEXT NOT NULL DEFAULT '{}',
                outcome TEXT NOT NULL DEFAULT '',
                finished_at TEXT,
                trigger TEXT NOT NULL DEFAULT ''
            )
        """)
        existing = {row["name"] for row in self._db.fetchall("PRAGMA table_info(pipeline_runs)")}
        for name, ddl in _NEW_COLUMNS:
            if name not in existing:
                self._db.execute(f"ALTER TABLE pipeline_runs ADD COLUMN {name} {ddl}")

    def _now(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    def _now_iso(self) -> str:
        """阶段指标时间戳：带时区 + 微秒，保证快速阶段也能算出非负耗时。"""
        return datetime.now(timezone.utc).isoformat()

    def create(self, run_id: str | None = None, trigger: str = "web") -> str:
        """创建一条新的管道运行记录，返回 run_id。"""
        run_id = run_id or str(uuid.uuid4())
        now = self._now()
        trigger_norm = (trigger or "web").strip().lower()[:16] or "web"
        self._db.execute(
            "INSERT INTO pipeline_runs (run_id, current_step, status, progress, "
            "step_results, error_message, created_at, updated_at, stage_metrics, outcome, trigger) "
            "VALUES (?, 'scan', 'running', 0, '{}', '', ?, ?, '{}', '', ?)",
            (run_id, now, now, trigger_norm),
        )
        return run_id

    def update_step(
        self,
        run_id: str,
        step: str,
        status: str = "completed",
        progress: int = 0,
        step_results: dict | None = None,
        error: str = "",
    ) -> None:
        """更新当前步骤、进度和结果，并记录该阶段耗时/计数。"""
        now = self._now()
        existing = self.get(run_id)
        previous_step = existing.get("current_step") if existing else None
        merged = json.loads(existing["step_results"]) if existing and existing.get("step_results") else {}
        metrics = self._load_metrics(existing)
        if step_results:
            merged[step] = step_results
        self._apply_stage(metrics, step, status, step_results, error)
        outcome = self._derive_outcome(step, status, metrics)
        finished_at = self._now_iso() if outcome else (existing.get("finished_at") if existing else None)
        self._db.execute(
            "UPDATE pipeline_runs SET current_step=?, status=?, progress=?, "
            "step_results=?, error_message=?, updated_at=?, stage_metrics=?, outcome=?, finished_at=? "
            "WHERE run_id=?",
            (
                step,
                status,
                progress,
                json.dumps(merged, ensure_ascii=False),
                error,
                now,
                json.dumps(metrics, ensure_ascii=False),
                outcome,
                finished_at,
                run_id,
            ),
        )
        # 阶段真正变化才回调（首次创建时 `previous` 为空也会触发一次，便于“开始即报”）
        if previous_step != step and self.on_step_changed is not None:
            try:
                self.on_step_changed(run_id, step)
            except Exception as exc:
                # 汇报失败不得影响管道主流程
                logger.warning("pipeline step progress callback failed: %s", exc, exc_info=True)

    @staticmethod
    def _load_metrics(row: Optional[dict[str, Any]]) -> dict[str, Any]:
        """解析已有 `stage_metrics` JSON；损坏/缺失按空对象处理（不阻断写入）。

        历史行（迁移前）该列为空串或 `{}`，解析结果为空对象——读取端据此显示
        「历史批次不可统计」，绝不反推阶段耗时。
        """
        raw = (row or {}).get("stage_metrics") or "{}"
        try:
            parsed: Any = json.loads(raw)
        except (json.JSONDecodeError, TypeError) as exc:
            logger.warning("pipeline stage_metrics 解析失败，按空对象处理: %r (%s)", raw, exc)  # i18n-allow: 内部日志
            parsed = None
        return parsed if isinstance(parsed, dict) else {}

    @staticmethod
    def _apply_stage(
        metrics: dict[str, Any],
        step: str,
        status: str,
        step_results: Optional[dict],
        error: str,
    ) -> None:
        """把一次 update_step 折算成阶段指标（开始时间/耗时/计数/错误摘要）。"""
        now_iso = datetime.now(timezone.utc).isoformat()
        stage = metrics.get(step)
        if not isinstance(stage, dict):
            stage = {}
        stage["status"] = status
        if status == "running":
            stage.setdefault("started_at", now_iso)
        else:
            stage.setdefault("started_at", now_iso)
            stage["finished_at"] = now_iso
            stage["duration_ms"] = _duration_between(stage.get("started_at"), now_iso)
        if error:
            stage["error"] = str(error)[:_MAX_STAGE_ERROR_LEN]
        counts = _numeric_counts(step_results)
        if counts:
            # 同一阶段的 running/completed 两次上报合并（例如 query 先给 count、后给 found），
            # 不覆盖前一次已有计数，避免"阶段计数只剩最后一次"。
            merged_counts = dict(stage.get("counts") or {})
            merged_counts.update(counts)
            stage["counts"] = merged_counts
        metrics[step] = stage

    @staticmethod
    def _derive_outcome(step: str, status: str, metrics: dict[str, Any]) -> str:
        """由阶段状态推导 run 终态；未到终态返回空串（unknown/running）。

        `status` 有两种来源：① 本分支自动管道逐阶段写 running/completed/failed；
        ② 主线 0.243 的 `_pipeline.safe_update_batch_status` 按逐条汇总写
        completed/partial/failed（批级 partial 由 `pipeline_items` 派生）。
        两种都要能落到 `outcome`，故 `partial` 直接透传，completed 再按归档计数细分。
        """
        if status == "failed":
            return "failed"
        if status == "partial":
            # 主线批级 partial（逐条汇总：有成功也有失败）——不能被吞成 unknown
            return "partial"
        if status in {"stopped", "interrupted"}:
            return status
        if status != "completed" or step != "archive":
            return ""
        stage_counts = (metrics.get("archive") or {}).get("counts") or {}
        failed = int(stage_counts.get("failed", 0) or 0) + int(stage_counts.get("failed_count", 0) or 0)
        succeeded = int(stage_counts.get("moved", 0) or 0) + int(stage_counts.get("succeeded", 0) or 0)
        if failed <= 0:
            return "success"
        return "partial" if succeeded > 0 else "failed"

    def finish_run(self, run_id: str, outcome: str = "success", error: str = "") -> bool:
        """显式结束 run：写终态、结束时间，并把旧 `status` 列映射到兼容展示值。"""
        outcome_norm = (outcome or "").strip().lower()
        if outcome_norm not in _OUTCOME_TO_STATUS:
            logger.warning(  # i18n-allow: 内部日志
                "pipeline finish_run 收到未知 outcome: %r（按 failed 处理）",
                outcome,
            )
            outcome_norm = "failed"
        now = self._now()
        finished_at = self._now_iso()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET outcome=?, status=?, finished_at=?, updated_at=?, error_message=? "
            "WHERE run_id=?",
            (
                outcome_norm,
                _OUTCOME_TO_STATUS[outcome_norm],
                finished_at,
                now,
                str(error or "")[:_MAX_STAGE_ERROR_LEN],
                run_id,
            ),
        )
        return int(cur.rowcount or 0) > 0

    def mark_interrupted(self) -> int:
        """启动时把上次进程遗留的 running/stopping 标记为 interrupted。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='interrupted', outcome='interrupted', error_message=?, updated_at=? "
            "WHERE status IN ('running','stopping')",
            ("服务重启，任务中断", now),  # i18n-allow: 内部运行状态
        )
        return int(cur.rowcount or 0)

    def resume(self, run_id: str) -> bool:
        """把 interrupted 管道恢复为 running；只允许阶段级续跑。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='running', outcome='', error_message='', updated_at=? "
            "WHERE run_id=? AND status='interrupted'",
            (now, run_id),
        )
        return int(cur.rowcount or 0) > 0

    def request_stop(self, run_id: str) -> bool:
        """请求停止：只把 running 改成 stopping，等当前阶段边界收尾。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='stopping', error_message=?, updated_at=? "
            "WHERE run_id=? AND status='running'",
            ("用户请求停止", now, run_id),  # i18n-allow: 内部运行状态
        )
        return int(cur.rowcount or 0) > 0

    def finish_stop(self, run_id: str) -> bool:
        """确认已停止：stopping/running → stopped；保留 step_results 供排查。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='stopped', outcome='stopped', error_message=?, updated_at=?, "
            "finished_at=COALESCE(finished_at, ?) WHERE run_id=? AND status IN ('running','stopping')",
            ("用户已停止", now, self._now_iso(), run_id),  # i18n-allow: 内部运行状态
        )
        return int(cur.rowcount or 0) > 0

    def is_stop_requested(self, run_id: str) -> bool:
        """阶段边界检查：stopping/stopped 都视为停止。"""
        row = self._db.fetchone("SELECT status FROM pipeline_runs WHERE run_id=?", (run_id,))
        return bool(row and row.get("status") in {"stopping", "stopped"})

    def get(self, run_id: str) -> dict[str, Any] | None:  # type: ignore[return-value]
        """按 run_id 查询记录。"""
        return self._db.fetchone("SELECT * FROM pipeline_runs WHERE run_id=?", (run_id,))

    def list_runs(self, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        """按创建时间倒序分页返回 run 列表（只读链路视图数据源）。"""
        limit = min(max(1, int(limit)), 100)
        offset = max(0, int(offset))
        total_row = self._db.fetchone("SELECT COUNT(*) AS cnt FROM pipeline_runs")
        rows = self._db.fetchall(
            "SELECT run_id, current_step, status, progress, error_message, created_at, updated_at,"
            " stage_metrics, outcome, finished_at, trigger"
            " FROM pipeline_runs ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (limit, offset),
        )
        return {
            "total": int(total_row["cnt"]) if total_row else 0,
            "limit": limit,
            "offset": offset,
            "items": [dict(r) for r in rows],
        }

    def list_running(self) -> list[dict[str, Any]]:
        """返回所有运行中的管道记录（供进度汇报扫描）。"""
        # 只取汇报需要的列，避免把 step_results 大 JSON 读进内存；按更新时间倒序便于调度器限流
        rows = self._db.fetchall(
            "SELECT run_id, current_step, status, progress, created_at, updated_at "
            "FROM pipeline_runs WHERE status='running' ORDER BY updated_at DESC"
        )
        return [dict(r) for r in rows]


def _duration_between(started_at: Any, finished_at: str) -> int:
    """两个 ISO 时间戳之间的毫秒差；解析失败返回 0（不让指标阻断管道）。"""
    try:
        start = datetime.fromisoformat(str(started_at))
        end = datetime.fromisoformat(finished_at)
    except (TypeError, ValueError) as exc:
        # 阶段指标时间戳理论上都由本模块写入；解析失败说明数据被外部改动，记 info 留痕
        logger.info("pipeline stage timestamp unparsable: %r / %r (%s)", started_at, finished_at, exc)
        return 0
    return max(0, int((end - start).total_seconds() * 1000))


def _numeric_counts(payload: Optional[dict], depth: int = 2) -> dict[str, int]:
    """从 step_results 摘出数字计数（扁平键 + 一层嵌套 dict 的数字键）。

    只保留前 `_MAX_STAGE_COUNTS` 个键；布尔值不算计数（避免把开关当数量）。
    """
    counts: dict[str, int] = {}
    if not isinstance(payload, dict):
        return counts
    for key, value in payload.items():
        if len(counts) >= _MAX_STAGE_COUNTS:
            break
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            counts[str(key)] = int(value)
        elif isinstance(value, dict) and depth > 1:
            for child_key, child_value in _numeric_counts(value, depth - 1).items():
                if len(counts) >= _MAX_STAGE_COUNTS:
                    break
                if isinstance(child_value, int) and not isinstance(child_value, bool):
                    counts.setdefault(str(child_key), child_value)
    return counts
