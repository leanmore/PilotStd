"""统一 detail 复检 worker 与每周漂移抽样运行器（FlkCollector 复用）。"""

# 约定：
# 一、复检按 detail_queue 优先级/配额取批；sxx=4 预留优先，drift_confirm 有界。
# 二、确认性 detail 成功才写 status/evidence/detail_at；失败不清空既有证据。
# 三、抽样只写 last_sampled_at，不刷 status/evidence/detail_at；抽样请求计入同一日预算。
# 四、熔断立刻把 task_state 置 paused_circuit_break、告警并停止本批，不自动恢复。

from __future__ import annotations

from datetime import date
from typing import Any

from . import drift_sampler
from .alerts import record_alert
from .budget import remaining_requests, requests_used
from .collector import DailyCapReached, build_flk_collector
from .detail_queue import build_detail_queue, plan_detail_batch
from .flk_client import CircuitBreakError, FlkError
from .freshness import refresh_source_conclusions, transition_source_state
from .monitor import check_degraded_grace
from .repository import now_iso

FLK = "flk"


class DetailRecheckService:
    """共享队列的确认性 detail 复检与周抽样执行器（不替代同步 run 台账）。"""

    def __init__(
        self,
        db: Any,
        *,
        http: Any | None = None,
        qps: float = 1.0,
        daily_cap: int = 5000,
        today_provider: Any = lambda: date.today().isoformat(),
        now_provider: Any = now_iso,
        sleep: Any = __import__("time").sleep,
        max_retries: int = 3,
        backoff_base: float = 5.0,
        circuit_break_threshold: int = 5,
        drift_confirm_ratio: float = 0.10,
    ) -> None:
        self._db = db
        self._daily_cap = int(daily_cap)
        self._today = today_provider
        self._now = now_provider
        self._drift_confirm_ratio = float(drift_confirm_ratio)
        self._collector = build_flk_collector(
            db,
            qps=qps,
            daily_cap=daily_cap,
            http=http,
            today_provider=today_provider,
            now_provider=now_provider,
            sleep=sleep,
            max_retries=max_retries,
            backoff_base=backoff_base,
            circuit_break_threshold=circuit_break_threshold,
        )

    def _trip_circuit(self, reason: str) -> None:
        now = self._now()
        transition_source_state(self._db, FLK, task_state="paused_circuit_break", now=now)
        refresh_source_conclusions(self._db, FLK, now=now)
        record_alert(self._db, FLK, "circuit_break", f"consecutive rate limit/ban: {reason}", now=now)

    def run(self, *, max_items: int | None = None, queue: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """消费统一队列；返回选择/成功/失败/错误摘要，不伪造成功。"""
        now = self._now()
        items = queue if queue is not None else build_detail_queue(self._db, FLK, now=now)
        remaining = remaining_requests(self._db, day=self._today(), cap=self._daily_cap)
        planned = plan_detail_batch(items, daily_cap=self._daily_cap, drift_ratio=self._drift_confirm_ratio)
        selected = planned[:remaining]
        if max_items is not None:
            selected = selected[: max(0, int(max_items))]
        done = failed = 0
        errors: list[str] = []
        for item in selected:
            doc_id = int(item["legal_document_id"])
            try:
                result = self._collector.recheck_document(doc_id)
            # 日预算耗尽只停止本批，保留未处理队列后续续跑，不能把截断当全部完成。
            except DailyCapReached as exc:
                errors.append(f"daily_cap: {exc}")
                break
            # 连续限流触发熔断必须立刻暂停来源并转人工，不能继续请求或自动恢复。
            except CircuitBreakError as exc:
                self._trip_circuit(str(exc))
                errors.append(f"circuit_break: {exc}")
                break
            # 单文档错误只记失败并继续，不能拖垮整批已完成的复检结果。
            except (FlkError, ValueError, OSError) as exc:
                failed += 1
                errors.append(f"document {doc_id}: {type(exc).__name__}: {exc}")
                continue
            if result.status in ("ok", "unchanged"):
                done += 1
            else:
                failed += 1
                errors.append(f"document {doc_id}: {result.status}: {result.error}")
        if done:
            refresh_source_conclusions(self._db, FLK, now=self._now())
        check_degraded_grace(self._db, FLK, now=self._now())
        return {
            "selected": len(selected),
            "done": done,
            "failed": failed,
            "queue_size": len(items),
            "errors": errors,
            "budget_used_today": requests_used(self._db, day=self._today()),
        }

    def run_sampling(
        self, *, week_start: str | None = None, max_samples: int | None = None, seed: int | None = None
    ) -> dict[str, Any]:
        """每周分层抽样：detail-only 校验并滚动判定；达到阈值自动置 degraded/pending."""
        import random

        now = self._now()
        pick = drift_sampler.select_weekly_sample(
            self._db,
            FLK,
            now=now,
            week_start=week_start,
            rng=random.Random(seed) if seed is not None else None,
        )
        ids = list(pick["ids"])
        if max_samples is not None:
            ids = ids[: max(0, int(max_samples))]
        observed = inconsistent = 0
        errors: list[str] = []
        for doc_id in ids:
            try:
                result = self._collector.sample_detail_status(doc_id)
            # 抽样遇日预算耗尽只停止本批，不能把不完整样本当足量 0 不一致证明可靠。
            except DailyCapReached as exc:
                errors.append(f"daily_cap: {exc}")
                break
            # 抽样遇熔断必须暂停来源并转人工，不能继续采样或自动恢复。
            except CircuitBreakError as exc:
                self._trip_circuit(str(exc))
                errors.append(f"circuit_break: {exc}")
                break
            # 单文档抽样失败只记录原因并继续其余样本，不能静默当一致。
            except (FlkError, ValueError, OSError) as exc:
                errors.append(f"document {doc_id}: {type(exc).__name__}: {exc}")
                continue
            observed += 1
            if result["inconsistent"]:
                inconsistent += 1
        # 被配额/失败截断的抽样如实标代表性下降，不允许当足量 0 不一致证明可靠。
        shortfall = bool(pick["deep_shortfall"]) or observed < len(ids)
        verdict = drift_sampler.record_sample_window(
            self._db,
            FLK,
            week_start=pick["week_start"],
            sample_count=observed,
            inconsistent=inconsistent,
            deep_shortfall=shortfall,
            now=now,
        )
        mode = drift_sampler.apply_drift_verdict(self._db, FLK, verdict, now=now)
        return {
            "week_start": pick["week_start"],
            "selected": len(ids),
            "observed": observed,
            "inconsistent": inconsistent,
            "deep_shortfall": shortfall,
            "verdict": verdict.suggestion,
            "drift_mode": mode,
            "errors": errors,
        }
