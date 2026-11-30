# 模块：项目//流水线_脚本
# 流水线_表封装

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from pilotstd.core.db import Database

from .pipeline_items import PipelineItemStore

logger = logging.getLogger(__name__)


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
        """幂等建表（实际创建依赖迁移 v26，此处仅做防御）。"""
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
                updated_at TEXT NOT NULL
            )
        """)

    def _now(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    def create(self, run_id: str | None = None) -> str:
        """创建一条新的管道运行记录，返回 run_id。"""
        run_id = run_id or str(uuid.uuid4())
        now = self._now()
        self._db.execute(
            "INSERT INTO pipeline_runs (run_id, current_step, status, progress, "
            "step_results, error_message, created_at, updated_at) "
            "VALUES (?, 'scan', 'running', 0, '{}', '', ?, ?)",
            (run_id, now, now),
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
        """更新当前步骤、进度和结果。"""
        now = self._now()
        existing = self.get(run_id)
        previous_step = existing.get("current_step") if existing else None
        merged = json.loads(existing["step_results"]) if existing and existing.get("step_results") else {}
        if step_results:
            merged[step] = step_results
        self._db.execute(
            "UPDATE pipeline_runs SET current_step=?, status=?, progress=?, "
            "step_results=?, error_message=?, updated_at=? WHERE run_id=?",
            (step, status, progress, json.dumps(merged, ensure_ascii=False), error, now, run_id),
        )
        # 阶段真正变化才回调（首次创建时 `previous` 为空也会触发一次，便于“开始即报”）
        if previous_step != step and self.on_step_changed is not None:
            try:
                self.on_step_changed(run_id, step)
            except Exception as exc:
                # 汇报失败不得影响管道主流程
                logger.warning("pipeline step progress callback failed: %s", exc, exc_info=True)

    def mark_interrupted(self) -> int:
        """启动时把上次进程遗留的 running/stopping 标记为 interrupted。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='interrupted', error_message=?, updated_at=? "
            "WHERE status IN ('running','stopping')",
            ("服务重启，任务中断", now),  # i18n-allow: 内部运行状态
        )
        return int(cur.rowcount or 0)

    def resume(self, run_id: str) -> bool:
        """把 interrupted 管道恢复为 running；只允许阶段级续跑。"""
        now = self._now()
        cur = self._db.execute(
            "UPDATE pipeline_runs SET status='running', error_message='', updated_at=? "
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
            "UPDATE pipeline_runs SET status='stopped', error_message=?, updated_at=? "
            "WHERE run_id=? AND status IN ('running','stopping')",
            ("用户已停止", now, run_id),  # i18n-allow: 内部运行状态
        )
        return int(cur.rowcount or 0) > 0

    def is_stop_requested(self, run_id: str) -> bool:
        """阶段边界检查：stopping/stopped 都视为停止。"""
        row = self._db.fetchone("SELECT status FROM pipeline_runs WHERE run_id=?", (run_id,))
        return bool(row and row.get("status") in {"stopping", "stopped"})

    def get(self, run_id: str) -> dict[str, Any] | None:  # type: ignore[return-value]
        """按 run_id 查询记录。"""
        return self._db.fetchone("SELECT * FROM pipeline_runs WHERE run_id=?", (run_id,))

    def list_running(self) -> list[dict[str, Any]]:
        """返回所有运行中的管道记录（供进度汇报扫描）。"""
        # 只取汇报需要的列，避免把 step_results 大 JSON 读进内存；按更新时间倒序便于调度器限流
        rows = self._db.fetchall(
            "SELECT run_id, current_step, status, progress, created_at, updated_at "
            "FROM pipeline_runs WHERE status='running' ORDER BY updated_at DESC"
        )
        return [dict(r) for r in rows]
