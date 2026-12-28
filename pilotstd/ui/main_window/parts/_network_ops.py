# 模块：项目/界面/主窗口/网络底座接线
"""主窗口网络底座接线（B0.6）：三态横幅 + 状态栏 + 恢复 Toast + retry drain 生命周期。

接线点（全部在 Desktop 层，Core 只提供纯函数）：
- `NetworkStateService`（`pilotstd/platform/network_state.py`）驱动三态；
- 状态栏永久标签 + 中央区顶部横幅展示 online/degraded/offline；
- 离线横幅「离线模式（只读）」+ 手动重试按钮；
- 网络恢复：横幅消失 + 一条 Toast + 继续离线排队下载 + 补一次 retry drain；
- 周期探测由 `QTimer` 驱动（默认 5s，`network.probe_interval_seconds` 可配），启动后延迟
  首次探测（`pilotstd/ui/timing.py::FIRST_NETWORK_PROBE_DELAY_MS`），避免占用启动阶段。

探测参数来源（2026-12-04，v0.264.0）：`probe_settings_from_config(self._config)` 读取
`network.probe_targets` / `network.probe_timeout_seconds` / `network.probe_interval_seconds`，
非法/空配置回退默认并 WARNING（解析在 `pilotstd/platform/network_probe_config.py`）。

线程约束：`NetworkStateService` 的订阅回调可能在工作线程触发（查询结果回调），
本模块统一经 `MainWindow.network_state_changed` 信号切回主线程后再碰 Qt 控件。
"""

from __future__ import annotations

import logging

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import QApplication, QDockWidget, QLabel, QWidget

from ....core import network_errors
from ....i18n import _
from ....platform.network_probe_config import probe_settings_from_config
from ....platform.network_state import get_network_state
from ....platform.notify import NotifyService
from ...core.handlers.download_terminal_status import download_terminal_status
from ...timing import FIRST_NETWORK_PROBE_DELAY_MS
from ...widgets.network_banner import NetworkBanner

logger = logging.getLogger("pilotstd.ui")


# ── 初始化：横幅 / 状态栏 / 周期探测 ────────────────────────


def _setup_network(self) -> None:
    """初始化网络状态服务、三态横幅、状态栏标签与周期探测。"""
    # 探测参数：配置键优先，非法/空回退默认（解析函数内部 WARNING）；服务只在首次创建时取值
    probe_settings = probe_settings_from_config(getattr(self, "_config", None))
    service = get_network_state(probe_settings=probe_settings)
    self._network_state = service
    self._network_banner = NetworkBanner(self)
    self._network_status_label = QLabel(_("network.state.online"))
    self._announcement_source_label = QLabel("")
    status_bar = getattr(self, "status_bar", None)
    if status_bar is not None:
        status_bar.addPermanentWidget(self._network_status_label)
        status_bar.addPermanentWidget(self._announcement_source_label)
    # 横幅用顶部 dock 承载：不改变 centralWidget（splitter），避免影响既有布局契约
    dock = QDockWidget(self)
    dock.setObjectName("networkBannerDock")
    dock.setWidget(self._network_banner)
    dock.setTitleBarWidget(QWidget())
    dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
    dock.setAllowedAreas(Qt.DockWidgetArea.TopDockWidgetArea)
    self.addDockWidget(Qt.DockWidgetArea.TopDockWidgetArea, dock)
    dock.setVisible(False)
    self._network_dock = dock
    self._network_banner.retry_requested.connect(self._on_network_retry)
    self.network_state_changed.connect(self._apply_network_snapshot)
    self._network_unsubscribe = service.subscribe(self._on_network_changed)
    self._network_probe_timer = QTimer(self)
    self._network_probe_timer.timeout.connect(service.probe_now)
    self._network_probe_timer.start(int(probe_settings.interval_seconds * 1000))
    self._last_network_state = str(service.snapshot().state.value)
    self._apply_network_snapshot(service.snapshot())
    app = QApplication.instance()
    if app is not None:
        app.aboutToQuit.connect(self._shutdown_network)
    # 启动阶段只做一次延迟探测：不阻塞首帧（联网探测有超时上限）
    QTimer.singleShot(FIRST_NETWORK_PROBE_DELAY_MS, service.probe_now)


def _start_retry_drain(self) -> None:
    """在管理器就绪后启动 Win retry drain（QTimer 60s，在线才消费失败队列）。"""
    if getattr(self, "_retry_drain", None) is not None:
        return
    from ...runtime.retry_drain import RetryDrain

    def _on_retry_start(_count: int) -> None:
        """自动重试确有待处理任务才开始显示进行中，空队列不闪状态。"""
        self.status_changed.emit(_("download_in_progress"))

    def _on_retry_finish(stats: object | None) -> None:
        """自动重试结束按同一终态 helper 收口；异常也报失败，不留下载中。"""
        if stats is None:
            text = _("status.download_failed").format(error=_("status.download_retry_error"))
        else:
            key, params = download_terminal_status(
                success=getattr(stats, "success", 0),
                failed=getattr(stats, "failed", 0) + getattr(stats, "errors", 0),
                skipped=getattr(stats, "skipped_exists", 0) + getattr(stats, "skipped_adopted", 0),
                total=getattr(stats, "total", 0),
            )
            text = _(key)
            if params:
                text = text.format(**params)
        self.status_changed.emit(text)

    self._retry_drain = RetryDrain(
        network_state=self._network_state,
        engine_provider=lambda: getattr(getattr(self, "_mgr", None), "download_engine", None),
        on_start=_on_retry_start,
        on_finish=_on_retry_finish,
    )
    self._retry_drain.start()
    if getattr(self, "_last_network_state", "online") == "online":
        self._resume_offline_downloads()


