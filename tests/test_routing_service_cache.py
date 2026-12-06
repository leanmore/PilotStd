# tests/test_routing_service_cache.py
"""路由服务单例 mtime 热加载 + QuotaManager 站点集对齐（0.271.0 能力书回写 P0）。

覆盖（全部临时 YAML，零网络）：
- mtime/size 变化 → 锁内重建；未变 → 同一实例（不重读文件）；
- 显式 `reload_routing_service(force=True)` 强制重建、`reload_if_changed()` 返回是否重建；
- 重建失败保留旧对象 + logger.error（查询不因能力书写坏中断）；
- 配额按站点集对齐：保留现有站点已用计数、新站点初始 0、删除站点清理；
- 并发重建只构建一次（锁内双检）；
- 「每次新建」读取方回归：`aggregate_factory._routing_service` 与
  `docker/api/query_aggregate._build_service` 天然看到最新文件（不缓存）。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import yaml

import pilotstd.query.routing.router_v2 as router_v2
from pilotstd.query.routing import service_cache


def _site(site_id: str, *, batch_limit: int = 10, types: tuple[str, ...] = ("GB",)) -> dict:
    """构造最小合法站点条目（`load_capabilities` 只读旧字段，`.get` 容错）。"""
    return {
        "site_id": site_id,
        "classification": {"level1": "特色", "level2": "按标准类型区分"},
        "capabilities": {
            "supported_types": list(types),
            "industries": [],
            "is_international": False,
            "search_reliability": "high",
        },
        "constraints": {"batch_limit": batch_limit},
        "status": {"historical_hit_rate": 0.0},
    }


def _write_book(path: Path, sites: list[dict]) -> None:
    """写最小能力书（PyYAML dump，够 RouterEngine 使用）。"""
    path.write_text(
        yaml.safe_dump({"schema_version": "3.0", "sites": sites}, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def _bump_mtime(path: Path) -> None:
    """把 mtime_ns 前移，保证缓存键必变（Windows 文件系统分辨率兜底）。"""
    current = path.stat().st_mtime_ns
    stamp = time.time_ns()
    os.utime(path, ns=(current + 1_000_000, max(current, stamp)))


@pytest.fixture(autouse=True)
def _isolate_singleton():
    """每个用例前后清空进程级单例，避免跨用例串味。"""
    service_cache.reset_routing_service()
    yield
    service_cache.reset_routing_service()


@pytest.fixture()
def book(tmp_path: Path) -> Path:
    """初始能力书：std_gov（GB，配额 10）+ 特色站 mee（HJ）。"""
    path = tmp_path / "site_capabilities.yaml"
    _write_book(path, [_site("std_gov", batch_limit=10), _site("mee", types=("HJ",))])
    return path


class TestMtimeReload:
    def test_get_reuses_instance_when_unchanged(self, book: Path, monkeypatch) -> None:
        """键未变：返回同一实例，且不再调用 load_capabilities（不重读 YAML）。"""
        calls: list[str] = []
        original = router_v2.load_capabilities

        def counting(path: str):
            calls.append(path)
            return original(path)

        monkeypatch.setattr(router_v2, "load_capabilities", counting)
        first = service_cache.get_routing_service(str(book))
        assert len(calls) == 1
        assert service_cache.get_routing_service(str(book)) is first
        assert len(calls) == 1, "缓存键未变时不得重建/重读能力书"

    def test_mtime_change_rebuilds(self, book: Path) -> None:
        """能力书 mtime/size 变化 → 下一次 get 重建，站点集跟着变。"""
        first = service_cache.get_routing_service(str(book))
        assert {site.site_id for site in first.capabilities} == {"std_gov", "mee"}
        _write_book(book, [_site("std_gov", batch_limit=10), _site("new_site", types=("DB",))])
        _bump_mtime(book)
        second = service_cache.get_routing_service(str(book))
        assert second is not first
        assert {site.site_id for site in second.capabilities} == {"std_gov", "new_site"}

    def test_force_reload_returns_new_instance(self, book: Path) -> None:
        """force=True 即使键未变也重建（维护 op apply 后的确定性入口）。"""
        first = service_cache.get_routing_service(str(book))
        second = service_cache.reload_routing_service(str(book), force=True)
        assert second is not first
        assert service_cache.get_routing_service(str(book)) is second

    def test_reload_if_changed_reports_change(self, book: Path) -> None:
        service_cache.get_routing_service(str(book))
        assert service_cache.reload_if_changed(str(book)) is False, "键未变不应重建"
        _write_book(book, [_site("std_gov", batch_limit=99)])
        _bump_mtime(book)
        assert service_cache.reload_if_changed(str(book)) is True

    def test_reload_failure_keeps_previous_instance(self, book: Path, monkeypatch, caplog) -> None:
        """能力书写坏：get 保留旧对象并 logger.error；不会把查询链打挂。"""
        first = service_cache.get_routing_service(str(book))
        original = router_v2.load_capabilities

        def broken(_path: str):
            raise yaml.YAMLError("synthetic corrupt capability book")

        monkeypatch.setattr(router_v2, "load_capabilities", broken)
        _write_book(book, [_site("std_gov")])
        _bump_mtime(book)
        with caplog.at_level(logging.ERROR, logger="pilotstd.query.routing.service_cache"):
            second = service_cache.get_routing_service(str(book))
        assert second is first, "重建失败必须回退旧对象"
        assert any("reload failed" in record.message for record in caplog.records)
        monkeypatch.setattr(router_v2, "load_capabilities", original)

    def test_explicit_reload_failure_raises_and_keeps_singleton(self, book: Path, monkeypatch) -> None:
        """维护 op 用的 reload 语义：失败必须抛出（op 据此回滚文件），旧单例不变。"""
        first = service_cache.get_routing_service(str(book))

        def broken(_path: str):
            raise yaml.YAMLError("synthetic")

        monkeypatch.setattr(router_v2, "load_capabilities", broken)
        with pytest.raises(yaml.YAMLError):
            service_cache.reload_routing_service(str(book), force=True)
        assert service_cache.get_routing_service(str(book)) is first

    def test_concurrent_rebuild_builds_once(self, book: Path, monkeypatch) -> None:
        """并发调用 get：锁内双检，只构建一次（不重复读大 YAML）。"""
        calls: list[int] = []
        original = router_v2.load_capabilities

        def slow(path: str):
            calls.append(1)
            time.sleep(0.05)
            return original(path)

        monkeypatch.setattr(router_v2, "load_capabilities", slow)
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _i: service_cache.get_routing_service(str(book)), range(4)))
        assert len(calls) == 1, f"并发首次构建应只读一次，实际 {len(calls)}"
        assert len({id(result) for result in results}) == 1


class TestQuotaAlignment:
    def test_quota_state_aligned_by_site_set(self, book: Path) -> None:
        """reload 后：存量站点保留已用计数、新站点 0、删除站点清理。"""
        first = service_cache.get_routing_service(str(book))
        assert first.consume_quota("std_gov") is True
        assert first.consume_quota("std_gov") is True
        assert first.consume_quota("mee") is True
        _write_book(
            book,
            [
                _site("std_gov", batch_limit=10),
                _site("new_site", types=("DB",)),
            ],
        )
        _bump_mtime(book)
        second = service_cache.get_routing_service(str(book))
        assert second is not first
        assert second.quota._used["std_gov"] == 2, "现有站点已用配额必须保留（不被 reload 清零）"
        assert second.quota._used["new_site"] == 0, "新站点初始化默认配额"
        assert "mee" not in second.quota._used, "删除站点的配额状态必须清理"
        assert second.quota.consume("new_site") is True

    def test_quota_reset_when_path_changes(self, book: Path, tmp_path: Path) -> None:
        """显式切换能力书路径：旧路径配额状态不得带到新配置。"""
        first = service_cache.get_routing_service(str(book))
        first.consume_quota("std_gov")
        other = tmp_path / "other_book.yaml"
        _write_book(other, [_site("std_gov", batch_limit=10)])
        second = service_cache.get_routing_service(str(other))
        assert second is not first
        assert second.quota._used["std_gov"] == 0


class TestFreshReaders:
    """「每次新建」的读取方不做缓存，天然看到最新能力书（回归）。"""

    def test_aggregate_factory_builds_fresh_service(self, book: Path) -> None:
        from pilotstd.platform.aggregate_factory import _routing_service

        first = _routing_service(book)
        _write_book(book, [_site("std_gov", batch_limit=10)])
        _bump_mtime(book)
        second = _routing_service(book)
        assert first is not None and second is not None and first is not second

    def test_server_aggregate_reads_latest_book(self, book: Path, monkeypatch) -> None:
        from types import SimpleNamespace

        import docker.api.query_aggregate as query_aggregate

        monkeypatch.setattr(query_aggregate, "_CAPABILITIES", book)
        mgr = SimpleNamespace(query_engine=None, cfg=None, db=None)
        service = query_aggregate._build_service(mgr)
        assert service._routing is not None
        assert "std_gov" in service._routing.get_route_chain("GB/T 1.1-2020").sites
        _write_book(book, [_site("mee", types=("HJ",))])
        _bump_mtime(book)
        service2 = query_aggregate._build_service(mgr)
        assert "std_gov" not in service2._routing.get_route_chain("GB/T 1.1-2020").sites


def test_reset_helper_clears_singleton(book: Path) -> None:
    first = service_cache.get_routing_service(str(book))
    service_cache.reset_routing_service()
    second = service_cache.get_routing_service(str(book))
    assert second is not first, "reset 后应重新构建（测试隔离入口）"


def test_thread_safe_quota_consumption(book: Path) -> None:
    """配额消费仍原子（reload 改动不得破坏线程安全契约）。"""
    service = service_cache.get_routing_service(str(book))
    results: list[bool] = []
    lock = threading.Lock()

    def consume() -> None:
        value = service.consume_quota("mee")
        with lock:
            results.append(value)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(lambda _i: consume(), range(20)))
    assert sum(results) == 10, "batch_limit 10 的站点在并发下只能成功消费 10 次"
