"""WG-11 公告统计/对账：本机四计数/来源/解析状态/检查覆盖与只读不变量。"""

from __future__ import annotations

import pytest

from pilotstd.announce.local_stats import announcement_overview, announcement_reconcile
from pilotstd.core.db import Database


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "stats.db"))
    database.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,updated_at,"
        "created_at) "
        "VALUES"
        "(1,'announcement_gb','p1','A-1','甲乙公告','2020-01-01','completed','2026-12-20T09:00:00','2020-01-01'),"
        "(2,'announcement_hb','p2','B-2','待解析','2020-02-01','pending','2026-12-19T09:00:00','2020-02-01'),"
        "(3,'announcement_db','p3','C-3','失败公告','2020-03-01','failed','2026-12-18T09:00:00','2020-03-01'),"
        "(4,'announcement_hb','p4','D-4','无声明公告','2020-04-01','completed','2026-12-20T08:00:00','2020-04-01')"
    )
    database.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,standard_number,"
        "std_name,"
        "matched,standard_count,fetched_at) VALUES"
        "(11,1,'A-1','announcement_gb','p1',1,'GB 1-2020','标准一',1,3,'2026-12-20T08:00:00'),"
        "(12,1,'A-1','announcement_gb','p1',2,'GB 2-2020','标准二',0,3,'2026-12-20T08:00:00'),"
        "(41,4,'D-4','announcement_hb','p4',1,'HB 4-2020','标准四',1,NULL,'2026-12-20T08:00:00')"
    )
    yield database
    database.close_all()


def _snapshot(db):
    return (
        [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM announcements ORDER BY id")],
        [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM announcement_record ORDER BY id")],
    )


def test_overview_counts_sources_parse_status_today(db):
    before = _snapshot(db)
    overview = announcement_overview(db, today="2026-12-20")
    assert overview["total_announcements"] == 4
    assert overview["total_records"] == 3
    assert overview["matched_records"] == 2
    assert overview["today_new_records"] == 3
    assert overview["by_source"] == {
        "announcement_gb": {"announcements": 1, "standards": 2},
        "announcement_hb": {"announcements": 2, "standards": 1},
        "announcement_db": {"announcements": 1, "standards": 0},
    }
    assert overview["by_parse_status"] == {"completed": 2, "pending": 1, "failed": 1}
    assert overview["latest_updated_at"] == "2026-12-20T09:00:00"
    assert announcement_overview(db, today="2026-12-19")["today_new_records"] == 0
    assert _snapshot(db) == before, "统计查询必须全字段只读"


def test_reconcile_reuses_declared_actual_and_exposes_unchecked(db):
    before = _snapshot(db)
    result = announcement_reconcile(db)
    assert result["items"] == [
        {
            "source_site": "announcement_gb",
            "announce_no": "A-1",
            "declared": 3,
            "actual": 2,
            "diff": -1,
        }
    ]
    assert result["total"] == 1
    assert result["checked_groups"] == 1
    assert result["unchecked_groups"] == 1, "NULL声明组必须显示为未检查，不能混进0不一致"
    assert _snapshot(db) == before


def test_overview_zero_record_headers_are_pending_or_failed_not_reconcile_diff(tmp_path):
    db = Database(str(tmp_path / "empty.db"))
    try:
        db.execute(
            "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,updated_at,"
            "created_at) "
            "VALUES(1,'announcement_gb','p','A','空明细','2020-01-01','completed','2020-01-01','2020-01-01'),"
            "(2,'announcement_hb','q','B','失败空明细','2020-01-01','failed','2020-01-01','2020-01-01')"
        )
        overview = announcement_overview(db, today="2020-01-01")
        assert overview["total_announcements"] == 2 and overview["total_records"] == 0
        assert overview["by_parse_status"] == {"completed": 0, "pending": 1, "failed": 1}
        rec = announcement_reconcile(db)
        assert rec["items"] == [] and rec["checked_groups"] == 0 and rec["unchecked_groups"] == 0
    finally:
        db.close_all()
