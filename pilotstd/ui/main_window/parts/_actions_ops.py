"""Extracted action/manager methods for MainWindow."""

from __future__ import annotations

import logging
import os
import time as _time

from PyQt6.QtWidgets import QApplication, QMessageBox

from ....i18n import _
from ...core.handlers.actions_flow_engine import ActionsFlowEngine
from ...workers import RowUpdate

logger = logging.getLogger("pilotstd.ui")


# ── 管线统计 ──


def get_pipeline_stats(self) -> dict:
    """收集当前管线各阶段统计数据（扫描、下载、过期、待确认、精确匹配）。"""
    if not self._mgr_ready:
        return {}
    dl = self._mgr.get_stage_queue("download")
    ex = self._mgr.get_stage_queue("expire")
    pe = self._mgr.get_stage_queue("pending")
    exact = (
        sum(1 for p in self._parsed_results if getattr(p, "match_status", "") == "exact") if self._parsed_results else 0
    )
    return {
        "scan_count": len(self._parsed_results) if self._parsed_results else 0,
        "query_download": len(dl),
        "query_expire": len(ex),
        "query_pending": len(pe),
        "query_exact": exact,
        "query_total": len(dl) + len(ex) + len(pe),
    }


# ── 管理器初始化 ──


def _init_manager(self) -> None:
    """延迟初始化 StandardManager 并连接所有 UI 组件。

    v0.260.0 Win 启动崩溃修复：初始化失败必须**可见**（日志 + 弹窗 + 状态栏 +
    工具栏提示 + 诊断入口），不再让异常冒泡到 Qt 槽导致整个 GUI 静默失效。
    单个通知构建器失败由 `NotificationManager._init_event_builders` 内部隔离，
    不会走到本兜底；本兜底覆盖其余任何初始化异常。
    """
    if self._mgr_ready:
        return
    try:
        _init_manager_components(self)
    except Exception as exc:  # noqa: BLE001 — UI 边界：任何初始化失败都必须可见、可诊断
        _on_core_init_failed(self, exc)


def _init_manager_components(self) -> None:
    """真正执行初始化；失败冒泡给 `_init_manager` 统一做可见降级。"""
    from ....manager import StandardManager

    self._core_ready = False
    self._watch_started = False
    mgr = StandardManager(config=self._config)
    self._mgr = mgr
    self._mgr_ready = True
    self._wire_tray_event_sink()  # W2：按端分流（桌面→托盘）
    self._set_toolbar_enabled(True)
    self._apply_aggregate_entry_state()  # B2：按 query.aggregate.enabled 决定入口可用性
    self._apply_announce_cache_mode()
    self.status_bar.showMessage(_("ready"), 2000)
    self._check_download_queue()
    if self._config.get("watchdog.enabled", False):  # 可选：watchdog 启用时才启动目录监听
        mgr.start_watching()
        self._watch_started = True
    self._init_core()
    self._core_ready = True
    # B0.6：manager 就绪后启动 Win retry drain（在线才消费失败队列）并在在线时继续离线排队下载
    self._start_retry_drain()
    if hasattr(self, "_start_archive_pdf_worker"):
        self._start_archive_pdf_worker()
    if hasattr(self, "_start_announcement_auto"):
        self._start_announcement_auto()
    # 启动自检（仅在类型脚本__=1时执行）
    from ...core._self_check import run_self_check

    run_self_check(self)
    self._file_menu.setEnabled(True)


def _on_core_init_failed(self, exc: BaseException) -> None:
    """核心初始化失败的可见降级：日志 + 弹窗 + 状态栏 + 工具栏提示 + 诊断入口。"""
    reason = f"{type(exc).__name__}: {exc}"
    self._mgr_ready = False
    self._core_init_failure_reason = reason
    logger.error("核心初始化失败，界面功能不可用: %s", reason, exc_info=True)  # i18n-allow: 内部日志
    self._set_toolbar_enabled(False)
    tip = _("core_init_failed_tooltip").format(reason=reason)
    for key in ActionsFlowEngine.get_toolbar_button_keys():
        btn = getattr(self, key, None)
        if btn is not None:
            btn.setToolTip(tip)
    status_bar = getattr(self, "status_bar", None)
    not_started = "" if getattr(self, "_core_ready", False) else _("core_init_failed_not_started")
    status_text = _("core_init_failed_status").format(reason=reason)
    if not_started:
        status_text = f"{status_text} {not_started}"
    if status_bar is not None:
        status_bar.showMessage(status_text)
    message = _("core_init_failed_body").format(reason=reason)
    if not_started:
        message = f"{message}\n\n{not_started}"
    try:
        QMessageBox.critical(self, _("core_init_failed_title"), message)
    except Exception:  # noqa: BLE001 — Qt 不可用属极端情况：至少日志/stderr 留痕，不吞掉
        logger.exception("核心未初始化弹窗展示失败")  # i18n-allow: 内部日志


