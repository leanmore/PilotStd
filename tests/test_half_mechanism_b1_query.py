# tests/test_half_mechanism_b1_query.py
"""B1 反例测试：查询链站点失败原因码 + 批次状态终态/读侧（修复前必须红）。"""

from __future__ import annotations

from pilotstd.core.db import Database


class _SiteFailedResult:
    standard_number = "GB/T 9999-2026"
    standard_name = ""
    is_adopted = False
    error_message = "connection refused"

    def resolved_kind(self) -> str:
        return "site_failed"


def test_site_failed_item_has_reason_code() -> None:
    """站点失败逐条状态必须带稳定原因码（network），不能是空串。"""
    from docker.api.query import _query_item_states

    items = _query_item_states(["GB/T 9999-2026"], [_SiteFailedResult()])

    assert items[0]["status"] == "failed"
    assert items[0]["reason_code"] == "network"


def test_running_batch_is_terminal_after_restart(tmp_path, monkeypatch) -> None:
    """服务重启后遗留的 running 批次必须收敛为 failed + interrupted。"""
    path = str(tmp_path / "b1_query.db")
    db = Database(path)
    db.execute(
        "INSERT INTO batch_state (batch_id, status, total_items, completed_items, failed_items)"
        " VALUES ('b1-stale','running',10,3,0)"
    )
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    from docker.app import _clean_zombie_tasks

    _clean_zombie_tasks()

    row = db.fetchone("SELECT status, reason_code FROM batch_state WHERE batch_id='b1-stale'")
    assert row is not None
    assert row["status"] == "failed"
    assert row["reason_code"] == "interrupted"
    db.close_all()


def test_batch_state_has_read_side(tmp_path) -> None:
    """batch_state 不再只写不读：按 batch_id 能读回终态行。"""
    path = str(tmp_path / "b1_query_read.db")
    db = Database(path)
    db.execute(
        "INSERT INTO batch_state (batch_id, status, total_items, completed_items, failed_items)"
        " VALUES ('b1-read','completed',10,10,0)"
    )
    from pilotstd.query.engine._batch_state import get_batch_state

    row = get_batch_state("b1-read", db)

    assert row is not None
    assert row["status"] == "completed"
    assert row["total_items"] == 10
    db.close_all()
