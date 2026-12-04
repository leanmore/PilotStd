# 模块：项目/平台/网络状态服务
"""网络状态服务（B0.6 网络底座，Desktop 层）。

Win 是**单文件便携版**：没有安装目录、没有 Web 后端。本模块只回答一个本地问题——
「这台机器现在能不能连外网 / 哪些站点挂了」，**不做 Web 后端健康检查**（便携版无后端概念）。

三态与转移条件（设计见 `docs/plans/2026-12-01-win-network-foundation-design.md` §二）：

| 当前 | 事件 | 目标 | 说明 |
|---|---|---|---|
| 任意 | 系统探测失败 | `offline` | 系统层断网立即判离线（阈值 1 次，不做抖动等待） |
| online/degraded | 站点失败反馈 `notify_site_result(ok=False)` | `degraded` | 仅站点失败不判整机离线 |
| offline/degraded | 探测成功且连续成功 ≥ 阈值 | `online` | 恢复后先 `degraded`（`recovering`）再回在线 |
| degraded | 站点成功反馈清空失败集合 | `online` | 失败站点全部恢复并达到连续成功阈值 |

探测源优先级：`QNetworkInformation`（Qt 6.4+，桌面可用）→ socket 连接探测（降级）；
探测失败**不阻断业务**（默认按在线处理），只有明确"探测失败"才切离线。
可注入 `probe` 便于单测（Linux CI offscreen 无需真实网络）。

探测参数（目标/超时/间隔）由 `pilotstd/platform/network_probe_config.py` 解析成
`ProbeSettings` 后注入（2026-12-04，v0.264.0）：默认值与改造前硬编码逐字一致；企业网
封闭默认 443 目标时可通过配置键改成内网可达目标，不再需要改代码。

线程模型：服务为纯 Python 对象（**零 Qt 依赖**），可在工作线程被 `notify_site_result`，
订阅回调按调用方线程执行；Qt UI 侧需自行经信号切回主线程。
"""

from __future__ import annotations

import contextlib
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Protocol

from pilotstd.platform.network_probe_config import (
    DEFAULT_PROBE_INTERVAL_SECONDS as DEFAULT_PROBE_INTERVAL_SECONDS,
)
from pilotstd.platform.network_probe_config import (
    DEFAULT_PROBE_TARGETS,
    DEFAULT_PROBE_TIMEOUT_SECONDS,
    ProbeSettings,
)

logger = logging.getLogger(__name__)

# 状态原因码（稳定机器键，UI 负责翻译）
REASON_OK = "ok"
REASON_SYSTEM_OFFLINE = "system_offline"
REASON_PARTIAL = "partial"
REASON_RECOVERING = "recovering"
REASON_UNKNOWN = "unknown"

# 站点失败反馈的默认保留时长（秒）：超过后自动衰减，避免一次偶发失败永久显示降级横幅。
SITE_FAILURE_TTL_SECONDS = 600.0
# 系统探测恢复所需的连续成功次数（design §二「连续成功 ≥M」）。
RECOVERY_SUCCESS_THRESHOLD = 2
# 探测目标/超时/间隔常量与解析在 `network_probe_config.py`；本模块再导出
# `DEFAULT_PROBE_INTERVAL_SECONDS` 保持旧 import 路径可用（UI 已改读 `probe_settings_from_config`）。


class NetworkState(str, Enum):
    """网络三态（`str` 子类：落日志/序列化直接用可读值）。"""

    ONLINE = "online"
    DEGRADED = "degraded"
    OFFLINE = "offline"


@dataclass(frozen=True)
class NetworkSnapshot:
    """网络状态快照（不可变，供 UI/策略/日志消费）。"""

    state: NetworkState = NetworkState.ONLINE
    reason: str = REASON_OK
    failed_sites: tuple[str, ...] = ()
    # 站点 → 原因（机器码，UI 用 `network_errors.reason_text` 翻译）
    failed_reasons: tuple[tuple[str, str], ...] = ()
    since: float = 0.0

    @property
    def is_online(self) -> bool:
        """是否处于在线态（严格三态判断，`degraded` 不算在线）。"""
        return self.state is NetworkState.ONLINE

    @property
    def is_offline(self) -> bool:
        """是否处于离线态。"""
        return self.state is NetworkState.OFFLINE

    def to_dict(self) -> dict[str, Any]:
        """转普通字典（日志/诊断/测试断言用）。"""
        return {
            "state": self.state.value,
            "reason": self.reason,
            "failed_sites": list(self.failed_sites),
            "failed_reasons": [list(item) for item in self.failed_reasons],
            "since": self.since,
        }


