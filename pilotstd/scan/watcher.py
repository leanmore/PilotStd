# 项目/扫描/监控器脚本—增量文件监控（事件驱动+_索引持久化）
# 处理创建/修改/删除/移动四类事件，自动更新索引
# 封装生命周期，启动时先全量扫描再启动增量监控
"""基于 watchdog 的文件系统监控器，实现增量扫描。

2026-12-07（#9）：监听不再只更新索引——文件落盘（经去抖稳定后）会通过可注入的
`archive_callback` 交给门面的既有归档入口（`archive_standards`）做自动归档；
`archive_callback=None` 或 `watchdog.auto_archive=false` 时保持旧行为（只索引）。
回调在 watchdog 线程里执行，**失败只记日志不抛**，不影响后续事件。
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any, Callable, List, Optional

from watchdog.events import FileSystemEvent, PatternMatchingEventHandler
from watchdog.observers import Observer

logger = logging.getLogger(__name__)

#: 落盘去抖默认值（秒）：watchdog 会对「下载完成/复制」连发 created+modified，
#: 归档必须等文件不再变化后再做，否则会把半截文件搬走。
DEFAULT_ARCHIVE_DELAY_SECONDS = 2.0

#: 归档回调契约：`callback(path)`；返回结构化结果（可忽略），异常由 watcher 捕获记日志。
ArchiveCallback = Callable[[str], Any]


def _log_trace_id() -> str:
    """生成日志结构化上下文用的短随机追踪号（线程安全，无依赖）。"""
    import secrets

    return secrets.token_hex(4)


class FileWatchHandler(PatternMatchingEventHandler):
    """文件变更事件处理器：过滤 → 哈希 → 解析 → 更新 file_index →（可选）自动归档。"""

    def __init__(
        self,
        file_index: Any,
        parser: Any,
        patterns: Optional[list[str]] = None,
        ignore_patterns: Optional[list[str]] = None,
        skip_dir_patterns: Optional[list[str]] = None,
        archive_callback: Optional[ArchiveCallback] = None,
        archive_delay_seconds: float = DEFAULT_ARCHIVE_DELAY_SECONDS,
    ) -> None:
        super().__init__(patterns=patterns, ignore_patterns=ignore_patterns, ignore_directories=True)
        self._file_index = file_index
        self._parser = parser
        self._skip_dir_patterns = skip_dir_patterns or []
        self._archive_callback = archive_callback
        self._archive_delay = max(0.0, float(archive_delay_seconds))
        # 同一路径的连发事件只保留最后一个 timer（去抖）；`stop()` 时统一取消
        self._archive_lock = threading.Lock()
        self._archive_timers: dict[str, threading.Timer] = {}

    def _should_skip(self, path: str) -> bool:
        """检查路径是否在跳过目录/外部送回终态/本进程自写路径下（归档管道 v2 循环切断）。"""
        norm = os.path.normpath(path).lower()

        for pat in self._skip_dir_patterns:
            if pat.lower() in norm.split(os.sep):
                return True
        # D8：`inbox/_external` 是单向终点；自身写入在跳过时清除加速标记。
        # 正确性靠持久 `SENT_TO_INBOX` 审计，内存集合只加速。
        from ..monitor.external_writes import clear_self_write, is_self_write, is_terminal_path

        if is_terminal_path(path):
            logger.debug("watcher 跳过终态目录(_external/_quarantine): %s", path)  # i18n-allow: 内部运维日志
            return True
        if is_self_write(path):
            clear_self_write(path)
            logger.debug("watcher 跳过自身写入: %s", path)  # i18n-allow: 内部运维日志
            return True
        return False

    @staticmethod
    def _consume_self_write(path: str) -> bool:
        """本进程自写事件 → 忽略并清标记（只作加速；持久正确性由审计 sent 记录保证）。"""
        from ..monitor.external_writes import clear_self_write, is_self_write

        if not is_self_write(path):
            return False
        clear_self_write(path)
        return True

    # ____—计算哈希→解析→更新索引，异常静默丢弃
    def _handle_new_or_modified(self, path: str) -> None:
        """处理文件创建或修改：计算哈希 → 解析文件名 → 更新索引 → 触发自动归档。"""
        if self._should_skip(path):
            return
        if self._consume_self_write(path):
            logger.debug("watcher 忽略自写事件: %s", path)  # i18n-allow: 内部运维日志
            return
        parsed = None
        try:
            from ..core.file_utils import hash_file_content

            file_hash = hash_file_content(path)
            parsed = self._parser.parse(os.path.basename(path))
            if parsed:
                self._file_index.upsert(
                    file_path=path,
                    logical_code=parsed.logical_code,
                    number=parsed.number,
                    year=parsed.year,
                    part=getattr(parsed, "part", None),
                    std_name=getattr(parsed, "std_name", ""),
                    file_hash=file_hash,
                    status=getattr(parsed, "effect_status", "") or "",
                    raw_number=getattr(parsed, "raw_number", ""),
                )
        except OSError as e:
            # 注意：不能引用 file_hash（计算哈希本身就可能抛 OSError，此时它未绑定）
            logger.debug("watcher index file failed (locked/deleted, %s): %s", path, e)
        # OSError（占用/已删）在上面单独按 debug 降级；到这里是其余异常（解析器、索引 SQL 等）：只 warning 留堆栈，
        # 不让它冒到监听回调。
        # finally 仍会调度自动归档（不可解析也回调），所以代价是本条索引/哈希可能没更新，而不是归档被取消；
        # 归档入口会再记录失败原因。
        except Exception:
            # i18n-allow: 内部运维日志
            logger.warning("watcher 文件事件处理失败: %s", path, exc_info=True)
        finally:
            # #9：索引之后自动归档（不可解析也回调：由归档入口逐条记录原因，不静默丢文件）
            self._schedule_archive(path)

    # ── 自动归档（#9）：去抖 + 线程安全 + 失败不打断监听 ──

    def _schedule_archive(self, path: str) -> None:
        """把一次落盘事件排入去抖 timer；同路径后续事件覆盖前一个 timer。"""
        if self._archive_callback is None:
            return
        with self._archive_lock:
            previous = self._archive_timers.pop(path, None)
            if previous is not None:
                previous.cancel()
            timer = threading.Timer(self._archive_delay, self._run_archive, args=(path,))
            timer.daemon = True
            self._archive_timers[path] = timer
            timer.start()

    def _run_archive(self, path: str) -> None:
        """timer 到期：文件仍存在才回调归档入口；任何异常只记日志（监听线程不退出）。"""
        with self._archive_lock:
            self._archive_timers.pop(path, None)
        if self._archive_callback is None:
            return
        if not os.path.isfile(path):
            logger.debug("watcher 自动归档跳过（文件已消失）: %s", path)  # i18n-allow: 内部运维日志
            return
        try:
            self._archive_callback(path)
        # 归档回调在去抖 timer 线程里执行，异常只 warning 并带 trace 标识、不外抛，避免一次归档失败影响后续事件和监听。
        # 代价是这次自动归档未确认完成，文件可能仍在 inbox 或只被部分处理，没有自动重试，
        # 只能看日志后人工核对或等新事件再次触发。
        except Exception:
            # i18n-allow: 内部运维日志
            logger.warning(
                "watcher 自动归档回调失败: trace_id=%s source_type=file_watcher target_chat_id=- path=%s",
                _log_trace_id(),
                path,
                exc_info=True,
            )

    def cancel_pending_archives(self) -> int:
        """取消所有未到期的归档 timer，返回取消数量（`FileWatcher.stop()`/测试用）。"""
        with self._archive_lock:
            timers = list(self._archive_timers.values())
            self._archive_timers.clear()
        for timer in timers:
            timer.cancel()
        return len(timers)

    def on_created(self, event: FileSystemEvent) -> None:
        self._handle_new_or_modified(str(event.src_path))

    def on_modified(self, event: FileSystemEvent) -> None:
        self._handle_new_or_modified(str(event.src_path))

    def on_deleted(self, event: FileSystemEvent) -> None:
        """文件删除事件：从 file_index 中移除已删除的文件路径（并取消其归档 timer）。"""
        if self._should_skip(str(event.src_path)):
            return
        with self._archive_lock:
            timer = self._archive_timers.pop(str(event.src_path), None)
        if timer is not None:
            timer.cancel()
        try:
            # D1：删除事件不硬删登记，标 missing 保留记录与审计（30 天清理另跑）。
            self._file_index.mark_missing(event.src_path)
        except Exception:
            # 批次3-A：索引移除失败必须记录（文件已删但索引残留 → 脏索引），禁止静默吞错
            logger.warning(
                "watcher 索引移除失败: trace_id=%s source_type=file_watcher target_chat_id=- path=%s",
                _log_trace_id(),
                event.src_path,
                exc_info=True,
            )

    def on_moved(self, event: FileSystemEvent) -> None:
        """文件移动/重命名：删除旧路径 → 按新路径重新索引（并触发新路径归档）。"""
        if self._should_skip(str(event.dest_path)):
            return
        with self._archive_lock:
            stale = self._archive_timers.pop(str(event.src_path), None)
        if stale is not None:
            stale.cancel()
        try:
            self._file_index.remove(event.src_path)  # 先移除旧路径索引
            self._handle_new_or_modified(str(event.dest_path))  # 再按新路径重新索引
        except Exception:
            # 批次3-A：移动后索引更新失败必须记录（新旧路径索引漂移），禁止静默吞错
            logger.warning(
                "watcher 索引移动更新失败: trace_id=%s source_type=file_watcher target_chat_id=- "
                "src=%s dest=%s",
                _log_trace_id(),
                event.src_path,
                event.dest_path,
                exc_info=True,
            )


class FileWatcher:
    """文件系统监控器：封装 watchdog Observer 生命周期和启动策略。"""

    def __init__(
        self,
        file_index: Any,
        parser: Any,
        config_manager: Any,
        archive_callback: Optional[ArchiveCallback] = None,
        archive_delay_seconds: float = DEFAULT_ARCHIVE_DELAY_SECONDS,
    ) -> None:
        self._file_index = file_index
        self._parser = parser
        self._observer: Any = None  # watchdog Observer 类型桩不完整
        self._watched_dirs: List[str] = []
        self._handler: Optional[FileWatchHandler] = None
        # #9：落盘自动归档（门面注入 archive_standards 单文件入口）
        self._archive_callback = archive_callback
        self._archive_delay = archive_delay_seconds

        # 从配置获取过滤规则（与保持一致）
        exts = config_manager.get("scan.extensions", [".pdf", ".doc", ".docx", ".txt"])
        self._patterns = [f"*{ext}" for ext in exts]
        self._skip_dir_names = config_manager.get("scan.skip_folders", ["过期作废"])
        self._skip_keywords = config_manager.get("scan.exclude_patterns", [])
        # 归档开关（配置单源 default True；false 时退回「只更新索引」旧行为）
        self._auto_archive = bool(config_manager.get("watchdog.auto_archive", True))

    def start(self, root_paths: List[str]) -> None:
        """启动文件监控。先全量扫描填充索引，再启动 watcher。"""
        if self._observer is not None:
            return  # 已在运行

        self._watched_dirs = root_paths
        handler = FileWatchHandler(
            file_index=self._file_index,
            parser=self._parser,
            patterns=self._patterns,
            skip_dir_patterns=self._skip_dir_names,
            archive_callback=self._archive_callback if self._auto_archive else None,
            archive_delay_seconds=self._archive_delay,
        )
        self._handler = handler
        self._observer = Observer()
        for path in root_paths:
            if os.path.isdir(path):
                self._observer.schedule(handler, path, recursive=True)  # 递归监控整个目录树
                logger.info("watcher 已启动: %s", path)
            else:
                logger.warning("watcher 跳过不存在的目录: %s", path)
        self._observer.start()

    def stop(self) -> None:
        """停止文件监控（先取消未到期的自动归档 timer，再停 Observer）。"""
        if self._handler is not None:
            self._handler.cancel_pending_archives()
        if self._observer:
            self._observer.stop()
            self._observer.join(timeout=5)
            self._observer = None
            logger.info("watcher 已停止")

    @property
    def is_running(self) -> bool:
        return self._observer is not None and self._observer.is_alive()
