"""Record rejected maintenance-op apply attempts (op_locked)."""

from __future__ import annotations

from typing import Any, Callable

from pilotstd.core.task_reason import REASON_LOCKED
from pilotstd.core.task_status import mark_task_skipped, observe_task_run


def record_op_locked(
    op: Any,
    record: Any,
    task_name: str,
    user_id: int | None,
    audit_extra: dict[str, Any] | None,
    write_func: Callable[..., Any],
) -> None:
    """Write a skipped task-history row and a failed-envelope audit for a busy op.

    ``write_func`` is injected so callers/tests keep their existing write_audit target.
    """
    with observe_task_run(task_name, trigger="manual", single_flight=False):
        mark_task_skipped(REASON_LOCKED)
    write_func(
        action="MAINTENANCE_OP_APPLY_FAILED",
        resource=f"POST /api/maintenance/ops/{op.op_id}/apply",
        detail={
            "op_id": op.op_id,
            "plan_hash": record.plan_hash,
            "outcome": "error",
            "error_code": "op_locked",
            "duration_ms": 0,
            **(audit_extra or {}),
        },
        user_id=user_id,
    )