# ── 诊断入口（核心未初始化时仍必须可用）──


def _diagnose_paths(self) -> tuple[str, str]:
    """返回 `(日志目录, crash_log 路径)`；解析失败回退系统临时目录（诊断入口不许再失败）。"""
    import tempfile

    try:
        from ....core.config.host_paths import current

        log_dir = str(current().log_dir)
    except Exception:  # noqa: BLE001 — 诊断入口本身必须尽力给出可用路径
        logger.exception("解析日志目录失败，回退系统临时目录")  # i18n-allow: 内部日志
        log_dir = tempfile.gettempdir()
    return log_dir, os.path.join(log_dir, "crash_log.txt")


def _show_diagnose_info(self) -> None:
    """帮助菜单「打开诊断信息」：打开日志目录并显示 app.log / crash_log 路径。"""
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices

    log_dir, crash_log = _diagnose_paths(self)
    try:
        os.makedirs(log_dir, exist_ok=True)
    except OSError:
        logger.exception("创建日志目录失败: %s", log_dir)  # i18n-allow: 内部日志
    try:
        QDesktopServices.openUrl(QUrl.fromLocalFile(log_dir))
    except Exception:  # noqa: BLE001 — 打开文件管理器失败不应阻断路径提示
        logger.exception("打开日志目录失败: %s", log_dir)  # i18n-allow: 内部日志
    QMessageBox.information(
        self,
        _("diag_info_title"),
        _("diag_info_body").format(log_dir=log_dir, crash_log=crash_log),
    )


# ── 工具栏状态控制 ──


def _set_toolbar_enabled(self, enabled: bool) -> None:
    """统一启用/禁用所有工具栏按钮。"""
    for key in ActionsFlowEngine.get_toolbar_button_keys():
        btn = getattr(self, key, None)
        if btn is not None:
            btn.setEnabled(enabled)


def _apply_announce_cache_mode(self, enabled: bool | None = None) -> None:
    """A/B 是独立功能开关：Web 模式不再禁用本机公告按钮，仅由管理器就绪控制可用。"""
    if hasattr(self, "btn_announce") and getattr(self, "_mgr_ready", False):
        self.btn_announce.setEnabled(True)


# ── 阶段切换 ──


def _switch_to_stage(self, stage: str) -> None:
    """将工作区切换到指定管线段（download/expire/pending）。"""
    if not self._mgr_ready:
        return
    items = self._mgr.get_stage_queue(stage)
    self._clear_table()
    total = len(items)
    for i, parsed in enumerate(items):
        self._add_table_row(RowUpdate(seq=i + 1, parsed=parsed, work_status=parsed.stage_status, total=total))
    self._update_button_states()


# ── 按钮状态更新 ──


def _update_button_states(self) -> None:
    """根据当前工作区状态更新工具栏按钮的启用/禁用。"""
    if not self._mgr_ready:
        return
    has_results = bool(self._parsed_results)
    has_download = bool(self._mgr.get_stage_queue("download"))
    has_archive = bool(self._mgr.get_stage_queue("all"))
    self.btn_query.setEnabled(has_results)
    self.btn_download.setEnabled(has_download)
    self.btn_normalize.setEnabled(has_archive)
    self.btn_save.setEnabled(has_archive)
    self.btn_cancel.setEnabled(False)


# ── 取消操作 ──


def _on_cancel(self) -> None:
    """停止所有 Worker、重置暂停状态并恢复 UI。"""
    self._stop_workers()
    self._paused = False
    self._suppress_dialogs = False  # 重置，防止泄漏到后续手动操作
    self._pause_event.set()
    self.btn_pause.setText(_("toolbar_pause"))
    s = self.style()
    assert s is not None, _("action.assert.style")
    self.btn_pause.setIcon(s.standardIcon(s.StandardPixmap.SP_MediaPause))
    self.btn_query.setEnabled(True)
    self.btn_download.setEnabled(True)
    self.btn_cancel.setEnabled(False)
    self.progress_bar.setVisible(False)
    self._update_button_states()
    self.status_changed.emit(_("status_action_cancelled"))


# ── 暂停/继续切换 ──