def _start_archive_pdf_worker(self) -> None:
    """Win 启动后拉起本地正文索引 worker；失败只告警，不影响主窗口其他功能。"""
    mgr = getattr(self, "_mgr", None)
    if mgr is None:
        return
    try:
        from pilotstd.archive_pdf.b_worker import start_queue_worker

        # 终态通知复用现有通知管理器（经 local_sink/托盘），不直接操作 UI 控件。
        notification_mgr = getattr(mgr, "notification_mgr", None)
        notifier = getattr(notification_mgr, "send_event", None)
        start_queue_worker(mgr.db, getattr(self, "_config", None), notifier=notifier)
    # worker 是后置能力，启动失败只告警；不能在 UI 初始化路径向上抛导致主窗口不可用。
    except Exception:
        # B 索引是后置能力：worker 没起来时归档/查询仍可用，后续重启或人工 drain 补处理。
        logger.warning("archive_pdf worker start failed", exc_info=True)


def _network_banner_text(self, snapshot: object) -> str:
    """按快照生成横幅文案：offline 固定只读提示；degraded 列站点(原因)。"""
    state = getattr(snapshot, "state", None)
    state_value = str(getattr(state, "value", state) or "")
    if state_value != "degraded":
        return _("network.banner.offline")
    reasons = dict(getattr(snapshot, "failed_reasons", ()) or ())
    sites = []
    for site in getattr(snapshot, "failed_sites", ()) or ():
        reason = reasons.get(site, "")
        if reason:
            sites.append(_("network.banner.site_reason").format(site=site, reason=network_errors.reason_text(reason)))
        else:
            sites.append(str(site))
    return _("network.banner.degraded").format(sites=", ".join(sites) if sites else "-")


def _on_network_changed(self, snapshot: object) -> None:
    """订阅回调（可能在工作线程）：只发信号，由主线程槽更新控件。"""
    self.network_state_changed.emit(snapshot)


# ── 状态应用：横幅显隐 / 状态栏文案 / 切换 Toast ─────────────


def _apply_network_snapshot(self, snapshot: object) -> None:
    """主线程应用状态快照：状态栏文案 / 横幅显隐 / 恢复-离线 Toast。"""
    if snapshot is None:
        return
    state = getattr(snapshot, "state", None)
    state_value = str(getattr(state, "value", state) or "online")
    label = getattr(self, "_network_status_label", None)
    if label is not None:
        state_keys = {"online", "degraded", "offline"}
        label.setText(_("network.state." + state_value) if state_value in state_keys else state_value)
    banner = getattr(self, "_network_banner", None)
    if banner is not None:
        if state_value == "online":
            banner.hide_banner()
        elif state_value == "degraded":
            banner.show_state("degraded", self._network_banner_text(snapshot))
        else:
            banner.show_state("offline", self._network_banner_text(snapshot))
    dock = getattr(self, "_network_dock", None)
    if dock is not None:
        dock.setVisible(state_value != "online")
    previous = getattr(self, "_last_network_state", state_value)
    self._last_network_state = state_value
    if previous != state_value:
        self._notify_network_transition(previous, state_value)


def _notify_network_transition(self, previous: str, current: str) -> None:
    """状态切换的本地 Toast：断网提示只读降级；恢复提示 + 继续排队任务。"""
    if current == "offline":
        NotifyService.get().show_warning(_("network.toast.offline.title"), _("network.toast.offline.body"))
        return
    if current == "online" and previous in ("offline", "degraded"):
        NotifyService.get().show(_("network.toast.recovered.title"), _("network.toast.recovered.body"))
        self._resume_offline_downloads()
        drain = getattr(self, "_retry_drain", None)
        if drain is not None:
            drain.request_drain(0)


def _resume_offline_downloads(self) -> None:
    """网络恢复时继续离线排队的下载任务（无排队/UI 未就绪时安全返回）。"""
    core = getattr(self, "_core", None)
    download = getattr(core, "download", None) if core is not None else None
    resume = getattr(download, "resume_offline_queue", None)
    if not callable(resume):
        return
    try:
        resumed = int(resume() or 0)
    except Exception:  # noqa: BLE001 - 恢复排队失败只记日志，不影响网络状态展示
        logger.exception("resume offline download queue failed")
        return
    if resumed:
        logger.info("offline download queue resumed: %d task(s)", resumed)


def _on_network_retry(self) -> None:
    """横幅「重试」：清空站点失败集合 + 立即探测 + 触发一次 retry drain。"""
    # 服务缺失（早于初始化退出）时安全返回，不抛异常打断关闭流程
    service = getattr(self, "_network_state", None)
    if service is None:
        return
    snapshot = service.retry_all()
    self._apply_network_snapshot(snapshot)
    drain = getattr(self, "_retry_drain", None)
    if drain is not None:
        drain.request_drain(0)


def _shutdown_network(self) -> None:
    """退出时停止探测定时器、取消订阅并停掉 retry drain（幂等）。"""
    timer = getattr(self, "_network_probe_timer", None)
    if timer is not None:
        timer.stop()
    unsubscribe = getattr(self, "_network_unsubscribe", None)
    if callable(unsubscribe):
        unsubscribe()
        self._network_unsubscribe = None
    drain = getattr(self, "_retry_drain", None)
    if drain is not None:
        drain.stop()
