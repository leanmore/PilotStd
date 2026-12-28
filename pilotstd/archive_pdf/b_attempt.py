"""归档 PDF 尝试创建（从 `b_repository` 拆出；含 lease 写入）。

创建即 `PROCESSING`，`attempt_no` 取既有最大号加一，并同步把 `job` 置为
`PROCESSING`。领取时写入 `lease_owner` 与 `lease_expires_at`（默认 1800s），
持有者来自当前 worker 上下文或缺省标识；不新增 schema 列/配置键。
"""

from __future__ import annotations

from typing import Any

from .b_lease import current_lease_owner, current_lease_ttl, default_lease_owner, lease_deadline_iso
from .ids import new_attempt_id


def begin_attempt(
    conn: Any, job: dict[str, Any], *, sha256: str, size: int, now: str, batch_id: str
) -> tuple[str, int]:
    """新增 `attempt` 并把 `job` 置为 `PROCESSING`；返回 `(attempt_id, attempt_no)`。"""
    # 从既有尝试最大号加一，而不是依赖作业计数：即使上次收口在中途崩溃，
    # 也不会生成重复 `attempt_no` 或回退计数。
    row = conn.execute(
        "SELECT COALESCE(MAX(attempt_no), 0) AS n FROM archive_pdf_attempt WHERE job_id=?", (job["job_id"],)
    ).fetchone()
    attempt_no = int(row["n"]) + 1
    attempt_id = new_attempt_id()
    owner = current_lease_owner() or default_lease_owner()
    expires = lease_deadline_iso(now, current_lease_ttl())
    conn.execute(
        "INSERT INTO archive_pdf_attempt (attempt_id, job_id, attempt_no, batch_id, status, "
        "index_state, before_sha256, before_size, target_sha256, target_size, started_at, "
        "lease_owner, lease_expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            attempt_id,
            job["job_id"],
            attempt_no,
            batch_id,
            "PROCESSING",
            "NOT_INDEXED",
            sha256,
            size,
            sha256,
            size,
            now,
            owner,
            expires,
        ),
    )
    # 本通道不修改原文件，目标身份等于读取前身份；进行中状态要求结果、索引、失败字段清空。
    conn.execute(
        "UPDATE archive_pdf_job SET status='PROCESSING', result_type=NULL, index_state='NOT_INDEXED', "
        "skip_reason=NULL, failure_code=NULL, failure_kind=NULL, attempt_count=?, last_attempt_id=?, "
        "expected_before_sha256=?, expected_before_size=?, target_sha256=?, target_size=?, "
        "updated_at=?, finished_at=NULL WHERE job_id=?",
        (attempt_no, attempt_id, sha256, size, sha256, size, now, job["job_id"]),
    )
    return attempt_id, attempt_no
