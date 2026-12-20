"""WG-09 仪表盘纯聚合：消费WG-11/10/07/06真实服务口径、只读快照、异常不伪装0。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.announce.local_management import add_local_favorite
from pilotstd.core.db import Database
from pilotstd.manager import backup_admin  # noqa: F401 确保同包无循环导入副作用
from pilotstd.manager.dashboard_snapshot import get_dashboard_snapshot
from pilotstd.query.local_history import list_local_query_history, record_local_query_history


def _seed(tmp_path):
    db = Database(str(tmp_path / "dash.db"))
    for i, (code, status) in enumerate([("GB", "现行"), ("HB", "已废止"), ("DB", "即将实施"), ("GB", "未知")], 1):
        fp = str(tmp_path / f"{i}.pdf")
        open(fp, "wb").write(b"x")
        db.execute(
            "INSERT INTO file_index(id,file_path,logical_code,number,year,part,std_name,status,file_status) "
            "VALUES(?,?,?,?,?,?,?,?,'active')",
            (i, fp, code, str(100 + i), 2020, "", f"标准{i}", status),
        )
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,updated_at,"
        "created_at) "
        "VALUES(1,'announcement_gb','p','A-1','公告','2020-01-01','completed','2026-12-20T09:00:00','2020-01-01')"
    )
    db.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,standard_number,"
        "std_name,"
        "matched,standard_count,fetched_at) VALUES(11,1,'A-1','announcement_gb','p',1,'GB 101-2020',"
        "'标准1',1,1,'2026-12-20T08:00:00')"
    )
    db.execute(
        "INSERT INTO task_queue(task_id,task_type,status,total_items,completed_items,failed_items,"
        "created_at,updated_at,result_json,error_log) "
        "VALUES('download:1','download','failed',1,0,1,'2026-12-20T08:00:00','2026-12-20T09:00:00',?,'timeout')",
        ('{"standard_number":"GB 101-2020","reason_code":"network","error_message":"timeout"}',),
    )
    record_local_query_history(db, ["GB 101-2020"], [{"standard_number": "GB 101-2020", "status": "现行"}])
    add_local_favorite(db, "GB 101-2020")
    return db


def _snapshot(db):
    return {
        t: [tuple(dict(r).items()) for r in db.fetchall(f"SELECT * FROM {t} ORDER BY rowid")]
        for t in [
            "file_index",
            "announcements",
            "announcement_record",
            "task_queue",
            "win_query_history",
            "win_announcement_favorites",
        ]
    }


def test_snapshot_consumes_same_services_and_is_readonly(tmp_path):
    db = _seed(tmp_path)
    try:
        before = _snapshot(db)
        snap = get_dashboard_snapshot(db, today="2026-12-20", now="2026-12-20T12:00:00")
        assert snap["generated_at"] == "2026-12-20T12:00:00"
        assert snap["standards"] == {"active": 1, "inactive": 1, "upcoming": 1, "unknown": 1, "total": 4}
        ann = snap["announcements"]
        assert (ann["total_announcements"], ann["total_records"], ann["matched_records"], ann["today_new_records"]) == (
            1,
            1,
            1,
            1,
        )
        assert ann["by_parse_status"] == {"completed": 1, "pending": 0, "failed": 0}
        assert (ann["mismatch_total"], ann["checked_groups"], ann["unchecked_groups"]) == (0, 1, 0)
        down = snap["downloads"]
        assert (
            down["total"] == 1
            and down["by_status"]["failed"] == 1
            and down["failed_retryable"] == 1
            and down["bad_payload"] == 0
        )
        act = snap["activity"]
        hist = list_local_query_history(db)
        assert (
            act["query_history_total"] == 1
            and act["last_query_at"] == hist["items"][0]["queried_at"]
            and act["favorites_count"] == 1
        )
        assert snap["announcements"]["by_source"]["announcement_gb"] == {"announcements": 1, "standards": 1}
        assert _snapshot(db) == before
    finally:
        db.close_all()


def test_snapshot_propagates_read_errors_not_zero(tmp_path):
    db = _seed(tmp_path)
    try:

        class Broken:
            def get_stats(self):
                raise RuntimeError("stats unavailable")

        with pytest.raises(RuntimeError, match="stats unavailable"):
            get_dashboard_snapshot(SimpleNamespace(db=db, standard_service=Broken()))
    finally:
        db.close_all()
