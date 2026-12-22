"""P1-B 法规同步编排：全量分页、断点续抓、发布日期增量与周期对账。"""

# 同步约定：
# 一、run 活跃（listing/ingesting/paused）时同来源不再新建，只能 resume。
# 二、列表按 total_at_start 快照枚举；先入 job 再推进 next_page，崩溃可重放该页。
# 三、job 开始 attempts+1；done 永不重做；failed 只有 --retry-failed 才可重跑。
# 四、--retry-failed：failed→pending、last_error=''、attempts 不清零，notes 记重试数。
# 五、DailyCapReached → run paused、当前 job 回 pending；旧 run 不推进 completed 水位。
# 六、增量水位只认 completed incremental 的 window_end；reconcile 只补缺失 bbbs。
# 七、不在启动时自动跑全量；定时只跑增量/对账，且受各 enabled 配置与进程单飞锁约束。
# 八、列表页只按当次首响应总数核对，运行中总数变化只记备注不追跑。
# 九、增量的日期窗口只读最近一个已完成的增量运行，失败或暂停不推进水位。
# 十、对账只补本地没有的文档，不重复下载已有文档。
# 十一、相同来源同一时间只允许一个未完成运行，后续必须续跑。
# 十二、协议错误直接失败，网络瞬态错误暂停后可以继续。
# 十三、所有状态只在数据库台账中记录，网络失败不会伪装成抓取成功。

from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping
from datetime import date, timedelta
from typing import Any

from . import sync_repository as repo
from .collector import DailyCapReached, FlkCollector, build_flk_collector
from .flk_client import FlkError, FlkPage, FlkProtocolError, FlkTransientError
from .freshness import ensure_source_state, refresh_source_conclusions, transition_source_state
from .reconcile import reconcile_existing_row
from .repository import now_iso

LEGAL_SYNC_LOCK = "legal_flk_sync"
FLK = "flk"
_MODES = ("full", "incremental", "reconcile")


class SyncError(Exception):
    """法规同步可显式报告的失败。"""


class SyncBusyError(SyncError):
    """同来源存在未完成 run；应 resume 而不是新建。"""


class ListIncompleteError(SyncError):
    """列表空/短页或去重后数量与 total_at_start 不符。"""


def _as_date(value: str) -> date:
    """严格解析 YYYY-MM-DD；非法日期由调用方转参数错误。"""
    return date.fromisoformat(str(value))


def compute_incremental_window(
    db: Any,
    *,
    today: str | None = None,
    lookback_days: int = 30,
    overlap_days: int = 30,
    source_site: str = FLK,
) -> tuple[str, str]:
    """返回 (window_start, window_end)；水位只认 completed 的 incremental。"""
    end = _as_date(today or date.today().isoformat())
    last_end = repo.latest_completed_window_end(db, source_site)
    if last_end:
        # 与上次尾日重叠 overlap_days 天（含尾日）：start = prev_end - overlap + 1。
        overlap = max(1, int(overlap_days))
        start = _as_date(last_end) - timedelta(days=overlap - 1)
    else:
        # 无 completed 历史时向前看 lookback_days 天，首次增量兜底覆盖。
        start = end - timedelta(days=max(0, int(lookback_days)))
    if start > end:
        start = end
    return start.isoformat(), end.isoformat()


