# 模块：项目/管理器/门面/_下载脚本
"""DownloadHandler：下载执行、流式下载、下载等待队列，替代原 DownloadMixin。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from pilotstd.core.notification.context import NotificationContext
from pilotstd.core.status import Status

from ...download.models import ADOPTED_SKIP_MESSAGE, BatchDownloadStats, DownloadTask
from ...models import ParsedStdInfo
from ._import_download_state import adopt_import_download_results as adopt_import_download_state
from ._receipts import (
    DOWNLOAD_FAILED,
    DOWNLOAD_SKIPPED_ADOPTED,
    DOWNLOAD_SKIPPED_EXISTS,
    DOWNLOAD_SUCCESS,
)

if TYPE_CHECKING:
    from ._core import ManagerCore

logger = logging.getLogger(__name__)
# 下载处理器，封装所有下载方法，替代原


class DownloadHandler:
    """下载处理器 — 封装所有下载方法，替代原 DownloadMixin。"""

    def __init__(self, core: "ManagerCore"):
        """初始化下载处理器，持有 ManagerCore 引用。"""
        self._core = core

    def _handle_expired_if_needed(self) -> None:
        """（已废弃）废止标准统一走主线 organize() 归档，不再独立处理。保留方法签名供测试兼容。"""

    def _post_process_download(self, completed: list[DownloadTask], tasks: list[DownloadTask]) -> None:
        """下载后处理：更新 source_path 和缓存状态。"""
        for task in completed:
            if task.status.value == "success" and task.saved_path:
                for i, p in enumerate(self._core.download_list):
                    if i < len(tasks) and tasks[i] is task:
                        p.source_path = task.saved_path
                        old_status = getattr(p, "effect_status", "") or ""
                        old_match = getattr(p, "match_status", "") or ""
                        new_effect = ""
                        if old_status in (
                            Status.WITHDRAWN.value,
                            Status.WITHDRAWN_NORMALIZED.value,
                            Status.VOIDED.value,
                            Status.SUPERSEDED.value,
                        ):
                            new_effect = Status.ACTIVE.value
                        elif old_status == Status.ACTIVE.value and old_match == "newer":
                            new_effect = "待实施"
                        if new_effect:
                            cached = self._core.cache.get(task.standard_number, getattr(task, "source_site", ""))
                            if cached:
                                cached.status = new_effect
                                self._core.cache.put(cached)
                        break

    # 下载—批量下载分类结果中的标准文件
    def download(
        self,
        query_results: list[Any] | None = None,
        _adapter: Any = None,
        context: NotificationContext | None = None,
    ) -> tuple[list[DownloadTask], BatchDownloadStats]:
        """下载分类结果中的标准文件。
        _adapter: DI 注入，可传入 mock 下载适配器覆盖默认适配器。
        """
        results = query_results or self._core.query_results

        tasks: list[DownloadTask] = []
        queried = self._core.queried_items if self._core.queried_items else self._core.parsed_results

        for p in self._core.download_list:
            for i, r in enumerate(results):
                if i < len(queried) and queried[i] is p:
                    tasks.append(
                        DownloadTask(
                            standard_number=r.standard_number,
                            query_result=r,
                            source_site=getattr(r, "source_site", ""),
                        )
                    )
                    break

        completed, stats = self._core.download_engine.download_batch(
            tasks, notification_mgr=self._core.notification_mgr, context=context
        )
        self._core.download_tasks = completed
        self._post_process_download(completed, tasks)

        logger.info(
            "下载完成: 入队 %d, 成功 %d, 跳过(已存在 %d/采标 %d), 失败 %d",
            len(tasks),
            stats.success,
            stats.skipped_exists,
            stats.skipped_adopted,
            stats.failed,
        )
        return tasks, stats

    # 下载_—流式下载（线程安全），逐条下载并回调进度和结果
    def download_stream(
        self,
        on_progress: Any = None,
        on_result: Any = None,
        _adapter: Any = None,
        context: NotificationContext | None = None,
    ) -> tuple[list[DownloadTask], BatchDownloadStats]:
        """流式下载（线程安全）。
        _adapter: DI 注入，可传入 mock 下载适配器覆盖默认适配器。
        """

        tasks: list[tuple[int, DownloadTask, Any]] = []
        queried = self._core.queried_items if self._core.queried_items else self._core.parsed_results

        for p in self._core.download_list:
            for i, r in enumerate(self._core.query_results):
                if i < len(queried) and queried[i] is p:
                    tasks.append(
                        (
                            i,
                            DownloadTask(
                                standard_number=r.standard_number,
                                query_result=r,
                                source_site=getattr(r, "source_site", ""),
                            ),
                            p,
                        )
                    )
                    break

        completed: list[DownloadTask] = []
        stats = BatchDownloadStats()
        total = len(tasks)

        for idx, (orig_idx, task, parsed) in enumerate(tasks):
            result = self._core.download_engine.download_single(task, skip_adopted=True)
            completed.append(result)
            stats.total += 1

            if result.status.value == "success":
                stats.success += 1
                if result.saved_path:
                    parsed.source_path = result.saved_path
            elif result.status.value == "failed":
                stats.failed += 1
            else:
                # BUG-5：SKIPPED 有两种业务终态——「文件已存在」与「采标受限（版权）」。
                # 此前统一记 skipped_exists、回执统一写「采标受限」，UI 汇总再把它们算成失败。
                # 这里按引擎打的 error_message 区分（唯一来源 `download/models.py`）。
                if result.error_message == ADOPTED_SKIP_MESSAGE:
                    stats.skipped_adopted += 1
                else:
                    stats.skipped_exists += 1

            if result.status.value == "success":
                status = DOWNLOAD_SUCCESS
            elif result.status.value == "failed":
                status = DOWNLOAD_FAILED
            elif result.error_message == ADOPTED_SKIP_MESSAGE:
                status = DOWNLOAD_SKIPPED_ADOPTED
            else:
                status = DOWNLOAD_SKIPPED_EXISTS
            if on_result:
                on_result(orig_idx, status)
            if on_progress:
                on_progress(idx + 1, total)

        self._core.download_tasks = completed

        # 通知接线：download_batch 路径由引擎内部发 batch_download_complete，本流式
        # 路径手工累加 `stats` 属另一条实现，必须自行补发，否则 Web(/api/download) 与
        # 桌面(DownloadWorker) 批量下载结束零通知；`favorites` 链经 run_paced_batches
        # 自建汇总，不经过本方法，故不会重复通知。
        # 载荷四键与引擎 _notify_download_complete 同口径（`builders` 读取同名键）：
        # `total` 由循环累加；通知契约只有一个 `skipped`，故把它映射为**跳过总数**
        # （已存在 + 采标）；两种跳过的细分计数保留在 `stats` 里供 UI 汇总分列（BUG-5）。
        if self._core.notification_mgr:
            try:
                self._core.notification_mgr.send_event(
                    "batch_download_complete",
                    {
                        "total": stats.total,
                        "success": stats.success,
                        "failed": stats.failed,
                        "skipped": stats.skipped_exists + stats.skipped_adopted,
                    },
                    context=context,
                )
            # 批量下载已执行完并得到 stats，完成通知只是汇总提醒；发送失败只告警，不把已完成的下载改报失败。
            # 代价是用户漏收本次 total/success/failed/skipped 统计，仍可从日志与返回值核对。
            except Exception as e:
                logger.warning("批量下载完成通知发送失败: %s", e)

        logger.info(
            "流式下载完成: 成功 %d, 跳过(已存在 %d/采标 %d), 失败 %d",
            stats.success,
            stats.skipped_exists,
            stats.skipped_adopted,
            stats.failed,
        )
        return completed, stats

    def download_by_numbers(self, numbers: list[str]) -> tuple[list[DownloadTask], Any]:
        """按标准号列表下载。"""
        return self._core.scheduled_svc.download_by_numbers(numbers)  # type: ignore[no-any-return]

    def adopt_import_download_results(self, tasks: list[DownloadTask]) -> list[ParsedStdInfo]:
        """导入下载完成后，用本次任务替换全部查询/下载阶段状态。

        旧查询的 parsed_results / queried_items / download_list / expire_list / pending_list
        都不可再作为后续“归档”或按钮状态的输入；只保留本次真正落到磁盘（saved_path）的任务。
        """
        return adopt_import_download_state(self._core, tasks)

    # ── 下载等待队列 ──

    def enqueue_download_wait(self, parsed: Any) -> bool:
        """将解析结果加入下载等待队列；返回是否已入队（幂等命中也算成功）。"""
        return bool(self._core.pending_svc.enqueue_download_wait(parsed))

    def get_due_downloads(self) -> list[dict[str, Any]]:
        """获取到期的下载等待队列项。"""
        return self._core.pending_svc.get_due_downloads()  # type: ignore[no-any-return]

    def remove_download_queue(self, standard_number: str) -> None:
        """从下载等待队列中移除指定标准号。"""
        self._core.pending_svc.remove_download_queue(standard_number)
