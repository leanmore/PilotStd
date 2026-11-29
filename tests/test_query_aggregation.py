"""P0 聚合搜索单测：默认关闭 / 合并去重 / 置信度 / 超时隔离 / 异常隔离 / max_sites。"""

from __future__ import annotations

import time
from types import SimpleNamespace

from pilotstd.query.aggregation import (
    CONFIG_ENABLED,
    CONFIG_KEYWORD_SITES,
    CONFIG_MAX_SITES,
    CONFIG_PER_SITE_LIMIT,
    CONFIG_PER_SITE_TIMEOUT,
    CONFIG_TOTAL_BUDGET,
    AggregationService,
)
from pilotstd.query.models import QueryResult


class FakeConfig:
    """最小配置桩：`get(key, default)`。"""

    def __init__(self, **values: object) -> None:
        self._values = values

    def get(self, key: str, default: object = None) -> object:
        return self._values.get(key, default)


class FakeAdapter:
    """假适配器：返回预置结果，可注入延迟/异常，并记录调用次数。"""

    def __init__(self, site: str, rows: list[QueryResult], delay: float = 0.0, boom: bool = False) -> None:
        self._site = site
        self._rows = rows
        self._delay = delay
        self._boom = boom
        self.calls: list[str] = []

    @property
    def site_name(self) -> str:
        return self._site

    def _search_candidates(self, term: str) -> list[QueryResult]:
        self.calls.append(term)
        if self._delay:
            time.sleep(self._delay)
        if self._boom:
            raise RuntimeError("boom")
        return list(self._rows)


class FakeRouting:
    """假路由：返回固定站点顺序。"""

    def __init__(self, sites: list[str]) -> None:
        self._sites = sites

    def get_route_chain(self, query: str):  # noqa: ANN201
        return SimpleNamespace(sites=[SimpleNamespace(site_name=s) for s in self._sites])


def enabled_cfg(**over: object) -> FakeConfig:
    base: dict[str, object] = {
        CONFIG_ENABLED: True,
        CONFIG_PER_SITE_TIMEOUT: 2.0,
        CONFIG_TOTAL_BUDGET: 4.0,
        CONFIG_MAX_SITES: 6,
    }
    base.update(over)
    return FakeConfig(**base)


def row(number: str, name: str = "某标准", status: str = "现行") -> QueryResult:
    return QueryResult(standard_number=number, standard_name=name, status=status)


class TestDisabled:
    def test_default_enabled(self) -> None:
        """2026-11-29 投产：缺省配置默认开启（与 FACTORY_DEFAULTS 一致）。"""
        adapter = FakeAdapter("site_a", [row("GB/T 1.1-2020")])
        service = AggregationService(adapters=[adapter], config=FakeConfig())
        assert service.enabled is True

    def test_explicit_disable(self) -> None:
        """显式关闭：零网络请求、返回 enabled=False。"""
        adapter = FakeAdapter("site_a", [row("GB/T 1.1-2020")])
        service = AggregationService(adapters=[adapter], config=FakeConfig(**{CONFIG_ENABLED: False}))
        result = service.search("GB/T 1.1-2020")
        assert result.enabled is False
        assert result.items == []
        assert adapter.calls == []


class TestMerge:
    def test_same_number_merged_with_sources_and_exact(self) -> None:
        a = FakeAdapter("std_gov", [row("GB/T 1.1-2020", "标准化工作导则", "现行")])
        b = FakeAdapter("csres", [row("GB/T 1.1-2020", "标准化工作导则", "现行")])
        service = AggregationService(adapters=[a, b], routing=FakeRouting(["std_gov", "csres"]), config=enabled_cfg())
        result = service.search("GB/T 1.1-2020")
        assert result.enabled is True
        assert len(result.items) == 1
        item = result.items[0]
        assert item.sources == ["std_gov", "csres"]
        assert item.confidence == "exact"
        assert item.status_key == "active"

    def test_keyword_query_keeps_distinct_numbers(self) -> None:
        a = FakeAdapter("std_gov", [row("GB/T 1.1-2020"), row("GB/T 1.2-2020")])
        service = AggregationService(adapters=[a], routing=FakeRouting(["std_gov"]), config=enabled_cfg())
        result = service.search("标准化 导则")
        assert {i.standard_number for i in result.items} == {"GB/T 1.1-2020", "GB/T 1.2-2020"}
        assert all(i.confidence == "keyword" for i in result.items)

    def test_exact_item_sorted_before_keyword(self) -> None:
        a = FakeAdapter("std_gov", [row("GB/T 2.1-2019"), row("GB/T 1.1-2020")])
        service = AggregationService(adapters=[a], routing=FakeRouting(["std_gov"]), config=enabled_cfg())
        result = service.search("GB/T 1.1-2020")
        assert [i.standard_number for i in result.items] == ["GB/T 1.1-2020", "GB/T 2.1-2019"]
        assert result.items[0].confidence == "exact"
        assert result.items[1].confidence == "keyword"


