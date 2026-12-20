"""WG-06 本机查询历史：v94迁移/回滚、详情快照、只保留最近200批、无账号字段。"""

from __future__ import annotations

from dataclasses import dataclass

from pilotstd.core.db import Database
from pilotstd.core.db._migrate_v94_win_query_history import _migrate_v94_win_query_history, downgrade_v94
from pilotstd.query import local_history as lh


@dataclass
class ResultStub:
    """模拟查询结果dataclass，验证JSON快照不依赖PyQt对象。"""

    standard_number: str
    status: str


def test_v94_migration_and_rollback_preserve_other_tables(tmp_path):
    db = Database(str(tmp_path / "history.db"))
    try:
        cols = [r["name"] for r in db.fetchall("PRAGMA table_info(win_query_history)")]
        assert "results_json" in cols and "user_id" not in cols
        lh.record_local_query_history(db, ["GB/T 1-2020"], [ResultStub("GB/T 1-2020", "现行")])
        downgrade_v94(db)
        assert db.fetchall("SELECT name FROM sqlite_master WHERE name='win_query_history'") == []
        assert db.fetchone("SELECT COUNT(*) AS c FROM announcements")["c"] == 0
        _migrate_v94_win_query_history(db)
        assert lh.list_local_query_history(db)["total"] == 0
    finally:
        db.close_all()


def test_record_list_get_snapshot_and_only_manual_source(tmp_path):
    db = Database(str(tmp_path / "history.db"))
    try:
        hid = lh.record_local_query_history(
            db,
            ["GB/T 1-2020", "bad-input"],
            [ResultStub("GB/T 1-2020", "现行"), {"status": "未识别"}],
            site="std_gov",
            force_refresh=True,
        )
        listing = lh.list_local_query_history(db)
        assert listing["total"] == 1 and listing["items"][0]["id"] == hid
        assert listing["items"][0]["inputs"] == ["GB/T 1-2020", "bad-input"]
        detail = lh.get_local_query_history(db, hid)
        assert detail["source"] == "manual" and detail["site"] == "std_gov" and detail["force_refresh"] == 1
        assert detail["results"][0] == {"standard_number": "GB/T 1-2020", "status": "现行"}
        assert detail["results"][1] == {"status": "未识别"}
        assert lh.get_local_query_history(db, 99999) is None
    finally:
        db.close_all()


def test_history_is_capped_to_latest_200_batches(tmp_path):
    db = Database(str(tmp_path / "history.db"))
    try:
        ids = [lh.record_local_query_history(db, [f"input-{i}"], []) for i in range(205)]
        listing = lh.list_local_query_history(db, page_size=200)
        assert listing["total"] == 200
        assert listing["items"][0]["id"] == ids[-1] and listing["items"][-1]["id"] == ids[-200]
        assert db.fetchone("SELECT COUNT(*) AS c FROM win_query_history")["c"] == 200
    finally:
        db.close_all()
