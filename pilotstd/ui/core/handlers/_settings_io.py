# 模块：项目//核心/处理器/__脚本
"""SettingsConfigIO — 配置加载/保存，从 SettingsHandler 拆分以控制文件大小。

薄包装层：仅负责 Qt 控件 ↔ dict 数据搬运，序列化/反序列化委托给 SettingsConfigIOEngine。
"""

from typing import Any

from PyQt6.QtCore import QDate

from ....i18n import _
from .settings_io_flow_engine import LANG_CODES, OCR_CREDENTIAL_FIELDS, SettingsConfigIOEngine


class SettingsConfigIO:
    """设置配置 IO：从 SettingsHandler 实例读取/写入控件值。"""

    def __init__(self, config: Any, handler: Any) -> None:
        self._config = config
        self._h = handler  # SettingsHandler 实例
        self._engine = SettingsConfigIOEngine()

    # ──公共接口──

    def load_all_configs(self) -> None:
        """从 ConfigManager 加载所有设置到 UI 控件。"""
        self._load_general()
        self._load_appearance()
        self._load_library()
        self._load_advanced()

    def save_all_configs(self) -> None:
        """将所有 UI 控件值保存到 ConfigManager。"""
        self._save_general()
        self._save_appearance()
        self._save_library()
        self._save_advanced()
        self._config.save(audit=True)

        # 触发窗口级副作用
        mw = self._h._parent.window() if self._h._parent else None
        if mw:
            if hasattr(mw, "_apply_icon"):
                mw._apply_icon()
            if hasattr(mw, "_apply_announce_cache_mode"):
                mw._apply_announce_cache_mode(
                    self._h._announce_cache_cb.isChecked() if self._h._announce_cache_cb else False
                )

    # ================================================================ 分隔
    # 语言、启动行为、列可见性
    # ================================================================ 分隔

    def _load_general(self) -> None:
        """加载通用设置：语言、启动行为、列可见性。"""
        h = self._h
        if not all([h._lang_combo, h._skip_welcome_cb, h._dash_cb]):
            return

        raw = {
            "appearance.language": self._config.get(
                "appearance.language", self._engine.DEFAULT_GENERAL["appearance.language"]
            ),
            "appearance.skip_welcome": self._config.get(
                "appearance.skip_welcome", self._engine.DEFAULT_GENERAL["appearance.skip_welcome"]
            ),
            "appearance.column_visibility": self._config.get(
                "appearance.column_visibility",
                self._engine.DEFAULT_GENERAL["appearance.column_visibility"],
            ),
        }
        result = self._engine.deserialize_general(raw)

        lang_map = {
            "zh_CN": _("lang_zh_CN"),
            "zh_TW": _("lang_zh_TW"),
            "en": _("lang_en"),
        }
        h._lang_combo.setCurrentText(lang_map.get(result["appearance.language"], _("lang_zh_CN")))
        h._skip_welcome_cb.setChecked(result["appearance.skip_welcome"])
        h._dash_cb.setChecked(True)

        visible = result["appearance.column_visibility"]
        if not visible:
            visible = self._engine.DEFAULT_GENERAL["appearance.column_visibility"]
        for c, cb in h._col_checkboxes.items():
            cb.blockSignals(True)
            cb.setChecked(visible[c] if c < len(visible) else True)
            cb.blockSignals(False)

    def _save_general(self) -> None:
        """保存通用设置。"""
        h = self._h
        data: dict[str, Any] = {"appearance.hyphen_style": True}

        if h._lang_combo:
            idx = h._lang_combo.currentIndex()
            if 0 <= idx < len(LANG_CODES):
                data["appearance.language"] = self._engine.resolve_language_code(idx)
        if h._skip_welcome_cb:
            data["appearance.skip_welcome"] = h._skip_welcome_cb.isChecked()

        visible = []
        for c in range(9):
            visible.append(h._col_checkboxes[c].isChecked() if c in h._col_checkboxes else True)
        data["appearance.column_visibility"] = visible

        result = self._engine.serialize_general(data)
        for key, value in result.items():
            self._config.set(key, value)
        # 列可见性副作用
        mw = h._parent.window() if h._parent else None
        if mw and hasattr(mw, "_apply_column_visibility"):
            mw._apply_column_visibility(result["appearance.column_visibility"])

    # ================================================================ 分隔
    # 主题、图标
    # ================================================================ 分隔

    def _load_appearance(self) -> None:
        """加载外观设置：主题、图标。"""
        h = self._h
        if not all([h._theme_combo, h._icon_combo]):
            return

        raw = {
            "appearance.theme": self._config.get(
                "appearance.theme", self._engine.DEFAULT_APPEARANCE["appearance.theme"]
            ),
            "appearance.icon_theme": self._config.get(
                "appearance.icon_theme", self._engine.DEFAULT_APPEARANCE["appearance.icon_theme"]
            ),
        }
        result = self._engine.deserialize_appearance(raw)

        theme_index = h._theme_combo.findData(result["appearance.theme"])
        if theme_index >= 0:
            h._theme_combo.setCurrentIndex(theme_index)
        icon_display = self._engine.get_icon_display_name(result["appearance.icon_theme"])
        h._icon_combo.setCurrentText(icon_display)

    def _save_appearance(self) -> None:
        """保存外观设置。"""
        h = self._h
        data: dict[str, Any] = {}
        if h._theme_combo:
            data["appearance.theme"] = h._theme_combo.currentData() or h._theme_combo.currentText()
        if h._icon_combo:
            data["appearance.icon_theme"] = h._icon_combo.currentData() or self._engine.get_icon_internal_key(
                h._icon_combo.currentText()
            )

        result = self._engine.serialize_appearance(data)
        for key, value in result.items():
            self._config.set(key, value)

    # ================================================================ 分隔
    # 存储路径、扫描选项
    # ================================================================ 分隔

    def _load_library(self) -> None:
        """加载资源库设置：存储路径、扫描选项。"""
        h = self._h
        if not all([h._root_dir, h._expire_name, h._auto_clean_cb]):
            return

        # 默认值全部来自核心 FACTORY_DEFAULTS（派生见 settings_io_flow_engine.DEFAULT_*）；
        # 设置页不再用 QStandardPaths 文档目录作第二默认值（Win P1-D，v0.269.0）。
        default_root = self._engine.DEFAULT_LIBRARY["storage.root_dir"]
        raw = {
            "storage.root_dir": self._config.get("storage.root_dir", default_root),
            "storage.expire_folder": self._config.get(
                "storage.expire_folder", self._engine.DEFAULT_LIBRARY["storage.expire_folder"]
            ),
            "storage.downloads_dir": self._config.get(
                "storage.downloads_dir", self._engine.DEFAULT_LIBRARY["storage.downloads_dir"]
            ),
            "organize.auto_clean_source": self._config.get(
                "organize.auto_clean_source", self._engine.DEFAULT_LIBRARY["organize.auto_clean_source"]
            ),
            "storage.mirror_skipped_dirs": self._config.get(
                "storage.mirror_skipped_dirs", self._engine.DEFAULT_LIBRARY["storage.mirror_skipped_dirs"]
            ),
            "storage.mirror_fallback": self._config.get(
                "storage.mirror_fallback", self._engine.DEFAULT_LIBRARY["storage.mirror_fallback"]
            ),
            "watchdog.enabled": self._config.get("watchdog.enabled", self._engine.DEFAULT_LIBRARY["watchdog.enabled"]),
            "file.clear_readonly": self._config.get(
                "file.clear_readonly", self._engine.DEFAULT_LIBRARY["file.clear_readonly"]
            ),
        }
        # 扫描字段用默认值兜底
        raw["scan.skip_folders"] = self._config.get(
            "scan.skip_folders", self._engine.DEFAULT_LIBRARY["scan.skip_folders"]
        )
        raw["scan.extensions"] = self._config.get("scan.extensions", self._engine.DEFAULT_LIBRARY["scan.extensions"])
        raw["scan.exclude_patterns"] = self._config.get(
            "scan.exclude_patterns", self._engine.DEFAULT_LIBRARY["scan.exclude_patterns"]
        )

        # 默认值（含 root_dir 运行时兜底）统一取核心派生值；不再注入第二默认值
        result = self._engine.deserialize_library(raw)

        h._root_dir.setText(result["storage.root_dir"])
        h._expire_name.setText(result["storage.expire_folder"])
        # 核心默认 storage.downloads_dir=None（可空）→ 文本框显示空串，保存时回写 None；
        # 脏数据（非字符串）按「未设置」展示，避免 setText 类型异常。
        downloads_dir = result["storage.downloads_dir"]
        h._downloads_dir.setText(downloads_dir if isinstance(downloads_dir, str) else "")
        h._auto_clean_cb.setChecked(result["organize.auto_clean_source"])
        if h._mirror_skipped_cb:
            h._mirror_skipped_cb.setChecked(result["storage.mirror_skipped_dirs"])
        if h._mirror_fallback_cb:
            h._mirror_fallback_cb.setChecked(result["storage.mirror_fallback"])
        if h._watchdog_cb:
            h._watchdog_cb.setChecked(result["watchdog.enabled"])
        if h._clear_readonly_cb:
            h._clear_readonly_cb.setChecked(result["file.clear_readonly"])
        if h._skip_folders:
            h._skip_folders.setText(", ".join(result["scan.skip_folders"]))
        if h._scan_extensions:
            h._scan_extensions.setText(", ".join(result["scan.extensions"]))
        if h._skip_file_keywords:
            h._skip_file_keywords.setText(", ".join(result["scan.exclude_patterns"]))

    def _save_library(self) -> None:
        """保存资源库设置。"""
        h = self._h
        data: dict[str, Any] = {}

        if h._root_dir:
            # 空串 = 未设置 → 回退核心出厂默认（不再是文档目录）
            data["storage.root_dir"] = h._root_dir.text().strip() or self._engine.DEFAULT_LIBRARY["storage.root_dir"]
        if h._expire_name:
            data["storage.expire_folder"] = (
                h._expire_name.text().strip() or self._engine.DEFAULT_LIBRARY["storage.expire_folder"]
            )
        if h._downloads_dir:
            # 核心默认 None；文本框清空 = 未设置，回写 None（与核心默认同语义）
            data["storage.downloads_dir"] = h._downloads_dir.text().strip() or None
        if h._auto_clean_cb:
            data["organize.auto_clean_source"] = h._auto_clean_cb.isChecked()
        if h._mirror_skipped_cb:
            data["storage.mirror_skipped_dirs"] = h._mirror_skipped_cb.isChecked()
        if h._mirror_fallback_cb:
            data["storage.mirror_fallback"] = h._mirror_fallback_cb.isChecked()
        if h._watchdog_cb:
            data["watchdog.enabled"] = h._watchdog_cb.isChecked()
        if h._clear_readonly_cb:
            data["file.clear_readonly"] = h._clear_readonly_cb.isChecked()
        if h._skip_folders:
            data["scan.skip_folders"] = self._engine.parse_comma_separated_with_fallback(
                h._skip_folders.text(), self._engine.DEFAULT_LIBRARY["scan.skip_folders"]
            )
        if h._scan_extensions:
            data["scan.extensions"] = self._engine.parse_comma_separated_with_fallback(
                h._scan_extensions.text(), self._engine.DEFAULT_LIBRARY["scan.extensions"]
            )
        if h._skip_file_keywords:
            data["scan.exclude_patterns"] = self._engine.parse_comma_separated_with_fallback(
                h._skip_file_keywords.text(), self._engine.DEFAULT_LIBRARY["scan.exclude_patterns"]
            )

        result = self._engine.serialize_library(data)
        for key, value in result.items():
            self._config.set(key, value)

    # ================================================================ 分隔
    # 网络代理、文字识别密钥、缓存、公告
    # ================================================================ 分隔

    def _load_advanced(self) -> None:
        """加载高级配置入口"""
        h = self._h
        if not all([h._proxy, h._ua_cb, h._announcement_cb, h._cache_cb]):
            return
        data = self._load_advanced_from_config()
        self._apply_advanced_settings(data)

    def _load_advanced_from_config(self) -> dict:
        """从配置加载高级设置并反序列化"""
        h = self._h
        raw = {
            "network.proxy": self._config.get("network.proxy", self._engine.DEFAULT_ADVANCED["network.proxy"]),
            "network.ua_rotation": self._config.get(
                "network.ua_rotation", self._engine.DEFAULT_ADVANCED["network.ua_rotation"]
            ),
            "announcement.enabled": self._config.get(
                "announcement.enabled", self._engine.DEFAULT_ADVANCED["announcement.enabled"]
            ),
            "announcement.since_date": self._config.get(
                "announcement.since_date", self._engine.DEFAULT_ADVANCED["announcement.since_date"]
            ),
            "query.use_cache": self._config.get("query.use_cache", self._engine.DEFAULT_ADVANCED["query.use_cache"]),
        }
        if h._announce_cache_cb:
            raw["query.use_announcement_match"] = self._config.get(
                "query.use_announcement_match",
                self._engine.DEFAULT_ADVANCED["query.use_announcement_match"],
            )
        if h._announce_url_edit:
            raw["query.announcement_url"] = self._config.get(
                "query.announcement_url", self._engine.DEFAULT_ADVANCED["query.announcement_url"]
            )
        if h._announce_api_key_edit:
            raw["query.announcement_api_key"] = self._config.get(
                "query.announcement_api_key", self._engine.DEFAULT_ADVANCED["query.announcement_api_key"]
            )
        return self._engine.deserialize_advanced(raw)

    def _apply_advanced_settings(self, data: dict) -> None:
        """应用高级设置到UI"""
        h = self._h

        h._proxy.setText(data["network.proxy"])
        h._ua_cb.setChecked(data["network.ua_rotation"])

        h._announcement_cb.blockSignals(True)
        h._announcement_cb.setChecked(data["announcement.enabled"])
        h._announcement_cb.blockSignals(False)
        if h._announce_since_unlimited_cb and h._announce_since_date:
            since = str(data.get("announcement.since_date", "") or "")
            h._announce_since_date.blockSignals(True)
            h._announce_since_unlimited_cb.blockSignals(True)
            h._announce_since_unlimited_cb.setChecked(not since)
            parsed = QDate.fromString(since, "yyyy-MM-dd") if since else QDate(1900, 1, 1)
            h._announce_since_date.setDate(parsed if parsed.isValid() else QDate(1900, 1, 1))
            h._announce_since_date.setEnabled(bool(since))
            h._announce_since_unlimited_cb.blockSignals(False)
            h._announce_since_date.blockSignals(False)

        h._cache_cb.setChecked(data["query.use_cache"])

        if h._announce_cache_cb:
            h._announce_cache_cb.blockSignals(True)
            h._announce_cache_cb.setChecked(data["query.use_announcement_match"])
            h._announce_cache_cb.blockSignals(False)
        if h._announce_url_edit:
            h._announce_url_edit.setText(data["query.announcement_url"])
        if h._announce_api_key_edit:
            h._announce_api_key_edit.setText(data["query.announcement_api_key"])

        if h._announce_url_edit and h._announce_cache_cb:
            h._announce_url_edit.setEnabled(h._announce_cache_cb.isChecked())

        # 文字识别密钥占位符（不加载实际值到文本框，只显示提示）
        if h._ocr_provider_combo is not None:
            idx = h._ocr_provider_combo.findData(self._config.get("ocr.provider", ""))
            h._ocr_provider_combo.setCurrentIndex(max(idx, 0))
        if all(
            [
                h._ocr_api_key,
                h._ocr_secret_key,
                h._ocr_secret_id,
                h._ocr_tencent_secret_key,
                h._ocr_access_key_id,
                h._ocr_access_key_secret,
            ]
        ):
            for attr, key, hint in OCR_CREDENTIAL_FIELDS:
                widget = getattr(h, attr)
                widget.setPlaceholderText(_("settings.ocr.saved") if self._config.get(key, "") else _(hint))

    def _save_advanced(self) -> None:
        """保存高级设置：网络代理、OCR 密钥、缓存、公告。"""
        h = self._h
        data: dict[str, Any] = {}

        if h._proxy:
            data["network.proxy"] = h._proxy.text().strip()
        if h._ua_cb:
            data["network.ua_rotation"] = h._ua_cb.isChecked()
        if h._announcement_cb:
            data["announcement.enabled"] = h._announcement_cb.isChecked()
        if h._announce_since_unlimited_cb and h._announce_since_date:
            data["announcement.since_date"] = (
                ""
                if h._announce_since_unlimited_cb.isChecked()
                else h._announce_since_date.date().toString("yyyy-MM-dd")
            )
        if h._cache_cb:
            data["query.use_cache"] = h._cache_cb.isChecked()
        if h._announce_cache_cb:
            data["query.use_announcement_match"] = h._announce_cache_cb.isChecked()
        if h._announce_url_edit:
            data["query.announcement_url"] = h._announce_url_edit.text().strip()
        if h._announce_api_key_edit:
            data["query.announcement_api_key"] = h._announce_api_key_edit.text().strip()

        # 文字识别密钥
        if h._ocr_provider_combo is not None:
            data["ocr.provider"] = h._ocr_provider_combo.currentData() or ""
        if all(
            [
                h._ocr_api_key,
                h._ocr_secret_key,
                h._ocr_secret_id,
                h._ocr_tencent_secret_key,
                h._ocr_access_key_id,
                h._ocr_access_key_secret,
            ]
        ):
            data["ocr.baidu_api_key"] = h._ocr_api_key.text().strip()
            data["ocr.baidu_secret_key"] = h._ocr_secret_key.text().strip()
            data["ocr.tencent_secret_id"] = h._ocr_secret_id.text().strip()
            data["ocr.tencent_secret_key"] = h._ocr_tencent_secret_key.text().strip()
            data["ocr.aliyun_access_key_id"] = h._ocr_access_key_id.text().strip()
            data["ocr.aliyun_access_key_secret"] = h._ocr_access_key_secret.text().strip()

            for attr, _hint in [
                ("_ocr_api_key", "settings.ocr.saved"),
                ("_ocr_secret_key", "settings.ocr.saved"),
                ("_ocr_secret_id", "settings.ocr.saved"),
                ("_ocr_tencent_secret_key", "settings.ocr.saved"),
                ("_ocr_access_key_id", "settings.ocr.saved"),
                ("_ocr_access_key_secret", "settings.ocr.saved"),
            ]:
                w = getattr(h, attr)
                w.clear()
                w.setPlaceholderText(_(_hint))

        old_since = str(self._config.get("announcement.since_date", "") or "")
        result = self._engine.serialize_advanced(data)
        for key, value in result.items():
            self._config.set(key, value)
        new_since = str(result.get("announcement.since_date", data.get("announcement.since_date", old_since)) or "")
        mw = h._parent.window() if getattr(h, "_parent", None) else None
        # 仅存在主窗口生命周期钩子才通知后台同步；无钩子时配置已保存，避免测试替身报错。
        if mw and hasattr(mw, "_apply_announcement_settings_changed"):
            moved_earlier = bool(
                old_since != new_since and (new_since == "" or old_since == "" or new_since < old_since)
            )
            mw._apply_announcement_settings_changed(backfill_since=new_since if moved_earlier else None)
