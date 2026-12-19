"""WIN-ANN Win 使用层整批选源与公告缓存隔离；Web 结果只驻内存，绝不写本地公告表。"""

from __future__ import annotations

import logging
import sys
from typing import Any, Callable, cast

import requests

from ...announcement.local_availability import has_local_announcement_data, local_announcements_updated_at
from ...core.frozen import is_frozen
from ...query.cache_policy import no_announcement_cache
from ...query.models import QueryResult
from ..announce_cache_query import build_cached_result
from .announcement_source import (
    SOURCE_LOCAL,
    SOURCE_NONE,
    SOURCE_WEB,
    choose_announcement_source,
    collect_web_matches,
    web_is_configured,
)

logger = logging.getLogger(__name__)


class AnnouncementBatchUnavailable(RuntimeError):
    """Web 中途断开且本机公告不可用：整批失败，已得部分 Web 结果全部丢弃。"""


class WinAnnouncementBatch:
    """把功能开关解释为一批查询的单一来源；不轮换下载/查询其他流程。"""

    def __init__(self, qs: Any) -> None:
        self._qs = qs
        self._core = qs._core

    @staticmethod
    def is_win_mode() -> bool:
        """冻结 Win exe 或 Windows 源码运行启用新语义；Docker/Web 服务保持旧行为。"""
        return bool(is_frozen() or sys.platform.startswith("win"))

    def _cfg(self, key: str, default: Any = None) -> Any:
        return self._core.cfg.get(key, default)

    def _service(self) -> Any:
        return getattr(self._core, "announce_svc", None) or getattr(self._core, "_announce_svc", None)

    def _local_enabled(self) -> bool:
        return bool(self._cfg("announcement.enabled", False))

    def _web_enabled(self) -> bool:
        return bool(self._cfg("query.use_announcement_match", False))

    def _local_available(self) -> bool:
        return self._local_enabled() and has_local_announcement_data(self._service())

    def _web_enabled_configured(self) -> bool:
        return web_is_configured(self._core.cfg)

    def _local_updated_at(self) -> str:
        return local_announcements_updated_at(self._service())

    def lookup_local_announcement(self, number: str) -> dict[str, Any] | None:
        """本机公告唯一读取入口：直接问本地 AnnounceService，不经过冻结分支 HTTP。"""
        svc = self._service()
        if svc is None:
            return None
        try:
            row = svc.lookup_announcement(number)
        except Exception as exc:  # noqa: BLE001 - 本机缓存坏只按未命中，不让整批实时查询崩溃
            logger.warning("本机公告查询失败 %s: %s", number, exc)  # i18n-allow: 内部运维日志
            return None
        return row if isinstance(row, dict) else None

    def lookup_web_announcement(self, number: str) -> tuple[str, Any]:
        """返回 hit(data)/miss/unavailable/unconfigured；只有明确 HTTP200 found=false 才是 MISS。"""
        if not web_is_configured(self._core.cfg):
            # 缺地址/密钥是未配置，不是 Web 未命中；不能用它触发本机降级。
            return "unconfigured", None
        base = str(self._cfg("query.announcement_url", "") or "").strip().rstrip("/")
        key = str(self._cfg("query.announcement_api_key", "") or "").strip()
        timeout = self._cfg("network.timeout", 30)
        try:
            resp = requests.get(
                f"{base}/api/announce/lookup",
                params={"number": number},
                timeout=timeout,
                headers={"Authorization": f"Bearer {key}"},
            )
            resp.raise_for_status()
            body = resp.json()
        except (requests.exceptions.RequestException, ValueError) as exc:  # 网络/响应异常仅标不可用，绝不冒充 MISS。
            logger.info("Web 公告查询不可用（%s）：%s", number, exc)  # i18n-allow: 内部运维日志
            return "unavailable", None
        if not isinstance(body, dict):  # 非对象响应当作不可用，避免把坏包误判未收录。
            return "unavailable", None
        if body.get("found") and isinstance(body.get("data"), dict):
            return "hit", {"data": body["data"], "cached_at": body.get("cached_at", "")}
        if body.get("found") is False:
            return "miss", None
        return "unavailable", None

    def _numbers(self, items: list[Any]) -> list[str]:
        """还原公告查询使用的完整标准号（含逻辑代号/年份/分部）。"""
        numbers = []
        for p in items:
            part = getattr(p, "part", None)
            part_str = f".{part}" if part else ""
            numbers.append(f"{p.logical_code} {p.number}{part_str}-{p.year}")
        return numbers

    def _engine_only(
        self,
        items: list[Any],
        callback: Callable[[int, Any], None] | None,
        progress: Callable[[int], None] | None,
        site: str | None,
        force_refresh: bool,
    ) -> list[QueryResult]:
        """只走实时引擎并关闭两路公告缓存；用于无公告源或 Web 未命中条目。"""
        with no_announcement_cache():
            return cast(
                "list[QueryResult]",
                self._qs._query_via_engine(
                    items, callback, site=site, force_refresh=force_refresh, progress_callback=progress
                ),
            )

    def _local_then_realtime(
        self,
        items: list[Any],
        numbers: list[str],
        callback: Callable[[int, Any], None] | None,
        progress: Callable[[int], None] | None,
        site: str | None,
        force_refresh: bool,
        simulate_resolved: str | None = None,
    ) -> list[QueryResult]:
        """整批从本机公告取命中；本机未命中的条目才走禁用公告缓存的实时引擎。"""
        results: list[QueryResult | None] = [None] * len(items)
        misses: list[int] = []
        for index, number in enumerate(numbers):
            data = self.lookup_local_announcement(number)
            if data is None:
                misses.append(index)
                continue
            hit = build_cached_result(
                number, data, source_site="local_announcement_match",
                source_label="本机公告数据",  # i18n-allow: 查询结果来源标签
            )
            results[index] = hit
            if callback:
                callback(index, hit)
        miss_items = [items[i] for i in misses]
        miss_map = {mi: original for mi, original in enumerate(misses)}
        mapped_cb = (lambda mi, r: callback(miss_map[mi], r)) if callback else None
        live = self._engine_only(miss_items, mapped_cb, progress, site, force_refresh)
        for mi, result in enumerate(live):
            results[misses[mi]] = result
        used_local = any(results[i] is not None and i not in misses for i in range(len(items)))
        resolved = simulate_resolved or (SOURCE_LOCAL if used_local else SOURCE_NONE)
        self._record(resolved, site)
        return [r for r in results if r is not None]

    def _record(self, source: str, site: str | None) -> None:
        if not site:
            self._core.last_announcement_source = source

    def query(
        self,
        items: list[Any],
        callback: Callable[[int, Any], None] | None,
        progress: Callable[[int], None] | None,
        site: str | None,
        force_refresh: bool,
    ) -> list[QueryResult]:
        """执行 Win 新选源：00/10 本机或实时；01 Web 或实时；11 Web→不可用整批本机。"""
        numbers = self._numbers(items)
        local_enabled = self._local_enabled()
        local_available = self._local_available()
        web_enabled = self._web_enabled()
        web_configured = web_is_configured(self._core.cfg)
        source = choose_announcement_source(
            local_enabled=local_enabled,
            local_available=local_available,
            web_enabled=web_enabled,
            web_configured=web_configured,
        )
        if site:
            source = SOURCE_NONE
        if source == SOURCE_WEB:
            # 先跑完整批 Web 才能决定整批命中；部分结果只驻留 WebBatch，失败时直接清空丢弃。
            batch = collect_web_matches(numbers, self.lookup_web_announcement)
            if batch.unavailable_index is None:
                return self._finish_web(items, numbers, batch, callback, progress, site, force_refresh)
            # i18n-allow: 内部运维日志
            logger.info("Web 公告整批不可用 @%d，丢弃已取回结果，改本机或整批失败", batch.unavailable_index)
            if local_enabled and local_available:
                # 双开中途断：整批重试本机，不把已拿到的 Web 命中混入结果，也不逐条换源。
                return self._local_then_realtime(items, numbers, callback, progress, site, force_refresh)
            if batch.unavailable_index > 0:
                self._record(SOURCE_NONE, site)
                raise AnnouncementBatchUnavailable("Web 公告查询中断且本机公告数据不可用")  # i18n-allow: 内部异常
            # 首次请求就不可达且没有本机数据：按单端首次无数据=没有公告数据，走实时站点。
            self._record(SOURCE_NONE, site)
            return self._engine_only(items, callback, progress, site, force_refresh)
        if source == SOURCE_LOCAL:
            # 纯本机模式只允许本机公告命中；miss 条目走禁公告缓存的实时引擎，绝不查 Web。
            return self._local_then_realtime(items, numbers, callback, progress, site, force_refresh)
        self._record(SOURCE_NONE, site)
        # 00 或 A 开但从未采集/无可用本机数据：无公告数据，全批实时站点。
        return self._engine_only(items, callback, progress, site, force_refresh)

    def _finish_web(
        self,
        items: list[Any],
        numbers: list[str],
        batch: Any,
        callback: Callable[[int, Any], None] | None,
        progress: Callable[[int], None] | None,
        site: str | None,
        force_refresh: bool,
    ) -> list[QueryResult]:
        """Web 整批全可达后 emit 命中并仅对明确 MISS 跑实时；这里不写任何本地公告表。"""
        results: list[QueryResult | None] = [None] * len(items)
        for index, payload in batch.hits.items():
            # 只有整批 Web 全可达后才 emit；只构造成内存 QueryResult，绝不调用 CacheRepository.put。
            hit = build_cached_result(numbers[index], payload["data"])
            results[index] = hit
            if callback:
                callback(index, hit)
        miss_items = [items[i] for i in batch.misses]
        mapped_cb = (lambda mi, r: callback(batch.misses[mi], r)) if callback else None
        live = self._engine_only(miss_items, mapped_cb, progress, site, force_refresh)
        for mi, result in enumerate(live):
            results[batch.misses[mi]] = result
        self._record(SOURCE_WEB, site)
        return [r for r in results if r is not None]
