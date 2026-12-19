# 项目//工作者/归档脚本—，从工作者脚本拆分
# 分隔
# 后台归档线程：文件移动 + 磁盘空间检查 + 断点续做。
import logging
import os
import shutil
import threading
import time as _time
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from pilotstd.core.status import Status

from ...core.file_utils import make_standard_filename
from ...core.notification.context import NotificationContext
from ...i18n import _ as tr
from ...organizer.industry_lookup import get_folder_name
from ..errors import format_ui_error
from ._common import (
    _WORKER_BATCH_SIZE,
    _WORKER_FLUSH_INTERVAL,
    WorkerAborted,
    _log_progress,
    _pct,
    check_stop,
    wait_pause_or_abort,
)

logger = logging.getLogger(__name__)


# ──：归档线程──


class ArchiveWorker(QThread):
    """后台归档线程：移动文件到标准库目录，含磁盘检查+断点续做。"""

    progress = pyqtSignal(int)
    batch_ready = pyqtSignal(list)
    finished_signal = pyqtSignal()
    error = pyqtSignal(str)

    def __init__(
        self,
        mgr: Any,
        parsed_list: Any,
        library_root: Any,
        config: Any = None,
        overwrite: bool = False,
        pause_event: Any = None,
        parent: Any = None,
    ) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self.parsed_list = parsed_list
        self.library_root = library_root
        self._config = config
        self._overwrite = overwrite
        self._pause_event = pause_event
        self._stopped = False

    def stop(self) -> None:
        self._stopped = True

    def run(self) -> None:
        """在线程中执行归档流式处理，批量通知 UI。
        try/finally 保证任何退出路径（含磁盘不足提前 return）都恰好发射一次 finished_signal。
        """
        _t_start = _time.monotonic()
        try:
            total_size = 0
            for p in self.parsed_list:
                check_stop(self)  # #17a：大列表求和的循环内也设检查点
                if p.source_path and os.path.exists(p.source_path):
                    total_size += os.path.getsize(p.source_path)
            _disk_root = self.library_root if os.path.exists(self.library_root) else os.path.dirname(self.library_root)
            _, _, free = shutil.disk_usage(_disk_root)
            if total_size > free * 0.9:
                self.error.emit(
                    tr("worker.disk_space_low").format(
                        need=f"{total_size / 1024 / 1024:.0f}",
                        free=f"{free / 1024 / 1024:.0f}",
                    )
                )
                return  # 提前返回，finally 保证 finished_signal 发射

            batch: list[tuple[Any, ...]] = []
            last_flush = _time.monotonic()
            _last_log = _t_start

            def on_result(idx: Any, status: Any) -> None:
                """收集归档结果到批次，达到阈值或超时后批量发射。"""
                nonlocal batch, last_flush
                check_stop(self)  # #17a：单条粒度中断检查点（中止底层归档流）
                batch.append((idx, status))
                now = _time.monotonic()
                if len(batch) >= _WORKER_BATCH_SIZE or (batch and now - last_flush >= _WORKER_FLUSH_INTERVAL):
                    self.batch_ready.emit(batch)
                    batch = []
                    last_flush = now

            def on_progress(cur: int, total: int) -> None:
                """更新进度百分比，每 15 秒输出阶段日志。"""
                nonlocal _last_log
                check_stop(self)  # #17a
                wait_pause_or_abort(self._pause_event, self)
                self.progress.emit(_pct(cur, total))
                now = _time.monotonic()
                if now - _last_log >= 15:
                    _log_progress(logger, "归档", cur, total, _t_start)  # i18n-allow: 进度日志标签
                    _last_log = now

            logger.info("[ArchiveWorker] about to call archive_standards")
            # B2：归档可能卡在慢盘/网络卷；用守卫等待给出 UI 终态（不强行杀线程，
            # 后台 daemon 线程在 IO 返回后自行退出）。
            done = threading.Event()
            outcome: dict[str, BaseException] = {}

            def _archive() -> None:
                """在守护线程中执行阻塞归档；异常交回外层统一发 error。"""
                try:
                    self._mgr.archive_standards(
                        self.parsed_list,
                        progress_callback=on_progress,
                        on_result=on_result,
                        overwrite=self._overwrite,
                        # 桌面单用户模式，user_id 固定 1；多用户桌面需从登录态取
                        context=NotificationContext(scope="system"),
                    )
                except BaseException as exc:  # 含 WorkerAborted，交回外层统一处理
                    outcome["error"] = exc
                finally:
                    done.set()

            threading.Thread(target=_archive, daemon=True, name="archive-move").start()
            if not done.wait(self._timeout_seconds()):
                self.error.emit(tr("worker.archive_timeout"))
                return
            if "error" in outcome:
                raise outcome["error"]
            logger.info("[ArchiveWorker] archive_standards returned")
            if batch and not self._stopped and not self.isInterruptionRequested():
                self.batch_ready.emit(batch)
        except WorkerAborted:
            logger.info("[ArchiveWorker] 收到停止请求，已在中止点退出")
        except Exception as e:
            self.error.emit(format_ui_error(e))
        finally:
            _elapsed = _time.monotonic() - _t_start
            logger.info("[ArchiveWorker] elapsed=%.1fs", _elapsed)
            self.finished_signal.emit()

    def _timeout_seconds(self) -> float:
        """归档守卫超时（秒）：配置分钟数，缺省 120 分钟。"""
        try:
            minutes = float(self._mgr.cfg.get("archive.timeout_minutes", 120) or 120)
        # 读取 archive.timeout_minutes 缺失、非法或配置对象不可用时回退 120 分钟，坏配置不让归档 worker 起不来。
        # 代价是卡住的归档要等满 2 小时才被守卫中止。
        except (AttributeError, TypeError, ValueError):
            minutes = 120.0
        return max(1.0, minutes) * 60.0

    # ── 目标路径计算（静态方法）──

    @staticmethod
    def target_path(parsed: Any, library_root: str, config: Any = None) -> str | None:
        """根据解析信息计算标准文件的目标归档路径。"""
        name = make_standard_filename(
            logical_code=parsed.logical_code,
            number=parsed.number,
            year=parsed.year,
            std_name=parsed.std_name,
            part=getattr(parsed, "part", None),
            language=getattr(parsed, "language", ""),
            num_prefix=getattr(parsed, "num_prefix", ""),
            num_suffix=getattr(parsed, "num_suffix", ""),
            ext=getattr(parsed, "ext", ".pdf"),
            raw_number=getattr(parsed, "raw_number", None),
        )
        folder = get_folder_name(parsed.logical_code)
        target_dir = os.path.join(library_root, folder)
        if parsed.effect_status in (
            Status.WITHDRAWN.value,
            Status.WITHDRAWN_NORMALIZED.value,
            Status.VOIDED.value,
            Status.SUPERSEDED.value,
            Status.EXPIRED.value,
        ):
            target_dir = os.path.join(target_dir, "过期作废")  # i18n-allow: 业务目录名（数据值）
        return os.path.join(target_dir, name)
