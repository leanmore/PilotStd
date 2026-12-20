"""WG-01..04 本地公告管理：列表/详情/收藏(主键标准号)/失败明细与受控回滚。"""

from __future__ import annotations

import pytest

from pilotstd.announce import local_management as lm
from pilotstd.core.db import Database
from pilotstd.core.db._migrate_v93_win_favorites import _migrate_v93_win_favorites, downgrade_v93


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "announce.db"))
    database.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES(1,'announcement_gb','p1','2020-1','玻璃公告','2020-01-01','completed',"
        "'2020-01-02','2020-01-01'),(2,'announcement_hb','p2','HB-2','待解析公告','2020-02-01','pending',"
        "'2020-02-02','2020-02-01'),(3,'announcement_hb','p3','2020-1','同号另一来源','2020-01-01','failed',"
        "'2020-01-03','2020-01-01')"
    )
    database.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,"
        "standard_number,std_name,fetched_at) VALUES(11,1,'2020-1','announcement_gb','p1',1,'GB 1-2020','玻璃',"
        "'2020-01-02'),(12,1,'2020-1','announcement_gb','p1',2,'GB 2-2020','钢', '2020-01-02')"
    )
    yield database
    database.close_all()


def test_wg01_list_is_local_headers_with_filters_and_empty_pending(db):
    all_rows = lm.list_local_announcements(db)
    assert all_rows["total"] == 3
    by_no = {(x["source_site"], x["announce_no"]): x for x in all_rows["items"]}
    assert by_no[("announcement_gb", "2020-1")]["record_count"] == 2
    assert by_no[("announcement_gb", "2020-1")]["effective_status"] == "completed"
    assert by_no[("announcement_hb", "HB-2")]["effective_status"] == "pending"
    assert by_no[("announcement_gb", "2020-1")]["title"] == "玻璃公告"
    assert lm.list_local_announcements(db, status="pending")["total"] == 1
    hb_numbers = {x["announce_no"] for x in lm.list_local_announcements(db, source_site="announcement_hb")["items"]}
    assert hb_numbers == {"HB-2", "2020-1"}
    assert lm.list_local_announcements(db, keyword="玻璃")["total"] == 1


def test_wg02_detail_requires_source_for_same_number_and_exposes_records(db):
    with pytest.raises(lm.AnnouncementNotFoundError):
        lm.get_local_announcement(db, "2020-1")
    one = lm.get_local_announcement(db, "2020-1", "announcement_gb")
    assert one["record_count"] == 2 and one["effective_status"] == "completed"
    assert [r["standard_number"] for r in one["records"]] == ["GB 1-2020", "GB 2-2020"]
    assert lm.get_local_announcement(db, "missing") is None


def test_wg03_favorite_primary_key_is_standard_survives_reparse_and_is_idempotent(db):
    cols = [r["name"] for r in db.fetchall("PRAGMA table_info(win_announcement_favorites)")]
    assert "standard_number" in cols and "last_record_id" in cols and "user_id" not in cols
    fk = db.fetchall("PRAGMA foreign_key_list(win_announcement_favorites)")
    assert fk == [], "last_record_id 只能快照，不得外键随重解析删除"
    assert lm.add_local_favorite(db, " GB  1-2020 ") is True
    assert lm.add_local_favorite(db, "GB 1-2020") is False
    old = db.fetchone("SELECT last_record_id FROM win_announcement_favorites WHERE standard_number='GB 1-2020'")
    assert old["last_record_id"] == 11
    db.execute("DELETE FROM announcement_record WHERE id=11")
    db.execute(
        "INSERT INTO announcement_record(id,announcement_id,announce_no,source_site,pid,row_index,"
        "standard_number,std_name,fetched_at) VALUES(99,1,'2020-1','announcement_gb','p1',1,'GB 1-2020','玻璃新',"
        "'2020-02-02')"
    )
    favs = lm.list_local_favorites(db)
    assert len(favs) == 1 and favs[0]["current_record_id"] == 99
    assert lm.list_local_announcements(db, favorite_only=True)["total"] == 1
    assert lm.remove_local_favorite(db, "GB 1-2020") is True
    assert lm.remove_local_favorite(db, "GB 1-2020") is False
    with pytest.raises(ValueError):
        lm.add_local_favorite(db, "  ")
    with pytest.raises(ValueError):
        lm.add_local_favorite(db, "NOT-EXIST")


