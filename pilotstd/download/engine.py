# 模块：项目/下载/引擎脚本
# 下载引擎：适配器编排、后处理命名、并发控制、统计收集

from __future__ import annotations

import logging
import os
import sys
import time
from typing import Any, Callable, List, Optional

import requests

from ..core.file_utils import (
    ensure_dir,
    make_standard_filename,
)
from ..core.frozen import is_frozen
from ..core.notification.context import NotificationContext
from ..core.path_guard import validate_path_in_root
from ..core.std_utils import is_gb_code
from .adapters.base import BaseDownloadAdapter
from .capability_service import QUERY_TO_DOWNLOAD_SITE
from .capability_service import resolve as resolve_capability
from .failure_queue import prepare_task_for_persist
from .failures import build_failure_groups, finalize_task
from .filename_parts import build_filename_fields
from .models import ADOPTED_SKIP_MESSAGE, BatchDownloadStats, DownloadStatus, DownloadTask
from .part_cleanup import cleanup_stale_parts
from .retry_lifecycle import retry_pending_with_lifecycle
from .session import SessionManager
from .task_store import DownloadTaskStore

logger = logging.getLogger(__name__)

# 字节抓取的瞬时故障重试（与原收藏链下载重试的 3 次尝试口径一致）
_FETCH_MAX_ATTEMPTS = 3
# 抓取失败后第 1、2 次重试前分别等 2 秒、4 秒（共 3 次尝试），给源站短暂恢复时间、避免连续重试打得太密；取 2/4
# 秒的依据待作者确认。
_FETCH_BACKOFF_SECONDS = (2, 4)


