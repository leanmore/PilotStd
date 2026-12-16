"""Maintenance-op glue for data_repair (same implementation as the offline CLI)."""

from __future__ import annotations

from typing import Any

from . import data_repair


def data_repair_plan(db_path: str, timeout_seconds: int) -> dict[str, Any]:
    """Build the repair plan; two actionable categories and announcement observation."""
    return data_repair.build_plan_from_db(db_path, list(data_repair.CATEGORIES), timeout_seconds)


def data_repair_apply(
    db_path: str,
    plan: dict[str, Any],
    timeout_seconds: int,
    user_id: int | None,
    audit_resource: str,
) -> dict[str, Any]:
    """Apply the repair plan in one transaction with the domain audit."""
    return data_repair.apply_plan_from_db(
        db_path,
        plan,
        timeout_seconds,
        user_id=user_id,
        resource=audit_resource or data_repair.AUDIT_RESOURCE,
    )