def test_wg04_failure_list_filters_and_resolve_is_not_retry_or_delete(db):
    db.execute(
        "INSERT INTO fetch_failures(id,task_type,source_site,since_date,error_message,reason_code,created_at) VALUES"
        "(1,'scheduled','announcement_gb','','timeout detail','timeout','2020-01-01'),"
        "(2,'attachment_parse','announcement_gb','','bad pdf','attachment_parse_failed','2020-01-02'),"
        "(3,'scheduled','announcement_hb','','old resolved','network','2020-01-03')"
    )
    db.execute("UPDATE fetch_failures SET resolved=1 WHERE id=3")
    active = lm.list_failure_records(db)
    assert active["total"] == 2 and active["unresolved"] == 2
    att = lm.list_failure_records(db, task_type="attachment_parse")
    assert [r["id"] for r in att["items"]] == [2]
    before = dict(db.fetchone("SELECT * FROM fetch_failures WHERE id=1"))
    assert lm.resolve_failure_record(db, 1) == 1
    after = dict(db.fetchone("SELECT * FROM fetch_failures WHERE id=1"))
    changed = {k: (before[k], after[k]) for k in before if before[k] != after[k]}
    assert changed == {"resolved": (before["resolved"], 1)}
    assert lm.list_failure_records(db)["unresolved"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM fetch_failures")["c"] == 3


def test_wg03_v93_migration_and_controlled_downgrade(db):
    assert db.fetchone("PRAGMA user_version") is not None
    assert db.fetchone("SELECT COUNT(*) AS c FROM sqlite_master WHERE name='win_announcement_favorites'")["c"] == 1
    lm.add_local_favorite(db, "GB 1-2020")
    downgrade_v93(db)
    assert db.fetchone("SELECT COUNT(*) AS c FROM sqlite_master WHERE name='win_announcement_favorites'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM announcement_record")["c"] == 2
    _migrate_v93_win_favorites(db)
    assert lm.list_local_favorites(db) == []


def test_wg02_win_attachment_parse_uses_shared_kernel_and_reparse_delegates(db, monkeypatch):
    from types import SimpleNamespace

    from pilotstd.announce import local_tasks
    from pilotstd.announcement import parser as announcement_parser

    db.execute("UPDATE announcements SET attachment_url='http://example/a.wps' WHERE id=2")
    monkeypatch.setattr(announcement_parser, "download_attachment", lambda url: b"att")
    monkeypatch.setattr(
        announcement_parser,
        "parse_announcement_detail",
        lambda **kwargs: ([{"std_code": "HB 9-2020", "std_name": "行标", "confidence": 0.9}], {"source": "attachment"}),
    )
    mgr = SimpleNamespace(db=db)
    result = local_tasks.run_local_attachment_parse(mgr, "HB-2", "announcement_hb")
    assert result == {"status": "parsed", "parse_status": "completed", "record_count": 1}
    detail = lm.get_local_announcement(db, "HB-2", "announcement_hb")
    assert detail["records"][0]["standard_number"] == "HB 9-2020"
    assert local_tasks.run_local_attachment_parse(mgr, "HB-2", "announcement_hb")["status"] == "already_parsed"
    db.execute("UPDATE announcements SET attachment_url='' WHERE id=3")
    with pytest.raises(ValueError, match="no attachment"):
        local_tasks.run_local_attachment_parse(mgr, "2020-1", "announcement_hb")
    calls: list[tuple[str, str]] = []
    mgr._announce_svc = SimpleNamespace(
        crawler=SimpleNamespace(
            reparse_from_source=lambda no, src: calls.append((no, src)) or {"status": "reparsed", "records": 1}
        )
    )
    assert local_tasks.run_local_reparse(mgr, "2020-1", "announcement_gb")["status"] == "reparsed"
    assert calls == [("2020-1", "announcement_gb")]
