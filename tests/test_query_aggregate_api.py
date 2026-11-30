"""聚合端点 API 层测试（GET 纯读语义 + 默认关闭 409 + 开启后返回聚合结果）。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api import query_aggregate
from pilotstd.query.aggregation import CONFIG_ENABLED, CONFIG_PER_SITE_TIMEOUT, CONFIG_TOTAL_BUDGET
from pilotstd.query.models import QueryResult


class _Cfg:
    """最小配置桩：启用聚合（测试只验证端点链路，不联网）。"""

    def __init__(self, enabled: bool) -> None:
        self._enabled = enabled

    def get(self, key: str, default: object = None) -> object:
        if key == CONFIG_ENABLED:
            return self._enabled
        if key == CONFIG_PER_SITE_TIMEOUT:
            return 2.0
        if key == CONFIG_TOTAL_BUDGET:
            return 3.0
        return default


class _Adapter:
    """假适配器：固定返回一条标准。"""

    @property
    def site_name(self) -> str:
        return "fake_site"

    def _search_candidates(self, term: str) -> list[QueryResult]:
        return [QueryResult(standard_number="GB/T 1.1-2020", standard_name="导则", status="现行")]


class _Engine:
    """假查询引擎：只提供一个站点与适配器。"""

    def get_all_sites(self) -> list[str]:
        return ["fake_site"]

    def get_adapter(self, site: str):
        return _Adapter() if site == "fake_site" else None


def _client(enabled: bool) -> TestClient:
    app = FastAPI()
    app.include_router(query_aggregate.router)
    mgr = SimpleNamespace(query_engine=_Engine(), cfg=_Cfg(enabled))
    app.dependency_overrides[query_aggregate.get_manager_dep] = lambda: mgr
    return TestClient(app)


class TestAggregateEndpoint:
    def test_disabled_returns_409_without_network(self) -> None:
        client = _client(enabled=False)
        resp = client.get("/api/query/aggregate", params={"query": "GB/T 1.1-2020"})
        assert resp.status_code == 409
        assert "aggregate disabled" in resp.json()["error"]

    def test_enabled_returns_payload_with_site_summaries(self) -> None:
        """启用后返回 200 + 逐站摘要（真实路由选出的站点没有装配适配器 ⇒ 逐站 unavailable）。

        聚合结果条目由服务层测试覆盖（假适配器）；本用例只验证**端点链路**：开关、路由选站、逐站摘要、
        不因未装配站点而 500（失败隔离）。
        """
        client = _client(enabled=True)
        resp = client.get("/api/query/aggregate", params={"query": "GB/T 1.1-2020", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["enabled"] is True
        assert payload["stats"]["sites_total"] >= 1
        assert payload["items"] == [] or isinstance(payload["items"], list)
        assert len(payload["sites"]) >= 1
        assert all("site" in site for site in payload["sites"])

    def test_missing_query_returns_422(self) -> None:
        client = _client(enabled=True)
        assert client.get("/api/query/aggregate").status_code == 422

    def test_items_include_rank_fields_and_stats_before_after(self) -> None:
        """R7 契约：items 新增 `rank_score`/`rank_reason`，stats 新增排序前后对比。

        关键词查询会回退到已装配站点（fake_site）；旧字段必须保持（向后兼容，新增而非替换）。
        """
        client = _client(enabled=True)
        resp = client.get("/api/query/aggregate", params={"query": "压力容器", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["items"], "关键词查询应命中 fake_site（否则本用例失去意义）"
        item = payload["items"][0]
        old_fields = {"standard_number", "standard_name", "status", "status_key", "confidence", "sources"}
        assert old_fields <= set(item)
        assert isinstance(item["rank_score"], float)
        assert item["rank_reason"].startswith("active")
        assert set(payload["stats"]) >= {
            "sites_total",
            "sites_ok",
            "sites_failed",
            "items",
            "rank_moved",
            "rank_top_changed",
            "sites_detail",
        }
        assert payload["stats"]["rank_moved"] >= 0
        assert payload["stats"]["rank_top_changed"] in (0, 1)

    def test_number_query_returns_shape_and_normalized(self) -> None:
        """编号查询：响应回传 query_kind/normalized_query（规范化用于精确匹配）。"""
        client = _client(enabled=True)
        resp = client.get("/api/query/aggregate", params={"query": "gb/t1.1-2020", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["query"] == "gb/t1.1-2020"
        assert payload["query_kind"] == "number"
        assert payload["normalized_query"] == "GB/T 1.1-2020"
        # 路由链站点均未装配适配器 ⇒ 全部失败，归因 all_sites_failed
        assert payload["reason"] == "all_sites_failed"
        detail = payload["stats"]["sites_detail"]
        assert isinstance(detail, list) and detail
        assert set(detail[0]) == {"site", "ok", "count", "elapsed_ms", "error_kind", "error"}
        assert detail[0]["ok"] is False and detail[0]["error_kind"] == "adapter_unavailable"

    def test_keyword_query_returns_keyword_kind_and_site_detail(self) -> None:
        """关键词查询：query_kind=keyword、normalized_query 保留原文；逐站明细带命中数。"""
        client = _client(enabled=True)
        resp = client.get("/api/query/aggregate", params={"query": "压力容器", "max_sites": 2})
        assert resp.status_code == 200
        payload = resp.json()
        assert payload["query_kind"] == "keyword"
        assert payload["normalized_query"] == "压力容器"
        assert payload["items"]
        assert payload["reason"] == ""
        detail = {row["site"]: row for row in payload["stats"]["sites_detail"]}
        assert detail["fake_site"]["ok"] is True and detail["fake_site"]["count"] == 1
        assert isinstance(detail["fake_site"]["elapsed_ms"], int)
        assert detail["fake_site"]["error_kind"] == ""

    def test_empty_result_reason_contract(self) -> None:
        """空结果归因：全站失败 ⇒ all_sites_failed（并带各站原因）。"""
        client = _client(enabled=True)
        resp = client.get("/api/query/aggregate", params={"query": "GB/T 1.1-2020", "max_sites": 1})
        payload = resp.json()
        assert payload["items"] == []
        assert payload["reason"] == "all_sites_failed"
        assert payload["stats"]["sites_failed"] == payload["stats"]["sites_total"]




    def test_default_config_enables_aggregate(self) -> None:
        """投产：缺省配置（无显式 enabled）时聚合默认开启。"""
        from pilotstd.query.aggregation import AggregationService

        service = AggregationService(adapters=[], config=None)
        assert service.enabled is True

if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
