"""全局聚合搜索（P0 后端编排）——一次查询跨站并行检索、合并去重、按置信度排序。

设计要点（见 `docs/plans/2026-11-26-global-aggregate-search-plan.md`）：
1. **默认开启**（2026-11-29 投产起，`query.aggregate.enabled=true`）；显式关闭时直接返回
   `enabled=False`（API 层 409），不改变现有单站查询链路；
2. **并发闸门**：线程池 + 全局并发上限（默认 4）+ 单站超时（默认 8s）+ 总预算（默认 12s），
   单站失败/超时**不影响整体**（结果里带 `errors` 与逐站耗时）；
3. **按站限速**：同一站点两次调用间隔下限（默认 0.5s），避免聚合放大触发风控；
4. **结果合并**：按标准号归一（`parse_std_number`）去重，同号多站合并为一条并记录 `sources`；
   置信度：查询可解析为编号且命中编号一致 = `exact`，其余 = `keyword`；
5. **可注入**：适配器/路由/配置均可注入（测试与矩阵脚本复用，避免真实网络）。

本模块是纯编排层，不实现站点解析；站点解析仍由各适配器 `_search_candidates()` 负责。
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Any, Callable

from pilotstd.core.std_utils import parse_std_number
from pilotstd.query.aggregation_input import build_stats, detect_query_input, empty_reason
from pilotstd.query.aggregation_models import AggregateItem, AggregateResult, SiteOutcome
from pilotstd.query.aggregation_ranking import (
    CONFIG_SITE_WEIGHTS,
    DEFAULT_SITE_WEIGHTS,
    normalize_site_weights,
    rank_reason,
    rank_sort_key,
    score_item,
)

# 实现分层：候选站点选择（路由/注册顺序）→ 并发执行（线程池 + 超时）→ 合并（归一/去重/排序）。
# 每一层都可注入替身：`routing`（站点顺序）、`adapters`/`adapter_getter`（检索实现）、`config`（开关与参数）。
logger = logging.getLogger(__name__)

# 配置键（`pilotstd/core/config/defaults.py` 同步登记；全部有默认值，缺配置也能工作）
CONFIG_ENABLED = "query.aggregate.enabled"
CONFIG_MAX_CONCURRENCY = "query.aggregate.max_concurrency"
CONFIG_PER_SITE_TIMEOUT = "query.aggregate.per_site_timeout"
CONFIG_MAX_SITES = "query.aggregate.max_sites"
CONFIG_MIN_INTERVAL = "query.aggregate.per_site_min_interval"
CONFIG_TOTAL_BUDGET = "query.aggregate.total_budget"
# 每站结果上限：关键词检索单站可能返回 10-20 条，不截断会让合并结果爆炸（P1）
CONFIG_PER_SITE_LIMIT = "query.aggregate.per_site_limit"
# 关键词查询的候选站点：标准号查询仍走路由链；纯关键词查询路由链不适用（可能只给 1 个特殊站）
CONFIG_KEYWORD_SITES = "query.aggregate.keyword_sites"
LOCAL_SOURCE_LABEL = "公告缓存"  # i18n-allow: API sources 契约标签（用户指定）

_DEFAULTS: dict[str, Any] = {
    # 2026-11-29 投产：与 pilotstd/core/config/defaults.py 的默认值保持一致（默认开启）
    CONFIG_ENABLED: True,
    CONFIG_MAX_CONCURRENCY: 4,
    CONFIG_PER_SITE_TIMEOUT: 8.0,
    CONFIG_MAX_SITES: 6,
    CONFIG_MIN_INTERVAL: 0.5,
    CONFIG_TOTAL_BUDGET: 12.0,
    CONFIG_PER_SITE_LIMIT: 10,
    CONFIG_KEYWORD_SITES: ["std_gov", "csres", "cssn", "dbba", "gongbiaoku", "ahbz"],
    CONFIG_SITE_WEIGHTS: dict(DEFAULT_SITE_WEIGHTS),
}


def _to_float(value: Any, default: float) -> float:
    """配置值转 float；非法值回退默认（配置来自 DB/JSON，不信任类型）。"""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value: Any, default: int) -> int:
    """配置值转 int；非法值回退默认。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _dedupe_key(standard_number: str) -> str:
    """标准号归一键：解析成功用结构化字段，失败回退去空白大写原文。"""
    parsed = parse_std_number(standard_number or "")
    if parsed and parsed.get("code") and parsed.get("number") is not None:
        return "|".join(
            str(parsed.get(name) or "")
            for name in ("code", "number", "part", "num_prefix", "num_suffix", "year")
        )
    return "".join(str(standard_number or "").upper().split())


