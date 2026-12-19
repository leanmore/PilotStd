# 模块：项目/查询/引擎/_脚本
"""批量查询编排器 — 6 阶段流水线入口。分发/分桶/收尾委托 BatchDispatcher。

流水线阶段：初始化状态 → 按站点分桶 → 分发上下文 → 并行调度 → 收集 csres → 收尾。
单条目走 _single 串行路径，多条目走 BatchDispatcher 并行路径。
"""

from __future__ import annotations

import logging
import os
import time
from typing import TYPE_CHECKING, Any, Callable, List, Optional, Tuple

from ..models import QueryResult
from ._batch_dispatcher import BatchDispatcher, _DispatchContext

if TYPE_CHECKING:
    from ._core_types import EngineCore
    from ._csres import CsresHandler
    from ._mini_bucket import MiniBucketHandler
    from ._overflow import OverflowHandler
    from ._report import ReportHandler
    from ._routing import RoutingHandler
    from ._single import SingleQueryHandler

logger = logging.getLogger(__name__)


def record_result_metrics(metrics: Any, results: list[Any], total: int) -> None:
    """把本批 found/not_found 写入 `query_metrics`（G-02：此前只有 validate_failed 落表）。

    `found` 以 `QueryResult.is_found()` 为准（与 health_probe/日志统计同口径），
    `not_found = 总数 - found`；总数以入参 `total` 为准（防止分桶丢项时算少）。
    """
    found = sum(1 for r in results if getattr(r, "is_found", lambda: False)())
    metrics.set("found", found)
    metrics.set("not_found", max(0, int(total) - found))