class TestIsolation:
    def test_slow_site_times_out_but_fast_site_returns(self) -> None:
        fast = FakeAdapter("fast", [row("GB/T 1.1-2020")])
        slow = FakeAdapter("slow", [row("GB/T 9.9-2020")], delay=0.6)
        cfg = enabled_cfg(**{CONFIG_PER_SITE_TIMEOUT: 0.1, CONFIG_TOTAL_BUDGET: 0.2})
        service = AggregationService(adapters=[fast, slow], routing=FakeRouting(["fast", "slow"]), config=cfg)
        result = service.search("GB/T 1.1-2020")
        by_site = {o.site: o for o in result.sites}
        assert by_site["fast"].ok is True
        assert by_site["slow"].ok is False and by_site["slow"].error == "timeout"
        assert [i.standard_number for i in result.items] == ["GB/T 1.1-2020"]

    def test_adapter_exception_isolated(self) -> None:
        bad = FakeAdapter("bad", [], boom=True)
        good = FakeAdapter("good", [row("DB50/T 950-2026")])
        service = AggregationService(adapters=[bad, good], routing=FakeRouting(["bad", "good"]), config=enabled_cfg())
        result = service.search("DB50/T 950-2026")
        by_site = {o.site: o for o in result.sites}
        assert by_site["bad"].ok is False and by_site["bad"].error == "RuntimeError"
        assert [i.standard_number for i in result.items] == ["DB50/T 950-2026"]


class TestLimits:
    def test_max_sites_caps_candidates(self) -> None:
        adapters = [FakeAdapter(f"s{i}", [row(f"GB/T {i}.1-2020")]) for i in range(5)]
        cfg = enabled_cfg(**{CONFIG_MAX_SITES: 2})
        service = AggregationService(
            adapters=adapters, routing=FakeRouting([f"s{i}" for i in range(5)]), config=cfg
        )
        service.search("GB/T 1.1-2020", max_sites=2)
        assert sum(len(a.calls) for a in adapters) == 2

    def test_missing_adapter_reported_not_fatal(self) -> None:
        good = FakeAdapter("good", [row("GB/T 1.1-2020")])
        service = AggregationService(adapters=[good], routing=FakeRouting(["good", "missing"]), config=enabled_cfg())
        result = service.search("GB/T 1.1-2020")
        by_site = {o.site: o for o in result.sites}
        assert by_site["missing"].ok is False and "unavailable" in by_site["missing"].error
        assert result.items

    def test_result_to_dict_is_jsonable(self) -> None:
        import json

        a = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        service = AggregationService(adapters=[a], routing=FakeRouting(["std_gov"]), config=enabled_cfg())
        payload = service.search("GB/T 1.1-2020").to_dict()
        assert json.loads(json.dumps(payload))["items"][0]["standard_number"] == "GB/T 1.1-2020"


class TestP1Hardening:
    """P1：关键词选站不依赖路由链、每站上限、聚合级指标。"""

    def test_keyword_query_uses_keyword_sites_not_routing(self) -> None:
        """线上冒烟缺陷回归：关键词查询不能被路由链选成单个特殊站。"""
        routed = FakeAdapter("njbz365", [])
        good_a = FakeAdapter("std_gov", [row("GB/T 48564-2026", "压力容器规范")])
        good_b = FakeAdapter("csres", [row("GB/T 48564-2026", "压力容器规范")])
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["std_gov", "csres"]})
        service = AggregationService(
            adapters=[routed, good_a, good_b],
            routing=FakeRouting(["njbz365"]),
            config=cfg,
        )
        result = service.search("压力容器")
        assert routed.calls == []
        assert good_a.calls == ["压力容器"] and good_b.calls == ["压力容器"]
        assert result.items[0].standard_number == "GB/T 48564-2026"
        assert set(result.items[0].sources) == {"std_gov", "csres"}

    def test_number_query_still_uses_routing(self) -> None:
        """标准号查询保持路由链选站（关键词选站只作用于非编号查询）。"""
        adapter = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["csres"]})
        service = AggregationService(
            adapters=[adapter], routing=FakeRouting(["std_gov"]), config=cfg
        )
        result = service.search("GB/T 1.1-2020")
        assert adapter.calls == ["GB/T 1.1-2020"]
        assert result.items

    def test_per_site_limit_truncates_rows(self) -> None:
        """每站上限：单站返回 5 条、上限 2 ⇒ 只保留 2 条。"""
        rows = [row(f"GB/T {i}.1-2020") for i in range(5)]
        adapter = FakeAdapter("std_gov", rows)
        cfg = enabled_cfg(**{CONFIG_PER_SITE_LIMIT: 2})
        service = AggregationService(adapters=[adapter], routing=FakeRouting(["std_gov"]), config=cfg)
        result = service.search("GB/T 1.1-2020")
        assert result.sites[0].count == 2
        assert len(result.items) == 2

    def test_stats_reported(self) -> None:
        """聚合级指标：站点总数/成功/失败/条目数。"""
        ok = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        bad = FakeAdapter("csres", [], boom=True)
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["std_gov", "csres"]})
        service = AggregationService(adapters=[ok, bad], routing=FakeRouting(["std_gov"]), config=cfg)
        result = service.search("GB/T 1.1-2020")
        # 标准号查询走路由链，只有 std_gov 单站 → 指标里 failed=0（csres 不在候选）
        assert result.stats["sites_total"] == 1
        assert result.stats["sites_ok"] == 1
        assert result.stats["sites_failed"] == 0
        assert result.stats["items"] == 1


