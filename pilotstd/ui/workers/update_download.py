# 模块：项目//工作者/_下载脚本
"""UpdateDownloadWorker — 后台下载更新文件，通过信号通知进度。"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

from PyQt6.QtCore import QThread, pyqtSignal

from ...i18n import _
from ...platform.desktop_audit import audit_update_failed, audit_update_replace

logger = logging.getLogger(__name__)


class UpdateDownloadWorker(QThread):
    """后台线程：下载更新文件 + 生成更新脚本。"""

    progress_msg = pyqtSignal(str)  # 状态栏消息
    download_ready = pyqtSignal(str)  # bat 脚本路径（成功）
    download_failed = pyqtSignal(str)  # 错误信息（失败）

    def __init__(self, release: dict[str, Any], parent: Any = None) -> None:
        super().__init__(parent)
        self._release = release

    def run(self) -> None:
        """在线程中下载更新文件、校验 SHA256、生成更新脚本。"""
        from pilotstd.platform.updater import download_update, extract_sha256_from_body, generate_update_script

        download_url = self._release["download_url"]
        filename = self._release["filename"]
        self.progress_msg.emit(_("worker.update_downloading").format(name=filename))

        dl_path = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), filename)
        sha256_expected = extract_sha256_from_body(self._release["body"])

        try:
            ok = download_update(download_url, dl_path, sha256_expected)
            if not ok:
                msg = _("worker.update_download_failed")
                audit_update_failed(version=str(self._release.get("version") or ""), filename=filename, error=msg)
                self.download_failed.emit(msg)
                return
        except Exception as e:
            audit_update_failed(version=str(self._release.get("version") or ""), filename=filename, error=str(e))
            self.download_failed.emit(str(e))
            return

        exe_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(__file__)

        # 写入试探：实际创建/删除测试文件来验证目录可写（os.access 在 Windows 上不可靠）
        try:
            test_file = os.path.join(exe_dir, ".write_test")
            with open(test_file, "w") as f:
                f.write("")
            os.remove(test_file)
        except (PermissionError, OSError):
            # 便携版不做"请以管理员身份运行"假设：提示换到可写目录（UAC 仅更新替换的可选路径）
            msg = _("update_dir_not_writable")
            audit_update_failed(version=str(self._release.get("version") or ""), filename=filename, error=msg)
            self.download_failed.emit(msg)
            return

        bat_path = generate_update_script(dl_path, exe_dir)
        try:
            self._execute_updater(bat_path)
        except Exception as e:
            msg = _("worker.update_start_failed").format(error=e)
            audit_update_failed(version=str(self._release.get("version") or ""), filename=filename, error=msg)
            self.download_failed.emit(msg)
            return
        # 本地审计（UPDATE_REPLACE；Web 无对应端点，服务端替换走镜像发布）
        audit_update_replace(version=str(self._release.get("version") or ""), filename=filename)
        self.download_ready.emit(bat_path)

    def _execute_updater(self, bat_path: str) -> None:
        """执行更新脚本。平台相关逻辑，提取为独立方法以便测试 mock。

        便携版原则（架构矩阵 §四.6）：exe 所在目录**已通过写探测**，替换不需要管理员；
        因此用普通 `open` 启动批处理，零提权（仅 exe 目录不可写时才可能走 UAC 可选路径）。

        Raises:
            NotImplementedError: 非 Windows 平台暂不支持自更新。
        """
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.shell32.ShellExecuteW(
                None,
                "open",
                "cmd.exe",
                f'/c "{bat_path}"',
                None,
                1,
            )
        else:
            raise NotImplementedError(_("worker.update_not_supported").format(platform=sys.platform))