class BatchHandler:
    """批量查询编排器 — 执行 6 阶段逐桶查询流水线。

    分发编排由 BatchDispatcher 提供（组合注入）；本类负责入口调度和流水线编排。
    """

    # 溢出阶段 ahbz 的每批尝试额度：每次向该站派溢出条目（含单站链补试）扣 1，扣完就跳过、条目可能落到待确认；只限溢出、
    # 不动常规分桶，为何是 170 待作者确认
    _AHBZ_OVERFLOW_QUOTA = 170
    # 溢出阶段 njbz365 的每批尝试额度：每次派给该站（含单站链那一次补试）扣 1，耗尽后跳过该站、条目可能待确认；
    # 只限溢出，为何与 ahbz 不同取 200 待作者确认
    _NJBZ_OVERFLOW_QUOTA = 200

    def __init__(
        self,
        core: "EngineCore",
        routing: "RoutingHandler",
        single: "SingleQueryHandler",
        csres: "CsresHandler",
        mini_bucket: "MiniBucketHandler",
        overflow: "OverflowHandler",
        report: "ReportHandler",
    ) -> None:
        # 注入组件引用（自身+补丁各取所需）
        self._core = core
        self._routing = routing
        self._single = single
        self._csres = csres
        self._mini_bucket = mini_bucket
        self._overflow = overflow
        self._report = report

        ctx = _DispatchContext(
            core=core,
            routing=routing,
            mini_bucket=mini_bucket,
            csres=csres,
            report=report,
            ahbz_overflow_quota=self._AHBZ_OVERFLOW_QUOTA,
            njbz_overflow_quota=self._NJBZ_OVERFLOW_QUOTA,
        )
        self._dispatcher = BatchDispatcher(ctx)

    # ──薄代理（委托补丁）──

    def _init_batch_state(self, n, progress_callback, metrics=None):
        return self._dispatcher._init_batch_state(n, progress_callback, metrics)

    def _bucket_items(self, parsed_list, preferred_site=None):
        return self._dispatcher._bucket_items(parsed_list, preferred_site)

    def _setup_dispatch_context(self, state, result_callback, progress_callback):
        self._dispatcher._setup_dispatch_context(state, result_callback, progress_callback)

    def _dispatch_queries(self, buckets, state, preferred_site=None):
        self._dispatcher._dispatch_queries(buckets, state, preferred_site)

    def _collect_csres_results(self, state):
        self._dispatcher._collect_csres_results(state)

    def _finalize_batch(self, state, parsed_list, n, temp_cooldown_skips):
        return self._dispatcher._finalize_batch(state, parsed_list, n, temp_cooldown_skips)

    # ── 入口 ──

    def query_standards(
        self,
        items: List[Tuple[str, int, int, str, Optional[int], str]],
        progress_callback: Optional[Callable[[int], None]] = None,
        result_callback: Optional[Callable[[int, QueryResult], None]] = None,
        use_parallel: Optional[bool] = None,
        force_refresh: bool = False,
        preferred_site: str | None = None,
    ) -> List[QueryResult]:
        """统一查询入口：所有端（CLI/Web/WinUI）均通过此方法查询。"""
        n = len(items)
        if n == 0:
            return []
        # 单条目显式串行→走_逐条查询路径
        if use_parallel is False or (use_parallel is None and n <= 1):
            results: list[QueryResult] = []
            pause_event = self._core.pause_event
            for i, item in enumerate(items):
                if pause_event is not None:
                    pause_event.wait()
                r = self._single._query_one(
                    logical_code=item[0],
                    number=item[1],
                    year=item[2],
                    std_name=item[3] if len(item) > 3 else "",
                    part=item[4] if len(item) > 4 else None,
                    force_refresh=force_refresh,
                    num_prefix=item[5] if len(item) > 5 else "",
                    num_suffix=item[6] if len(item) > 6 else "",
                    preferred_site=preferred_site,
                )
                results.append(r)
                if result_callback:
                    result_callback(i, r)
                if progress_callback:
                    progress_callback(i + 1)
            return results

        return self.query_batch_parsed(
            items, progress_callback=progress_callback, result_callback=result_callback, preferred_site=preferred_site
        )

    def query_batch_parsed(
        self,
        parsed_list: List[Tuple[str, int, int, str, Optional[int], str]],
        progress_callback: Optional[Callable[[int], None]] = None,
        result_callback: Optional[Callable[[int, QueryResult], None]] = None,
        preferred_site: str | None = None,
    ) -> List[QueryResult]:
        """批量查询主流程：初始化 → 分桶 → 分发 → 收集 → 收尾。"""
        self._core.query_active = True
        n = len(parsed_list)

        from ._metrics import QueryMetrics

        metrics = QueryMetrics(batch_id=f"batch-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}")

        state = None
        try:
            state = self._init_batch_state(n, progress_callback, metrics)
            # B1：先落 running，异常时落 failed（含 reason_code），成功时由 _finalize_batch
            # 覆盖为 completed——批次状态因此有完整终态，不再只有“完成才有一行”。
            self._dispatcher._persist_batch_state(state, n, 0, status="running")
            buckets = self._bucket_items(parsed_list, preferred_site)
            self._setup_dispatch_context(state, result_callback, progress_callback)
            self._dispatch_queries(buckets, state, preferred_site)
            self._collect_csres_results(state)

            temp_cooldown_skips = self._overflow._handle_overflow(state, result_callback, preferred_site)
            # csres 后台结果可能在 `overflow` 之后才落定；`overflow` 会对未命中项写 pending，
            # 故收尾前必须再合并一次，否则“日志评分=100 而 stats.found=0”（2026-11-17 复现）
            self._collect_csres_results(state)
            results = self._finalize_batch(state, parsed_list, n, temp_cooldown_skips)
            record_result_metrics(metrics, results, n)
            return results  # type: ignore[no-any-return]
        except Exception as exc:
            if state is not None:
                try:
                    completed = int(state["_prog_completed"][0])
                except (KeyError, IndexError, TypeError):
                    completed = 0
                from pilotstd.core.task_reason import classify_error

                self._dispatcher._persist_batch_state(
                    state, n, completed, status="failed", reason_code=classify_error(str(exc))
                )
            raise
        finally:
            try:
                from pilotstd.scan.parser._result_builder import get_validate_fail_count

                fail_count = get_validate_fail_count()
                if fail_count > 0:
                    metrics.increment("validate_failed", count=fail_count)
            except Exception:
                logger.exception("validate_failed 归入失败（非阻断）")
            try:
                metrics.persist_to_db()
            except Exception:
                logger.exception("metrics 持久化失败（非阻断）")
