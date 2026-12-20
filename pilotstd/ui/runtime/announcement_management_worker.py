"""Win 公告解析/重解析后台 worker（WG-02）：网络与解析不占 UI 线程，共用公告单飞租约。"""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from pilotstd.core.task_reason import redact_error

from .announcement_auto import end_announcement_run, try_begin_announcement_run


class AnnouncementTaskWorker(QThread):
    """单公告动作 worker；成功/失败均发终态并 finally 释放租约，失败不删除旧公告记录。"""

    done_signal = pyqtSignal(object)
    failed_signal = pyqtSignal(str)
    busy_occurred = pyqtSignal()

    def __init__(self, mgr: Any, action: str, announce_no: str, source_site: str, parent: Any = None) -> None:
        super().__init__(parent)
        self._mgr = mgr
        self._action = action
        self._announce_no = announce_no
        self._source_site = source_site

    def run(self) -> None:
        """在 QThread 内调用共享内核；与抓取/其他公告动作互斥，拿不到租约不并发执行。"""
        # 拿不到公告单飞租约说明已有抓取或解析在跑，本次跳过且不能释放别人的锁。
        if not try_begin_announcement_run():
            self.busy_occurred.emit()
            return
        try:
            if self._action == "parse":
                result = self._mgr.run_local_attachment_parse(self._announce_no, self._source_site)
            else:
                result = self._mgr.run_local_reparse(self._announce_no, self._source_site)
            self.done_signal.emit(result)
        # 后台异常转为可读失败信号，不能让线程异常吞掉旧数据保留结果。
        except Exception as exc:
            self.failed_signal.emit(redact_error(str(exc)) or exc.__class__.__name__)
        finally:
            end_announcement_run()
