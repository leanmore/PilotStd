"""WIN-ANN 四组合/整批单源/中途断回退/缓存隔离/空本机不是命中。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from pilotstd.manager.facade._win_announcement_query import AnnouncementBatchUnavailable, WinAnnouncementBatch
from pilotstd.manager.facade.announcement_source import (
    SOURCE_LOCAL,
    SOURCE_NONE,
    SOURCE_WEB,
    choose_announcement_source,
    collect_web_matches,
)
from pilotstd.query.cache import CacheRepository
from pilotstd.query.cache_policy import announcement_cache_allowed, no_announcement_cache
from pilotstd.query.engine._stale_cache import fetch_stale_result
from pilotstd.query.models import QueryResult


def _item(n: int = 1):
    return SimpleNamespace(logical_code="GB", number=str(n), year="2020", part=None)


def _cfg(**vals):
    base = {
        "announcement.enabled": False,
        "query.use_announcement_match": False,
        "query.announcement_url": "http://web.example",
        "query.announcement_api_key": "k",
        "network.timeout": 1,
    }
    base.update(vals)
    return SimpleNamespace(get=lambda key, default=None: base.get(key, default))


class _QS:
    def __init__(self, cfg, local_rows=None):
        self._core = SimpleNamespace(cfg=cfg, last_announcement_source="none")
        self.local_rows = local_rows or {}
        self.local_calls = []
        self.web_calls = []
        self.engine_calls = []
        self.web_states = {}
        self.qs_engine_callback = None

    def _query_via_engine(self, items, callback, site=None, force_refresh=False, progress_callback=None):
        assert announcement_cache_allowed() is False, "实时引擎必须禁用公告缓存"
        self.engine_calls.append([p.number for p in items])
        out = []
        for p in items:
            r = QueryResult(standard_number=f"GB {p.number}-2020", source_site="live_site")
            out.append(r)
            if callback:
                callback(len(out) - 1, r)
        return out


def _batch(qs):
    b = WinAnnouncementBatch(qs)

    def local(number):
        qs.local_calls.append(number)
        return qs.local_rows.get(number)

    b.lookup_local_announcement = local

    def web(number):
        qs.web_calls.append(number)
        return qs.web_states[number]

    b.lookup_web_announcement = web
    return b


def test_policy_four_combinations():
    assert (
        choose_announcement_source(local_enabled=False, local_available=False, web_enabled=False, web_configured=True)
        == SOURCE_NONE
    )
    assert (
        choose_announcement_source(local_enabled=True, local_available=True, web_enabled=False, web_configured=True)
        == SOURCE_LOCAL
    )
    assert (
        choose_announcement_source(local_enabled=False, local_available=False, web_enabled=True, web_configured=True)
        == SOURCE_WEB
    )
    assert (
        choose_announcement_source(local_enabled=True, local_available=True, web_enabled=True, web_configured=True)
        == SOURCE_WEB
    )
    assert (
        choose_announcement_source(local_enabled=True, local_available=False, web_enabled=True, web_configured=True)
        == SOURCE_WEB
    )
    assert (
        choose_announcement_source(local_enabled=True, local_available=True, web_enabled=True, web_configured=False)
        == SOURCE_LOCAL
    )
    assert (
        choose_announcement_source(local_enabled=True, local_available=False, web_enabled=True, web_configured=False)
        == SOURCE_NONE
    )


def test_web_batch_collect_stops_immediately_and_discards_partial_hits():
    calls = []

    def lookup(n):
        calls.append(n)
        return {
            "GB 1": ("hit", {"data": {"standard_name": "N"}}),
            "GB 2": ("miss", None),
            "GB 3": ("unavailable", None),
        }[n]

    b = collect_web_matches(["GB 1", "GB 2", "GB 3", "GB 4"], lookup)
    assert calls == ["GB 1", "GB 2", "GB 3"], "UNAVAILABLE 后剩余 HTTP 立即不再发"
    assert b.hits == {} and b.misses == [] and b.unavailable_index == 2


def test_11_web_hit_and_miss_never_reads_local():
    qs = _QS(_cfg(**{"announcement.enabled": True, "query.use_announcement_match": True}))
    qs.local_rows = {"GB 1-2020": {"standard_name": "LOCAL SECRET"}}
    qs.web_states = {
        "GB 1-2020": ("hit", {"data": {"standard_name": "WEB HIT", "status": "现行"}}),
        "GB 2-2020": ("miss", None),
    }
    b = _batch(qs)
    # 强制认为本机有数据：11 仍必须 Web优先，Web miss 不读本机
    b._local_available = lambda: True
    emitted = []
    results = b.query([_item(1), _item(2)], lambda i, r: emitted.append((i, r.source_site)), None, None, False)
    assert [r.source_site for r in results] == ["web_announcement_match", "live_site"]
    assert [p for p in qs.engine_calls] == [["2"]]
    assert qs.local_calls == [] and qs.local_rows
    assert emitted[0] == (0, "web_announcement_match")


def test_11_mid_web_unavailable_falls_back_whole_batch_local_or_fails_whole():
    cfg = _cfg(**{"announcement.enabled": True, "query.use_announcement_match": True})
    qs = _QS(cfg)
    qs.web_states = {"GB 1-2020": ("hit", {"data": {"standard_name": "WEB"}}), "GB 2-2020": ("unavailable", None)}
    b = _batch(qs)
    b._local_available = lambda: True
    qs.local_rows = {"GB 1-2020": {"standard_name": "LOCAL 1"}, "GB 2-2020": {"standard_name": "LOCAL 2"}}
    emitted = []
    results = b.query([_item(1), _item(2)], lambda i, r: emitted.append((i, r.source_site)), None, None, False)
    assert qs.web_calls == ["GB 1-2020", "GB 2-2020"]
    assert [r.source_site for r in results] == ["local_announcement_match", "local_announcement_match"]
    assert "WEB" not in emitted
    # 本机不可用：整批失败，不得返回部分 Web 结果
    qs2 = _QS(cfg)
    qs2.web_states = dict(qs.web_states)
    qs2.local_rows = {}
    b2 = _batch(qs2)
    # 无 announce_svc/空库 → 本机不可用；不得返回部分 Web 结果
    with pytest.raises(AnnouncementBatchUnavailable):
        b2.query([_item(1), _item(2)], lambda i, r: emitted.append((i, r)), None, None, False)


def test_00_10_01_unavailable_and_never_fetched():
    # 00 + Web 可达也不查 Web/本机
    qs = _QS(_cfg())
    qs.web_states = {}
    b = _batch(qs)
    b._local_available = lambda: True
    assert len(b.query([_item(1)], None, None, None, False)) == 1
    assert not qs.web_calls and qs.engine_calls == [["1"]]
    # 10 Web 可达也不 HTTP，用本机命中
    qs = _QS(_cfg(**{"announcement.enabled": True}))
    qs.local_rows = {"GB 1-2020": {"standard_name": "LOCAL"}}
    b = _batch(qs)
    b._local_available = lambda: True
    qs.web_states = {}
    r = b.query([_item(1)], None, None, None, False)
    assert r[0].source_site == "local_announcement_match" and not qs.web_calls
    # 01 首次 Web不可达 → 无公告数据走实时；A开从未抓过 → 本机不算可用
    from pilotstd.announcement.local_availability import has_local_announcement_data

    assert has_local_announcement_data(None) is False
    qs = _QS(_cfg(**{"query.use_announcement_match": True}))
    qs.web_states = {"GB 1-2020": ("unavailable", None)}
    b = _batch(qs)
    assert b._local_available() is False
    assert b.query([_item(1)], None, None, None, False)[0].source_site == "live_site"
    assert qs.local_calls == []


class _DB:
    def __init__(self, rows):
        self.rows = rows

    def fetchone(self, *_a, **_k):
        return self.rows.pop(0) if self.rows else None


def _repo(rows):
    r = CacheRepository.__new__(CacheRepository)
    r._db = _DB(rows)
    r._active_ttl = 30
    r._inactive_ttl = 7
    return r


def test_cache_policy_blocks_both_announcement_channels_but_keeps_network_cache():
    ann_standard = {
        "standard_number": "GB 1-2020",
        "source_site": "announcement",
        "source": "network",
        "result_json": json.dumps({"standard_number": "GB 1-2020", "source_site": "announcement", "source": "旧公告"}),
        "data_state": "fresh",
    }
    repo = _repo([ann_standard])
    with no_announcement_cache():
        assert repo.get("GB 1-2020", "announcement") is None
    network = dict(
        ann_standard,
        source_site="live_site",
        source="network",
        result_json=json.dumps({"standard_number": "GB 1-2020", "source_site": "live_site", "source": "实时"}),
    )
    with no_announcement_cache():
        assert _repo([network]).get("GB 1-2020", "live_site").source_site == "live_site"
    # standard不命中：禁止回退 announcement_match（只允许消费第一次 fetchone）
    fake = _DB([])
    repo = CacheRepository.__new__(CacheRepository)
    repo._db = fake
    repo._active_ttl = 30
    repo._inactive_ttl = 7
    with no_announcement_cache():
        assert repo.get("GB 1-2020", "live_site") is None
    # 旧 stale 回退两个入口也被堵住
    with no_announcement_cache():
        assert fetch_stale_result(_repo([ann_standard]), "GB 1-2020", "announcement") is None
        assert fetch_stale_result(_repo([ann_standard]), "GB 1-2020", "", "announcement_match") is None
        assert fetch_stale_result(_repo([network]), "GB 1-2020", "live_site").source_site == "live_site"