class NetworkProbe(Protocol):
    """探测源接口：返回 True=系统网络可用，False=不可用。"""

    def probe(self) -> bool: ...


class AssumedOnlineProbe:
    """测试/未知环境用：不联网、恒返回在线（探测失败不阻断业务）。"""

    def probe(self) -> bool:
        """恒返回在线。"""
        return True


class SocketNetworkProbe:
    """socket 连接探测（降级方案）：任意外网地址 TCP 连通即视为在线。

    `targets`/`timeout` 来自 `ProbeSettings`（默认值 = 改造前硬编码）；
    `connect` 可注入（单测传替身），默认 `socket.create_connection`；
    超时很短，避免拖慢 UI 线程。
    """

    def __init__(
        self,
        targets: tuple[tuple[str, int], ...] = DEFAULT_PROBE_TARGETS,
        timeout: float = DEFAULT_PROBE_TIMEOUT_SECONDS,
        connect: Callable[..., Any] | None = None,
    ) -> None:
        self._targets = targets
        self._timeout = timeout
        self._connect = connect or socket.create_connection

    def probe(self) -> bool:
        """依次尝试目标地址，任一成功返回 True；全部失败返回 False。"""
        for host, port in self._targets:
            conn = None
            try:
                conn = self._connect((host, port), self._timeout)
            except OSError:
                # 单目标不可达属预期探测结果：继续试下一个（不视为异常吞错）
                conn = None
            except Exception:  # noqa: BLE001 - 探测失败不得阻断业务（默认在线由调用方处理）
                logger.warning("network probe unexpected error, treat as unreachable")
                conn = None
            if conn is None:
                continue
            with contextlib.suppress(OSError):
                conn.close()
            return True
        return False


class QtNetworkProbe:
    """QNetworkInformation（Qt 6.4+）探测；不可用时回退到注入的降级探测源。"""

    def __init__(self, fallback: NetworkProbe | None = None) -> None:
        self._fallback = fallback or SocketNetworkProbe()
        self._loaded = False

    def _ensure_loaded(self) -> bool:
        """惰性加载 QNetworkInformation（导入/加载失败返回 False）。"""
        if self._loaded:
            return True
        try:
            from PyQt6.QtNetwork import QNetworkInformation
        except ImportError:
            logger.info("PyQt6.QtNetwork unavailable, fallback to socket probe")
            return False
        try:
            info = QNetworkInformation.instance()
            if info is None:
                return False
            if not QNetworkInformation.load(QNetworkInformation.Feature.Reachability):
                return False
        except Exception:  # noqa: BLE001 - 平台 Qt 版本差异：加载失败即降级探测
            logger.warning("QNetworkInformation load failed, fallback to socket probe")
            return False
        self._info = info
        self._loaded = True
        return True

    def probe(self) -> bool:
        """优先用 Qt 可达性；未知/不支持时按在线处理（探测失败不阻断业务）。"""
        try:
            from PyQt6.QtNetwork import QNetworkInformation
        except ImportError:
            return self._fallback.probe()
        if not self._ensure_loaded():
            return self._fallback.probe()
        info: Any = getattr(self, "_info", None)
        if info is None:
            return self._fallback.probe()
        try:
            reachability = info.reachability()
        except Exception:  # noqa: BLE001 - 读取失败按在线处理（不阻断业务）
            logger.warning("QNetworkInformation reachability read failed, assume online")
            return True
        offline = QNetworkInformation.Reachability.Disconnected
        if reachability == offline:
            return False
        # Online / Local / Site / Unknown：都按"可用"处理，绝不因不确定而阻断业务
        return True


def is_test_environment() -> bool:
    """是否测试环境（测试中禁止真实网络探测，避免 GUI 用例变慢/被网络策略影响）。"""
    return os.environ.get("PILOTSTD_TEST_MODE") == "1" or os.environ.get("PYTEST_RUNNING") == "1"


def default_probe(settings: ProbeSettings | None = None) -> NetworkProbe:
    """默认探测源：测试环境直接乐观在线；否则 Qt 优先、socket 降级。

    `settings` 来自 `network_probe_config.probe_settings_from_config()`；缺省用默认值
    （与改造前硬编码一致），测试环境不构造 socket 探测（不碰真实网络）。
    """
    if is_test_environment():
        return AssumedOnlineProbe()
    effective = settings or ProbeSettings()
    fallback = SocketNetworkProbe(targets=effective.targets, timeout=effective.timeout_seconds)
    return QtNetworkProbe(fallback=fallback)


