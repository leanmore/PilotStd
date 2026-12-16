"""A2/B：服务端公告缓存本地查询与聚合并入（外部全失败仍返回本地结果）。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from pilotstd.core.db import Database
from pilotstd.manager.announce_service import AnnounceService
from pilotstd.manager.scheduled_service import ScheduledService
from pilotstd.query.aggregation import LOCAL_SOURCE_LABEL, AggregationService
from pilotstd.query.models import QueryResult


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


def test_scheduled_query_uses_local_announcement_cache_without_engine(tmp_path) -> None:
    """API 批量查询路径同样优先本地公告缓存；命中时不再调用实时引擎。"""
    calls = []

    class _Engine:
        def query_standards(self, items, **kwargs):
            calls.append((list(items), kwargs))
            return [QueryResult(standard_number="GB/T 17096-1997", standard_name="engine") for _ in items]

    class _Announce:
        def lookup_announcement(self, number):
            if number != "GB/T 17096-1997":
                return None
            return {
                "standard_name": "本地公告",
                "announcement_no": "2026年第49号",
                "publish_date": "2026-11-30",
                "abolition_date": "2026-11-30",
            }

    svc = ScheduledService(
        cfg={"query.use_announcement_match": True},
        scanner=None,
        parser=None,
        query_engine=_Engine(),
        file_index=None,
        quota_tracker=None,
        download_engine=None,
        announce_service=_Announce(),
    )
    results, _stats = svc.query_by_numbers(["GB/T 17096-1997"])
    assert results[0].standard_name == "本地公告"
    assert results[0].source_site == "web_announcement_match"
    assert calls == []


def test_aggregate_local_announcement_fields_win_over_external_metadata(tmp_path) -> None:
    """站点 QueryResult 也带 publish_date/abolition_date，聚合不得覆盖本地公告字段。"""
    db = _seed(tmp_path)
    try:
        svc = _service(db)
        local_rows = [SimpleNamespace(**row) for row in svc.search_announcements("GB/T 17096-1997")]

        class _ExternalAdapter:
            site_name = "bad_site"

            def _search_candidates(self, term):
                return [
                    QueryResult(
                        standard_number="GB/T 17096-1997",
                        standard_name="站点名",
                        status="现行",
                        publish_date="1997-11-11",
                        abolition_date="网站无此分类",
                    )
                ]

        service = AggregationService(
            adapters=[_ExternalAdapter()],
            site_order=["bad_site"],
            config={},
            capability_resolver=lambda *_args: False,
            local_source=lambda _query: local_rows,
        )
        item = service.search("GB/T 17096-1997").items[0]
        assert item.publish_date == "2026-11-30"
        assert item.abolition_date == "2026-11-30"
        assert item.announcement_no == "2026年第49号"
        assert set(item.sources) == {"bad_site", LOCAL_SOURCE_LABEL}
    finally:
        db.close_all()


def test_local_search_index_tracks_record_changes(tmp_path) -> None:
    db = _seed(tmp_path)
    try:
        svc = _service(db)
        assert svc.search_announcements("GB/T 17096-1997")
        db.execute(
            "UPDATE announcement_record SET standard_number=?, std_name=? "
            "WHERE standard_number=?",
            ("GB/T 99999-2020", "测试标准", "GB/T 17096-1997"),
        )
        assert svc.search_announcements("GB/T 17096-1997") == []
        assert svc.search_announcements("GB/T 99999-2020")
        db.execute("DELETE FROM announcement_record WHERE standard_number='GB/T 99999-2020'")
        assert svc.search_announcements("GB/T 99999-2020") == []
    finally:
        db.close_all()


def test_local_search_uses_announcement_title_fallback(tmp_path) -> None:
    db = _seed(tmp_path)
    try:
        svc = _service(db)
        hits = svc.search_announcements("关于废止")
        assert [hit["standard_number"] for hit in hits] == ["GB/T 17096-1997"]
    finally:
        db.close_all()


def test_aggregate_local_timeout_returns_external_and_marks_timeout() -> None:
    class _ExternalAdapter:
        site_name = "good_site"

        def _search_candidates(self, term):
            return [
                QueryResult(
                    standard_number="GB/T 10000-2020",
                    standard_name="外部结果",
                    status="现行",
                )
            ]

    def _slow_local(_query):
        time.sleep(0.2)
        return []

    service = AggregationService(
        adapters=[_ExternalAdapter()],
        site_order=["good_site"],
        config={"query.aggregate.local_timeout": 0.02},
        capability_resolver=lambda *_args: False,
        local_source=_slow_local,
    )
    result = service.search("GB/T 10000-2020")
    assert [item.standard_number for item in result.items] == ["GB/T 10000-2020"]
    local = [site for site in result.sites if site.site == LOCAL_SOURCE_LABEL]
    assert len(local) == 1
    assert local[0].ok is False
    assert local[0].error == "timeout"
    assert local[0].error_kind == "timeout"
    detail = [item for item in result.stats["sites_detail"] if item["site"] == LOCAL_SOURCE_LABEL]
    assert detail[0]["error_kind"] == "timeout"


def test_local_source_finished_in_budget_survives_slow_external() -> None:
    class _SlowExternalAdapter:
        site_name = "slow_site"

        def _search_candidates(self, term):
            time.sleep(0.2)
            return []

    local_row = SimpleNamespace(
        standard_number="GB/T 17096-1997", standard_name="本地结果"
    )
    service = AggregationService(
        adapters=[_SlowExternalAdapter()],
        site_order=["slow_site"],
        config={"query.aggregate.local_timeout": 0.05},
        capability_resolver=lambda *_args: False,
        local_source=lambda _query: [local_row],
    )
    result = service.search("GB/T 17096-1997")
    local = [site for site in result.sites if site.site == LOCAL_SOURCE_LABEL]
    assert len(local) == 1
    assert local[0].ok is True
    assert result.items[0].standard_name == "本地结果"
