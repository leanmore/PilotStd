# tests/unit/query/test_stale_cache_engine.py
"""B0.6 查询 stale 缓存回退（`pilotstd/query/engine/_single.py` + `models.py`）。

验收点（设计 §四/§六）：
1. 在线命中：请求前缓存命中 → `cache_state="hit"`（既有语义不变）；
2. 失败回退：网络失败（适配器异常/网络监控记录错误/v2 全链失败）→ 返回旧缓存并标 `stale`；
3. 过期标注：`stale` 结果带 `cached_at`，且能绕过 `data_state='stale'` 的命中封锁（回退专用）；
4. 无旧值/未启用缓存时不伪造缓存结果；`force_refresh` 语义不变（跳过请求前命中）；
5. `BatchQueryStats.from_results` 汇总 cache_hit / cache_stale。
"""

from __future__ import annotations

from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.query.cache import CacheRepository
from pilotstd.query.engine._single import SingleQueryHandler
from pilotstd.query.models import (
    CACHE_STATE_HIT,
    CACHE_STATE_STALE,
    RESULT_KIND_NOT_FOUND,
    BatchQueryStats,
    QueryResult,
)
from pilotstd.query.network import get_monitor
from pilotstd.query.routing.router_v2 import AllRoutesExhaustedException

TARGET = "GB/T 1-2020"


@pytest.fixture
def cache_db(tmp_path: Any):
    """临时库上的缓存仓库（每个用例独立 DB，避免行串味）。"""
    db = Database(str(tmp_path / "cache.db"))
    try:
        yield CacheRepository(db)
    finally:
        db.close_all()


@pytest.fixture(autouse=True)
def _reset_network_monitor() -> Any:
    """每个用例前后清空全局网络错误计数（回退判定依赖错误增量）。"""
    get_monitor().reset()
    yield
    get_monitor().reset()


class _FailingAdapter:
    """模拟站点网络失败：记录一次网络错误并返回未命中结果。"""

    site_name = "site_a"
    site_label = "站点A"

    def __init__(self) -> None:
        self.calls = 0

    def query_with_strategy(self, *_args: Any, **_kwargs: Any) -> QueryResult:
        """记录错误并返回 not_found（与真实适配器 safe_request 失败后的返回一致）。"""
        self.calls += 1
        get_monitor().record_error(self.site_name)
        return QueryResult(
            standard_number=TARGET,
            error_message="未找到匹配结果",
            source_site=self.site_name,
            result_kind=RESULT_KIND_NOT_FOUND,
        )


class _RaisingAdapter:
    """模拟适配器直接抛网络异常。"""

    site_name = "site_a"
    site_label = "站点A"

    def query_with_strategy(self, *_args: Any, **_kwargs: Any) -> QueryResult:
        """抛连接异常，验证异常路径的 stale 回退。"""
        raise ConnectionError("simulated network down")


def _handler(cache: Any, adapter: Any, *, use_cache: bool = True) -> SingleQueryHandler:
    """构造注入 fake core/routing 的 SingleQueryHandler。"""

    class _Core:
        def __init__(self) -> None:
            self.adapters = [adapter]
            self.adapter_map = {adapter.site_name: adapter}
            self.cache = cache
            self.use_cache = use_cache
            self.rotator = None
            self.quota = None
            self.metrics = None

        def record(self, _site: str, _count: int) -> None:
            """记录命中（替身空实现）。"""

    class _Routing:
        def _get_priority(self, _logical_code: str, _preferred_site: Any) -> list[str]:
            """固定返回单站优先级链。"""
            return ["site_a"]

    return SingleQueryHandler(core=_Core(), routing=_Routing())


def _seed_cache(cache: CacheRepository, *, stale: bool = False) -> None:
    """写入一条缓存结果；`stale=True` 时把行标记为失效（模拟事件驱动失效）。"""
    cache.put(
        QueryResult(
            standard_number=TARGET,
            standard_name="标准名称",
            status="现行",
            source_site="site_a",
            match_status="exact",
        )
    )
    if stale:
        cache._db.execute(
            "UPDATE standard_info_cache SET data_state='stale', "
            "cached_at='2026-01-02T03:04:05+08:00' WHERE standard_number=?",
            (TARGET,),
        )


class TestOnlineCacheHit:
    """在线命中：既有语义 + 新增 cache_state 标注。"""

    def test_cache_hit_marks_hit(self, cache_db: CacheRepository) -> None:
        """请求前命中新鲜缓存 → `cache_state="hit"`，不发起查询。"""
        _seed_cache(cache_db)
        adapter = _FailingAdapter()
        handler = _handler(cache_db, adapter)
        result = handler._query_one("GB/T", 1, 2020)
        assert result.standard_name == "标准名称"
        assert result.cache_state == CACHE_STATE_HIT
        assert adapter.calls == 0