class LegalSyncService:
    """单写者顺序同步服务（CLI/调度/测试共用）。"""

    def __init__(
        self,
        db: Any,
        *,
        http: Any | None = None,
        qps: float = 1.0,
        daily_cap: int = 5000,
        page_size: int = 50,
        max_retries: int = 3,
        backoff_base: float = 5.0,
        sleep: Callable[[float], None] = time.sleep,
        today_provider: Callable[[], str] = lambda: date.today().isoformat(),
        now_provider: Callable[[], str] = now_iso,
        lookback_days: int = 30,
        overlap_days: int = 30,
        reconcile_period_days: int = 7,
        detail_rotation_days: int = 30,
        source_site: str = FLK,
        max_jobs: int | None = None,
        collector_factory: Callable[[], FlkCollector] | None = None,
    ) -> None:
        self._db = db
        self._http = http
        self._qps = qps
        self._daily_cap = daily_cap
        self._page_size = max(1, int(page_size))
        self._max_retries = max_retries
        self._backoff_base = backoff_base
        self._sleep = sleep
        self._today = today_provider
        self._now = now_provider
        self._lookback_days = lookback_days
        self._overlap_days = overlap_days
        self._reconcile_period_days = int(reconcile_period_days)
        self._detail_rotation_days = int(detail_rotation_days)
        self._source = source_site
        self._default_max_jobs = max_jobs
        self._collector: FlkCollector | None = None
        self._collector_factory = collector_factory

    def _get_collector(self) -> FlkCollector:
        """惰性创建 flk 采集器，复用同一个实例以保持限速与配额钩子。"""
        if self._collector is None:
            if self._collector_factory is not None:
                self._collector = self._collector_factory()
            else:
                self._collector = build_flk_collector(
                    self._db,
                    qps=self._qps,
                    daily_cap=self._daily_cap,
                    http=self._http,
                    today_provider=self._today,
                    now_provider=self._now,
                    sleep=self._sleep,
                    max_retries=self._max_retries,
                    backoff_base=self._backoff_base,
                )
        return self._collector

    def _filters_for(self, run: Mapping[str, Any]) -> dict[str, Any] | None:
        if run["mode"] == "incremental":
            return {"gbrq": [run["window_start"], run["window_end"]]}
        return None

    def run_new(
        self,
        mode: str,
        *,
        window_start: str | None = None,
        window_end: str | None = None,
        max_jobs: int | None = None,
    ) -> dict[str, Any]:
        """新建 run 并执行到 completed/paused/failed 之一。"""
        if mode not in _MODES:
            raise ValueError(f"unsupported mode: {mode}")
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 未完成 run 只允许续跑，禁止新建并发 run 以免重复入队与消耗配额。
        if unfinished is not None:
            raise SyncBusyError(f"unfinished run {unfinished['id']} status={unfinished['status']}; use --resume")
        # 增量必须已有 completed full 基线；失败/暂停/reconcile 不算基线，绝不退回 lookback 首次覆盖。
        if mode == "incremental" and not repo.has_completed_full(self._db, self._source):
            raise ValueError("incremental requires a completed full baseline; run --mode full first")
        if mode == "incremental":
            if window_start is None and window_end is None:
                window_start, window_end = compute_incremental_window(
                    self._db,
                    today=self._today(),
                    lookback_days=self._lookback_days,
                    overlap_days=self._overlap_days,
                    source_site=self._source,
                )
            elif window_start is None or window_end is None:
                raise ValueError("window-start and window-end must be given together")
            start, end = _as_date(window_start), _as_date(window_end)
            if start > end:
                raise ValueError("window-start must be <= window-end")
            window_start, window_end = start.isoformat(), end.isoformat()
        elif window_start is not None or window_end is not None:
            raise ValueError("window arguments are only for incremental mode")
        else:
            window_start, window_end = "", ""
        run_id = repo.create_run(
            self._db,
            self._source,
            mode,
            page_size=self._page_size,
            window_start=window_start,
            window_end=window_end,
            now=self._now(),
        )
        effective_jobs = self._default_max_jobs if max_jobs is None else max_jobs
        return self._execute(run_id, effective_jobs)

    def resume_run(
        self,
        run_id: int,
        *,
        max_jobs: int | None = None,
        retry_failed: bool = False,
    ) -> dict[str, Any]:
        """续跑未完成 run，或显式 retry 失败 job 后继续。"""
        run = repo.get_run(self._db, run_id)
        if run is None:
            raise ValueError(f"run not found: {run_id}")
        status = run["status"]
        if status == "completed":
            raise ValueError("run already completed")
        if status == "failed":
            raise ValueError("failed run cannot be resumed; start a new run")
        # circuit_break 是人工熔断：禁止自动/CLI 直接 resume，必须人工确认后再新建/处理。
        if run.get("pause_reason") == "circuit_break":
            raise ValueError("run paused by circuit_break; manual confirmation is required")
        # 有失败任务时必须显式 --retry-failed 才续跑，避免悄悄重试失败项。
        if status == "completed_with_failures" and not retry_failed:
            raise ValueError("run has failed jobs; pass --retry-failed to retry")
        if retry_failed:
            retried = repo.retry_failed_jobs(self._db, run_id, now=self._now())
            if retried:
                repo.increment_note(self._db, run_id, "retried_failed", retried, now=self._now())
                repo.update_run(self._db, run_id, status="ingesting", finished_at="", now=self._now())
                status = "ingesting"
        recovered = repo.reset_running_jobs(self._db, run_id, now=self._now())
        if recovered:
            repo.increment_note(self._db, run_id, "recovered_running", recovered, now=self._now())
        latest = repo.get_run(self._db, run_id)
        if latest is None:
            raise ValueError(f"run not found: {run_id}")
        next_status = "ingesting" if int(latest["list_complete"]) else "listing"
        repo.update_run(self._db, run_id, status=next_status, pause_reason="", now=self._now())
        transition_source_state(self._db, self._source, task_state="scheduled", now=self._now())
        refresh_source_conclusions(self._db, self._source, now=self._now())
        return self._execute(run_id, max_jobs)

    def run_scheduled_incremental(self) -> dict[str, Any]:
        """调度入口：有 paused 未完成 run 优先续跑，否则新建增量；不新建 full。"""
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 已有未完成 run 时调度只续跑或报忙，禁止新建并发 run 以免重复抓取。
        if unfinished is not None:
            # circuit_break 必须人工处理，调度不得自动续跑；只返回忙态待人工确认。
            if unfinished["status"] == "paused" and unfinished.get("pause_reason") != "circuit_break":
                return self.resume_run(unfinished["id"])
            summary = repo.run_summary(self._db, unfinished["id"])
            summary["busy"] = True
            return summary
        # 无 completed full 时调度不偷偷首次覆盖，也不自动启动全量；留待人工先跑 full。
        # 没有 completed full 基线时只返回 skipped，绝不能回退 lookback 首次抓取以免假完整。
        if not repo.has_completed_full(self._db, self._source):
            return {"status": "skipped_no_full_baseline"}
        start, end = compute_incremental_window(
            self._db,
            today=self._today(),
            lookback_days=self._lookback_days,
            overlap_days=self._overlap_days,
            source_site=self._source,
        )
        return self.run_new("incremental", window_start=start, window_end=end)

    def run_scheduled_reconcile(self) -> dict[str, Any]:
        """调度入口：无未完成 run 时新建 reconcile 对账；有则返回 busy 不新建。"""
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 同来源有未完成 run 时只返回忙，不新建对账以免与全量/增量并发。
        if unfinished is not None:
            summary = repo.run_summary(self._db, unfinished["id"])
            summary["busy"] = True
            return summary
        return self.run_new("reconcile")

    def _stop_run(self, run_id: int, status: str, reason: str, pause_reason: str = "") -> dict[str, Any]:
        """把 run 置为 paused（保留可续）或 failed（终止），写原因并返回汇总。"""
        now = self._now()
        finished = "" if status == "paused" else now
        repo.update_run(
            self._db,
            run_id,
            status=status,
            last_error=str(reason)[:2000],
            finished_at=finished,
            pause_reason=pause_reason if status == "paused" else "",
            now=now,
        )
        if status == "paused":
            # task_state 与 pause_reason 同刻变更；transition 单条 UPDATE bump generation。
            task_map = {
                "daily_cap": "paused_daily_cap",
                "circuit_break": "paused_circuit_break",
                "max_jobs": "skipped",
                "pending": "skipped",
                "transient": "skipped",
            }
            transition_source_state(self._db, self._source, task_state=task_map.get(pause_reason, "skipped"), now=now)
            refresh_source_conclusions(self._db, self._source, now=now)
        return repo.run_summary(self._db, run_id)

    def _execute(self, run_id: int, max_jobs: int | None) -> dict[str, Any]:
        """执行 run：先完成列表枚举，再按顺序消费 pending 任务直至终态或暂停。"""
        run = repo.get_run(self._db, run_id)
        if run is None:
            raise ValueError(f"run not found: {run_id}")
        if not int(run["list_complete"]):
            stopped = self._list_phase(run_id)
            # 列表阶段已失败或暂停时直接返回该结果，不再继续消费 job。
            if stopped is not None:
                return stopped
            repo.update_run(self._db, run_id, status="ingesting", now=self._now())
        processed = 0
        while True:
            counts = repo.job_counts(self._db, run_id)
            # 达到调用方 --max-jobs 上限且仍有 pending 时只暂停，确保后续可续而非丢任务。
            if max_jobs is not None and processed >= max_jobs and counts.get("pending", 0):
                return self._stop_run(run_id, "paused", f"max_jobs {max_jobs} reached", "max_jobs")
            job = repo.next_pending_job(self._db, run_id)
            if job is None:
                break
            outcome = self._process_job(run_id, job)
            processed += 1
            if outcome == "paused":
                return repo.run_summary(self._db, run_id)
        counts = repo.job_counts(self._db, run_id)
        if counts.get("pending", 0):
            return self._stop_run(run_id, "paused", "pending jobs remain", "pending")
        status = (
            "completed" if counts.get("failed", 0) == 0 and counts.get("running", 0) == 0 else "completed_with_failures"
        )
        repo.update_run(
            self._db, run_id, status=status, finished_at=self._now(), last_error="", pause_reason="", now=self._now()
        )
        # 首建/完成即按当前 generation 落两见证结论；X3 首建 generation=0 不得全员 stale。
        state = ensure_source_state(self._db, self._source, now=self._now())
        if (
            state.reconcile_period_days != self._reconcile_period_days
            or state.detail_rotation_days != self._detail_rotation_days
        ):
            transition_source_state(
                self._db,
                self._source,
                reconcile_period_days=self._reconcile_period_days,
                detail_rotation_days=self._detail_rotation_days,
                now=self._now(),
            )
        transition_source_state(self._db, self._source, task_state="scheduled", now=self._now())
        refresh_source_conclusions(self._db, self._source, now=self._now())
        return repo.run_summary(self._db, run_id)

    def _list_phase(self, run_id: int) -> dict[str, Any] | None:
        """枚举列表直到完成；返回 summary 表示因错误/配额提前停止，None 表示列表完成。"""
        while True:
            run = repo.get_run(self._db, run_id)
            if run is None:
                raise ValueError(f"run not found: {run_id}")
            if int(run["list_complete"]):
                return None
            try:
                page = self._get_collector().list_page(
                    int(run["next_page"]), int(run["page_size"]), filters=self._filters_for(run)
                )
                finished = self._apply_list_page(run, page)
            # 日配额耗尽只暂停 run 并保留 next_page 游标，不能把截断列表当完成。
            except DailyCapReached as exc:
                return self._stop_run(run_id, "paused", f"daily cap: {exc}", "daily_cap")
            # 列表网络瞬态错误暂停并保留游标，避免整轮从头重翻。
            except FlkTransientError as exc:
                return self._stop_run(run_id, "paused", f"list transient: {exc}", "transient")
            # 协议错或列表不完整直接失败，绝不能把残缺结果当抓满。
            except (FlkProtocolError, ListIncompleteError, ValueError) as exc:
                return self._stop_run(run_id, "failed", f"{type(exc).__name__}: {exc}")
            if finished:
                return None

    def _apply_list_page(self, run: Mapping[str, Any], page: FlkPage) -> bool:
        """把一页列表去重后入队并推进游标，返回列表是否已枚举完成。"""
        run_id = int(run["id"])
        page_num = int(run["next_page"])
        page_size = int(run["page_size"])
        total = int(run["total_at_start"] or 0)
        now = self._now()
        if page_num == 1:
            total = int(page.total)
            repo.update_run(self._db, run_id, total_at_start=total, now=now)
        elif int(page.total) != total:
            repo.set_note(self._db, run_id, "last_seen_total", int(page.total), now=now)
        expected_pages = (total + page_size - 1) // page_size if total > 0 else 0
        rows = list(page.rows)
        if page_num < expected_pages and len(rows) < page_size:
            raise ListIncompleteError(
                f"short list page {page_num}: got {len(rows)} expected {page_size}, total_at_start={total}"
            )
        docs: list[tuple[str, str]] = []
        invalid = 0
        drift = 0
        null_rows = 0
        for row in rows:
            bbbs = str(row.get("bbbs") or "").strip()
            if not bbbs:
                invalid += 1
                continue
            if run["mode"] == "reconcile":
                outcome = reconcile_existing_row(
                    self._db, source_site=self._source, row=row, now=now, today=self._today()
                )
                if outcome != "missing":
                    # 已存在文档只做状态比对；只有本地缺失的 bbbs 才进入补抓任务。
                    if outcome == "drift":
                        drift += 1
                    elif outcome == "null":
                        null_rows += 1
                    continue
            docs.append((bbbs, json.dumps(row, ensure_ascii=False, separators=(",", ":"))))
        inserted, ignored = repo.enqueue_jobs(self._db, run_id, self._source, docs, now=now)
        if invalid:
            repo.increment_note(self._db, run_id, "invalid_rows", invalid, now=now)
        if ignored:
            repo.increment_note(self._db, run_id, "duplicate_rows", ignored, now=now)
        if drift:
            repo.increment_note(self._db, run_id, "drift_detected", drift, now=now)
        if null_rows:
            repo.increment_note(self._db, run_id, "null_sxx_queued", null_rows, now=now)
        next_page = page_num + 1
        complete = 1 if page_num >= expected_pages else 0
        repo.update_run(self._db, run_id, next_page=next_page, list_complete=complete, now=now)
        if complete and run["mode"] in ("full", "incremental"):
            jobs_total = repo.count_jobs(self._db, run_id)
            # 列表任务数必须等于启动时 total 快照，否则拒绝判完成。
            if jobs_total != total:
                raise ListIncompleteError(f"list coverage mismatch: jobs={jobs_total} total_at_start={total}")
        return bool(complete)

    def _process_job(self, run_id: int, job: Mapping[str, Any]) -> str:
        """执行一个 pending 任务并落 done/failed/paused 结果，返回结果状态。"""
        job_id = int(job["id"])
        # 条件更新失败说明任务已被其他执行者领取，跳过以防重复执行同一个 job。
        if not repo.mark_job_running(self._db, job_id, now=self._now()):
            return "skipped"
        try:
            row = json.loads(job["row_json"])
            result = self._get_collector().collect_document(row)
        # 日配额到限只把当前 job 退回 pending 并暂停，保留已写快照可继续。
        except DailyCapReached as exc:
            repo.requeue_job_pending(self._db, job_id, now=self._now())
            self._stop_run(run_id, "paused", f"daily cap: {exc}", "daily_cap")
            return "paused"
        # 单任务协议或解析异常记为 failed 并保留原因，不能拖垮已完成的 job。
        except (FlkError, ValueError, OSError) as exc:
            repo.mark_job_failed(self._db, job_id, f"{type(exc).__name__}: {exc}", now=self._now())
            return "failed"
        if result.status in ("ok", "unchanged"):
            repo.mark_job_done(self._db, job_id, now=self._now())
            return "done"
        repo.mark_job_failed(self._db, job_id, result.error or f"document status: {result.status}", now=self._now())
        return "failed"


# 调度入口从独立模块导出：保持 P1 的 `from pilotstd.legal.sync import run_scheduled_*` 兼容。
from .sync_jobs import run_scheduled_incremental_job, run_scheduled_reconcile_job  # noqa: E402, F401
