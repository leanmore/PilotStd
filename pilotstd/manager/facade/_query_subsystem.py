# 模块：项目/管理器/门面/_查询_脚本
"""QuerySubsystem — 查询执行 + 报告统计的组合类。

原 _QueryExecMixin + _QueryReportMixin，合并为独立类（组合注入到 QueryHandler）。
交叉调用原来通过 MRO（self._classify_after_query 等），现在同一 self 上直接调用。
模块依赖: requests (HTTP), core.std_utils (分类), query.models (数据类)
"""

# 设计决策:为何不拆为+两个类？
# 两个原之间存在单向交叉调用(__查询→___查询/__查询_)，
# 拆分会引入循环依赖或额外的回调注册。合并保持内聚性。

from __future__ import annotations

import logging
from typing import Any, Callable, cast

import requests

from pilotstd.core import status as status_dict
from pilotstd.core.frozen import is_frozen
from pilotstd.core.status import Status

from ...core.notification.batch import ensure_batch_key
from ...core.notification.context import NotificationContext
from ...core.std_utils import GB_CODES, classify_std_code
from ...query.models import RESULT_KIND_SITE_FAILED, RESULT_KIND_UNRECOGNIZED, BatchQueryStats, QueryResult
from ...query.result_meta import apply_pipeline_input_meta
from ..announce_cache_query import build_cached_result
from ._query_notify import build_query_failed_payloads, build_query_summary_plan

logger = logging.getLogger(__name__)


