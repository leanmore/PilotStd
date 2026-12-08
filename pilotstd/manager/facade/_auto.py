# 模块：项目/管理器/门面/_脚本
"""AutoPipeline：一键自动运行管线（扫描→查询→下载→归档→收容），替代原 AutoMixin。"""

from __future__ import annotations

import logging
import time as _time
from typing import TYPE_CHECKING, Any

from ...core.notification.batch import batch_scope, current_batch_key
from ...core.notification.context import NotificationContext
from ...task.pipeline_metrics import (
    finish_run,
    outcome_from_counts,
    record_archive_stage,
    record_download_stage,
    record_query_stage,
    record_scan_stage,
    start_run,
)

if TYPE_CHECKING:
    from ._core import ManagerCore
    from ._download import DownloadHandler
    from ._organize import OrganizeHandler
    from ._query import QueryHandler
    from ._scan import ScanHandler

logger = logging.getLogger(__name__)


class AutoPipeline:
    """自动管线 — 编排扫描→查询→下载→归档流程，替代原 AutoMixin。"""

    def __init__(
        self,
        core: "ManagerCore",
        scan_handler: "ScanHandler",
        query_handler: "QueryHandler",
        download_handler: "DownloadHandler",
        organize_handler: "OrganizeHandler",
    ):
        """初始化自动管线，注入核心和四个阶段处理器。"""
        self._core = core
        self._scan = scan_handler
        self._query = query_handler
        self._download = download_handler
        self._organize = organize_handler

    def _pipeline_store(self):
        """取链路指标存储（未接线的测试替身返回 None，record_* 全部 no-op）。"""
        return getattr(self._core, "pipeline_store", None)

    @staticmethod
    def _is_external_root(root_path: str) -> bool:
        """`inbox/_external` 是外部送回的终态目录：自动管线不得把它当普通 inbox 处理。

        切断「外部孤儿送回 → 兜底镜像回库 → 再次被判定外部写入」的循环（D8）。
        """
        from ...monitor.external_writes import is_external_inbox

        return bool(is_external_inbox(root_path))

    @staticmethod
    def _drop_external_entries(parsed: list[Any]) -> list[Any]:
        """扫描结果剔除 `_external` 终态条目（monitor 递归扫 inbox 时可能扫到）。"""
        from ...monitor.external_writes import is_external_inbox

        kept = [item for item in parsed if not is_external_inbox(getattr(item, "source_path", "") or "")]
        dropped = len(parsed) - len(kept)
        if dropped:
            # i18n-allow: 内部运维日志
            logger.info("自动运行跳过 _external 终态条目: %d", dropped)
        return kept

    # ── 一键自动运行（同步版） ────────────────────────────

    def auto_run(
        self, root_path: str, _adapter: Any = None, context: NotificationContext | None = None
    ) -> dict[str, int]:
        """一键自动运行：扫描 → 查询 → 下载 → 归类。
        _adapter: DI 注入，可传入 mock 适配器链覆盖默认适配器。
        """
        # 通知聚合 B1 · E1：一次"一键处理"（扫描→查询→下载→规范化→归档）= **一个批次** ⇒
        # 四阶段通知共用同一批次键，被聚合器按①批次键收敛为**一条**（需求①"一次导入汇总成 1 条"）。
        # 用作用域而非层层传参：见 pilotstd/core/notification/batch.py 的模块 docstring。
        # T-02：自动管道同样要在 `pipeline_runs` 留链路指标（此前只有 Web 扫描入口会创建 run）。
        run_id = start_run(self._pipeline_store(), trigger="auto")
        with batch_scope("imp"):
            try:
                report = self._auto_run_impl(root_path, _adapter, context=context, run_id=run_id)
            except Exception as exc:
                finish_run(self._pipeline_store(), run_id, "failed", error=str(exc))
                raise
        finish_run(self._pipeline_store(), run_id, _report_outcome(report))
        return report

    def _auto_run_impl(
        self,
        root_path: str,
        _adapter: Any = None,
        context: NotificationContext | None = None,
        run_id: Any = None,
    ) -> dict[str, int]:
        """`auto_run` 的实际实现（批次作用域由入口负责打开，见 `auto_run` 的注释）。"""
        report: dict[str, int] = {
            "scan": 0,
            "query_found": 0,
            "download_success": 0,
            "organize_moved": 0,
        }
        if self._is_external_root(root_path):
            # i18n-allow: 内部运维日志
            logger.info("自动运行跳过 _external 终态目录: %s", root_path)
            return report
        t_stage = _time.monotonic()

        parsed = self._scan.scan_directory(root_path)
        parsed = self._drop_external_entries(parsed)
        report["scan"] = len(parsed)
        record_scan_stage(self._pipeline_store(), run_id, len(parsed))
        logger.info("阶段耗时 scan: %.1fs (%d 条)", _time.monotonic() - t_stage, len(parsed))
        t_stage = _time.monotonic()

        # 查询阶段：调用查询_处理器.查询
        _, q_stats = self._query.query(parsed)
        report["query_found"] = q_stats.found
        record_query_stage(self._pipeline_store(), run_id, q_stats)
        logger.info("阶段耗时 query: %.1fs (%d 条)", _time.monotonic() - t_stage, q_stats.found)
        t_stage = _time.monotonic()

        # 下载阶段：从下载_下载文件
        dl_tasks, dl_stats = self._download.download()
        report["download_success"] = dl_stats.success
        record_download_stage(self._pipeline_store(), run_id, dl_stats)
        logger.info("阶段耗时 download: %.1fs (%d 成功)", _time.monotonic() - t_stage, report["download_success"])
        t_stage = _time.monotonic()

        org_result = self._organize.archive_standards(parsed)
        report["organize_moved"] = org_result["moved"]
        report["organize_failed"] = int(org_result.get("failed", 0) or 0)
        record_archive_stage(self._pipeline_store(), run_id, org_result)
        # 2026-11-15：归档明细计数必须可见（否则"查到没搬"无法区分同名同内容/同名冲突）
        logger.info(
            "归档明细: moved=%d failed=%d skipped_exists=%d conflict_pending=%d "  # i18n-allow: 内部日志
            "skipped_source=%d dedup_skipped=%d",
            int(org_result.get("moved", 0) or 0),
            int(org_result.get("failed", 0) or 0),
            int(org_result.get("skipped_exists", 0) or 0),
            int(org_result.get("conflict_pending", 0) or 0),
            int(org_result.get("skipped_source", 0) or 0),
            int(org_result.get("dedup_skipped", 0) or 0),
        )
        report["mirror_skipped"] = 0
        report["fallback_mirrored"] = 0
        report["fallback_skipped_dup"] = 0
        report["fallback_quarantined"] = 0
        logger.info("阶段耗时 archive: %.1fs (%d 已移动)", _time.monotonic() - t_stage, report["organize_moved"])
        t_stage = _time.monotonic()

        if self._core.cfg.get("storage.mirror_skipped_dirs", True):
            skipped = getattr(self._core, "last_skipped_dirs", [])
            if skipped:
                mirror_result = self._organize.organize_skipped_dirs(skipped, source_root=root_path)
                report["mirror_skipped"] = mirror_result.get("moved", 0)

        if self._core.cfg.get("storage.mirror_fallback", True):
            fallback_result = self._organize.organize_fallback(root_path)
            report["fallback_mirrored"] = fallback_result.get("moved", 0)
            report["fallback_skipped_dup"] = int(fallback_result.get("skipped_dup", 0) or 0)
            report["fallback_quarantined"] = int(fallback_result.get("quarantined", 0) or 0)

        logger.info(
            "阶段耗时 收容: %.1fs (镜像跳过%d 兜底%d)",
            _time.monotonic() - t_stage,
            report["mirror_skipped"],
            report["fallback_mirrored"],
        )
        logger.info("自动运行完成: %s", report)
        self._notify_auto_pipeline_summary(report, context, root_path)
        return report

    def _notify_auto_pipeline_summary(
        self, report: dict[str, int], context: NotificationContext | None = None, root_path: str = ""
    ) -> None:
        """管道级终局汇总（Q11）：四阶段跑完后发一条，替代让用户自己拼 4 条阶段通知。

        只取 report 里的四个稳定键；`mirror_*` 属收容细节，不进用户可见汇总。

        P1 批 B-4：补「对象」——`task_id`＝本次一键处理的批次号（`batch_scope("imp")` 打开后
        由 `current_batch_key()` 取得），`path`＝处理范围（扫描根目录）。原实现只有四个计数，
        用户不知道"这是哪一批、哪次一键处理"。
        """
        mgr = self._core.notification_mgr
        if not mgr:
            return
        mgr.send_event(
            "auto_pipeline_summary",
            {
                "scan": report.get("scan", 0),
                "query_found": report.get("query_found", 0),
                "download_success": report.get("download_success", 0),
                "organize_moved": report.get("organize_moved", 0),
                "task_id": current_batch_key(),
                "path": root_path or "",
            },
            context=context,
        )

    # ── 内部阶段方法 ──────────────────────────────────────

    def _auto_stage_query(
        self,
        parsed: list[Any],
        on_query_progress: Any,
        on_query_result: Any,
        report: dict[str, int],
        t_stage: float,
        run_id: Any = None,
    ) -> tuple[dict[str, int], float]:
        """查询阶段：包装进度回调 → 调用 query → 更新 report。"""
        _progress_cb = None
        if on_query_progress:

            def _wrapped(cur: int, total: int) -> None:
                scaled = int(cur / total * 100) if total > 0 else 0
                on_query_progress(scaled, 100)

            _progress_cb = _wrapped

        _, q_stats = self._query.query(parsed, progress_callback=_progress_cb, result_callback=on_query_result)
        if on_query_progress:
            on_query_progress(100, 100)

        report["query_found"] = q_stats.found
        record_query_stage(self._pipeline_store(), run_id, q_stats)
        logger.info("阶段耗时 query: %.1fs (%d 条)", _time.monotonic() - t_stage, q_stats.found)
        return report, _time.monotonic()

    def _auto_stage_archive_and_fallback(
        self,
        parsed: list[Any],
        root_path: str,
        on_archive_result: Any,
        on_stage_change: Any,
        report: dict[str, int],
        t_stage: float,
        run_id: Any = None,
    ) -> dict[str, int]:
        """归档 + 镜像跳过目录 + 兜底残留文件 + done 信号。"""
        if on_stage_change:
            on_stage_change("archive", 0, len(parsed))

        to_archive = [p for p in parsed if getattr(p, "next_action", "") != "pending"]
        # BUG-1：archive_standards() 的回执下标是**它收到的列表**下标；本方法先过滤掉
        # pending 条目，若直接转发，UI 工作表格会按 to_archive 下标更新到错误的行。
        # 故把回执下标映射回原始 `parsed` 下标（与扫描阶段建行顺序一致）后再交给 UI。
        archive_cb = on_archive_result
        if on_archive_result is not None:
            original_indices = [i for i, p in enumerate(parsed) if getattr(p, "next_action", "") != "pending"]

            def _remap_archive_result(archive_index: Any, status: str) -> None:
                """把 to_archive 下标映射回 parsed 下标后转发（越界时原样传，不静默丢）。"""
                mapped = (
                    original_indices[archive_index]
                    if isinstance(archive_index, int) and 0 <= archive_index < len(original_indices)
                    else archive_index
                )
                on_archive_result(mapped, status)

            archive_cb = _remap_archive_result
        org_result = self._organize.archive_standards(to_archive, on_result=archive_cb)
        report["organize_moved"] = org_result.get("moved", 0)
        report["organize_failed"] = int(org_result.get("failed", 0) or 0)
        record_archive_stage(self._pipeline_store(), run_id, org_result)
        report["mirror_skipped"] = 0
        report["fallback_mirrored"] = 0
        report["fallback_skipped_dup"] = 0
        report["fallback_quarantined"] = 0
        t_stage = _time.monotonic()

        if self._core.cfg.get("storage.mirror_skipped_dirs", True):
            skipped = getattr(self._core, "last_skipped_dirs", [])
            if skipped:
                if on_stage_change:
                    on_stage_change("mirror_skipped", 0, len(skipped))
                mirror_result = self._organize.organize_skipped_dirs(skipped, source_root=root_path)
                report["mirror_skipped"] = mirror_result.get("moved", 0)

        if self._core.cfg.get("storage.mirror_fallback", True):
            if on_stage_change:
                on_stage_change("fallback", 0, 0)
            fallback_result = self._organize.organize_fallback(root_path)
            report["fallback_mirrored"] = fallback_result.get("moved", 0)
            report["fallback_skipped_dup"] = int(fallback_result.get("skipped_dup", 0) or 0)
            report["fallback_quarantined"] = int(fallback_result.get("quarantined", 0) or 0)

        if on_stage_change:
            on_stage_change("done", 0, 0)

        logger.info(
            "阶段耗时 收容: %.1fs (镜像跳过%d 兜底%d)",
            _time.monotonic() - t_stage,
            report["mirror_skipped"],
            report["fallback_mirrored"],
        )
        logger.info("自动运行完成: %s", report)
        return report

    # ── 流式自动运行（线程安全） ──────────────────────────

    def auto_run_stream(
        self,
        root_path: str,
        on_scan_batch: Any = None,
        on_scan_progress: Any = None,
        on_query_progress: Any = None,
        on_query_result: Any = None,
        on_download_progress: Any = None,
        on_download_result: Any = None,
        on_archive_result: Any = None,
        on_stage_change: Any = None,
        _adapter: Any = None,
        context: NotificationContext | None = None,
    ) -> dict[str, int]:
        """流式自动管线（线程安全）。
        _adapter: DI 注入，可传入 mock 适配器链覆盖默认适配器。
        """
        # 通知聚合 B1 · E1：流式"一键处理"同样是**一个批次**（与 auto_run 同款作用域），
        # 四阶段通知共用批次键 ⇒ 收敛为一条（需求①）。
        run_id = start_run(self._pipeline_store(), trigger="auto")
        with batch_scope("imp"):
            try:
                report = self._auto_run_stream_impl(
                    root_path,
                    on_scan_batch=on_scan_batch,
                    on_scan_progress=on_scan_progress,
                    on_query_progress=on_query_progress,
                    on_query_result=on_query_result,
                    on_download_progress=on_download_progress,
                    on_download_result=on_download_result,
                    on_archive_result=on_archive_result,
                    on_stage_change=on_stage_change,
                    context=context,
                    run_id=run_id,
                )
            except Exception as exc:
                finish_run(self._pipeline_store(), run_id, "failed", error=str(exc))
                raise
        finish_run(self._pipeline_store(), run_id, _report_outcome(report))
        return report

    def _auto_run_stream_impl(
        self,
        root_path: str,
        on_scan_batch: Any = None,
        on_scan_progress: Any = None,
        on_query_progress: Any = None,
        on_query_result: Any = None,
        on_download_progress: Any = None,
        on_download_result: Any = None,
        on_archive_result: Any = None,
        on_stage_change: Any = None,
        context: NotificationContext | None = None,
        run_id: Any = None,
    ) -> dict[str, int]:
        """`auto_run_stream` 的实际实现（批次作用域由入口 `auto_run_stream` 负责打开）。

        参数与入口一一对应（入口只做"开作用域 + 委托"）；四阶段进度与结果均经回调上报。
        """
        report: dict[str, int] = {
            "scan": 0,
            "query_found": 0,
            "download_success": 0,
            "organize_moved": 0,
        }
        if self._is_external_root(root_path):
            # i18n-allow: 内部运维日志
            logger.info("自动运行跳过 _external 终态目录: %s", root_path)
            if on_stage_change:
                on_stage_change("done", 0, 0)
            return report
        t_stage = _time.monotonic()

        if on_stage_change:
            on_stage_change("scan", 0, 0)

        parsed = self._scan.scan_directory_stream(root_path, on_progress=on_scan_progress, on_batch=on_scan_batch)
        parsed = self._drop_external_entries(parsed)
        report["scan"] = len(parsed)
        record_scan_stage(self._pipeline_store(), run_id, len(parsed))
        logger.info("阶段耗时 scan: %.1fs (%d 条)", _time.monotonic() - t_stage, len(parsed))
        t_stage = _time.monotonic()

        if not parsed:
            if on_stage_change:
                on_stage_change("done", 0, 0)
            return report

        if on_stage_change:
            on_stage_change("query", 0, len(parsed))

        report, t_stage = self._auto_stage_query(
            parsed, on_query_progress, on_query_result, report, t_stage, run_id=run_id
        )

        dl_list = self._core.download_list
        if dl_list:
            if on_stage_change:
                on_stage_change("download", 0, len(dl_list))
            _, dl_stats = self._download.download_stream(on_progress=on_download_progress, on_result=on_download_result)
            report["download_success"] = dl_stats.success
            record_download_stage(self._pipeline_store(), run_id, dl_stats)

        logger.info("阶段耗时 download: %.1fs (%d 成功)", _time.monotonic() - t_stage, report["download_success"])
        t_stage = _time.monotonic()

        result = self._auto_stage_archive_and_fallback(
            parsed, root_path, on_archive_result, on_stage_change, report, t_stage, run_id=run_id
        )
        self._notify_auto_pipeline_summary(result, context, root_path)
        return result


def _report_outcome(report: dict[str, int]) -> str:
    """自动管道 report → run 终态（有失败且有成功=partial；全失败=failed）。"""
    succeeded = int(report.get("download_success", 0) or 0) + int(report.get("organize_moved", 0) or 0)
    failed = int(report.get("organize_failed", 0) or 0)
    processed = int(report.get("scan", 0) or 0)
    return outcome_from_counts(succeeded=succeeded, failed=failed, processed=processed)
