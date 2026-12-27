"""归档 PDF 三维度状态、合法组合与状态迁移白名单。

本模块是契约的可执行形式；DB CHECK 只约束单行组合，跨行/重试迁移由应用层
`can_transition_job` / `can_transition_attempt` 拒绝并留痕。
"""

from __future__ import annotations

# 最终状态 / 生命周期
PENDING = "PENDING"
PROCESSING = "PROCESSING"
COMPLETED = "COMPLETED"
PARTIAL = "PARTIAL"
SKIPPED = "SKIPPED"
FAILED = "FAILED"
STATUSES: tuple[str, ...] = (PENDING, PROCESSING, COMPLETED, PARTIAL, SKIPPED, FAILED)
TERMINAL_STATUSES: frozenset[str] = frozenset({COMPLETED, PARTIAL, SKIPPED, FAILED})

# 结果类型（终端）
NOOP = "NOOP"
A = "A"
B = "B"
NA = "NA"
RESULT_TYPES: tuple[str, ...] = (NOOP, A, B, NA)

# 文本索引状态
NOT_INDEXED = "NOT_INDEXED"
PARTIALLY_INDEXED = "PARTIALLY_INDEXED"
INDEXED = "INDEXED"
INDEX_STATE_FAILED = "FAILED"
NOT_NEEDED = "NOT_NEEDED"
INDEX_STATES: tuple[str, ...] = (
    NOT_INDEXED,
    PARTIALLY_INDEXED,
    INDEXED,
    INDEX_STATE_FAILED,
    NOT_NEEDED,
)

# 失败分类
RETRYABLE = "RETRYABLE"
PERMANENT = "PERMANENT"
FAILURE_KINDS: tuple[str, ...] = (RETRYABLE, PERMANENT)

# 终端合法组合：(status, result_type, index_state)
# 与 _migrate_archive_pdf.py 的 CHECK 及契约 §3.2 一致。
LEGAL_TERMINAL_COMBOS: frozenset[tuple[str, str, str]] = frozenset(
    {
        (COMPLETED, NOOP, INDEXED),
        (COMPLETED, A, INDEXED),
        (COMPLETED, B, INDEXED),
        (PARTIAL, NOOP, PARTIALLY_INDEXED),
        (PARTIAL, NOOP, INDEX_STATE_FAILED),
        (PARTIAL, A, NOT_INDEXED),
        (PARTIAL, A, PARTIALLY_INDEXED),
        (PARTIAL, A, INDEX_STATE_FAILED),
        (PARTIAL, B, NOT_INDEXED),
        (PARTIAL, B, PARTIALLY_INDEXED),
        (PARTIAL, B, INDEX_STATE_FAILED),
        (SKIPPED, NA, NOT_NEEDED),
        (FAILED, NA, NOT_INDEXED),
        (FAILED, NA, INDEX_STATE_FAILED),
    }
)

# Job 状态迁移白名单；PARTIAL/FAILED 的 →PROCESSING 仅用于重试（新 attempt）。
JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    PENDING: frozenset({PROCESSING}),
    PROCESSING: frozenset({COMPLETED, PARTIAL, SKIPPED, FAILED}),
    COMPLETED: frozenset(),
    PARTIAL: frozenset({PROCESSING}),
    SKIPPED: frozenset(),
    FAILED: frozenset({PROCESSING}),
}

# Attempt 创建即 PROCESSING；终态不可再改，重试创建新 attempt。
ATTEMPT_TRANSITIONS: dict[str, frozenset[str]] = {
    PROCESSING: frozenset({COMPLETED, PARTIAL, SKIPPED, FAILED}),
    COMPLETED: frozenset(),
    PARTIAL: frozenset(),
    SKIPPED: frozenset(),
    FAILED: frozenset(),
}


def is_legal_terminal_combo(status: str, result_type: str, index_state: str) -> bool:
    """终态三元组是否在合法组合白名单内。"""
    return (status, result_type, index_state) in LEGAL_TERMINAL_COMBOS


def can_transition_job(current: str, target: str, *, failure_kind: str | None = None) -> bool:
    """Job 状态迁移是否被白名单允许。

    FAILED→PROCESSING 只有 failure_kind=RETRYABLE 允许；PARTIAL→PROCESSING 可用于
    重试失败页/索引；COMPLETED/SKIPPED 不自动重试（配置变更走新 job_key）。
    """
    if current not in JOB_TRANSITIONS or target not in JOB_TRANSITIONS[current]:
        return False
    if current == FAILED and target == PROCESSING:
        # why: 永久失败重试会无限循环/掩盖根因；只允许明确标记为可重试的失败。
        return failure_kind == RETRYABLE
    return True


def can_transition_attempt(current: str, target: str) -> bool:
    """Attempt 状态迁移是否允许（创建即 PROCESSING，终态不可复活）。"""
    if current not in ATTEMPT_TRANSITIONS:
        return False
    return target in ATTEMPT_TRANSITIONS[current]
