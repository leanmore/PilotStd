"""能力书 v3 向后兼容回归：旧读取方只读 v2 旧字段仍工作（Web 聚合 / Win 聚合窗口打包）。

背景（2026-12-04，v0.266.0）：`config/site_capabilities.yaml` 从 schema 2.0 升 3.0，新增
query_modes / supports_replaces_detail / supports_download / auth / rate_limit / measurement_status
等字段。契约：**旧读取方一行不改也能工作**——

1. `pilotstd/query/routing/router_v2.py::load_capabilities`：只读 v2 旧字段（`.get` 容错）；
2. `pilotstd/platform/aggregate_factory.py`（Win B2）：按路径装配 `AggregationService`；
3. `docker/api/query_aggregate.py::_build_service`（服务端聚合）：同一份能力模型；
4. Win 打包契约：`config/site_capabilities.yaml` 进 `datas`（另有
   `tests/test_desktop_packaging_contract.py` 守护，这里只验证文件可加载）。

测试点：
- v3 能力书加载后旧字段值不变（抽查 key 站点 + 全量键存在）；
- 路由链行为不变（GB/DB50/API/ASME 代表编号命中预期站点）；
- 旧读取方对「剥离 v3 新字段」的 v2 副本仍能加载（模拟旧版本/旧快照）；
- Win/服务端聚合装配不因 v3 新字段失败，路由可用。
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from pilotstd.platform.aggregate_factory import build_aggregation_service, resolve_capabilities_path
from pilotstd.query.routing.router_v2 import RoutingService, load_capabilities

ROOT = Path(__file__).resolve().parent.parent
CAP = ROOT / "config" / "site_capabilities.yaml"

#: v3 新增字段（v2 旧读取方不会读；剥离后必须仍能加载）
V3_CAPABILITY_KEYS = (
    "query_modes",
    "supports_replaces_detail",
    "supports_download",
    "supported_code_systems",
    "auth",
    "name_search",
)
V3_CONSTRAINT_KEYS = ("rate_limit", "concurrency", "timeout_seconds", "anti_crawl")
V3_STATUS_KEYS = ("measurement_status", "measured_at", "sample_size")


class _FakeMgr:
    """聚合装配所需的最小管理器桩（无查询引擎/无配置/无 DB）。"""

    query_engine = None
    cfg = None
    db = None


@pytest.fixture(scope="module")
def capabilities() -> list[Any]:
    """真实 v3 能力书加载结果（模块级共享）。"""
    return load_capabilities(str(CAP))


def _site(capabilities: list[Any], site_id: str) -> Any:
    """按 site_id 取站点能力对象。"""
    return next(c for c in capabilities if c.site_id == site_id)


def test_v3_book_loads_24_sites(capabilities: list[Any]) -> None:
    """v3 能力书仍是 24 站（v2 断言不回归）。"""
    assert len(capabilities) == 24
    assert len({c.site_id for c in capabilities}) == 24


@pytest.mark.parametrize(
    ("site_id", "batch_limit", "types", "province"),
    [
        ("std_gov", 100, ["GB", "GB/T", "GB/Z"], ""),
        ("csres", 10, ["GB", "GB/T", "GB/Z"], ""),
        ("mee", 50, ["HJ"], ""),
        ("cqis", 50, ["DB"], "重庆"),
        ("njbz365", 20, [], ""),
    ],
)
def test_v2_field_values_unchanged(
    capabilities: list[Any], site_id: str, batch_limit: int, types: list[str], province: str
) -> None:
    """抽查旧字段值：v3 升级不得改 v2 语义（否则路由/配额行为会静默变化）。"""
    site = _site(capabilities, site_id)
    assert site.constraints.batch_limit == batch_limit
    assert site.capabilities.supported_types == types
    assert site.capabilities.province == province


def test_every_site_keeps_v2_keys(capabilities: list[Any]) -> None:
    """全量旧字段仍在（load_capabilities 对每站都能取到分类/能力/约束/状态）。"""
    for site in capabilities:
        assert site.classification.level1 and site.classification.level2, site.site_id
        assert isinstance(site.capabilities.supported_types, list), site.site_id
        assert isinstance(site.capabilities.industries, list), site.site_id
        assert isinstance(site.capabilities.is_international, bool), site.site_id
        assert site.capabilities.search_reliability in {"unknown", "low", "medium", "high"}, site.site_id
        assert site.constraints.batch_limit > 0, site.site_id
        assert 0.0 <= site.status.historical_hit_rate <= 1.0, site.site_id


@pytest.mark.parametrize(
    ("query", "expected_first"),
    [
        ("GB/T 1.1-2020", {"std_gov", "csres", "cssn"}),
        ("API 610-2004", {"api_webstore"}),
        ("ASME B16.5-2020", {"asme"}),
    ],
)
def test_routing_chain_unchanged(query: str, expected_first: set[str]) -> None:
    """路由链首站不变（v3 新增字段不参与 v2 路由计算）。"""
    routing = RoutingService(str(CAP))
    chain = routing.get_route_chain(query)
    assert chain.sites, f"{query} 路由为空"
    assert chain.sites[0] in expected_first, f"{query} -> {chain.sites[:3]}"


def test_db50_still_routes_to_cqis() -> None:
    """省级标准路由（D-2）不回归：DB50/T 必须包含重庆站。"""
    routing = RoutingService(str(CAP))
    assert "cqis" in routing.get_route_chain("DB50/T 1234-2021").sites


class TestV2ReaderAgainstStrippedSnapshot:
    """旧读取方对「没有 v3 新字段」的 v2 快照仍可加载（模拟旧版本/旧打包快照）。"""

    @pytest.fixture()
    def v2_snapshot(self, tmp_path: Path) -> Path:
        """从 v3 文件剥离 v3 新字段，写一份 v2 形态快照。"""
        data = copy.deepcopy(yaml.safe_load(CAP.read_text(encoding="utf-8")))
        data["schema_version"] = "2.0"
        for site in data["sites"]:
            caps = site["capabilities"]
            for key in V3_CAPABILITY_KEYS:
                caps.pop(key, None)
            if "province" not in caps:
                caps.pop("province", None)
            for key in V3_CONSTRAINT_KEYS:
                site["constraints"].pop(key, None)
            for key in V3_STATUS_KEYS:
                site["status"].pop(key, None)
        path = tmp_path / "site_capabilities_v2.yaml"
        path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
        return path

    def test_load_capabilities_accepts_v2_snapshot(self, v2_snapshot: Path) -> None:
        loaded = load_capabilities(str(v2_snapshot))
        assert len(loaded) == 24
        assert _site(loaded, "std_gov").constraints.batch_limit == 100

    def test_windows_aggregate_factory_accepts_v2_snapshot(self, v2_snapshot: Path) -> None:
        service = build_aggregation_service(_FakeMgr(), capabilities_path=v2_snapshot)
        assert service._routing is not None
        assert service._routing.get_route_chain("GB/T 1.1-2020").sites


class TestWinAggregateFactory:
    def test_resolves_real_capabilities_path(self) -> None:
        path = resolve_capabilities_path()
        assert path is not None and path.is_file()
        assert path.resolve() == CAP.resolve()

    def test_build_service_with_real_book(self) -> None:
        service = build_aggregation_service(_FakeMgr(), capabilities_path=CAP)
        assert service._routing is not None
        chain = service._routing.get_route_chain("GB/T 1.1-2020")
        assert chain.sites and chain.sites[0] in {"std_gov", "csres", "cssn"}


class TestServerAggregateApi:
    def test_docker_aggregate_reads_same_book(self) -> None:
        """服务端聚合端点使用同一份能力模型（路径存在 + 路由可装配）。"""
        from docker.api.query_aggregate import _build_service

        service = _build_service(_FakeMgr())
        assert service._routing is not None
        assert service._routing.get_route_chain("API 610-2004").sites[0] == "api_webstore"


def test_v3_book_copy_loads_from_arbitrary_path(tmp_path: Path) -> None:
    """Win 便携 exe 场景：能力书在 exe 同级 config/ 也能被旧读取方加载。"""
    target = tmp_path / "config" / "site_capabilities.yaml"
    target.parent.mkdir(parents=True)
    shutil.copyfile(CAP, target)
    assert len(load_capabilities(str(target))) == 24