def _on_pause_toggle(self) -> None:
    """切换暂停状态：暂停时清除 Event 停止 Worker，继续时设置 Event 恢复。"""
    self._paused = not self._paused
    s = self.style()
    assert s is not None, _("action.assert.style")
    if self._paused:
        self.btn_pause.setText(_("toolbar_continue"))
        self.btn_pause.setIcon(s.standardIcon(s.StandardPixmap.SP_MediaPlay))
        self.status_changed.emit(_("paused"))
        self._pause_event.clear()
    else:
        self.btn_pause.setText(_("toolbar_pause"))
        self.btn_pause.setIcon(s.standardIcon(s.StandardPixmap.SP_MediaPause))
        self.status_changed.emit(_("resumed"))
        self._pause_event.set()


# ── 规则配置 ──


def _on_rule_query(self) -> None:
    """打开网站规则配置对话框（查询/下载适配规则）。"""
    from ...dialogs import ConfigPageDialog
    from ...pages.rules_page import RulesPage

    dlg = ConfigPageDialog(RulesPage(self._config), _("menu.rules_dialog_title"), self)
    dlg.exec()


def _on_rule_download(self) -> None:
    """下载规则配置（与查询规则共用同一对话框）。"""
    self._on_rule_query()


# ── 任务中心 ──


def _on_task_center(self) -> None:
    """打开任务中心对话框，展示后台任务历史和进度。"""
    if not self._mgr_ready:
        return
    from ...pages.task_page import TaskCenterDialog

    dlg = TaskCenterDialog(self._mgr.task_queue, self)
    dlg.exec()


def _on_announcement_center(self) -> None:
    """打开本机公告管理面（WG-01..04）；窗口只读本地库，抓取/解析动作不在此自动触发。"""
    if not self._mgr_ready:
        return
    from ...pages.announcement_center import AnnouncementCenterDialog

    dlg = AnnouncementCenterDialog(self._mgr, self)
    dlg.exec()


def _on_query_history(self) -> None:
    """打开本机查询历史只读页（WG-06）；不发起查询、不改历史快照。"""
    if not self._mgr_ready:
        return
    from ...pages.query_history_dialog import QueryHistoryDialog

    dlg = QueryHistoryDialog(self._mgr, self)
    dlg.exec()


def _on_standard_status(self) -> None:
    """打开标准状态只读统计页（WG-07）；复用标准服务四卡口径，不触发时效检查。"""
    if not self._mgr_ready:
        return
    from ...pages.standard_status_dialog import StandardStatusDialog

    dlg = StandardStatusDialog(self._mgr, self)
    dlg.exec()


def _on_notification_log(self) -> None:
    """打开本机通知日志只读页（WG-05）；不按账号过滤、不修改日志。"""
    if not self._mgr_ready:
        return
    from ...pages.notification_log_dialog import NotificationLogDialog

    dlg = NotificationLogDialog(self._mgr, self)
    dlg.exec()


def _on_backup_manager(self) -> None:
    """打开受管备份/恢复页（WG-08）；恢复回调先停worker再关连接，成功后强制退出要求重启。"""
    if not self._mgr_ready:
        return
    from PyQt6.QtWidgets import QApplication, QMessageBox

    from pilotstd.manager.backup_admin import BackupAdminError, restore_managed_backup
    from pilotstd.manager.backup_restore_preflight import preflight

    from ...pages.backup_manager_dialog import BackupManagerDialog

    db_path = str(getattr(self._mgr.db, "_db_path", ""))

    def restore(name: str) -> bool:
        """确认后执行：预检→停全部worker→关闭管理器/DB→恢复→强制退出；失败自动回滚后也退出。"""
        app = QApplication.instance()
        try:
            report = preflight(db_path, name)
            # 预检未通过不允许进入停worker/关库阶段，避免打断正常使用却没有恢复计划。
            if not report.get("ok"):
                raise BackupAdminError(str(report.get("reason") or "preflight_failed"))
            self._stop_workers()
            self._stop_archive_pdf_worker()
            self._mgr.shutdown()
            restore_managed_backup(db_path, name)
        # 恢复前已停worker/关库；失败时内核回滚原库，仍强制退出重启以免界面复用已关闭连接。
        except Exception as exc:
            logger.warning("本机备份恢复失败: %s", exc, exc_info=True)  # i18n-allow: 内部运维日志
            QMessageBox.critical(
                self, _("backup.restore_failed_title"), _("backup.restore_failed_restart").format(error=str(exc))
            )
        else:
            QMessageBox.information(self, _("backup.restore_success_title"), _("backup.restore_success_restart"))
        if app is not None:
            app.quit()
        return True

    dlg = BackupManagerDialog(self._mgr, self, on_restore=restore)
    dlg.exec()


# ── 设置 ──


