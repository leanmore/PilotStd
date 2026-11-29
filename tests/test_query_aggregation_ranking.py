"""聚合搜索排序模型单测（R7）：状态优先 / 多站交叉验证 / 站点权重 / 可下载加成 / 稳定排序。

覆盖验收点（任务包 R7）：
1. 纯函数：状态分档、多站加成封顶、站点权重（默认 + 自定义 + 未知站点 1.0 + 非法配置回退）；
2. 可下载性：downloadable=true 加 0.15、不可下载**不加负分**、能力服务异常降级不中断查询；
3. 排序理由 `rank_reason` 是 ASCII 机器键（`状态[/N sites][/downloadable]`，前端三语本地化）；
4. 稳定排序：同分按标准号；
5. 服务层：默认配置下既有 20 条结果仍全部返回（不因排序/能力标注丢结果）。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.query.aggregation import (
    CONFIG_ENABLED,
    CONFIG_KEYWORD_SITES,
    CONFIG_MAX_SITES,
    CONFIG_PER_SITE_TIMEOUT,
    CONFIG_SITE_WEIGHTS,
    CONFIG_TOTAL_BUDGET,
    AggregationService,
)
from pilotstd.query.aggregation_ranking import (
    DEFAULT_SITE_WEIGHTS,
    EXACT_CONFIDENCE_BONUS,
    cross_site_bonus,
    downloadable_bonus,
    normalize_site_weights,
    rank_reason,
    rank_sort_key,
    score_item,
    site_weight,
    status_score,
    top_site_weight,
)
from pilotstd.query.models import QueryResult


class FakeConfig:
    """最小配置桩：`get(key, default)`。"""

    def __init__(self, **values: object) -> None:
        self._values = values

    def get(self, key: str, default: object = None) -> object:
        return self._values.get(key, default)


class FakeAdapter:
    """假适配器：返回预置结果并记录调用。"""

    def __init__(self, site: str, rows: list[QueryResult]) -> None:
        self._site = site
        self._rows = rows
        self.calls: list[str] = []

    @property
    def site_name(self) -> str:
        return self._site

    def _search_candidates(self, term: str) -> list[QueryResult]:
        self.calls.append(term)
        return list(self._rows)


class FakeRouting:
    """假路由：固定站点顺序。"""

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


def score(
    *,
    status_key: str = "active",
    confidence: str = "keyword",
    sources: list[str] | None = None,
    downloadable: bool = False,
    weights: dict[str, float] | None = None,
) -> float:
    """测试内简写：默认单站 keyword 条目。"""
    return score_item(
        status_key=status_key,
        confidence=confidence,
        sources=sources if sources is not None else ["std_gov"],
        downloadable=downloadable,
        weights=weights,
    )


class TestStatusPriority:
    def test_active_beats_upcoming_beats_withdrawn(self) -> None:
        """状态优先：现行 > 即将实施 > 废止/作废（同站点同置信度）。"""
        assert score(status_key="active") > score(status_key="upcoming") > score(status_key="withdrawn")
        # 废止/作废同档（都不可直接使用，不区分先后）
        assert status_score("withdrawn") == status_score("voided") == status_score("superseded")

    def test_unknown_status_is_neutral(self) -> None:
        """未知状态中性：低于即将实施、高于废止。"""
        assert status_score("unknown") == 0.0
        assert status_score("active") > status_score("unknown") > status_score("withdrawn")

    def test_exact_confidence_keeps_existing_tier(self) -> None:
        """既有契约保留：exact 恒在 keyword 前（精确命中优先不算回退）。"""
        exact_old = score(confidence="exact", status_key="withdrawn")
        keyword_fresh = score(confidence="keyword", status_key="active")
        assert exact_old > keyword_fresh
        assert EXACT_CONFIDENCE_BONUS == 2.0


class TestCrossSite:
    def test_two_sites_bonus(self) -> None:
        assert cross_site_bonus(1) == 0.0
        assert cross_site_bonus(2) == 0.1

    def test_three_or_more_capped(self) -> None:
        """3 站及以上 +0.2 封顶（4/5 站不继续加成）。"""
        assert cross_site_bonus(3) == 0.2
        assert cross_site_bonus(4) == 0.2
        assert cross_site_bonus(5) == 0.2

    def test_multi_site_score_higher(self) -> None:
        """2 站 > 1 站；3 站 > 2 站；但 3 站及以上封顶（4 站与 3 站同分）。"""
        assert score(sources=["std_gov", "csres"]) > score(sources=["std_gov"])
        assert score(sources=["std_gov", "csres", "cssn"]) > score(sources=["std_gov", "csres"])
        assert score(sources=["std_gov", "csres", "cssn", "dbba"]) == score(
            sources=["std_gov", "csres", "cssn"]
        )


class TestSiteWeights:
    def test_default_gov_high_aggregator_low(self) -> None:
        """默认权重：gov 类高、样例/企业聚合类低；未知站点 1.0。"""
        assert site_weight("std_gov") > 1.0
        assert site_weight("njbz365") < 1.0
        assert site_weight("gongbiaoku") < 1.0
        assert site_weight("unknown_site_xyz") == 1.0
        assert DEFAULT_SITE_WEIGHTS["std_gov"] > DEFAULT_SITE_WEIGHTS["njbz365"]

    def test_custom_weights_override_defaults(self) -> None:
        weights = normalize_site_weights({"std_gov": 0.5, "njbz365": 2.0})
        assert site_weight("std_gov", weights) == 0.5
        assert site_weight("njbz365", weights) == 2.0
        # 未在配置里出现的站点：内置默认仍在，未知站点回退 1.0
        assert site_weight("dbba", weights) == DEFAULT_SITE_WEIGHTS["dbba"]
        assert site_weight("unknown_site_xyz", weights) == 1.0

    def test_invalid_config_falls_back_to_defaults(self) -> None:
        """配置不是映射 / 值非法：回退内置默认，不影响查询。"""
        assert normalize_site_weights(None) == DEFAULT_SITE_WEIGHTS
        assert normalize_site_weights("not-a-mapping") == DEFAULT_SITE_WEIGHTS
        weights = normalize_site_weights({"std_gov": "bad", "njbz365": None})
        assert site_weight("std_gov", weights) == DEFAULT_SITE_WEIGHTS["std_gov"]

    def test_top_site_weight_uses_best_source(self) -> None:
        """多站命中取权重最高的来源（最可信站点决定站点分）。"""
        assert top_site_weight(["njbz365", "std_gov"]) == site_weight("std_gov")
        assert top_site_weight([]) == 1.0


class TestDownloadable:
    def test_downloadable_adds_bonus(self) -> None:
        assert downloadable_bonus(True) == 0.15
        assert score(downloadable=True) - score(downloadable=False) == pytest.approx(0.15, abs=1e-6)

    def test_not_downloadable_has_no_penalty(self) -> None:
        """不可下载不加负分：与「未标注」同分（不能因拿不到文件就压到正常标准之后）。"""
        assert downloadable_bonus(False) == 0.0
        assert score(downloadable=False) == score(downloadable=False, status_key="active")


class TestRankReason:
    def test_full_reason_grammar(self) -> None:
        """3 站 + 可下载：`active/3sites/downloadable`（前端按 `/` 分段本地化）。"""
        reason = rank_reason(status_key="active", sources=["std_gov", "csres", "cssn"], downloadable=True)
        assert reason == "active/3sites/downloadable"

    def test_single_site_omits_sites_token(self) -> None:
        assert rank_reason(status_key="withdrawn", sources=["std_gov"], downloadable=False) == "withdrawn"

    def test_reason_is_ascii_machine_key(self) -> None:
        """G-047：排序理由不得是写死中文，必须是稳定 ASCII 机器键。"""
        reason = rank_reason(status_key="active", sources=["std_gov", "csres"], downloadable=True)
        assert reason.isascii()
        assert " " not in reason

    def test_unknown_status_falls_back_to_unknown_token(self) -> None:
        assert rank_reason(status_key="", sources=["std_gov"]).startswith("unknown")


class TestStableSort:
    def test_tie_breaks_by_standard_number(self) -> None:
        """同分稳定排序：按标准号升序，且输入顺序不影响结果。"""
        items = [("GB/T 2.1-2020", 2.0), ("GB/T 1.1-2020", 2.0), ("GB/T 1.5-2020", 2.0)]
        ordered = sorted(items, key=lambda pair: rank_sort_key(pair[1], pair[0]))
        assert [n for n, _ in ordered] == ["GB/T 1.1-2020", "GB/T 1.5-2020", "GB/T 2.1-2020"]

    def test_higher_score_sorts_first(self) -> None:
        items = [("a", 1.0), ("b", 3.0)]
        ordered = sorted(items, key=lambda pair: rank_sort_key(pair[1], pair[0]))
        assert [n for n, _ in ordered] == ["b", "a"]


class TestConfigDefaults:
    def test_factory_defaults_match_ranking_defaults(self) -> None:
        """配置默认值（FACTORY_DEFAULTS）与排序模型内置默认必须一致（防两处漂移）。"""
        from pilotstd.core.config.defaults import FACTORY_DEFAULTS

        assert FACTORY_DEFAULTS["query.aggregate.site_weights"] == DEFAULT_SITE_WEIGHTS


class TestServiceRanking:
    def _service(
        self,
        adapters: list[FakeAdapter],
        cfg: FakeConfig,
        sites: list[str] | None = None,
    ) -> AggregationService:
        names = sites if sites is not None else [a.site_name for a in adapters]
        return AggregationService(adapters=adapters, routing=FakeRouting(names), config=cfg)

    def test_status_order_within_keyword(self) -> None:
        """同站同置信度：现行排在即将实施、废止之前。"""
        adapter = FakeAdapter(
            "std_gov",
            [
                row("GB/T 9.1-2020", status="废止"),
                row("GB/T 9.2-2021", status="即将实施"),
                row("GB/T 9.3-2022", status="现行"),
            ],
        )
        result = self._service([adapter], enabled_cfg()).search("GB/T 9.3-2022")
        assert [i.status_key for i in result.items] == ["active", "upcoming", "withdrawn"]
        assert all(i.rank_reason for i in result.items)
        assert result.items[0].rank_score > result.items[-1].rank_score

    def test_items_dict_has_rank_fields_and_is_jsonable(self) -> None:
        import json

        adapter = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        payload = self._service([adapter], enabled_cfg()).search("GB/T 1.1-2020").to_dict()
        item = json.loads(json.dumps(payload))["items"][0]
        assert isinstance(item["rank_score"], float)
        assert item["rank_reason"].startswith("active")

    def test_downloadable_resolver_bonus_and_reason(self) -> None:
        """可下载性来自注入的能力判定（生产由 capability_service 提供）。"""
        adapter = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        service = AggregationService(
            adapters=[adapter],
            routing=FakeRouting(["std_gov"]),
            config=enabled_cfg(),
            capability_resolver=lambda number, site: True,
        )
        item = service.search("GB/T 1.1-2020").items[0]
        assert "downloadable" in item.rank_reason
        assert item.rank_score == pytest.approx(score_item(
            status_key="active",
            confidence="exact",
            sources=["std_gov"],
            downloadable=True,
            weights=DEFAULT_SITE_WEIGHTS,
        ), abs=1e-6)

    def test_resolver_failure_degrades_without_breaking_search(self) -> None:
        """能力判定异常：降级为不加分（不抛、不把结果弄丢）。"""
        adapter = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        service = AggregationService(
            adapters=[adapter],
            routing=FakeRouting(["std_gov"]),
            config=enabled_cfg(),
            capability_resolver=lambda number, site: (_ for _ in ()).throw(RuntimeError("db down")),
        )
        result = service.search("GB/T 1.1-2020")
        assert result.items
        assert "downloadable" not in result.items[0].rank_reason

    def test_default_resolver_uses_capability_service_for_gb(self) -> None:
        """未注入判定时默认走 `capability_service`（GB 家族代码兜底=可下载），不引入循环依赖。"""
        adapter = FakeAdapter("std_gov", [row("GB/T 1.1-2020")])
        result = self._service([adapter], enabled_cfg()).search("GB/T 1.1-2020")
        assert "downloadable" in result.items[0].rank_reason

    def test_custom_site_weights_change_order(self) -> None:
        """站点权重可配：把样例站权重调高后，同状态条目排序随配置变化。"""
        gov = FakeAdapter("std_gov", [row("T/CECS 100-2020")])
        sample = FakeAdapter("njbz365", [row("T/CECS 200-2020")])
        cfg = enabled_cfg(**{CONFIG_KEYWORD_SITES: ["std_gov", "njbz365"]})
        default_order = self._service([gov, sample], cfg).search("团体标准").items
        assert default_order[0].standard_number == "T/CECS 100-2020"

        cfg_override = enabled_cfg(
            **{
                CONFIG_KEYWORD_SITES: ["std_gov", "njbz365"],
                CONFIG_SITE_WEIGHTS: {"std_gov": 0.5, "njbz365": 2.0},
            }
        )
        gov2 = FakeAdapter("std_gov", [row("T/CECS 100-2020")])
        sample2 = FakeAdapter("njbz365", [row("T/CECS 200-2020")])
        overridden = self._service([gov2, sample2], cfg_override).search("团体标准").items
        assert overridden[0].standard_number == "T/CECS 200-2020"

    def test_default_config_returns_existing_20_items(self) -> None:
        """默认配置（缺省项全部走内置默认）：2 站 × 每站上限 10 ⇒ 既有 20 条结果全部返回。

        排序/能力标注是纯后处理，不得丢结果，也不得改变默认开启与硬预算语义。
        """
        a = FakeAdapter("std_gov", [row(f"DB50/T {i}-2020") for i in range(10)])
        b = FakeAdapter("csres", [row(f"DB50/T 10{i}-2020") for i in range(10)])
        service = AggregationService(adapters=[a, b], routing=FakeRouting(["std_gov", "csres"]), config=FakeConfig())
        result = service.search("GB/T 1.1-2020")
        assert result.enabled is True
        assert len(result.items) == 20
        assert result.stats["items"] == 20
        assert all(item.rank_reason for item in result.items)
        assert all(isinstance(item.rank_score, float) for item in result.items)

    def test_stats_reports_before_after_ranking(self) -> None:
        """stats 提供排序前后对比（移动条目数 / 头部是否变化），供可观测性使用。"""
        adapter = FakeAdapter(
            "std_gov",
            [row("GB/T 9.1-2020", status="废止"), row("GB/T 9.2-2022", status="现行")],
        )
        # 关键词查询 ⇒ 两条都是 keyword；旧顺序按标准号（9.1 在前），新顺序按状态（9.2 现行在前）
        result = self._service([adapter], enabled_cfg()).search("标准")
        assert set(result.stats) >= {"items", "rank_moved", "rank_top_changed"}
        assert isinstance(result.stats["rank_moved"], int)
        assert result.stats["rank_moved"] == 2
        assert result.stats["rank_top_changed"] == 1
        assert result.items[0].standard_number == "GB/T 9.2-2022"