class DownloadEngine:
    """文件下载引擎，负责适配器选择、文件后处理和统计。"""

    def __init__(
        self,
        adapters: List[BaseDownloadAdapter],
        session_manager: SessionManager,
        save_root: Optional[str] = None,
        min_delay: float = 1.0,
        max_delay: float = 2.0,
        batch_size: int = 10,
        long_rest: float = 15.0,
        max_workers: int = 2,
        max_retries: int = 2,
        db: Any = None,
    ):
        self._adapters = adapters
        self._session_mgr = session_manager
        if is_frozen():
            self._save_root = os.path.join(os.path.dirname(sys.executable), "downloads")
        elif save_root:
            self._save_root = save_root
        else:
            self._save_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "downloads"))
        self._min_delay = min_delay  # 请求间最小间隔秒数，防反爬
        self._max_delay = max_delay  # 请求间最大间隔秒数（实际随机取区间中值）
        self._batch_size = batch_size  # 每批下载数量，批次间长休息
        self._long_rest = long_rest  # 批次间休息秒数，避免触发站点限流
        self._max_workers = max_workers  # 并发下载线程数，2 线程平衡速度与反爬
        self._max_retries = max_retries  # 网络失败最大重试次数
        self._task_store = DownloadTaskStore(db) if db is not None else None
        self._db = db  # 下载能力表查询用；None 时 capability_service 走代码兜底

        ensure_dir(self._save_root)
        # 启动清理：删除超过 1 小时的 `.part`（下载中断残留；1 小时内可能仍在下载）
        try:
            removed = cleanup_stale_parts(self._save_root)
            if removed:
                # i18n-allow: 内部日志/参数
                logger.warning("启动清理残留 .part: %d 个", removed)
        except Exception:
            logger.exception("启动清理 .part 失败")

    # 公共接口

    def _persist_task(self, task: DownloadTask) -> None:
        # 落库前统一打失败分类并按退避排重试队列（无 db 时 prepare 仍是纯字段计算）
        prepare_task_for_persist(task)
        if self._task_store is not None:
            self._task_store.persist(task)

    def retry_pending(
        self,
        limit: int = 20,
        *,
        on_start: Callable[[int], None] | None = None,
        on_finish: Callable[[BatchDownloadStats | None], None] | None = None,
    ) -> int:
        """重启后自动重试未完成下载；可选生命周期回调仅用于状态显示，不改变重试/结果。"""
        return retry_pending_with_lifecycle(self, limit, on_start, on_finish)

    def fetch_bytes(self, task: DownloadTask) -> tuple[Optional[bytes], str]:
        """按任务路由到适配器取回内容，不落盘。返回 (内容, 错误信息)。

        供收藏下载链复用适配器编排（std_gov→openstd_download 映射、会话节流），
        由调用方决定落盘位置。采标标准直接拒绝（与 download_single 同口径）。
        网络类异常按 _FETCH_BACKOFF_SECONDS 退避重试；适配器自身给出的业务失败
        （缺 hcno / 暂无全文 / 验证码失败）不重试。
        """
        if task.query_result and getattr(task.query_result, "is_adopted", False):
            return None, ADOPTED_SKIP_MESSAGE
        adapter = self._find_adapter(task)
        if adapter is None:
            return None, self._no_adapter_message(task)

        last_error = ""
        for attempt in range(1, _FETCH_MAX_ATTEMPTS + 1):
            task.error_message = ""
            self._session_mgr.delay()
            try:
                content = adapter.download(task)
            # adapter.download 抛 requests.RequestException 时记下 last_error 并继续下一轮，不提前判失败。
            # 最多 _FETCH_MAX_ATTEMPTS 次、按退避表等待；只有适配器返回空内容/None 的业务失败才不再重试。
            except requests.RequestException as e:
                last_error = str(e)
                logger.warning("下载请求异常 (%d/%d): %s - %s", attempt, _FETCH_MAX_ATTEMPTS, task.standard_number, e)
            else:
                if content:
                    return content, ""
                # 适配器业务失败：重试无意义，直接回传其错误说明
                return None, task.error_message or "下载内容为空"
            if attempt < _FETCH_MAX_ATTEMPTS:
                time.sleep(_FETCH_BACKOFF_SECONDS[attempt - 1])
        return None, last_error

    def download_single(self, task: DownloadTask, skip_adopted: bool = True) -> DownloadTask:
        """下载单个任务，返回更新后的任务对象（含状态和本地路径）。"""
        # 查询阶段已判定为采标（采用国际标准）的任务默认直接置 SKIPPED 并跳过下载：这类标准版权受限、无全文，
        # 反复重试无意义。
        # 统计统一计 skipped_adopted 而非失败。
        if skip_adopted and task.query_result and getattr(task.query_result, "is_adopted", False):
            task.status = DownloadStatus.SKIPPED
            task.error_message = ADOPTED_SKIP_MESSAGE
            logger.info(f"跳过采标: {task.standard_number}")
            return finalize_task(task)

        # 下载前去重：目标文件已存在则跳过网络请求
        logger.debug("下载: %s | 适配器=%s", task.standard_number, task.source_site or "auto")
        existing_path = self._get_existing_file(task)
        if existing_path:
            task.status = DownloadStatus.SKIPPED
            task.saved_path = existing_path
            task.error_message = "文件已存在，跳过下载"
            logger.info(f"跳过已存在: {os.path.basename(existing_path)}")
            return finalize_task(task)

        adapter = self._find_adapter(task)
        if adapter is None:
            task.status = DownloadStatus.FAILED
            task.error_message = self._no_adapter_message(task)
            return finalize_task(task)

        self._session_mgr.delay()
        task.status = DownloadStatus.RUNNING

        try:
            content = adapter.download(task)
        # 只有 requests 的超时/连接异常归为可重试网络故障：未到 max_retries 时递增 retry_count 并置 RETRYING，用尽后置
        # FAILED。
        # 其它异常直接 FAILED，不占重试预算。
        except (requests.Timeout, requests.ConnectionError) as e:
            if task.retry_count < self._max_retries:
                task.retry_count += 1
                task.status = DownloadStatus.RETRYING
                task.error_message = f"网络异常，将重试 ({task.retry_count}/{self._max_retries}): {e}"
                logger.warning(task.error_message)
                return finalize_task(task)
            task.status = DownloadStatus.FAILED
            task.error_message = str(e)
            return finalize_task(task)
        except Exception as e:
            task.status = DownloadStatus.FAILED
            task.error_message = str(e)
            # 未知异常归 other，但**不得吞栈**：保留完整堆栈供排障（分类仍是可重试的 other）
            logger.exception("下载未知异常: %s | %s", task.standard_number, e)  # i18n-allow: 内部排障日志
            return finalize_task(task)

        if not content:  # None 或空 bytes 均视为失败
            # 适配器在下载阶段才发现的采标标准（版权闸）→ 归入「采标跳过」，
            # 与查询阶段就判定的采标同一统计口径（skipped_adopted），
            # 否则会被计成失败并被链路当成可重试错误。
            if task.error_message == ADOPTED_SKIP_MESSAGE:
                task.status = DownloadStatus.SKIPPED
                logger.info("跳过采标（下载阶段判定）: %s", task.standard_number)
                return finalize_task(task)
            task.status = DownloadStatus.FAILED
            logger.warning(
                "下载失败(content为空): %s | %s",
                task.standard_number,
                task.error_message or "无错误信息",
            )
            return finalize_task(task)

        saved = self._save_file(task, content, adapter)
        if saved:
            task.status = DownloadStatus.SUCCESS
        else:
            task.status = DownloadStatus.FAILED
            if not task.error_message:
                task.error_message = "文件保存失败"
        return finalize_task(task)

    def _execute_retry_batch(
        self,
        batch: List[DownloadTask],
        tasks: List[DownloadTask],
        task_index: dict[int, int],
        skip_adopted: bool,
        results: List[Optional[DownloadTask]],
    ) -> None:
        """执行一批下载任务的重试循环，原地修改 results。"""
        import concurrent.futures

        for retry_round in range(self._max_retries + 1):
            pending = [t for t in batch if t.status in (DownloadStatus.PENDING, DownloadStatus.RETRYING)]
            if not pending:
                break
            if retry_round > 0:
                wait = 2**retry_round  # 指数退避: 2s/4s/...
                logger.info(
                    "重试第 %d 轮，%d 个任务，等待 %ds",
                    retry_round,
                    len(pending),
                    wait,
                )
                time.sleep(wait)

            with concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers) as executor:
                futures = {}
                for task in pending:
                    idx = task_index[id(task)]
                    future = executor.submit(self.download_single, task, skip_adopted)
                    futures[future] = idx

                for future in concurrent.futures.as_completed(futures):
                    idx = futures[future]
                    try:
                        results[idx] = future.result()
                    # 某个下载线程抛异常时在这里把它标为 FAILED、写入 error_message 并放回对应结果槽，其它任务继续；
                    # 这样单条坏任务不会中断整批，也会照常被计入失败统计。
                    except Exception as e:
                        logger.error(f"下载线程异常: {e}")
                        task = tasks[idx]
                        task.status = DownloadStatus.FAILED
                        task.error_message = str(e)
                        results[idx] = task

    @staticmethod
    def _collect_batch_stats(completed: List[DownloadTask], stats: BatchDownloadStats) -> None:
        """原地更新批量下载统计。"""
        for task in completed:
            if task.status == DownloadStatus.SUCCESS:
                stats.success += 1
            elif task.status == DownloadStatus.SKIPPED:
                stats.skipped_adopted += 1
            elif task.status == DownloadStatus.FAILED:
                stats.failed += 1
                # 通知聚合 B1-1：置 FAILED 时采集**逐条失败明细**（4 列口径）。
                # · standard_name：从 task.query_result 取（`download/models.py:27` 的关联查询结果）；
                #   取不到一律填 "-"（不猜、不报错）。
                # · error_type：按 task.error_message 的关键词映射到既定枚举
                #   （`not_found` / `parse` / `network` / `timeout` / `unknown`）；映射不出即 `unknown`。
                _err = (getattr(task, "error_message", "") or "").lower()
                if "timeout" in _err or "timed out" in _err:
                    _etype = "timeout"
                elif any(k in _err for k in ("connect", "network", "ssl", "dns", "refused")):
                    _etype = "network"
                elif any(k in _err for k in ("parse", "decode", "invalid")):
                    _etype = "parse"
                elif any(k in _err for k in ("not found", "404")):
                    _etype = "not_found"
                else:
                    _etype = "unknown"
                stats.failed_items.append(
                    {
                        "standard_number": getattr(task, "standard_number", "") or "-",
                        "standard_name": getattr(getattr(task, "query_result", None), "std_name", "") or "-",
                        "error_type": _etype,
                        "error_message": (getattr(task, "error_message", "") or "")[:120] or "-",
                    }
                )
            else:
                stats.errors += 1
        # 失败分类汇总（推荐#6）：通知/日报只渲染「reason 计数 + 样本标准号」，不逐条刷屏
        stats.failure_groups = build_failure_groups(completed)

    @staticmethod
    def _notify_download_complete(
        notification_mgr: Any,
        stats: BatchDownloadStats,
        correlation_id: str = "",
        context: NotificationContext | None = None,
    ) -> None:
        """发送批量下载完成通知。

        `correlation_id`：**一次批量下载 = 一个批次**（通知聚合 B1 · E1）。
        由 `download_batch` 在入口生成一次并透传——通知聚合器据此走①批次键
        （`correlation_id × notify_event`），把整批的下载/规范化/存档通知收敛成**同一条**；
        为空则退化为 ②日常键（按实体分组）。
        """
        if not notification_mgr:
            return
        try:
            notification_mgr.send_event(
                "batch_download_complete",
                {
                    "correlation_id": correlation_id,
                    "total": stats.total,
                    "success": stats.success,
                    "failed": stats.failed + stats.errors,
                    "skipped": stats.skipped_adopted,
                    # 通知聚合 B1-1：失败明细（4 列口径；G-045 契约要求声明的 key 由生产者提供）
                    "failed_items": stats.failed_items,
                    # 推荐#6：失败分类汇总（reason 计数 + 样本标准号，供正文一行渲染）
                    "failure_groups": stats.failure_groups,
                },
                context=context,
            )
        except Exception as e:
            logger.warning("批量下载完成通知发送失败: %s", e)

    def download_batch(
        self,
        tasks: List[DownloadTask],
        skip_adopted: bool = True,
        notification_mgr: Any = None,
        context: NotificationContext | None = None,
    ) -> tuple[List[DownloadTask], BatchDownloadStats]:
        """批量下载，支持网络失败自动重试。"""
        import time as _time

        # 通知聚合 B1 · E1：**一次批量下载 = 一个批次**（与"一次导入"共用上下文键时即整条导入的阶段之一）。
        from pilotstd.core.notification.batch import ensure_batch_key as _ensure_batch_key

        _batch_key = _ensure_batch_key("dl")

        _dl_t0 = _time.monotonic()
        _total = len(tasks)
        stats = BatchDownloadStats(total=_total)
        results: List[Optional[DownloadTask]] = [None] * len(tasks)
        # 预建任务到索引的映射，避免重试循环中(²)的.索引()调用
        task_index = {id(t): i for i, t in enumerate(tasks)}
        # 先落 pending，再执行；重启后可按 task_queue 续跑
        for task in tasks:
            self._persist_task(task)

        for batch_start in range(0, len(tasks), self._batch_size):
            batch_end = min(batch_start + self._batch_size, len(tasks))
            batch = tasks[batch_start:batch_end]

            self._execute_retry_batch(batch, tasks, task_index, skip_adopted, results)

            if batch_end < len(tasks):
                _elapsed = _time.monotonic() - _dl_t0
                _pct = int(batch_end / _total * 100) if _total > 0 else 0
                logger.info(
                    "下载进度: %d/%d (%d%%) 已耗时 %.0fs，休息 %ds",
                    batch_end,
                    _total,
                    _pct,
                    _elapsed,
                    self._long_rest,
                )
                time.sleep(self._long_rest)

        completed = [r for r in results if r is not None]
        self._collect_batch_stats(completed, stats)
        for task in completed:
            self._persist_task(task)
        self._notify_download_complete(notification_mgr, stats, _batch_key, context)

        return completed, stats

    def run_paced_batches(self, items: List[Any], worker: Any) -> List[Any]:
        """按引擎节奏对条目逐个执行 worker：分批 + 批内并发 + 批间冷却。

        节奏参数（batch_size / max_workers / long_rest）与手动批量下载同源，
        收藏下载链据此复用同一套限流口径，不再自设"每天 N 条"上限；
        会话层的随机延迟由调用方在 worker 内经 SessionManager 生效。

        单个 worker 抛异常只把该项落为 None（不中断整批），由调用方判定成败。
        """
        import concurrent.futures

        results: List[Any] = []
        total = len(items)
        for start in range(0, total, self._batch_size):
            batch = items[start : start + self._batch_size]
            with concurrent.futures.ThreadPoolExecutor(max_workers=self._max_workers) as pool:
                futures = [pool.submit(worker, item) for item in batch]
                for future in futures:
                    try:
                        results.append(future.result())
                    # 批量调用中某个 worker 抛异常时只记 error 并在结果列表对应位置追加 None，保持结果与输入顺序对齐、
                    # 后续批次继续跑。
                    # None 表示该任务失败，调用方不能当空成功。
                    except Exception as e:
                        logger.error("批量任务线程异常: %s", e)
                        results.append(None)
            done = start + len(batch)
            if done < total:
                logger.info("批量任务进度: %d/%d，休息 %ds", done, total, self._long_rest)
                time.sleep(self._long_rest)
        return results

    # ---- 内部 ----

    def _resolve_target_path(self, task: DownloadTask) -> str:
        """解析任务的标准号并生成目标文件路径，校验路径范围。"""
        query = task.query_result
        std_name = getattr(query, "standard_name", "") if query else ""
        fields = build_filename_fields(task.standard_number)
        filename = make_standard_filename(
            fields.pop("logical_code"),
            fields.pop("number"),
            fields.pop("year"),
            std_name,
            ext=".pdf",
            **fields,
        )
        # 仅保留文件名，剥离可能混入的路径分隔符
        filename = os.path.basename(filename)
        final_path = os.path.join(self._save_root, filename)
        validate_path_in_root(final_path, self._save_root)  # 路径遍历防护
        return final_path

    def _get_existing_file(self, task: DownloadTask) -> Optional[str]:
        """计算目标文件路径，如果已存在则返回路径，否则返回 None。"""
        target_path = self._resolve_target_path(task)
        return target_path if os.path.exists(target_path) else None

    # 查询站点名→下载适配器名映射（查询和下载的_命名体系不同；唯一真相源在
    # capability_service.QUERY_TO_DOWNLOAD_SITE，这里再导出以兼容既有引用/文档）
    _QUERY_TO_DOWNLOAD_SITE = QUERY_TO_DOWNLOAD_SITE

    @staticmethod
    def _logical_code(task: DownloadTask) -> str:
        """取任务标准号的标准代号（如 `GB`、`GB/T`、`AQ/T`），解析不出返回空串。

        ⚠️ 必须用 `_parse_result_number` 的 `raw_code`：它的 `code` 字段已去掉斜杠
        （`GB/T` → `GBT`），而 `GB_CODES` 里存的是带斜杠的 `GB/T`，用 `code` 会把
        全部 GB/T 标准误判成非国标。
        """
        from ..query.search_strategy import _parse_result_number

        parsed = _parse_result_number(task.standard_number)
        if parsed and parsed.get("raw_code"):
            return str(parsed["raw_code"])
        return task.standard_number.split()[0] if " " in task.standard_number else task.standard_number

    def _no_adapter_message(self, task: DownloadTask) -> str:
        """无适配器时的可诊断错误：带上 source_site 与标准性质。

        原文案统一为"没有匹配的下载适配器"，把"路由落在未接下载的站点"和"标准类型
        本就不支持"混成一句，掩盖真实原因（2026-10-16 缺陷报告的次要发现）。
        """
        # 下面三条文案是 API 下载结果 `error` 字段的中文契约文案，与 ADOPTED_SKIP_MESSAGE
        # 及本文件既有错误文案同口径（调用方按文本识别业务终态），故不进 i18n。
        site = task.source_site or "-"
        code = self._logical_code(task) or "?"
        if getattr(task.query_result, "is_adopted", False):
            # i18n-allow: API error 字段的中文契约文案（同 ADOPTED_SKIP_MESSAGE 口径）
            return f"采标标准版权受限（{task.standard_number}, source_site={site}），无下载适配器"
        if is_gb_code(code):
            # i18n-allow: API error 字段的中文契约文案（同 ADOPTED_SKIP_MESSAGE 口径）
            return f"国标 {code} 未匹配到下载适配器（source_site={site}）：openstd 下载适配器未注册"
        # i18n-allow: API error 字段的中文契约文案（同 ADOPTED_SKIP_MESSAGE 口径）
        return f"非国标标准（代号={code}, source_site={site}），无下载适配器"

    def _find_adapter(self, task: DownloadTask) -> Optional[BaseDownloadAdapter]:
        """按任务路由到下载适配器：显式指定 → 能力判定 → can_handle 兜底。

        ⚠️ `source_site` 是**查询路由的产物**（哪个查询站点先答出来），与"该标准能否
        下载"无关：21 个查询适配器都可能答出一条国标，而 `openstd_download` 只出现在
        下载侧命名里 —— 只看 `source_site` 会让**同一部国标**因路由落点不同而时能下、
        时不能下（2026-10-16 实测：`GB 2894-2025` 落在 `cssn` 却无法下载）。

        因此显式指定落空后，交给 `capability_service` 按「能力表（v77）→ 代码兜底」判定
        标准性质与适配器；非国标仍返回 None，由调用方给出清晰的"非国标"错误。
        """
        if task.source_site:
            for a in self._adapters:
                if a.site_name == task.source_site:
                    return a
        capability = resolve_capability(task.standard_number, task.source_site, db=self._db)
        if capability.downloadable and capability.adapter:
            for a in self._adapters:
                if a.site_name == capability.adapter:
                    return a
        # 能力判定的适配器未注册（或不可下载）→ 回退 can_handle 兜底
        for a in self._adapters:
            if a.can_handle(task):
                return a
        return None

    def _save_file(self, task: DownloadTask, content: bytes, adapter: BaseDownloadAdapter) -> bool:
        """保存下载内容到规范命名的文件。

        **内容二次校验**（D2-1）：引擎是落盘前最后一道防线，站点返回的 HTML 错误页/
        空壳文档必须拒绝，不能因为适配器漏判就当成标准文件入库。
        **原子落盘**（D2-2）：先写 `.part` 再 `os.replace`，写一半失败不会留下残文件。
        """
        try:
            final_path = self._resolve_target_path(task)
            try:
                validate_path_in_root(final_path, self._save_root)
            except ValueError:
                logger.error("路径校验失败: %s", final_path)
                task.error_message = "路径校验失败"
                return False

            ext = os.path.splitext(final_path)[1].lower()
            if ext == ".pdf" and content[:5] != b"%PDF-":
                logger.warning("拒绝入库(非PDF): %s | 前32字节=%r", final_path, content[:32])
                task.error_message = "下载内容非 PDF（疑似错误页）"
                return False
            # 仅当目标文件后缀是 .doc/.docx 且内容不足 512 字节时拒绝入库。
            # 但当前 _resolve_target_path 固定生成 .pdf，正常下载进不到这个分支（单测靠 monkeypatch 路径命中）；512
            # 字节的依据待作者确认。
            if ext in (".doc", ".docx") and len(content) < 512:
                logger.warning("拒绝入库(文档过小): %s (%d bytes)", final_path, len(content))
                task.error_message = "下载内容过小，疑似无效文档"
                return False

            tmp_path = final_path + ".part"
            try:
                with open(tmp_path, "wb") as f:
                    f.write(content)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp_path, final_path)
            except OSError:
                if os.path.exists(tmp_path):
                    try:
                        os.remove(tmp_path)
                    except OSError:
                        logger.warning("清理临时文件失败: %s", tmp_path)  # i18n-allow: 内部运维日志
                raise

            task.saved_path = final_path
            # i18n-allow: 内部日志
            logger.info(f"保存成功: {final_path}")
            return True
        except OSError as e:
            # i18n-allow: API error 字段的中文契约文案
            logger.error(f"保存失败: {task.standard_number} - {e}")
            task.error_message = str(e)
            return False
