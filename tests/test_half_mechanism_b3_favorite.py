# tests/test_half_mechanism_b3_favorite.py
"""B3 反例测试：收藏链异常终态/原因码 + 取消收藏审计。"""

from __future__ import annotations

import pytest

from pilotstd.core.db import Database


def _seed(db: Database) -> None:
    db.execute(
        "INSERT OR IGNORE INTO users (id, username, password_hash, salt, role)"
        " VALUES (1,'probe','x','x','admin')"
    )
    db.execute(
        "INSERT OR IGNORE INTO announcement_record"
        " (id, source_site, pid, announce_no, standard_number, std_name, publish_date,"
        "  fetched_at, standard_type) VALUES"
        " (1,'announcement_gb','p1','2026-1','GB/T 3333-2026','Probe','2025-01-01',"
        "  '2026-01-01T00:00:00+00:00','NationalStd')"
    )
    db.execute("INSERT OR IGNORE INTO user_favorites (id,user_id,record_id,status) VALUES (1,1,1,'pending')")
    db.execute(
        "INSERT OR IGNORE INTO favorite_downloads"
        " (id,favorite_id,record_id,status,standard_type,standard_no,user_id,retry_count)"
        " VALUES (1,1,1,'pending','NationalStd','GB/T 3333-2026',1,0)"
    )


@pytest.fixture()
def env(tmp_path, monkeypatch):
    import pilotstd.services.favorite_chain_processor as fcp

    path = str(tmp_path / "b3_fav.db")
    db = Database(path)
    _seed(db)
    monkeypatch.setattr(fcp, "get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    yield fcp, db
    db.close_all()


def test_exception_path_reaches_abandoned_with_reason(env, monkeypatch) -> None:
    """下载连续抛异常 7 次必须进 abandoned（修复前永远 failed/retry=7）。"""
    fcp, db = env

    def _boom(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr("pilotstd.tasks.favorite_download.download_to_inbox", _boom)
    rec = {"id": 1, "record_id": 1, "user_id": 1, "favorite_id": 1, "standard_no": "GB/T 3333-2026"}

    outcomes = [fcp._process_one_record(dict(rec), "2026-12-09", notify=False) for _ in range(7)]

    row = db.fetchone("SELECT status, retry_count, reason_code FROM favorite_downloads WHERE id=1")
    assert outcomes[-1][0] == "abandoned"
    assert row["status"] == "abandoned"
    assert row["retry_count"] == 7
    assert row["reason_code"] == "network"


def test_normal_failure_writes_reason_code(env, monkeypatch) -> None:
    """download_to_inbox 内部置 failed 时，失败行也必须带原因码。"""
    fcp, db = env

    def _fail(favorite_id, user_id, record_id, notify=True):
        inner = fcp._new_db()
        try:
            inner.execute(
                "UPDATE favorite_downloads SET status='failed', error_message=? WHERE id=1",
                ("connection refused",),
            )
        finally:
            inner.close()

    monkeypatch.setattr("pilotstd.tasks.favorite_download.download_to_inbox", _fail)
    rec = {"id": 1, "record_id": 1, "user_id": 1, "favorite_id": 1, "standard_no": "GB/T 3333-2026"}

    outcome = fcp._process_one_record(dict(rec), "2026-12-09", notify=False)

    row = db.fetchone("SELECT status, retry_count, reason_code FROM favorite_downloads WHERE id=1")
    assert outcome[0] == "failed"
    assert row["status"] == "failed"
    assert row["retry_count"] == 1
    assert row["reason_code"] == "network"


def test_remove_favorite_writes_audit(env) -> None:
    """取消收藏（硬删）必须留审计。"""
    from docker.api.favorites import remove_favorite

    fcp, db = env
    result = remove_favorite(1, user_id=1, db=db)

    row = db.fetchone("SELECT action, detail FROM audit_logs WHERE action='FAVORITE_REMOVE'")
    assert result["status"] == "removed"
    assert row is not None
    assert "delete" in row["detail"]