class NetworkStateService:
    """网络三态状态机 + 订阅广播（纯 Python，可注入 probe/clock 单测）。"""

    def __init__(
        self,
        probe: NetworkProbe | None = None,
        clock: Callable[[], float] | None = None,
        recovery_success_threshold: int = RECOVERY_SUCCESS_THRESHOLD,
        site_failure_ttl: float = SITE_FAILURE_TTL_SECONDS,
        probe_settings: ProbeSettings | None = None,
    ) -> None:
        self._probe_settings = probe_settings or ProbeSettings()
        self._probe = probe or default_probe(self._probe_settings)
        self._clock = clock or time.time
        self._recovery_threshold = max(1, int(recovery_success_threshold))
        self._site_failure_ttl = float(site_failure_ttl)
        self._lock = threading.RLock()
        self._subscribers: list[Callable[[NetworkSnapshot], None]] = []
        self._state = NetworkState.ONLINE
        self._reason = REASON_OK
        self._since = self._clock()
        self._system_online = True
        self._system_disrupted = False
        self._recovery_streak = 0
        self._site_success_streak = 0
        # 站点 → (reason, 记录时间)；dict 保持插入序，展示顺序稳定
        self._failed: dict[str, tuple[str, float]] = {}

    # ── 只读查询 ─────────────────────────────────────────────

    @property
    def probe_settings(self) -> ProbeSettings:
        """当前探测参数快照（诊断/测试用；服务创建后不热更新，改配置需重启）。"""
        return self._probe_settings

    def snapshot(self) -> NetworkSnapshot:
        """返回当前快照（含过期站点失败衰减，不触发广播）。"""
        with self._lock:
            now = self._clock()
            self._prune_locked(now)
            self._refresh_state_locked()
            return self._build_snapshot_locked()

    def subscribe(self, callback: Callable[[NetworkSnapshot], None]) -> Callable[[], None]:
        """订阅状态变更；返回取消订阅函数（重复调用安全）。"""
        with self._lock:
            self._subscribers.append(callback)

        def _unsubscribe() -> None:
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)

        return _unsubscribe

    def unsubscribe(self, callback: Callable[[NetworkSnapshot], None]) -> None:
        """取消订阅（不存在时静默忽略）。"""
        with self._lock:
            if callback in self._subscribers:
                self._subscribers.remove(callback)

    # ── 事件入口 ─────────────────────────────────────────────

    def probe_now(self) -> NetworkSnapshot:
        """立即执行一次系统探测并更新状态；状态变化时广播。"""
        with self._lock:
            try:
                ok = bool(self._probe.probe())
            except Exception:  # noqa: BLE001 - 探测异常按"不可用"记录，但绝不抛出到 UI
                logger.warning("network probe raised, treat as offline")
                ok = False
            if ok:
                self._recovery_streak += 1
                self._system_online = True
                if self._recovery_streak >= self._recovery_threshold:
                    # 连续成功达阈值：系统层中断结束，后续看站点失败集合决定 degraded/online
                    self._system_disrupted = False
            else:
                self._recovery_streak = 0
                self._system_online = False
                self._system_disrupted = True
            return self._recompute_locked()

    def notify_site_result(self, site: str, ok: bool, reason: str = "") -> NetworkSnapshot:
        """站点查询/下载结果反馈：失败记入降级集合，成功则移除并累计恢复连续数。"""
        name = (site or "").strip() or REASON_UNKNOWN
        with self._lock:
            if ok:
                self._failed.pop(name, None)
                self._site_success_streak += 1
            else:
                self._failed[name] = (reason or REASON_UNKNOWN, self._clock())
                self._site_success_streak = 0
            return self._recompute_locked()

    def report_system_state(self, online: bool) -> NetworkSnapshot:
        """外部直接上报系统网络状态（系统事件源/测试用），不代表一次探测成功。"""
        with self._lock:
            self._system_online = bool(online)
            if online:
                self._recovery_streak += 1
                if self._recovery_streak >= self._recovery_threshold:
                    self._system_disrupted = False
            else:
                self._recovery_streak = 0
                self._system_disrupted = True
            return self._recompute_locked()

    def retry_all(self) -> NetworkSnapshot:
        """手动重试：清空站点失败集合、重置恢复计数并立即探测一次。"""
        with self._lock:
            self._failed.clear()
            self._site_success_streak = self._recovery_threshold
            self._recovery_streak = self._recovery_threshold
            self._system_online = True
            return self.probe_now()

    def clear_site_failures(self) -> NetworkSnapshot:
        """仅清空站点失败集合（如配置站点轮换后人工确认恢复）。"""
        with self._lock:
            self._failed.clear()
            self._site_success_streak = self._recovery_threshold
            return self._recompute_locked()

    # ── 内部 ─────────────────────────────────────────────────

    def _prune_locked(self, now: float) -> None:
        """移除超过 TTL 的站点失败记录（偶发失败不应永久显示降级）。

        过期视为"已恢复"：把站点连续成功计数直接抬到阈值，否则状态机会卡在
        `degraded/recovering` 等一个永远不会到来的成功回调。
        """
        if not self._failed or self._site_failure_ttl <= 0:
            return
        expired = [site for site, (_reason, ts) in self._failed.items() if now - ts >= self._site_failure_ttl]
        for site in expired:
            self._failed.pop(site, None)
            logger.info("network stale site failure expired: %s", site)
        if expired:
            self._site_success_streak = self._recovery_threshold

    def _build_snapshot_locked(self) -> NetworkSnapshot:
        """按内部状态构造快照（持锁调用）。"""
        return NetworkSnapshot(
            state=self._state,
            reason=self._reason,
            failed_sites=tuple(self._failed.keys()),
            failed_reasons=tuple((site, reason) for site, (reason, _ts) in self._failed.items()),
            since=self._since,
        )

    def _compute_locked(self) -> tuple[NetworkState, str]:
        """按当前内部字段推导 (state, reason)（纯计算，不改状态）。"""
        if not self._system_online:
            return NetworkState.OFFLINE, REASON_SYSTEM_OFFLINE
        # 系统层刚恢复：先走 recovering，连续探测成功达阈值才回在线（抗抖动）；
        # 注意站点失败导致的 degraded 不走本分支（由 `_system_disrupted` 区分）。
        if self._system_disrupted and self._recovery_streak < self._recovery_threshold:
            return NetworkState.DEGRADED, REASON_RECOVERING
        if self._failed:
            return NetworkState.DEGRADED, REASON_PARTIAL
        # 站点失败集合已清空：仍需连续成功 ≥M 才撤销降级横幅（避免单次偶发成功就闪回）
        if self._state is NetworkState.DEGRADED and self._reason == REASON_PARTIAL:
            if self._site_success_streak < self._recovery_threshold:
                return NetworkState.DEGRADED, REASON_RECOVERING
        return NetworkState.ONLINE, REASON_OK

    def _refresh_state_locked(self) -> None:
        """只重算内部 state/reason（不广播），供 `snapshot()` 在 TTL 清理后保持自洽。"""
        new_state, new_reason = self._compute_locked()
        if (new_state, new_reason) != (self._state, self._reason):
            self._state, self._reason = new_state, new_reason
            self._since = self._clock()

    def _recompute_locked(self) -> NetworkSnapshot:
        """重算并（仅在状态/原因/失败集合变化时）广播新快照。"""
        previous = self._build_snapshot_locked()
        new_state, new_reason = self._compute_locked()
        if (new_state, new_reason) != (self._state, self._reason):
            self._state, self._reason = new_state, new_reason
            self._since = self._clock()
        current = self._build_snapshot_locked()
        changed = (current.state, current.reason, current.failed_sites) != (
            previous.state,
            previous.reason,
            previous.failed_sites,
        )
        if changed:
            self._broadcast_locked(current)
        return current

    def _broadcast_locked(self, snapshot: NetworkSnapshot) -> None:
        """按订阅顺序通知；单个回调抛错不得影响其它订阅者/主流程。"""
        logger.info(
            "network state changed: %s (%s) failed=%s",
            snapshot.state.value,
            snapshot.reason,
            list(snapshot.failed_sites),
        )
        for callback in list(self._subscribers):
            try:
                callback(snapshot)
            except Exception:  # noqa: BLE001 - 订阅者（UI）异常不得拖垮状态机
                logger.exception("network state subscriber failed")


# ── 进程级默认实例（UI 侧共享；测试可替换/复位）──────────────────────────

_default_service: NetworkStateService | None = None
_default_lock = threading.Lock()


def get_network_state(probe_settings: ProbeSettings | None = None) -> NetworkStateService:
    """返回进程级网络状态服务（惰性创建，UI 与 handler 共享同一份状态）。

    `probe_settings` 只在**首次创建**时生效：桌面入口在 `MainWindow._setup_network()`
    先创建（早于查询/下载 handler），因此配置键生效；之后其它调用方无需再传
    （重复传参不会热替换服务）。
    """
    global _default_service
    with _default_lock:
        if _default_service is None:
            _default_service = NetworkStateService(probe_settings=probe_settings)
        return _default_service


def set_network_state(service: NetworkStateService | None) -> None:
    """替换进程级实例（测试注入 fake；传 None 复位为惰性新建）。"""
    global _default_service
    with _default_lock:
        _default_service = service


def is_default_service(service: NetworkStateService) -> bool:
    """判断给定实例是否就是进程级默认实例（供测试/接线断言）。"""
    return service is _default_service
