"""广域（部委）来源同步编排：复用 run/job 台账与来源态，不侵入 P1 flk 状态机。"""

# 约定：
# 一、flk 继续由 LegalSyncService 负责；本服务只服务 SourceAdapter（如 SAMR 各官方栏目）。
# 二、full 枚举全部；incremental 仅对本地缺失行入 job，由适配器按详情发布日期后过滤；
#    reconcile 只补缺失并刷新已有 list 见证，不做 flk 的 sxx 状态漂移比对。
# 三、日预算共享 scope=all；耗尽→paused(daily_cap) 保留 next_page 可续；单文档失败不拖垮整批。
# 四、终态统一 task_state=scheduled、catchup_state=done、drift_mode=healthy 并刷新双见证。
# 五、部委页面无机器可读现行状态时，适配器写 validity=PENDING；不在编排层擅自写现行。

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import date
from typing import Any, Mapping

from . import sync_repository as repo
from .alerts import record_alert
from .freshness import (
    ensure_source_state,
    refresh_source_conclusions,
    set_catchup_state,
    transition_source_state,
)
from .repository import now_iso
from .sources.base import SourceAdapter, SourceError, SourcePage, is_official_gov_url
from .sources.http import SourceDailyCapReached, SourceHttpError

FLK = "flk"
_MODES = ("full", "incremental", "reconcile")


class SourceSyncError(Exception):
    """广域来源同步显式失败。"""


class SourceListIncomplete(SourceSyncError):
    """来源列表空/短页或 list_seen 不等于公布 total。"""


def _as_date(value: str) -> date:
    return date.fromisoformat(str(value))


