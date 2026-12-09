# 模块：项目//模型脚本
# 任务数据模型

from dataclasses import dataclass
from enum import Enum


class TaskType(Enum):
    """任务类型枚举：扫描、查询、下载、归档（normalize 复用 ORGANIZE）、保存、过期处理。

    2026-12-01 Win B0 / BUG-4：归档动作原被写成「保存」标签，任务中心 `type_map` 无该键
    ⇒ 落成 `SCAN`（显示「扫描」）。新增 `ARCHIVE` 与 `normalize` 的 `ORGANIZE` 区分开，
    任务中心才能显示正确的「保存」业务名。
    """

    SCAN = "scan"
    QUERY = "query"
    DOWNLOAD = "download"
    ORGANIZE = "organize"
    ARCHIVE = "archive"
    EXPIRE = "expire"


class TaskStatus(Enum):
    """任务状态枚举：待处理、运行中、已暂停、已完成、失败、已取消。"""

    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# ──管道运行追踪（流水线_表）──


class PipelineStep(Enum):
    """管道五步阶段。"""

    SCAN = "scan"
    QUERY = "query"
    DOWNLOAD = "download"
    NORMALIZE = "normalize"
    ARCHIVE = "archive"


class PipelineStatus(Enum):
    """管道运行状态。"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class PipelineRun:
    """一次用户触发的管道执行记录（pipeline_runs 表）。"""

    id: int = 0
    run_id: str = ""
    current_step: str = ""  # PipelineStep 值
    status: str = ""  # PipelineStatus 值
    progress: int = 0  # 0–100
    step_results: str = "{}"  # 各步结果 JSON
    error_message: str = ""
    created_at: str = ""
    updated_at: str = ""


@dataclass
class TaskInfo:
    """任务信息（可序列化到 SQLite）。"""

    task_id: str = ""
    task_type: TaskType = TaskType.SCAN
    status: TaskStatus = TaskStatus.PENDING
    total_items: int = 0
    completed_items: int = 0
    failed_items: int = 0
    created_at: str = ""
    updated_at: str = ""
    result_json: str = ""  # 批次结果摘要 JSON
    error_log: str = ""  # 错误汇总
    reason_code: str = ""  # B3：稳定失败原因码（timeout/network/...；成功为空）

    @property
    def progress_pct(self) -> float:
        if self.total_items == 0:
            return 0.0
        return (self.completed_items / self.total_items) * 100
