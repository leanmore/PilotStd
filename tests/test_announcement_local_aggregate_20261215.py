"""A2/B：服务端公告缓存本地查询与聚合并入（外部全失败仍返回本地结果）。"""

from __future__ import annotations

from types import SimpleNamespace

from pilotstd.core.db import Database
from pilotstd.manager.announce_service import AnnounceService
from pilotstd.query.aggregation import LOCAL_SOURCE_LABEL, AggregationService


def _seed(tmp_path):
    db = Database(str(tmp_path / "pilotstd.db"))
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, publish_date) "
        "VALUES (?, ?, ?, ?, ?)",
        ("announcement_gb", "p1", "2026年第49号", "关于废止 8 项标准的公告", "2026-11-30"),
    )
    db.execute(
        "INSERT INTO announcement_record "
        "(source_site, pid, announce_no, standard_number, std_name, expiry_date, implement_date, fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "announcement_gb", "p1", "2026年第49号", "GB/T 17096-1997",
            "室内空气中氮氧化物卫生标准", "2026-11-30", "2026-12-01", "2026-11-30T00:00:00+00:00",
        ),
    )
    return db


def _service(db) -> AnnounceService:
    svc = AnnounceService.__new__(AnnounceService)
    svc._mgr = None
    svc._file_index = SimpleNamespace(_db=db)
    return svc


def test_local_lookup_and_search_expose_announcement_fields(tmp_path) -> None:
    db = _seed(tmp_path)
    try:
        svc = _service(db)
        row = svc.lookup_announcement("GB/T 17096-1997")
        assert row is not None
        assert row["announcement_no"] == "2026年第49号"
        assert row["publish_date"] == "2026-11-30"
        assert row["abolition_date"] == "2026-11-30"
        assert row["announcement_title"] == "关于废止 8 项标准的公告"
        assert row["record_id"] > 0
        hits = svc.search_announcements("氮氧化物")
        assert [hit["standard_number"] for hit in hits] == ["GB/T 17096-1997"]
    finally:
        db.close_all()


def test_aggregate_keeps_local_results_when_all_external_sites_fail(tmp_path) -> None:
    db = _seed(tmp_path)
    try:
        svc = _service(db)
        rows = svc.search_announcements("GB/T 17096-1997")
        local_rows = [SimpleNamespace(**row) for row in rows]

        class _BadAdapter:
            site_name = "bad_site"

            def _search_candidates(self, term):
                raise RuntimeError("external down")

        service = AggregationService(
            adapters=[_BadAdapter()],
            site_order=["bad_site"],
            config={},
            capability_resolver=lambda *_args: False,
            local_source=lambda _query: local_rows,
        )
        result = service.search("GB/T 17096-1997")
        assert result.enabled is True
        assert len(result.items) == 1
        item = result.items[0]
        assert item.sources == [LOCAL_SOURCE_LABEL]
        assert item.standard_number == "GB/T 17096-1997"
        assert item.announcement_no == "2026年第49号"
        assert item.publish_date == "2026-11-30"
        assert item.abolition_date == "2026-11-30"
        assert item.announcement_record_id is not None
        assert item.to_dict()["sources"] == [LOCAL_SOURCE_LABEL]
        assert any(site.site == LOCAL_SOURCE_LABEL for site in result.sites)
        assert result.reason != "all_sites_failed"
    finally:
        db.close_all()