class SourceSyncService:
    """非 flk 来源的顺序同步服务（运行/任务台账、预算、来源态与见证共用）。"""

    def __init__(
        self,
        db: Any,
        adapter: SourceAdapter,
        *,
        page_size: int = 50,
        today_provider: Any = lambda: date.today().isoformat(),
        now_provider: Any = now_iso,
        lookback_days: int = 30,
        overlap_days: int = 30,
        max_jobs: int | None = None,
    ) -> None:
        self._db = db
        self._adapter = adapter
        self._source = adapter.source_site
        self._page_size = max(1, int(page_size))
        self._today = today_provider
        self._now = now_provider
        self._lookback_days = lookback_days
        self._overlap_days = overlap_days
        self._default_max_jobs = max_jobs

    def run_new(
        self,
        mode: str,
        *,
        window_start: str | None = None,
        window_end: str | None = None,
        max_jobs: int | None = None,
        notes: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """新建并执行 run；incremental 必须有 completed full 基线。"""
        if mode not in _MODES:
            raise ValueError(f"unsupported mode: {mode}")
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 同一来源存在未完成 run 时禁止新建，避免并发写台账与重复入队。
        if unfinished is not None:
            raise SourceSyncError(f"unfinished run {unfinished['id']} status={unfinished['status']}; use --resume")
        # 增量必须已有 completed full 基线，避免只抓到局部就宣称增量完整。
        if mode == "incremental" and not repo.has_completed_full(self._db, self._source):
            raise ValueError("incremental requires a completed full baseline; run --mode full first")
        if mode == "incremental":
            if window_start is None and window_end is None:
                from .sync import compute_incremental_window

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
        if notes:
            repo.update_run(self._db, run_id, notes_json=notes, now=self._now())
        effective_jobs = self._default_max_jobs if max_jobs is None else max_jobs
        return self._execute(run_id, effective_jobs)

    def run_batch(
        self,
        entries: Sequence[Mapping[str, Any]],
        *,
        operator: str,
        batch_id: str,
        manifest_sha256: str,
        max_jobs: int | None = None,
    ) -> dict[str, Any]:
        """受控批次：按 manifest 条目逐条抓官方详情，台账留 operator/batch/hash。"""
        # 批次必须带操作人和批次号，缺失时不能形成可追溯审计记录。
        if not str(operator or "").strip() or not str(batch_id or "").strip():
            raise ValueError("batch manifest requires operator and batch_id")
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 批次仍需串行同一来源 run，不能和全量/增量并发写同一来源台账。
        if unfinished is not None:
            raise SourceSyncError(f"unfinished run {unfinished['id']} status={unfinished['status']}; use --resume")
        docs: list[tuple[str, str]] = []
        for entry in entries:
            source = str(entry.get("source_site") or self._source)
            # manifest 混入其它来源必须拒绝，防止把文档写进错误 source_site。
            if source != self._source:
                raise ValueError(f"manifest source_site {source!r} != {self._source!r}")
            source_doc_id = str(entry.get("source_doc_id") or "").strip()
            url = str(entry.get("url") or entry.get("source_url") or entry.get("evidence_url") or "").strip()
            local_path = str(entry.get("local_path") or "").strip()
            # 本地文件条目必须绑定官方 gov.cn 凭证并带标题，不能只凭本地文件名入库当官方依据。
            if local_path:
                # 缺官方 gov.cn 来源凭证的本地文件不得入库，避免把私有文件冒充官方依据。
                if not is_official_gov_url(url):
                    raise ValueError("local_path entry requires official gov.cn source_url/evidence_url")
                # 缺标题不能靠本地文件名猜元数据，必须由 manifest 显式提供。
                if not str(entry.get("title") or "").strip():
                    raise ValueError("local_path entry requires title metadata")
            # 无 local_path 的条目仍要求稳定 ID + 官方 URL；缺任一不能靠标题猜地址。
            elif not source_doc_id or not url:
                raise ValueError("manifest entry requires source_doc_id and url/source_url")
            row = dict(entry)
            row["source_doc_id"] = source_doc_id
            row["url"] = url
            row["batch_id"] = str(batch_id)
            row["operator"] = str(operator)
            row["manifest_sha256"] = str(manifest_sha256)
            docs.append((source_doc_id, json.dumps(row, ensure_ascii=False, separators=(",", ":"))))
        # 空清单不能创建一次“完成”的批次，避免把未采集误报为成功。
        if not docs:
            raise ValueError("batch manifest has no entries")
        now = self._now()
        run_id = repo.create_run(self._db, self._source, "batch", page_size=self._page_size, now=now)
        notes = {
            "batch_id": str(batch_id),
            "operator": str(operator),
            "manifest_sha256": str(manifest_sha256),
            "batch_entries": len(docs),
            "local_path_entries": sum(1 for e in entries if str(e.get("local_path") or "").strip()),
        }
        repo.update_run(
            self._db,
            run_id,
            list_complete=1,
            total_at_start=len(docs),
            next_page=1,
            notes_json=notes,
            now=now,
        )
        inserted, ignored = repo.enqueue_jobs(self._db, run_id, self._source, docs, now=now)
        if ignored:
            repo.increment_note(self._db, run_id, "duplicate_rows", ignored, now=now)
        _ = inserted
        effective_jobs = self._default_max_jobs if max_jobs is None else max_jobs
        return self._execute(run_id, effective_jobs)

    def resume_run(self, run_id: int, *, max_jobs: int | None = None, retry_failed: bool = False) -> dict[str, Any]:
        """续跑 paused/listing/ingesting；failed/completed 不可 resume，completed_with_failures 需显式重试。"""
        run = repo.get_run(self._db, run_id)
        if run is None:
            raise ValueError(f"run not found: {run_id}")
        status = run["status"]
        if status in ("completed", "failed"):
            raise ValueError(f"{status} run cannot be resumed")
        if run.get("pause_reason") == "circuit_break":
            raise ValueError("run paused by circuit_break; manual confirmation required")
        # 有失败任务的 run 必须显式 --retry-failed 才重试，避免无声掩盖失败。
        if status == "completed_with_failures" and not retry_failed:
            raise ValueError("run has failed jobs; pass --retry-failed to retry")
        if retry_failed:
            retried = repo.retry_failed_jobs(self._db, run_id, now=self._now())
            if retried:
                repo.increment_note(self._db, run_id, "retried_failed", retried, now=self._now())
                repo.update_run(self._db, run_id, status="ingesting", finished_at="", pause_reason="", now=self._now())
        recovered = repo.reset_running_jobs(self._db, run_id, now=self._now())
        if recovered:
            repo.increment_note(self._db, run_id, "recovered_running", recovered, now=self._now())
        latest = repo.get_run(self._db, run_id)
        if latest is None:
            raise ValueError(f"run not found: {run_id}")
        repo.update_run(
            self._db,
            run_id,
            status="ingesting" if int(latest["list_complete"]) else "listing",
            pause_reason="",
            now=self._now(),
        )
        transition_source_state(self._db, self._source, task_state="scheduled", now=self._now())
        refresh_source_conclusions(self._db, self._source, now=self._now())
        return self._execute(run_id, max_jobs)

    def run_scheduled_incremental(self) -> dict[str, Any]:
        """调度入口：paused 续跑；无 full 跳过；否则增量。"""
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 未完成 run 优先续跑/报 busy，避免另起增量与旧游标混跑。
        if unfinished is not None:
            # 仅可自动恢复非熔断暂停；熔断必须人工确认，不能自动重试。
            if unfinished["status"] == "paused" and unfinished.get("pause_reason") != "circuit_break":
                return self.resume_run(unfinished["id"])
            summary = repo.run_summary(self._db, unfinished["id"])
            summary["busy"] = True
            return summary
        # 无完整全量基线时跳过增量，防止调度把空库当完整来源。
        if not repo.has_completed_full(self._db, self._source):
            return {"status": "skipped_no_full_baseline"}
        from .sync import compute_incremental_window

        start, end = compute_incremental_window(
            self._db,
            today=self._today(),
            lookback_days=self._lookback_days,
            overlap_days=self._overlap_days,
            source_site=self._source,
        )
        return self.run_new("incremental", window_start=start, window_end=end)

    def run_scheduled_reconcile(self) -> dict[str, Any]:
        """调度 reconcile：仅补缺失并刷新 list 见证；已有 full 才运行。"""
        unfinished = repo.find_unfinished_run(self._db, self._source)
        # 已有未完成 run 时不再启动对账，避免同一来源并发。
        if unfinished is not None:
            summary = repo.run_summary(self._db, unfinished["id"])
            summary["busy"] = True
            return summary
        # 对账仅用于已全量来源；无 full 不能把部分缺失当漂移处理。
        if not repo.has_completed_full(self._db, self._source):
            record_alert(self._db, self._source, "reconcile_skipped", "no completed full baseline", now=self._now())
            return {"status": "skipped_no_full_baseline"}
        return self.run_new("reconcile")

    def _pause(self, run_id: int, reason: str, pause_reason: str) -> dict[str, Any]:
        """暂停 run 并保留游标/job；日预算耗尽与 max_jobs 共用，但记不同原因供续跑。"""
        now = self._now()
        repo.update_run(
            self._db,
            run_id,
            status="paused",
            last_error=reason[:2000],
            pause_reason=pause_reason,
            finished_at="",
            now=now,
        )
        transition_source_state(
            self._db, self._source, task_state="paused_daily_cap" if pause_reason == "daily_cap" else "skipped", now=now
        )
        refresh_source_conclusions(self._db, self._source, now=now)
        return repo.run_summary(self._db, run_id)

    def _fail(self, run_id: int, reason: str) -> dict[str, Any]:
        """显式失败并告警；来源态回到安全 task_state，不把截断结果当完成。"""
        now = self._now()
        repo.update_run(self._db, run_id, status="failed", last_error=reason[:2000], finished_at=now, now=now)
        state = ensure_source_state(self._db, self._source, now=now)
        transition_source_state(self._db, self._source, task_state=state.task_state, now=now)
        refresh_source_conclusions(self._db, self._source, now=now)
        record_alert(self._db, self._source, "source_run_failed", reason[:500], now=now)
        return repo.run_summary(self._db, run_id)

    def _execute(self, run_id: int, max_jobs: int | None) -> dict[str, Any]:
        """执行 listing→ingesting→终态；支持按预算/最大任务暂停并保留可续状态。"""
        run = repo.get_run(self._db, run_id)
        if run is None:
            raise ValueError(f"run not found: {run_id}")
        if not int(run["list_complete"]):
            stopped = self._list_phase(run_id)
            # 列表阶段暂停/失败必须原样返回，不能继续消费不完整列表。
            if stopped is not None:
                return stopped
            repo.update_run(self._db, run_id, status="ingesting", now=self._now())
        processed = 0
        while True:
            counts = repo.job_counts(self._db, run_id)
            # 达到 --max-jobs 上限且有剩余任务时暂停，保留游标供续跑。
            if max_jobs is not None and processed >= max_jobs and counts.get("pending", 0):
                return self._pause(run_id, f"max_jobs {max_jobs} reached", "max_jobs")
            job = repo.next_pending_job(self._db, run_id)
            if job is None:
                break
            outcome = self._process_job(run_id, job)
            processed += 1
            if outcome == "paused":
                return repo.run_summary(self._db, run_id)
        counts = repo.job_counts(self._db, run_id)
        if counts.get("pending", 0):
            return self._pause(run_id, "pending jobs remain", "pending")
        status = (
            "completed" if counts.get("failed", 0) == 0 and counts.get("running", 0) == 0 else "completed_with_failures"
        )
        now = self._now()
        repo.update_run(self._db, run_id, status=status, finished_at=now, last_error="", pause_reason="", now=now)
        ensure_source_state(self._db, self._source, now=now)
        transition_source_state(self._db, self._source, task_state="scheduled", now=now)
        set_catchup_state(self._db, self._source, "done", now=now)
        refresh_source_conclusions(self._db, self._source, now=now)
        return repo.run_summary(self._db, run_id)

    def _touch_list_at(self, run: Mapping[str, Any], row: Mapping[str, Any], now: str) -> None:
        """已存在文档在增量/reconcile 列表被看见时刷新 list 见证；不写 detail/evidence。"""
        source_doc_id = str(row.get("source_doc_id") or "")
        row_existing = self._db.fetchone(
            "SELECT d.id, v.legal_document_id FROM legal_document d LEFT JOIN legal_validity v "
            "ON v.legal_document_id=d.id WHERE d.source_site=? AND d.source_doc_id=?",
            (self._source, source_doc_id),
        )
        if row_existing is not None and row_existing["legal_document_id"] is not None:
            self._db.execute(
                "UPDATE legal_validity SET list_at=? WHERE legal_document_id=?",
                (now, int(row_existing["legal_document_id"])),
            )

    def _list_phase(self, run_id: int) -> dict[str, Any] | None:
        while True:
            run = repo.get_run(self._db, run_id)
            if run is None:
                raise ValueError(f"run not found: {run_id}")
            if int(run["list_complete"]):
                return None
            now = self._now()
            try:
                page: SourcePage = self._adapter.fetch_page(
                    page_num=int(run["next_page"]), page_size=int(run["page_size"]), run=run
                )
                finished = self._apply_page(run, page, now)
            # 共享日预算耗尽只暂停并保留游标，不能把截断列表当完整。
            except SourceDailyCapReached as exc:
                return self._pause(run_id, f"daily cap: {exc}", "daily_cap")
            # 页面/协议错误显式失败并告警，避免静默把异常当空列表。
            except (SourceHttpError, SourceListIncomplete, ValueError, OSError) as exc:
                return self._fail(run_id, f"{type(exc).__name__}: {exc}")
            if finished:
                return None

    def _apply_page(self, run: Mapping[str, Any], page: SourcePage, now: str) -> bool:
        run_id = int(run["id"])
        page_num = int(run["next_page"])
        rows = list(page.rows)
        total = int(page.total or 0)
        if page_num == 1:
            repo.update_run(self._db, run_id, total_at_start=total, now=now)
        elif int(page.total or 0) != int(run["total_at_start"] or 0):
            repo.set_note(self._db, run_id, "last_seen_total", int(page.total or 0), now=now)
        # 非末页却返回空行是来源截断信号，不能当正常末页。
        if page.has_more and not rows:
            raise SourceListIncomplete(f"empty page {page_num} while has_more=true")
        docs: list[tuple[str, str]] = []
        skipped_existing = 0
        for row in rows:
            source_doc_id = str(row.get("source_doc_id") or "")
            if not source_doc_id:
                continue
            existing = self._db.fetchone(
                "SELECT id FROM legal_document WHERE source_site=? AND source_doc_id=?",
                (self._source, source_doc_id),
            )
            if existing is not None:
                # full 重新抓所有行；incremental/reconcile 跳过已有文档但刷新 list 见证。
                if run["mode"] != "full":
                    skipped_existing += 1
                    self._touch_list_at(run, row, now)
                    continue
            docs.append((source_doc_id, json.dumps(row, ensure_ascii=False, separators=(",", ":"))))
        inserted, ignored = repo.enqueue_jobs(self._db, run_id, self._source, docs, now=now)
        if skipped_existing:
            repo.increment_note(self._db, run_id, "existing_rows", skipped_existing, now=now)
        if ignored:
            repo.increment_note(self._db, run_id, "duplicate_rows", ignored, now=now)
        repo.increment_note(self._db, run_id, "list_seen", len(rows), now=now)
        complete = 0 if page.has_more else 1
        repo.update_run(self._db, run_id, next_page=page_num + 1, list_complete=complete, now=now)
        if complete:
            summary = repo.run_summary(self._db, run_id)
            list_seen = int(summary.get("notes", {}).get("list_seen", 0) or 0)
            expected = int(summary.get("total_at_start", 0) or 0)
            # 列表实际行数必须等于官方 count，否则不能宣称枚举完整。
            if list_seen != expected:
                raise SourceListIncomplete(f"list_seen={list_seen} total_at_start={expected}")
            if run["mode"] == "full":
                jobs_total = repo.count_jobs(self._db, run_id)
                # 全量必须每个列表行都有 job，避免漏抓却标完成。
                if jobs_total != expected:
                    raise SourceListIncomplete(f"list jobs={jobs_total} total_at_start={expected}")
        return bool(complete)

    def _process_job(self, run_id: int, job: Mapping[str, Any]) -> str:
        """处理一个 job：窗口外 skipped 算已处理；预算暂停回队；其他异常计 failed。"""
        job_id = int(job["id"])
        # 只有本 worker 成功认领 running 才处理，避免重复消费同一 job。
        if not repo.mark_job_running(self._db, job_id, now=self._now()):
            return "skipped"
        run = repo.get_run(self._db, run_id) or {}
        try:
            row = json.loads(job["row_json"])
            result = self._adapter.collect_row(
                row,
                window_start=str(run.get("window_start") or ""),
                window_end=str(run.get("window_end") or ""),
                now=self._now(),
            )
        # 日预算耗尽是可控暂停：回队并保留上下文，不能把文档直接标失败。
        except SourceDailyCapReached as exc:
            repo.requeue_job_pending(self._db, job_id, now=self._now())
            self._pause(run_id, f"daily cap: {exc}", "daily_cap")
            return "paused"
        # 单文档异常记 failed 并留给 --retry-failed，避免拖垮整批或静默跳过。
        except (SourceHttpError, SourceError, ValueError, OSError) as exc:
            repo.mark_job_failed(self._db, job_id, f"{type(exc).__name__}: {exc}", now=self._now())
            return "failed"
        if result.status in ("ok", "unchanged"):
            repo.mark_job_done(self._db, job_id, now=self._now())
            return "done"
        if result.status == "skipped":
            repo.mark_job_done(self._db, job_id, now=self._now())
            repo.increment_note(self._db, run_id, "window_skipped", 1, now=self._now())
            return "done"
        repo.mark_job_failed(self._db, job_id, result.error or result.status, now=self._now())
        return "failed"