class TestStaleFallback:
    """网络失败回退旧值。"""

    def test_network_error_falls_back_to_stale(
        self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """v1 路径：适配器网络失败（监控有错误增量）→ 返回旧缓存并标 stale+cached_at。"""
        monkeypatch.setenv("ROUTING_ENGINE_VERSION", "v1")
        _seed_cache(cache_db, stale=True)
        handler = _handler(cache_db, _FailingAdapter())
        result = handler._query_one("GB/T", 1, 2020)
        assert result.standard_name == "标准名称"
        assert result.cache_state == CACHE_STATE_STALE
        assert result.cached_at == "2026-01-02T03:04:05+08:00"

    def test_adapter_exception_falls_back(self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch) -> None:
        """v1 路径：适配器抛异常 → 先尝试旧缓存，再决定是否上抛。"""
        monkeypatch.setenv("ROUTING_ENGINE_VERSION", "v1")
        _seed_cache(cache_db, stale=True)
        handler = _handler(cache_db, _RaisingAdapter())
        result = handler._query_one("GB/T", 1, 2020)
        assert result.cache_state == CACHE_STATE_STALE

    def test_v2_all_routes_exhausted_falls_back(
        self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """v2 路径：全链失败 → 返回旧缓存（而不是站点失败错误）。"""
        _seed_cache(cache_db, stale=True)
        handler = _handler(cache_db, _FailingAdapter())

        def _exhausted(*_args: Any, **_kwargs: Any) -> QueryResult:
            raise AllRoutesExhaustedException("all sites failed")

        monkeypatch.setattr(handler, "_query_one_v2", _exhausted)
        monkeypatch.delenv("ROUTING_ENGINE_VERSION", raising=False)
        result = handler._query_one("GB/T", 1, 2020)
        assert result.cache_state == CACHE_STATE_STALE
        assert result.standard_name == "标准名称"

    def test_force_refresh_still_falls_back(self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch) -> None:
        """`force_refresh` 只跳过请求前命中；网络失败后仍可用旧值兜底（新增行为）。"""
        monkeypatch.setenv("ROUTING_ENGINE_VERSION", "v1")
        _seed_cache(cache_db)
        handler = _handler(cache_db, _FailingAdapter())
        result = handler._query_one("GB/T", 1, 2020, force_refresh=True)
        assert result.cache_state == CACHE_STATE_STALE

    def test_no_cache_keeps_original_result(self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch) -> None:
        """无旧值可回退时不伪造缓存结果（保持 not_found 既有语义）。"""
        monkeypatch.setenv("ROUTING_ENGINE_VERSION", "v1")
        handler = _handler(cache_db, _FailingAdapter())
        result = handler._query_one("GB/T", 1, 2020)
        assert result.cache_state == ""
        assert result.resolved_kind() == RESULT_KIND_NOT_FOUND

    def test_cache_disabled_does_not_fall_back(
        self, cache_db: CacheRepository, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """缓存关闭（use_cache=False）时不做 stale 回退（不改变既有开关语义）。"""
        monkeypatch.setenv("ROUTING_ENGINE_VERSION", "v1")
        _seed_cache(cache_db, stale=True)
        handler = _handler(cache_db, _FailingAdapter(), use_cache=False)
        result = handler._query_one("GB/T", 1, 2020)
        assert result.cache_state == ""


class TestStats:
    """统计汇总透出缓存来源计数。"""

    def test_from_results_counts_cache_states(self) -> None:
        """`BatchQueryStats.from_results` 统计 hit/stale 条数。"""
        stats = BatchQueryStats.from_results(
            [
                QueryResult(standard_number="GB/T 1-2020", standard_name="x", cache_state=CACHE_STATE_HIT),
                QueryResult(standard_number="GB/T 2-2020", standard_name="y", cache_state=CACHE_STATE_STALE),
                QueryResult(standard_number="GB/T 3-2020", standard_name="z"),
            ]
        )
        assert stats.cache_hit == 1
        assert stats.cache_stale == 1
        assert stats.total == 3

    def test_report_cache_state_noop_without_cache(self) -> None:
        """`_report` 汇总缓存来源分布：空结果/无 cache_state 不报错。"""
        from pilotstd.query.engine._report import ReportHandler

        ReportHandler(MagicMockCore())._log_cache_state(  # noqa: SLF001 - 受控单测内部方法
            {0: QueryResult(standard_number="GB/T 1-2020", standard_name="x")}
        )


class MagicMockCore:
    """ReportHandler 需要的极小 core 替身。"""

    use_cache = False
    cache = None
