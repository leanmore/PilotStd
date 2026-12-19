# 模块：项目/查询/引擎/_脚本
"""溢出链式重试处理器 — 独立类，替代原 OverflowHandler（Mixin）。

组合模式重构：OverflowHandler → 独立类，依赖通过 EngineCore + RoutingHandler 注入。
不再作为 Mixin 被 BatchMixin 继承，而是由 BatchHandler 组合调用。
"""

from __future__ import annotations

import logging
import random
import time
from typing import TYPE_CHECKING, Any, Callable, Optional

from pilotstd.core.status import Status

from ..models import QueryResult
from ..routing.router_v2 import get_routing_service, is_v2_enabled
from ..search_strategy import MATCH_SCORE

if TYPE_CHECKING:
    from ._core_types import EngineCore
    from ._routing import RoutingHandler

logger = logging.getLogger(__name__)


def _log_trace_id() -> str:
    """生成日志结构化上下文用的短随机追踪号（线程安全，无依赖）。"""
    import secrets

    return secrets.token_hex(4)


class OverflowHandler:
    """溢出链式重试处理器 — 替代原 OverflowHandler（Mixin）。

    处理溢出条目（首次查询未达 100 分的条目），在多站点链中重试。
    依赖：
        - EngineCore：适配器映射、轮转器、配额、记录方法
        - RoutingHandler：构建优先级链、桶键生成
    """

    def __init__(self, core: "EngineCore", routing: "RoutingHandler") -> None:
        self._core = core
        self._routing = routing

    # ── 单站点溢出尝试 ──

    def _try_overflow_site(
        self,
        idx: int,
        item: tuple,
        site: str,
        adapter: Any,
        state: dict,
        result_callback: Optional[Callable[[int, QueryResult], None]],
    ) -> bool:
        """对单个站点执行溢出查询，处理结果并更新评分/链状态。
        返回 True 表示找到 >=100 分的结果，该项无需继续重试。
        """
        try:
            _t0 = time.time()
            result = adapter.query_with_strategy(item[0], item[1], item[2], item[3], item[4])
            _elapsed = round(time.time() - _t0, 3)
            rotator = self._core.rotator
            if rotator:
                rotator.record_query_result(
                    site,
                    result is not None and result.is_found(),
                    _elapsed,
                )
        except Exception:
            # 批次3-C3：单站点溢出查询失败必须记录（无上层日志覆盖），禁止静默吞错
            logger.warning(
                "溢出查询失败: trace_id=%s source_type=query_overflow target_chat_id=- "
                "site=%s code=%s num=%s",
                _log_trace_id(),
                site,
                item[0],
                item[1],
                exc_info=True,
            )
            return False

        if result is None or not result.is_found():
            # 未找到（None 或哨兵）：不是低分，按 NG 处理，并单独计 no_result
            self._core.record(site, 1)
            tried_chain = state["item_chains"].get(idx, [])
            tried_chain.append(site)
            state["item_chains"][idx] = tried_chain
            m = state.get("metrics")
            if m:
                m.increment("no_result")
            return False
        if result:
            result.source_site = site
            self._core.record(site, 1)
            state["_record_match"](site, getattr(result, "match_status", "err"))
            tried_chain = state["item_chains"].get(idx, [])
            tried_chain.append(site)
            state["item_chains"][idx] = tried_chain
            score = MATCH_SCORE.get(getattr(result, "match_status", ""), 0)
            _td = f"{item[0]} {item[1]}-{item[2]}"
            # 和首轮同一交付线：score>=100 只有 exact 才写回 state.results、计成功并返回 True 停止重试。
            # newer(80)/older(50) 等低分只记 LO 后继续下一站，最终可能留待确认，避免补救轮把低置信匹配当确定答案；match
            # 分数表改了这里要同步。
            if score >= 100:
                state["results"][idx] = result
                with state["_prog_lock"]:
                    state["_prog_ok"][0] += 1
                logger.info(
                    "查询 [%s] [OK]%s(%s)",
                    _td,
                    site,
                    getattr(result, "match_status", ""),
                )
                if result_callback and result.is_found():
                    result_callback(idx, result)
                state["bump"]()
                return True
            else:
                logger.info(
                    "查询 [%s] [LO]%s(%s=%d) 未达100分继续",
                    _td,
                    site,
                    getattr(result, "match_status", ""),
                    score,
                )
        return False

    # ── 单条目链式重试 ──

    def _process_overflow_item(
        self,
        idx: int,
        item: tuple,
        state: dict,
        result_callback: Optional[Callable[[int, QueryResult], None]],
        temp_skips: list,
        preferred_site: str | None = None,
    ) -> None:
        """处理单个溢出条目：遍历站点链尝试查询（含冷却/配额检查）。
        原地修改 state["results"]、state["item_chains"]、state["pending_reasons"]。
        """
        if idx in state["results"]:
            return

        chain = self._routing._build_chain_for_item(item, preferred_site)
        tried = list(state["item_chains"].get(idx, []))
        # 只有主站**确实尝试过**才跳过它（2026-11-15：原判定恒为真，空链/未尝试也被跳过）
        start = 1 if chain and chain[0] in tried else 0
        found = False
        adapter_map = self._core.adapter_map
        rotator = self._core.rotator

        # 遍历站点链：跳过主站点（已查过），按优先级重试后续站点
        attempted: list[str] = []
        for site in chain[start:]:
            if site not in adapter_map:
                continue
            if rotator and rotator.get_cooldown_remaining(site) > 0:
                temp_skips[0] += 1
                ov_q = state["overflow_quota"].get(site, [0])
                logger.debug(
                    "[QUOTA] 站点=%s 操作=溢出不可用 原因=冷却中 剩余溢出配额=%d",
                    site,
                    ov_q[0] if ov_q else 0,
                )
                continue
            if site in state["overflow_quota"] and not state["_try_overflow"](site):
                logger.debug(
                    "[QUOTA] 站点=%s 操作=溢出配额耗尽 剩余=%d",
                    site,
                    state["overflow_quota"][site][0],
                )
                continue

            adapter = adapter_map[site]
            attempted.append(site)
            if self._try_overflow_site(idx, item, site, adapter, state, result_callback):
                found = True
                break

        # 单站链允许同站重试一次（2026-11-15 裁定）：主站一次未中不再等于整链作废。
        # 上限：每个条目最多重试一次，且仅当主站确实试过、本次未尝试过它、且未重试过。
        retried = state.setdefault("_retried", set())
        if not found and len(chain) == 1 and chain[0] in tried and not attempted and idx not in retried:
            site = chain[0]
            if site in adapter_map and (not rotator or rotator.get_cooldown_remaining(site) <= 0):
                if site not in state["overflow_quota"] or state["_try_overflow"](site):
                    retried.add(idx)
                    if self._try_overflow_site(idx, item, site, adapter_map[site], state, result_callback):
                        found = True

        if not found:
            chain_str = "→".join(state["item_chains"].get(idx, [])) or "none"
            _td2 = f"{item[0]} {item[1]}-{item[2]}"
            quota_out = bool(not chain and is_v2_enabled() and get_routing_service().quota.all_exhausted())
            reason = "quota_exhausted" if quota_out else "chain_exhausted"
            logger.info("查询 [%s] [NG] tried=%s reason=%s", _td2, chain_str, reason)  # i18n-allow: 内部日志
            # ✅#461:_计数器（2026-11-15：配额耗尽与真正链路耗尽分开计数）
            m = state.get("metrics")
            if m:
                m.increment(reason)
            state["pending_reasons"].append((idx, chain_str))
            state["results"][idx] = QueryResult(
                standard_number=f"{item[0]} {item[1]}-{item[2]}",
                standard_name=item[3],
                status=Status.PENDING.value,
                source_site="",
                match_status=reason,
            )
            state["bump"]()

    # ── 溢出总控 ──

    def _handle_overflow(
        self,
        state: dict,
        result_callback: Optional[Callable[[int, QueryResult], None]],
        preferred_site: str | None = None,
    ) -> int:
        """错误恢复：溢出条目微批链迭代（含随机抖动防惊群）。
        返回因站点冷却而跳过的次数。
        """
        all_overflow = state["all_overflow"]
        temp_skips = [0]
        if not all_overflow:
            return 0

        if preferred_site:
            return 0  # 用户指定站点时跳过溢出回收

        # 按链长度升序排列：链短的条目优先处理，提升整体成功率
        all_overflow.sort(key=lambda x: len(self._routing._build_chain_for_item(x[1], preferred_site)))

        batch_size = 20
        for batch_start in range(0, len(all_overflow), batch_size):
            batch = all_overflow[batch_start : batch_start + batch_size]
            if batch_start > 0:
                jitter = random.uniform(2, 5)
                time.sleep(jitter)
            for idx, item in batch:
                self._process_overflow_item(idx, item, state, result_callback, temp_skips, preferred_site)

        return temp_skips[0]