def _status_key_of(result: Any) -> str:
    """取结果的状态英文键（适配器可能只给中文 status，此处转为键）。"""
    from pilotstd.core.status import STATUS_EN_KEYS, normalize_status

    status = str(getattr(result, "status", "") or "")
    normalized = normalize_status(status) if status else ""
    return STATUS_EN_KEYS.get(normalized, STATUS_EN_KEYS.get(status, "unknown"))


class AggregationService:
    """聚合搜索编排器：候选站点选择 → 并行检索 → 合并去重 → 排序。"""

    def __init__(
        self,
        adapters: list[Any] | None = None,
        routing: Any = None,
        config: Any = None,
        adapter_getter: Callable[[str], Any] | None = None,
        site_order: list[str] | None = None,
        capability_resolver: Callable[[str, str], bool] | None = None,
        local_source: Callable[[str], list[Any]] | None = None,
    ) -> None:
        self._adapter_getter = adapter_getter
        self._adapters: dict[str, Any] = {}
        for adapter in adapters or []:
            site = str(getattr(adapter, "site_name", "") or "")
            if site:
                self._adapters[site] = adapter
        self._routing = routing
        self._config = config
        self._site_order = list(site_order or [])
        # 可下载性判定器（标准号, 来源站）→ bool：API 层注入带 DB 的 capability_service；
        # 未注入时由 `_resolver()` 懒加载，避免 `pilotstd.query` 在模块级反向依赖下载层。
        self._capability_resolver = capability_resolver
        self._local_source = local_source
        self._interval_lock = threading.Lock()
        self._last_call: dict[str, float] = {}

    # ── 配置 ──

    def _cfg(self, key: str) -> Any:
        """读配置项：无配置桩或桩异常时回退内置默认值（聚合不得因配置故障不可用）。"""
        if self._config is None:
            return _DEFAULTS[key]
        try:
            return self._config.get(key, _DEFAULTS[key])
        except Exception:  # noqa: BLE001 - 配置桩异常不得影响查询
            return _DEFAULTS[key]

    @property
    def enabled(self) -> bool:
        """当前是否启用聚合（默认开启；显式关闭时返回 False，不影响单站查询）。"""
        return bool(self._cfg(CONFIG_ENABLED))

    # ── 站点选择 ──

    def _candidate_sites(self, query: str, max_sites: int | None = None) -> list[str]:
        """候选站点：**标准号查询**走路由链；**关键词查询**用 keyword_sites（路由链对关键词不适用）。

        P1 修复（线上冒烟实测）：关键词「压力容器」被路由链选成单个 `njbz365` 且返回 0 条；
        关键词查询应按「站点支持度」选站（矩阵已验证 std_gov/csres/cssn/dbba 等支持关键词模糊）。
        最后按 `max_sites` 截断；路由/配置不可用时退回注册顺序，保证端点不因选站失败而 500。
        """
        limit = max(1, int(max_sites) if max_sites else _to_int(self._cfg(CONFIG_MAX_SITES), 6))
        parsed = parse_std_number(query or "")
        if not (parsed and parsed.get("code")):
            return self._keyword_sites(limit)
        sites: list[str] = []
        if self._routing is not None:
            try:
                chain = self._routing.get_route_chain(query)
                for site in getattr(chain, "sites", []):
                    name = str(getattr(site, "site_name", site) or "")
                    if name:
                        sites.append(name)
            except Exception as exc:  # noqa: BLE001 - 路由故障降级为注册顺序
                logger.warning("aggregate routing failed, fallback to site order: %s", exc)
        if not sites:
            sites = [s for s in self._site_order if s] or list(self._adapters)
        # 去重保序
        unique: list[str] = []
        for name in sites:
            if name not in unique:
                unique.append(name)
        return unique[:limit]

    def _adapter_for(self, site: str) -> Any:
        """取站点适配器（优先注入表，其次工厂）。"""
        if site in self._adapters:
            return self._adapters[site]
        if self._adapter_getter is not None:
            try:
                return self._adapter_getter(site)
            except Exception as exc:  # noqa: BLE001
                logger.warning("aggregate adapter %s unavailable: %s", site, exc)
                return None
        return None

    def _keyword_sites(self, limit: int) -> list[str]:
        """关键词候选站：优先配置的 keyword_sites（只保留已装配适配器），不足时按注册顺序补齐。"""
        configured = self._cfg(CONFIG_KEYWORD_SITES)
        names = [str(n) for n in configured] if isinstance(configured, (list, tuple)) else []
        available = [n for n in names if self._adapter_for(n) is not None]
        if not available:
            available = [s for s in self._site_order if s] or list(self._adapters)
        unique: list[str] = []
        for name in available:
            if name not in unique:
                unique.append(name)
        return unique[:limit]

    def _throttle(self, site: str) -> None:
        """按站最小调用间隔限速（同一进程内重复调用场景；单次查询通常不触发）。"""
        interval = max(0.0, _to_float(self._cfg(CONFIG_MIN_INTERVAL), 0.5))
        if interval <= 0:
            return
        with self._interval_lock:
            last = self._last_call.get(site, 0.0)
            wait_for = last + interval - time.monotonic()
            if wait_for > 0:
                time.sleep(wait_for)
            self._last_call[site] = time.monotonic()

    # ── 单站检索 ──

    def _search_site(self, site: str, query: str) -> tuple[list[Any], SiteOutcome]:
        """在单站检索关键词；异常/超时由调用方兜底，本方法不吞错（返回 outcome）。"""
        adapter = self._adapter_for(site)
        started = time.monotonic()
        if adapter is None:
            return [], SiteOutcome(
                site=site,
                ok=False,
                elapsed_ms=0,
                error="adapter unavailable",
                error_kind="adapter_unavailable",
                detail="adapter unavailable",
            )
        try:
            self._throttle(site)
            rows = adapter._search_candidates(query) or []
            # 每站上限：关键词检索单站可能返回 10-20 条；截断在合并前，避免跨站结果爆炸
            limit = max(1, _to_int(self._cfg(CONFIG_PER_SITE_LIMIT), 10))
            rows = list(rows)[:limit]
            elapsed = int((time.monotonic() - started) * 1000)
            return rows, SiteOutcome(site=site, ok=True, elapsed_ms=elapsed, count=len(rows))
        except Exception as exc:  # noqa: BLE001 - 单站失败隔离，不影响整体
            elapsed = int((time.monotonic() - started) * 1000)
            logger.warning("aggregate site %s failed: %s", site, exc)
            # `error` 保持旧契约（异常类型名）；`detail` 带消息供站点级明细脱敏后展示
            return [], SiteOutcome(
                site=site,
                ok=False,
                elapsed_ms=elapsed,
                error=type(exc).__name__,
                error_kind="timeout" if isinstance(exc, TimeoutError) else "exception",
                detail=f"{type(exc).__name__}: {exc}",
            )

    # ── 合并 ──

    @staticmethod
    def _confidence(query: str, standard_number: str) -> str:
        """置信度：查询可解析且与结果编号一致 = exact，否则 keyword。"""
        parsed = parse_std_number(query or "")
        if not parsed or not parsed.get("code"):
            return "keyword"
        target = "|".join(
            str(parsed.get(name) or "")
            for name in ("code", "number", "part", "num_prefix", "num_suffix", "year")
        )
        return "exact" if _dedupe_key(standard_number) == target else "keyword"

    def _merge(
        self, query: str, batches: list[tuple[str, list[Any]]], site_rank: dict[str, int]
    ) -> list[AggregateItem]:
        """合并去重：同号多站合并 sources；精确命中优先排序。"""
        merged: dict[str, AggregateItem] = {}
        for site, rows in batches:
            for row in rows:
                if row is None or not getattr(row, "standard_number", ""):
                    continue
                if hasattr(row, "is_found") and not row.is_found():
                    continue
                key = _dedupe_key(str(row.standard_number))
                confidence = self._confidence(query, str(row.standard_number))
                item = merged.get(key)
                if item is None:
                    merged[key] = AggregateItem(
                        standard_number=str(row.standard_number).strip(),
                        standard_name=str(getattr(row, "standard_name", "") or ""),
                        status=str(getattr(row, "status", "") or ""),
                        status_key=_status_key_of(row),
                        confidence=confidence,
                        sources=[site],
                    )
                else:
                    if site not in item.sources:
                        item.sources.append(site)
                    if confidence == "exact":
                        item.confidence = "exact"
                    row_name = str(getattr(row, "standard_name", "") or "")
                    if not item.standard_name and row_name:
                        item.standard_name = row_name
                item = merged[key]
                if not item.status:
                    row_status = str(getattr(row, "status", "") or "")
                    if row_status:
                        item.status = row_status
                        item.status_key = _status_key_of(row)
                # 公告字段只取本地公告缓存行；外部 QueryResult 也有 publish_date/abolition_date，
                # 不能把站点元数据当成公告发布日期/废止日期。
                if site == LOCAL_SOURCE_LABEL:
                    for field_name in (
                        "announcement_no",
                        "publish_date",
                        "abolition_date",
                        "announcement_title",
                        "announcement_record_id",
                        "record_id",
                    ):
                        value = getattr(row, field_name, None)
                        if value not in (None, "") and getattr(item, field_name, None) in (None, ""):
                            setattr(item, field_name, value)
        items = list(merged.values())
        # sources 按候选站点顺序排序（路由链顺序），保证同一查询结果稳定可断言
        for item in items:
            item.sources.sort(key=lambda name: site_rank.get(name, len(site_rank)))
        items.sort(key=lambda i: (0 if i.confidence == "exact" else 1, -len(i.sources), i.standard_number))
        return items

    # ── 排序（R7：可解释、稳定、纯函数在 aggregation_ranking）──

    def _resolver(self) -> Callable[[str, str], bool] | None:
        """取可下载性判定器：优先注入；否则懒加载 capability_service（失败降级为不判定）。"""
        if self._capability_resolver is not None:
            return self._capability_resolver
        try:
            from pilotstd.download.capability_service import resolve as resolve_capability
        except Exception as exc:  # noqa: BLE001 - 能力服务不可用不得影响聚合查询
            logger.warning("aggregate capability service unavailable: %s", exc)
            return None

        def resolver(number: str, source_site: str) -> bool:
            return bool(resolve_capability(number, source_site).downloadable)

        return resolver

    def _rank(self, items: list[AggregateItem]) -> list[AggregateItem]:
        """给每条结果打分并稳定排序；能力判定异常只降级为「不加分」，不丢结果、不抛错。"""
        weights = normalize_site_weights(self._cfg(CONFIG_SITE_WEIGHTS))
        resolver = self._resolver()
        for item in items:
            downloadable = False
            if resolver is not None:
                source_site = item.sources[0] if item.sources else ""
                try:
                    downloadable = bool(resolver(item.standard_number, source_site))
                except Exception as exc:  # noqa: BLE001 - 单条判定失败不得中断聚合
                    logger.warning("aggregate capability check failed for %s: %s", item.standard_number, exc)
            item.rank_score = score_item(
                status_key=item.status_key,
                confidence=item.confidence,
                sources=item.sources,
                downloadable=downloadable,
                weights=weights,
            )
            item.rank_reason = rank_reason(
                status_key=item.status_key, sources=item.sources, downloadable=downloadable
            )
        items.sort(key=lambda i: rank_sort_key(i.rank_score, i.standard_number))
        return items

    # ── 入口 ──

    def search(self, query: str, max_sites: int | None = None) -> AggregateResult:
        """执行一次聚合检索（显式关闭时直接返回 `enabled=False`，不发任何网络请求）。"""
        # 输入上限：超长关键词会让部分站点进入极慢检索（压测实测 2000 字符 → 单站 21s）；
        # 截断到 200 字符（正常标准号/关键词远小于此），并在 API 层同样限制（400/422 可读）。
        query = str(query or "").strip()[:200]
        started = time.monotonic()
        # 输入形态在检索前识别：`number` 提供规范化编号（精确匹配键），`keyword`/`mixed` 保留原文
        query_input = detect_query_input(query)
        if not self.enabled:
            return AggregateResult(
                query=query,
                enabled=False,
                query_kind=query_input.kind,
                normalized_query=query_input.normalized_query,
            )
        sites = self._candidate_sites(query, max_sites)
        per_site_timeout = max(0.1, _to_float(self._cfg(CONFIG_PER_SITE_TIMEOUT), 8.0))
        total_budget = max(per_site_timeout, _to_float(self._cfg(CONFIG_TOTAL_BUDGET), 12.0))
        concurrency = min(max(1, _to_int(self._cfg(CONFIG_MAX_CONCURRENCY), 4)), max(1, len(sites)))

        outcomes: list[SiteOutcome] = []
        batches: list[tuple[str, list[Any]]] = []
        site_rank = {name: idx for idx, name in enumerate(sites)}
        # 硬总预算：**不用** `with ThreadPoolExecutor`（退出会 join 慢线程，实测超长查询 21s 超预算）。
        # wait 超时后取消未开始的 future，再 shutdown(wait=False) 立即返回；仍在跑的单站线程
        # 在后台自然结束（结果丢弃、异常被 worker 吞并记日志），保证 API 墙钟 ≈ 总预算。
        pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="agg")
        futures: dict[Future[tuple[list[Any], SiteOutcome]], str] = {}
        try:
            for site in sites:
                futures[pool.submit(self._search_site, site, query)] = site
            done, pending = wait(futures, timeout=min(total_budget, per_site_timeout * 2))
            for future in done:
                rows, outcome = future.result()
                batches.append((outcome.site, rows))
                outcomes.append(outcome)
            for future in pending:
                future.cancel()
                site = futures[future]
                outcomes.append(
                    SiteOutcome(
                        site=site,
                        ok=False,
                        elapsed_ms=int(per_site_timeout * 1000),
                        error="timeout",
                        error_kind="timeout",
                        detail="timeout",
                    )
                )
        finally:
            for future in futures:
                future.cancel()
            pool.shutdown(wait=False, cancel_futures=True)

        self._append_local(query, batches, outcomes, site_rank)

        outcomes.sort(key=lambda o: o.site)
        # 合并顺序固定（按站点名）⇒ 同一查询多次调用时 sources[] 顺序稳定（API 契约可断言）
        batches.sort(key=lambda batch: batch[0])
        # 精确匹配用规范化查询：`number` 形态下大小写/空白变体归一后与结果编号比较
        items = self._merge(query_input.normalized_query, batches, site_rank)
        # 排序前后对比：旧顺序（合并后置信度/来源数/标准号）→ 新顺序（rank_score/标准号）
        before_order = [item.standard_number for item in items]
        items = self._rank(items)
        after_order = [item.standard_number for item in items]
        elapsed = int((time.monotonic() - started) * 1000)
        # stats 保持旧键并新增 sites_detail；reason 是空结果/部分失败的归因机器键
        stats = build_stats(outcomes, len(items), before_order, after_order)
        reason = empty_reason(stats["sites_total"], stats["sites_failed"], stats["items"])
        return AggregateResult(
            query=query,
            enabled=True,
            items=items,
            sites=outcomes,
            elapsed_ms=elapsed,
            stats=stats,
            query_kind=query_input.kind,
            normalized_query=query_input.normalized_query,
            reason=reason,
        )

    def _append_local(
        self,
        query: str,
        batches: list[tuple[str, list[Any]]],
        outcomes: list[SiteOutcome],
        site_rank: dict[str, int],
    ) -> None:
        """本地公告缓存命中并入批次/站点摘要；本地源异常只降级不阻断外部结果。"""
        if self._local_source is None:
            return
        try:
            local_rows = list(self._local_source(query) or [])
        except Exception as exc:  # noqa: BLE001 - 本地源失败不得阻断外部聚合
            logger.warning("aggregate local source failed: %s", exc)
            return
        local_rows = [
            row for row in local_rows
            if row is not None and str(getattr(row, "standard_number", "") or "")
        ]
        if not local_rows:
            return
        batches.append((LOCAL_SOURCE_LABEL, local_rows))
        outcomes.append(SiteOutcome(site=LOCAL_SOURCE_LABEL, ok=True, elapsed_ms=0, count=len(local_rows)))
        site_rank[LOCAL_SOURCE_LABEL] = len(site_rank)
