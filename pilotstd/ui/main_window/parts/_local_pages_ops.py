"""WG-10/09本地总览页面 opener；只实例化只读Dialog，不触发任务或网络。"""

from __future__ import annotations


def _on_download_queue(self) -> None:
    """打开独立只读下载队列（WG-10）；无取消/重试/删除写入口。"""
    # 管理器尚未就绪时拒绝打开，避免只读页访问未初始化数据库导致崩溃。
    if not self._mgr_ready:
        return
    from ...pages.download_queue_dialog import DownloadQueueDialog

    DownloadQueueDialog(self._mgr, self).exec()


def _on_home_dashboard(self) -> None:
    """打开固定本地仪表盘（WG-09）；打开时刷新，不后台轮询、不替换启动页。"""
    # 管理器尚未就绪时拒绝打开，避免统计快照读取半初始化数据库造成误报。
    if not self._mgr_ready:
        return
    from ...pages.home_dashboard_dialog import HomeDashboardDialog

    HomeDashboardDialog(self._mgr, self).exec()
