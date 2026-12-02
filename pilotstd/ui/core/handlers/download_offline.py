# 模块：项目/界面/核心/处理器/下载离线协调
"""下载离线排队协调（B0.6 网络底座，Desktop 层，零 Qt 依赖）。

把「离线策略判定 + 本地排队持久化 + 状态提示」从 `DownloadUIHandler` 拆出，避免单文件
超过 G-010 有效行上限，同时让这些逻辑可脱离 Qt 单测：

- `decide()`：委托共享纯函数 `platform.offline_policy.decide(Action.DOWNLOAD, snapshot)`；
- `enqueue()`：离线时把待下载任务写入 data 目录的排队表（不发网络请求）；
- `release()`：网络恢复时取出排队任务，交给调用方（UI）启动下载 Worker。

边界：不启动 Worker、不碰 Qt 控件；副作用只有本地 JSON 写与状态栏文案回调。
"""

from __future__ import annotations

import logging
from typing import Any, Callable

from ....i18n import _
from ....platform.offline_policy import Action, Decision, decide

logger = logging.getLogger(__name__)


class OfflineDownloadCoordinator:
    """下载动作的离线策略 + 排队协调器。"""

    def __init__(
        self,
        network_state: Any = None,
        offline_queue: Any = None,
        status_cb: Callable[[str], None] | None = None,
    ) -> None:
        self._network_state = network_state
        self._offline_queue_instance = offline_queue
        self._status_cb = status_cb or (lambda _msg: None)

    # ── 策略判定 ─────────────────────────────────────────────

    def snapshot(self) -> Any:
        """读网络快照；未注入状态服务时回退进程级默认实例。"""
        service = self._network_state
        if service is None:
            from ....platform.network_state import get_network_state

            service = get_network_state()
        snapshot_fn = getattr(service, "snapshot", None)
        return snapshot_fn() if callable(snapshot_fn) else None

    def decide(self) -> tuple[Decision, str]:
        """按共享离线策略判定下载动作（离线→排队；降级/在线→正常）。"""
        return decide(Action.DOWNLOAD, self.snapshot())

    # ── 本地排队 ─────────────────────────────────────────────

    def queue(self) -> Any:
        """离线下载排队表（惰性创建；测试可注入 fake）。"""
        if self._offline_queue_instance is None:
            from ....platform.offline_queue import OfflineDownloadQueue

            self._offline_queue_instance = OfflineDownloadQueue()
        return self._offline_queue_instance

    def has_queue(self) -> bool:
        """排队表是否非空（网络恢复时是否需要继续）。"""
        size = getattr(self.queue(), "size", None)
        return bool(size()) if callable(size) else False

    def enqueue(self, items: list[Any]) -> int:
        """离线时把待下载任务写入本地排队表，并提示用户（不发起任何网络请求）。"""
        if not items:
            return 0
        count = int(self.queue().enqueue(items) or 0)
        if not count:
            return 0
        self._status_cb(_("network.offline.download_queued").format(count=count))
        from ....platform.notify import NotifyService

        NotifyService.get().show_warning(
            _("network.toast.queued.title"),
            _("network.toast.queued.body").format(count=count),
        )
        return count

    def release(self) -> list[Any]:
        """网络恢复：取出全部排队任务并清空排队（返回待下载列表）。"""
        items = self.queue().drain()
        if not items:
            return []
        self._status_cb(_("network.offline.resume_started").format(count=len(items)))
        logger.info("offline download queue released: %d task(s)", len(items))
        return list(items)
