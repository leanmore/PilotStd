# 模块：项目/界面/运行时/重试消费
"""Win 端下载失败队列的 retry drain（B0.6 网络底座）。

背景（`docs/plans/2026-12-01-win-network-foundation-design.md` §一）：
下载失败队列（`pilotstd/download/failure_queue.py`，寄存在 `task_queue`）由 Docker 的
每分钟调度器 `download_retry_drain` 驱动消费；**Win 端此前没有任何消费者**，失败下载
只写队列、永不重试（P0 行为缺口）。本模块是 Win 进程内的消费者，与 Web 同源口径
（同一队列 / 同一 `retry_pending()` / 同一 60s 频次）。

行为：
- QTimer 60s 周期；**离线暂停**（状态非 online 时直接跳过本轮，不发网络请求）；
- 启动即在线时延迟首个 tick（避免启动阶段抢 IO）；网络恢复时再补一次即时 drain；
- 用 fake timer 可单测，不依赖事件循环；引擎未就绪/调用异常只记日志，绝不拖垮 UI。
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Protocol

from ..timing import (
    ONLINE_TRIGGER_DELAY_MS as ONLINE_TRIGGER_DELAY_MS,
)
from ..timing import (
    RETRY_DRAIN_INTERVAL_MS as RETRY_DRAIN_INTERVAL_MS,
)
from ..timing import (
    STARTUP_FIRST_TICK_DELAY_MS as STARTUP_FIRST_TICK_DELAY_MS,
)

logger = logging.getLogger(__name__)

# 定时节奏常量已集中到 `pilotstd/ui/timing.py`（2026-12-04，v0.264.0）；
# 此处显式再导出，保持既有 import 路径（测试/文档引用）可用。


class DrainTimer(Protocol):
    """定时器抽象：周期触发 + 一次性触发 + 停止（Qt/fake 均可实现）。"""

    def start_periodic(self, msec: int, callback: Callable[[], None]) -> None: ...

    def start_once(self, msec: int, callback: Callable[[], None]) -> None: ...

    def stop(self) -> None: ...


def _default_timer_factory() -> DrainTimer:
    """默认 Qt 定时器适配器（惰性 import，模块本身零 Qt 依赖，单测可注入 fake）。"""
    from PyQt6.QtCore import QTimer

    class _QtTimerAdapter:
        """把 QTimer 的 API 收敛成 `DrainTimer` 协议（可单测替换）。"""

        def __init__(self) -> None:
            self._periodic: Any = None
            self._oneshots: list[Any] = []

        def start_periodic(self, msec: int, callback: Callable[[], None]) -> None:
            """启动周期定时器。"""
            timer = QTimer()
            timer.timeout.connect(callback)
            timer.start(msec)
            self._periodic = timer

        def start_once(self, msec: int, callback: Callable[[], None]) -> None:
            """启动一次性定时器（每次新建并在触发后自弃）。"""
            timer = QTimer()
            timer.setSingleShot(True)
            timer.timeout.connect(callback)
            timer.start(msec)
            self._oneshots.append(timer)

        def stop(self) -> None:
            """停止全部定时器（退出/关闭窗口时调用）。"""
            if self._periodic is not None:
                self._periodic.stop()
                self._periodic = None
            for timer in self._oneshots:
                timer.stop()
            self._oneshots.clear()

    return _QtTimerAdapter()


class RetryDrain:
    """Win 进程内失败下载队列消费器（QTimer 60s，在线才消费）。"""

    def __init__(
        self,
        network_state: Any,
        engine_provider: Callable[[], Any],
        timer_factory: Callable[[], DrainTimer] | None = None,
        interval_ms: int = RETRY_DRAIN_INTERVAL_MS,
        startup_delay_ms: int = STARTUP_FIRST_TICK_DELAY_MS,
        online_trigger_delay_ms: int = ONLINE_TRIGGER_DELAY_MS,
        on_start: Callable[[int], None] | None = None,
        on_finish: Callable[[Any], None] | None = None,
    ) -> None:
        self._network_state = network_state
        self._engine_provider = engine_provider
        self._timer_factory = timer_factory or _default_timer_factory
        self._interval_ms = int(interval_ms)
        self._startup_delay_ms = int(startup_delay_ms)
        self._online_trigger_delay_ms = int(online_trigger_delay_ms)
        self._on_start = on_start
        self._on_finish = on_finish
        self._timer: DrainTimer | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._running = False
        self._stopped = False
        self._draining = False
        # 观测字段（UI 诊断/单测断言；非 Qt 信号）
        self.ticks = 0
        self.drained = 0

    @property
    def running(self) -> bool:
        """是否已启动。"""
        return self._running

    def start(self) -> None:
        """启动周期消费，并订阅网络恢复事件（重复调用幂等）。"""
        if self._running:
            return
        self._running = True
        self._stopped = False
        self._timer = self._timer_factory()
        self._timer.start_periodic(self._interval_ms, self._tick)
        subscribe = getattr(self._network_state, "subscribe", None)
        if callable(subscribe):
            self._unsubscribe = subscribe(self._on_network_changed)
        snapshot = self._snapshot()
        if snapshot is not None and getattr(snapshot, "is_online", False):
            # 启动即在线：延迟首个 tick，避免启动阶段与查询/公告抢 IO
            self.request_drain(self._startup_delay_ms)

    def stop(self) -> None:
        """停止定时器并取消订阅（窗口关闭/退出时调用）。"""
        self._stopped = True
        self._running = False
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        if self._timer is not None:
            self._timer.stop()
            self._timer = None

    def request_drain(self, delay_ms: int = 0) -> None:
        """请求一次额外 drain（网络恢复/手动重试），延迟触发避免抖动。"""
        if self._timer is None or self._stopped:
            return
        self._timer.start_once(max(0, int(delay_ms)), self._tick)

    # ── 内部 ─────────────────────────────────────────────────

    def _snapshot(self) -> Any:
        """读网络快照；状态服务异常时返回 None（按"未知=不消费"保守处理）。"""
        snapshot_fn = getattr(self._network_state, "snapshot", None)
        if not callable(snapshot_fn):
            return None
        try:
            return snapshot_fn()
        except Exception:  # noqa: BLE001 - 状态读取失败不得让定时器崩掉
            logger.exception("retry drain: read network snapshot failed")
            return None

    def _on_network_changed(self, snapshot: Any) -> None:
        """网络状态变化：恢复在线时补一次 drain（离线时周期 tick 自身会跳过）。"""
        if getattr(snapshot, "is_online", False):
            logger.info("retry drain: network online again, schedule a drain")
            self.request_drain(self._online_trigger_delay_ms)

    def _tick(self) -> None:
        """周期回调：在线才消费失败队列；重入保护 + 全异常兜底。"""
        if self._stopped or self._draining:
            return
        snapshot = self._snapshot()
        # 未知（None，状态服务未就绪/读取失败）与明确离线都不消费；只有拿到在线快照才重试，保住离线不写网络。
        if snapshot is None or not getattr(snapshot, "is_online", False):
            logger.debug("retry drain: network not online, skip this tick")
            return
        engine = self._engine_provider()
        if engine is None:
            logger.debug("retry drain: download engine not ready, skip this tick")
            return
        retry_pending = getattr(engine, "retry_pending", None)
        if not callable(retry_pending):
            logger.warning("retry drain: engine has no retry_pending(), skip")
            return
        self._draining = True
        try:
            if self._on_start is not None or self._on_finish is not None:
                count = int(retry_pending(on_start=self._on_start, on_finish=self._on_finish) or 0)
            else:
                count = int(retry_pending() or 0)
        except Exception:  # noqa: BLE001 - 队列消费失败不能拖垮 UI 定时器
            logger.exception("retry drain: retry_pending failed")
            return
        finally:
            self._draining = False
        self.ticks += 1
        self.drained += count
        if count:
            logger.info("retry drain: consumed %d pending download task(s)", count)