class QuerySubsystem:
    """查询执行与报告统计。组合注入到 QueryHandler。"""

    # 原定义在上的类常量
    _CAT_LABEL = {
        "gb": "国标",
        "industry": "行业标准",
        "db": "地方标准",
        "iso_iec": "国际标准",
        "foreign": "国外标准",
        "group": "团体标准",
        "enterprise": "企业标准",
    }

    _PENDING_REASONS = {
        "older": "站点仅有更旧版本，未找到对应年份",
        "newer": "站点版本比本地文件更新",
        "code_only": "站点仅匹配到代号，标准号/年份不一致",
        "mismatch": "站点返回的标准名称与文件名不匹配",
    }

    _GB_CODES = GB_CODES
    _EXPIRE_STATUSES = status_dict.ABOLISHED_STATUSES

    def __init__(self, core):
        self._core = core

    def _win_batch(self) -> Any:
        """惰性持有 Win 公告整批编排器；旧 Web/Docker 路径不实例化也不受影响。"""
        batch = getattr(self, "_win_announcement_batch", None)
        if batch is None:
            from ._win_announcement_query import WinAnnouncementBatch

            batch = WinAnnouncementBatch(self)
            self._win_announcement_batch = batch
        return batch

    def get_announcement_source_state(self) -> dict[str, Any]:
        """界面读取当前选源/本机更新时间/Web未配置所需状态（不触发网络或抓取）。"""
        batch = self._win_batch()
        web_enabled = batch._web_enabled()
        return {
            "source": getattr(self._core, "last_announcement_source", "none"),
            "web_unconfigured": web_enabled and not batch._web_enabled_configured(),
            "local_enabled": batch._local_enabled(),
            "local_available": batch._local_available(),
            "local_updated_at": batch._local_updated_at(),
        }

    # ══════════════════════════════════════════════════════════ 分隔
    # 原_方法
    # ══════════════════════════════════════════════════════════ 分隔

    def _query_announcement_match(self, standard_number: str) -> dict[str, Any] | None:
        """查公告缓存：服务端直接读本地库；Win 冻结 exe 保留对端 HTTP 通道。"""
        if not is_frozen():
            return self._query_announcement_match_local(standard_number)
        # Windows 端复用群晖已抓取缓存：显式保留 query.announcement_url/api_key 的 HTTP 路径
        base_url = self._core.cfg.get("query.announcement_url", "http://localhost:9028")
        timeout = self._core.cfg.get("network.timeout", 30)
        api_key = self._core.cfg.get("query.announcement_api_key", "")
        if not api_key or not api_key.strip():
            return None
        url = f"{base_url.rstrip('/')}/api/announce/lookup"
        headers = {"Authorization": f"Bearer {api_key}"}
        try:
            resp = requests.get(url, params={"number": standard_number}, timeout=timeout, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        except requests.exceptions.Timeout:
            logger.info("公告缓存查询：%s → 超时，降级到实时网络查询", standard_number)
            return None
        except requests.exceptions.ConnectionError as e:
            logger.info("公告缓存查询：%s → 连接失败（%s），降级到实时网络查询", standard_number, e)
            return None
        except (requests.exceptions.RequestException, ValueError) as e:
            logger.info("公告缓存查询：%s → 异常（%s），降级到实时网络查询", standard_number, e)
            return None

        if body.get("found"):
            logger.info("公告缓存查询：%s → 命中", standard_number)
            return {"data": body["data"], "cached_at": body.get("cached_at", "")}
        logger.info("公告缓存查询：%s → 未命中", standard_number)
        return None

    def _query_announcement_match_local(self, standard_number: str) -> dict[str, Any] | None:
        """服务端本地公告查询：不 HTTP 调自己，不需要 query.announcement_url/api_key。"""
        svc = getattr(self._core, "announce_svc", None) or getattr(self._core, "_announce_svc", None)
        if svc is None:
            return None
        try:
            row = svc.lookup_announcement(standard_number)
        except Exception as exc:  # noqa: BLE001 - 本地缓存失败只降级到实时查询
            logger.warning("公告缓存本地查询失败: %s → %s", standard_number, exc)  # i18n-allow: 内部运维日志
            return None
        if not row:
            logger.info("公告缓存查询：%s → 未命中（本地）", standard_number)  # i18n-allow: 内部运维日志
            return None
        if not isinstance(row, dict):
            return None
        logger.info("公告缓存查询：%s → 命中（本地）", standard_number)  # i18n-allow: 内部运维日志
        return {"data": row, "cached_at": row.get("fetched_at", "")}

    @staticmethod
    def _build_result_from_cache(standard_number: str, cache_data: dict[str, Any]) -> QueryResult:
        """从 Web 公告缓存数据构建 QueryResult。"""
        return build_cached_result(standard_number, cache_data)

    def _query_via_cache(
        self,
        items: list[Any],
        result_callback: Callable[[int, Any], None] | None,
        progress_callback: Callable[[int], None] | None = None,
    ) -> list[QueryResult]:
        """公告缓存优先模式：先查 Web 缓存，未命中降级到实时引擎。"""
        cache_hit_map: dict[int, QueryResult] = {}
        miss_indices: list[int] = []
        miss_items: list[Any] = []

        for i, p in enumerate(items):
            part = getattr(p, "part", None)
            part_str = f".{part}" if part else ""
            std_num = f"{p.logical_code} {p.number}{part_str}-{p.year}"
            cache_hit = self._query_announcement_match(std_num)
            if cache_hit:
                cache_hit_map[i] = self._build_result_from_cache(std_num, cache_hit["data"])
                if result_callback:
                    result_callback(i, cache_hit_map[i])
            else:
                miss_indices.append(i)
                miss_items.append(p)

        _placeholder = QueryResult(standard_number="")
        results: list[QueryResult] = [_placeholder] * len(items)
        for i, r in cache_hit_map.items():
            results[i] = r

        if miss_items:
            miss_tuples = [
                (
                    p.logical_code,
                    p.number,
                    p.year,
                    p.std_name or "",
                    getattr(p, "part", None),
                    getattr(p, "num_prefix", ""),
                    getattr(p, "num_suffix", ""),
                    getattr(p, "source_path", ""),
                )
                for p in miss_items
            ]

            # 闭包：将_映射回原始索引，回填到列表
            def _fallback_callback(miss_idx: int, r: QueryResult) -> None:
                """未命中缓存时降级到实时引擎，将结果回填到正确位置。"""
                r.source = "live_fallback"
                orig_idx = miss_indices[miss_idx]
                results[orig_idx] = r
                if result_callback:
                    result_callback(orig_idx, r)

            engine_results = self._core.query_engine.query_standards(
                miss_tuples,
                result_callback=_fallback_callback,
                progress_callback=progress_callback,
            )
            for j, r in enumerate(engine_results):
                orig_idx = miss_indices[j]
                if results[orig_idx] is _placeholder:
                    r.source = "live_fallback"
                    results[orig_idx] = r

        for i in range(len(results)):
            if results[i] is _placeholder:
                p = items[i]
                part_str = f".{getattr(p, 'part', '')}" if getattr(p, "part", None) else ""
                results[i] = QueryResult(
                    standard_number=f"{p.logical_code} {p.raw_number or str(p.number)}{part_str}-{p.year}",
                    error_message="查询未执行",
                    result_kind=RESULT_KIND_SITE_FAILED,
                )
        return results

    def _query_via_engine(
        self,
        items: list[Any],
        result_callback: Callable[[int, Any], None] | None,
        site: str | None = None,
        force_refresh: bool = False,
        progress_callback: Callable[[int], None] | None = None,
    ) -> list[QueryResult]:
        """直接调用 QueryEngine 查询（无公告缓存的默认路径）。"""
        parsed_tuples = [
            (
                p.logical_code,
                p.number,
                p.year,
                p.std_name or "",
                p.part,
                getattr(p, "num_prefix", ""),
                getattr(p, "num_suffix", ""),
            )
            for p in items
        ]
        return self._core.query_engine.query_standards(  # type: ignore[no-any-return]
            parsed_tuples,
            result_callback=result_callback,
            progress_callback=progress_callback,
            preferred_site=site,
            force_refresh=force_refresh,
        )

    def _finalize_query(
        self,
        items: list[Any],
        results: list[QueryResult],
        context: NotificationContext | None = None,
    ) -> tuple[list[QueryResult], BatchQueryStats]:
        """统计 + 分类路由 + 待确认持久化 + 四分类通知（通知计划见 `_query_notify`）。"""
        ctx = context or NotificationContext(scope="system")
        # 0.246.0：管道查询同样按**条目下标**回填 `input_kind`/`raw_input`——此前引擎结果
        # 只有标准号，API/GUI 拿不到输入形态（与 `query_by_numbers` 同一对齐思路）。
        apply_pipeline_input_meta(items, results)
        # 通知聚合 B1 · E1：**一次批量查询 = 一个批次**。批次键让本次查询汇总通知走①批次键
        # （`correlation_id × notify_event`）收敛成一条；为空则退化 ②日常键（按实体分组）。
        # 外层若有导入上下文（batch_scope）则共用其键 ⇒ 与下载/规范化/存档合成一条。
        query_batch_key = ensure_batch_key("qry")
        self._core.query_results = results
        # 统计口径单一来源（BatchQueryStats.from_results），与按号查询入口共用同一套规则
        stats = BatchQueryStats.from_results(results)

        # 只有 site_failed（网络/鉴权/配额/响应异常）才逐条发 error；未收录/未识别不发
        try:
            if self._core.notification_mgr:
                for payload in build_query_failed_payloads(results):
                    self._core.notification_mgr.send_event("query_failed", payload, context=ctx)
        # 逐条 query_failed 提醒发送失败只告警，不让通知故障打断后续的分类、待确认登记和汇总；代价是用户漏收失败明细。
        # 整个 for 循环共用一个 try：一旦某条 send_event 抛错，本轮剩余的失败明细提醒也会被跳过，随后仍会尝试发汇总。
        except Exception as e:
            logger.warning("查询失败通知发送失败: %s", e)

        # 未识别结果的 standard_number 是用户原文、不是可查询实体 ⇒ 不参与分类路由
        queryable_results = [r for r in results if r.resolved_kind() != RESULT_KIND_UNRECOGNIZED]
        self._classify_after_query(items[: len(queryable_results)], queryable_results)
        if self._core.pending_list:
            self.record_pending(self._core.pending_list)
        self._report_query_summary(stats, items, results)

        try:
            if self._core.notification_mgr:
                plan = build_query_summary_plan(stats, results, query_batch_key, len(self._core.pending_list))
                if plan.event == "query_empty":
                    self._core.notification_mgr.send_event("query_empty", plan.payload, context=ctx)
                else:
                    self._core.notification_mgr.send_event("batch_query_summary", plan.payload, context=ctx)
        # 查询结果与 stats 已生成并会在下方返回，通知只是汇总提醒；发送异常只告警，不把已完成查询报失败。
        # 代价是用户漏收 batch_query_summary 或 query_empty 提醒，结果仍可从前端返回值读到。
        except Exception as e:
            logger.warning("查询汇总通知发送失败: %s", e)
        return results, stats

    def query(
        self,
        parsed_list: list[Any] | None = None,
        force_refresh: bool = False,
        progress_callback: Callable[[int, int], None] | None = None,
        result_callback: Callable[[int, Any], None] | None = None,
        site: str | None = None,
        _adapter: Any = None,
        context: NotificationContext | None = None,
    ) -> tuple[list[QueryResult], BatchQueryStats]:
        """批量查询标准的有效性状态。"""
        items = parsed_list or self._core.parsed_results
        self._core.queried_items = items
        total = len(items)
        engine_progress: Callable[[int], None] | None = None
        if progress_callback and total > 0:

            def _engine_progress(count: int) -> None:
                progress_callback(count, total)

            engine_progress = _engine_progress

        from ._win_announcement_query import WinAnnouncementBatch

        if WinAnnouncementBatch.is_win_mode():
            results = self._win_batch().query(
                items, result_callback, engine_progress, site, force_refresh
            )
        # 非 Win 旧路径保持原行为；仅 Win 分支才走整批选源，避免影响 Docker/Web 服务。
        elif site or not self._core.cfg.get("query.use_announcement_match", False):
            results = self._query_via_engine(
                items,
                result_callback,
                site=site,
                force_refresh=force_refresh,
                progress_callback=engine_progress,
            )
        else:
            results = self._query_via_cache(items, result_callback, progress_callback=engine_progress)

        return self._finalize_query(items, results, context)

    def query_stream(
        self,
        parsed_list: list[Any],
        on_progress: Callable[[int, int], None] | None = None,
        on_result: Callable[[int, Any], None] | None = None,
        site: str | None = None,
        force_refresh: bool = False,
        context: NotificationContext | None = None,
    ) -> tuple[list[QueryResult], BatchQueryStats]:
        """流式查询（线程安全），包装 query() 提供流式回调接口。"""
        return self.query(
            parsed_list=parsed_list,
            force_refresh=force_refresh,
            progress_callback=on_progress,
            result_callback=on_result,
            site=site,
            context=context,
        )

    # ══════════════════════════════════════════════════════════ 分隔
    # 原_方法
    # ══════════════════════════════════════════════════════════ 分隔

    def _report_category_breakdown(self, items: list[Any], results: list[QueryResult]) -> None:
        """按标准类型分组统计：国标/行业/地方/国际/国外，含待确认计数。"""
        cats: dict[str, dict[str, int]] = {}
        for p, r in zip(items, results):
            cat = self._CAT_LABEL.get(classify_std_code(p.logical_code), Status.UNKNOWN.value)
            if cat not in cats:
                cats[cat] = {"total": 0, "found": 0, "pending": 0}
            cats[cat]["total"] += 1
            if r.is_found():
                cats[cat]["found"] += 1
        pending_set = set(id(p) for p in self._core.pending_list)
        for p in items:
            cat = self._CAT_LABEL.get(classify_std_code(p.logical_code), Status.UNKNOWN.value)
            if id(p) in pending_set:
                cats[cat]["pending"] += 1

        for cat in ("国标", "行业标准", "地方标准", "国际标准", "国外标准", Status.UNKNOWN.value):
            c = cats.pop(cat, None)
            if c is None:
                continue
            pct = c["found"] / max(c["total"], 1) * 100
            parts = [f"{cat}: {c['found']}/{c['total']} 找到 ({pct:.1f}%)"]
            if c["pending"]:
                parts.append(f"其中 {c['pending']} 待确认")
            logger.info("  " + ", ".join(parts))
        for cat, c in cats.items():
            pct = c["found"] / max(c["total"], 1) * 100
            logger.info(
                "  %s: %d/%d 找到 (%.1f%%)%s",
                cat,
                c["found"],
                c["total"],
                pct,
                f"，其中 {c['pending']} 待确认" if c["pending"] else "",
            )

    def _report_download_queue(self, items: list[Any], results: list[QueryResult]) -> None:
        """统计下载队列：采标跳过、国外/国际无下载源、废止标记、待确认。"""
        dl = len(self._core.download_list)
        expire = len(self._core.expire_list)
        pending = len(self._core.pending_list)
        adopted_skip = 0
        foreign_skip = 0
        for p, r in zip(items, results):
            if not r.is_found():
                continue
            if getattr(r, "is_adopted", False):
                adopted_skip += 1
            else:
                cat = classify_std_code(p.logical_code)
                if cat in ("foreign", "iso_iec"):
                    foreign_skip += 1
        reason_parts = []
        if adopted_skip:
            reason_parts.append(f"{adopted_skip} 条因采标无法下载")
        if foreign_skip:
            reason_parts.append(f"{foreign_skip} 条因国外/国际标准无国内下载源")
        reason_str = "；".join(reason_parts) if reason_parts else "无可下载项"
        logger.info("  进入下载队列: %d, 标记废止: %d, 待确认: %d  (%s)", dl, expire, pending, reason_str)

    def _report_query_summary(self, stats: BatchQueryStats, items: list[Any], results: list[QueryResult]) -> None:
        """输出查询阶段汇总报告。"""
        n = len(items)
        logger.info("查询完成: %d/%d 找到 (%.1f%%)", stats.found, n, stats.found / max(n, 1) * 100)
        logger.info("%d 精确匹配", stats.exact)
        self._report_category_breakdown(items, results)

        pending_by_reason: dict[str, int] = {}
        for r in results:
            ms = getattr(r, "match_status", "") or ""
            if ms == "exact" or not ms:
                continue
            pending_by_reason[ms] = pending_by_reason.get(ms, 0) + 1
        if pending_by_reason:
            logger.info("  待确认 %d 条:", sum(pending_by_reason.values()))
            for ms, cnt in sorted(pending_by_reason.items(), key=lambda x: -x[1]):
                reason = self._PENDING_REASONS.get(ms, ms)
                logger.info("    %s: %d 条  (%s)", ms, cnt, reason)

        site_count: dict[str, int] = {}
        for r in results:
            site = getattr(r, "source_site", "") or ""
            if site and r.is_found():
                site_count[site] = site_count.get(site, 0) + 1
        if site_count:
            parts = [f"{s}={c}" for s, c in sorted(site_count.items(), key=lambda x: -x[1])]
            logger.info("  站点贡献: %s", "  ".join(parts))
        self._report_download_queue(items, results)

    @staticmethod
    def _parse_std_number(standard_number: str) -> tuple[str | None, int | None]:
        """从标准号字符串中提取代号和序号。"""
        from ..classifier import QueryClassifier

        return QueryClassifier.parse_std_number(standard_number)

    def _classify_after_query(self, parsed_list: list[Any], query_results: list[QueryResult]) -> None:
        """查询后分类：委托 classifier 统一分堆。"""
        self._core.classifier.classify(
            query_results,
            parsed_list,
            self._core.download_list,
            self._core.expire_list,
            self._core.pending_list,
            notification_mgr=self._core.notification_mgr,
        )

    def _resolve_replaces(self, standard_number: str) -> str:
        """跨站点补查替代关系。"""
        return cast(str, self._core.classifier.resolve_replaces(standard_number))

    # ══════════════════════════════════════════════════════════ 分隔
    # 原上的方法（被__查询调用）
    # ══════════════════════════════════════════════════════════ 分隔

    def record_pending(self, pending_items: list[Any]) -> None:
        """待确认清单持久化。"""
        self._core.pending_svc.record_pending(pending_items)