class TestBoundaryRobustness:
    """投产边界：断网/超时/0 结果/全站失败 —— 不抛异常、结果可解释、耗时有界。"""

    def test_network_error_isolated(self) -> None:
        bad = FakeAdapter("offline", [], boom=True)
        good = FakeAdapter("good", [row("GB/T 1.1-2020")])
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["offline", "good"]})
        service = AggregationService(adapters=[bad, good], routing=FakeRouting(["good"]), config=cfg)
        result = service.search("GB/T 1.1-2020")
        sites = {o.site: o for o in result.sites}
        assert sites["good"].ok is True
        assert result.items

    def test_all_sites_fail_still_returns(self) -> None:
        bad1 = FakeAdapter("a", [], boom=True)
        bad2 = FakeAdapter("b", [], boom=True)
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["a", "b"]})
        service = AggregationService(adapters=[bad1, bad2], routing=FakeRouting(["a"]), config=cfg)
        result = service.search("压力容器")
        assert result.enabled is True
        assert result.items == []
        assert result.stats["sites_failed"] >= 1

    def test_empty_results_graceful(self) -> None:
        a = FakeAdapter("std_gov", [])
        b = FakeAdapter("csres", [])
        service = AggregationService(adapters=[a, b], routing=FakeRouting(["std_gov"]), config=enabled_cfg())
        result = service.search("不存在的标准xyz")
        assert result.items == []
        assert result.stats["items"] == 0
        assert result.sites

    def test_stress_never_raises_and_bounded(self) -> None:
        """30 轮随机（空/命中/异常混合）：不抛异常，单轮墙钟不超过总预算 2 倍。"""
        import random

        random.seed(7)
        for _ in range(30):
            adapters = []
            for i in range(4):
                rows = [row(f"GB/T {i}.{j}-2020") for j in range(random.randint(0, 3))]
                adapters.append(FakeAdapter(f"s{i}", rows, boom=random.random() < 0.2))
            service = AggregationService(
                adapters=adapters, routing=FakeRouting([a.site_name for a in adapters]), config=enabled_cfg()
            )
            started = time.monotonic()
            result = service.search("GB/T 1.1-2020")
            elapsed = time.monotonic() - started
            assert result.enabled is True
            assert elapsed < 4.0  # total_budget=4.0 → 允许 2 倍余量（含线程池启动）

    def test_hard_budget_does_not_wait_slow_threads(self) -> None:
        """硬总预算：慢站 5s、总预算 0.3s ⇒ search 必须在 ~1s 内返回（不得 join 慢线程）。"""
        slow = FakeAdapter("slow", [row("GB/T 9.9-2020")], delay=5.0)
        fast = FakeAdapter("fast", [row("GB/T 1.1-2020")])
        cfg = enabled_cfg(**{CONFIG_PER_SITE_TIMEOUT: 0.2, CONFIG_TOTAL_BUDGET: 0.3})
        service = AggregationService(adapters=[fast, slow], routing=FakeRouting(["fast", "slow"]), config=cfg)
        started = time.monotonic()
        result = service.search("GB/T 1.1-2020")
        elapsed = time.monotonic() - started
        assert elapsed < 1.5, f"hard budget violated: {elapsed:.2f}s"
        assert result.enabled is True
        assert any(o.error == "timeout" for o in result.sites)