def _on_settings(self) -> None:
    """打开设置对话框，应用语言/主题/图标变更。

    2026-12-01（Win 端偏好设置打不开反馈）：构造/exec 全程兜底——失败时写完整
    traceback 到 `logs/app.log` 并弹可读错误（含排查指引），不再让异常冒泡把菜单
    动作变成「点了没反应」；页面内部单 Tab 构建失败也由 Handler 兜底，见
    `SettingsHandler.build_all_pages`。
    """
    from PyQt6.QtWidgets import QMessageBox as _QMessageBox

    try:
        from ...pages.settings_page import SettingsDialog

        dlg = SettingsDialog(self._config, self)
        dlg.exec()
    except Exception as exc:  # noqa: BLE001 - UI 边界：任何失败都必须可见、可诊断
        logger.exception("打开偏好设置失败")
        _QMessageBox.critical(
            self,
            _("settings_title"),
            _("settings_open_failed").format(err=str(exc)),
        )
        return
    self._apply_language()
    self._apply_theme()
    self._apply_icon()
    self._apply_aggregate_entry_state()  # 设置里可能改了 query.aggregate.enabled
    self.status_changed.emit(_("settings_updated"))


# ── 更新检查 ──


def _try_check_update_throttle(self, current: str) -> bool:
    """检查更新节流：24 小时内已检查过则跳过并提示。"""
    last_check = self._config.get("appearance.last_update_check", 0)
    if ActionsFlowEngine.is_update_throttled(last_check):
        QMessageBox.information(self, _("title_no_update"), _("update_already_latest").format(current=current))
        return True
    return False


def _confirm_update_available(self, current: str, release: dict) -> bool:
    """比较版本号并弹窗确认是否下载更新。"""
    from pilotstd.platform.updater import is_newer_version

    latest = release["tag_name"]
    if not is_newer_version(latest, current):
        QMessageBox.information(self, _("title_no_update"), _("update_already_latest").format(current=current))
        return False
    body = release["body"][:500]
    reply = QMessageBox.question(
        self,
        _("title_update_found"),
        _("update_new_version_msg").format(current=current, latest=latest, body=body),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
    )
    return bool(reply == QMessageBox.StandardButton.Yes)


def _download_update_file(self, release: dict) -> None:
    """启动后台线程下载更新文件，完成后通过信号触发重启提示。

    不阻塞 UI 线程——下载在 QThread 中执行。
    """
    from pilotstd.ui.workers.update_download import UpdateDownloadWorker

    worker = UpdateDownloadWorker(release, self)
    self._update_worker = worker
    worker.progress_msg.connect(lambda msg: self.status_changed.emit(msg))
    worker.download_ready.connect(self._prompt_restart)
    worker.download_failed.connect(
        lambda err: self.status_changed.emit(_("status.update_download_failed").format(error=err))
    )
    worker.finished.connect(worker.deleteLater)
    worker.finished.connect(lambda: setattr(self, "_update_worker", None))
    worker.start()


# ── 重启提示 ──


def _prompt_restart(self, bat_path: str) -> None:
    """弹窗确认后执行更新脚本并退出应用。"""
    import subprocess

    reply = QMessageBox.question(
        self,
        _("update_restart_title"),
        _("update_download_ready"),
        QMessageBox.StandardButton.Ok | QMessageBox.StandardButton.Cancel,
    )
    if reply == QMessageBox.StandardButton.Ok:
        subprocess.Popen(["cmd.exe", "/c", bat_path])
        QApplication.quit()


# ── 检查更新入口 ──


def _on_check_update(self) -> None:
    """检查更新的完整流程：节流 → GitHub API → 版本比较 → 下载/打开网页。"""
    from pilotstd import __version__
    from pilotstd.platform.updater import check_latest_version

    current = f"v{__version__}"
    if self._try_check_update_throttle(current):
        return
    self._config.set("appearance.last_update_check", _time.time())
    self._config.save()
    self.status_changed.emit(_("checking_update"))
    try:
        release = check_latest_version()
        if not release:
            raise RuntimeError(_("action.update.no_release"))
        if not self._confirm_update_available(current, release):
            return
        if not ActionsFlowEngine.is_frozen():
            import webbrowser

            webbrowser.open("https://github.com/leanmore/PilotStd/releases/latest")
            return
        self._download_update_file(release)  # 异步：QThread 完成后触发 _prompt_restart
    except Exception as e:  # 网络/API 失败仅提示，不阻断应用
        logger.warning("检查更新失败: %s", e)  # i18n-allow: 内部运维日志
        QMessageBox.information(self, _("title_no_update"), _("update_connection_failed").format(current=current))


# ── 关于 ──


def _on_about(self) -> None:
    """显示关于对话框（版本信息）。"""
    from pilotstd import __version__

    QMessageBox.about(self, _("about"), _("about_text").format(version=__version__))
