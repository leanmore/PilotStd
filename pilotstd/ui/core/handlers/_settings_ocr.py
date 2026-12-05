# 模块：项目//核心/处理器/_设置_OCR 页面
"""设置页 OCR 分页构建与模型状态刷新（从 `_settings.py` 拆出，控制单文件规模 G-010）。

本模块只做 OCR 分页的控件装配与状态回写，纯 UI 编排；配置读写仍由
`_settings_io.py` / `settings_io_flow_engine.py` 负责。文案均走 i18n 三语键。
"""

from __future__ import annotations

from typing import Any

from PyQt6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from pilotstd.ui.widgets.base_button import BaseButton
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect

from ....i18n import _


# ── OCR 分页构建 ──────────────────────────────────────────────
# 控件装配顺序：供应商选择 → 本地模型状态/下载 → 三家云厂商凭证输入 → 说明。
# 凭证控件均为密码输入；占位提示走 i18n 键，由 SettingsConfigIO 回填「已保存」。
def build_ocr_page(handler: Any) -> None:
    """构建 OCR 设置页：百度云/腾讯云/阿里云 OCR 凭证配置。"""
    w = QWidget()
    layout = QVBoxLayout(w)
    gb = QGroupBox(_("ocr_group"))
    form = QFormLayout(gb)
    handler._ocr_provider_combo = BaseSelect()
    handler._ocr_provider_combo.addItem(_("settings.ocr.provider_cloud_first"), "")
    handler._ocr_provider_combo.addItem(_("settings.ocr.provider_local_first"), "local")
    form.addRow(_("settings.ocr.provider_label"), handler._ocr_provider_combo)
    handler._ocr_model_status = QLabel(_("settings.ocr.model_checking"))
    handler._ocr_model_status.setWordWrap(True)
    handler._ocr_download_btn = BaseButton(_("settings.ocr.model_download"), kind="primary")
    handler._ocr_download_btn.clicked.connect(handler._download_local_ocr_model)
    local_row = QWidget()
    local_layout = QHBoxLayout(local_row)
    local_layout.setContentsMargins(0, 0, 0, 0)
    local_layout.addWidget(handler._ocr_model_status, 1)
    local_layout.addWidget(handler._ocr_download_btn)
    form.addRow(_("settings.ocr.model_row_label"), local_row)
    # 百度云 / 腾讯云 / 阿里云 OCR 凭证按键顺序与 OCR_CREDENTIAL_FIELDS 一致。
    handler._ocr_api_key = BaseInput(password=True)
    handler._ocr_api_key.setPlaceholderText(_("ocr_baidu_api_key"))
    form.addRow(_("ocr_baidu_api_key"), handler._ocr_api_key)
    handler._ocr_secret_key = BaseInput(password=True)
    handler._ocr_secret_key.setPlaceholderText(_("ocr_baidu_secret_key"))
    form.addRow(_("ocr_baidu_secret_key"), handler._ocr_secret_key)
    handler._ocr_secret_id = BaseInput(password=True)
    handler._ocr_secret_id.setPlaceholderText(_("ocr_tencent_secret_id"))
    form.addRow(_("ocr_tencent_secret_id"), handler._ocr_secret_id)
    handler._ocr_tencent_secret_key = BaseInput(password=True)
    handler._ocr_tencent_secret_key.setPlaceholderText(_("ocr_tencent_secret_key"))
    form.addRow(_("ocr_tencent_secret_key"), handler._ocr_tencent_secret_key)
    handler._ocr_access_key_id = BaseInput(password=True)
    handler._ocr_access_key_id.setPlaceholderText(_("ocr_aliyun_access_key_id"))
    form.addRow(_("ocr_aliyun_access_key_id"), handler._ocr_access_key_id)
    handler._ocr_access_key_secret = BaseInput(password=True)
    handler._ocr_access_key_secret.setPlaceholderText(_("ocr_aliyun_access_key_secret"))
    form.addRow(_("ocr_aliyun_access_key_secret"), handler._ocr_access_key_secret)
    note = QLabel(_("ocr_note"))
    note.setWordWrap(True)
    form.addRow(note)
    layout.addWidget(gb)
    layout.addStretch()
    handler._add_page(_("ocr_group"), w)
    refresh_ocr_model_status(handler)


# ── 本地模型状态 ──────────────────────────────────────────────
# 仅查本地文件是否已安装（不触发网络），失败时把异常文本写入状态标签。
def refresh_ocr_model_status(handler: Any) -> None:
    """显示本地模型是否已安装；不触发网络。"""
    if handler._ocr_model_status is None or handler._ocr_download_btn is None:
        return
    try:
        from pilotstd.announcement.ocr._model_manager import is_installed, target_dir

        installed = is_installed()
        path = target_dir()
        status_key = "settings.ocr.installed" if installed else "settings.ocr.not_installed"
        handler._ocr_model_status.setText(_(status_key).format(path=path))
        handler._ocr_download_btn.setEnabled(not installed)
    except Exception as exc:
        handler._ocr_model_status.setText(_("settings.ocr.check_failed").format(error=exc))


# ── 模型下载（QThread） ────────────────────────────────────────
# 下载 12MB 模型不能阻塞设置对话框：交给后台 Worker，完成后回写状态并恢复按钮。
def download_local_ocr_model(handler: Any) -> None:
    """后台下载模型；按钮期间禁用，结果回写状态。"""
    if handler._ocr_download_btn is None or handler._ocr_model_status is None:
        return
    # 下载 12MB 模型不能阻塞设置对话框，交给 QThread
    from ._ocr_download import OcrModelDownloadWorker

    handler._ocr_download_btn.setEnabled(False)
    handler._ocr_model_status.setText(_("settings.ocr.downloading"))
    worker = OcrModelDownloadWorker()
    handler._ocr_download_worker = worker
    worker.progress.connect(handler._ocr_model_status.setText)
    worker.download_done.connect(handler._on_ocr_model_downloaded)
    worker.download_failed.connect(handler._on_ocr_model_download_failed)
    worker.start()


# ── 下载回调 ──────────────────────────────────────────────────
def on_ocr_model_downloaded(handler: Any, path: str) -> None:
    """模型下载完成：回写安装路径（随后刷新状态）。"""
    if handler._ocr_model_status is not None:
        handler._ocr_model_status.setText(_("settings.ocr.installed").format(path=path))
    refresh_ocr_model_status(handler)


def on_ocr_model_download_failed(handler: Any, error: str) -> None:
    """模型下载失败：回写错误并恢复按钮。"""
    if handler._ocr_model_status is not None:
        handler._ocr_model_status.setText(_("settings.ocr.download_failed").format(error=error))
    if handler._ocr_download_btn is not None:
        handler._ocr_download_btn.setEnabled(True)
