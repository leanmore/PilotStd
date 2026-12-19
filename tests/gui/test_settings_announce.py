# tests/gui/test_settings_announce.py
# 公告互斥逻辑测试：脏数据仲裁、自动互切、取消不影响对方

import os
import tempfile

import pytest

from pilotstd.core.config import ConfigManager


@pytest.fixture
def cfg():
    """临时文件 ConfigManager，每次测试独立。"""
    tmp = tempfile.mkdtemp(prefix="pilotstd_test_cfg_")
    path = os.path.join(tmp, "config.json")
    mgr = ConfigManager(filepath=path)
    yield mgr
    import shutil

    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def settings_page(qapp, cfg):
    """创建真实 SettingsPage，已走完 __init__ + _load_from_config。"""
    from pilotstd.ui.pages.settings._core import SettingsPage

    page = SettingsPage(cfg)
    yield page
    page.close()
    page.deleteLater()


class TestDirtyDataArbitration:
    """WIN-ANN：双 True 是两个独立功能开关的合法组合，不再仲裁改用户配置。"""

    def test_double_true_arbitrates_to_local_only(self, qapp, cfg):
        """双 True 原样保留：A 本机采集与 B Web实时可同时开，只有使用层整批互斥。"""
        cfg.set("announcement.enabled", True)
        cfg.set("query.use_announcement_match", True)
        cfg.save()

        from pilotstd.ui.pages.settings._core import SettingsPage

        page = SettingsPage(cfg)
        h = page._handler
        try:
            assert h._announcement_cb.isChecked() is True
            assert h._announce_cache_cb.isChecked() is True
            assert h._announce_url_edit.isEnabled() is True
            assert h._announcement_cb.isEnabled() is True
            assert h._announce_cache_cb.isEnabled() is True
            assert cfg.get("query.use_announcement_match") is True
        finally:
            page.close()
            page.deleteLater()

    def test_single_true_no_change(self, settings_page, cfg):
        """只有本地公告 True 时，加载后不被仲裁误伤。"""
        cfg.set("announcement.enabled", True)
        cfg.set("query.use_announcement_match", False)
        cfg.save()
        h = settings_page._handler
        h.load_all_configs()

        assert h._announcement_cb.isChecked() is True
        assert h._announce_cache_cb.isChecked() is False


class TestAutoToggle:
    """WIN-ANN：勾选一方不再取消另一方。"""

    def test_check_cache_auto_unchecks_local(self, settings_page):
        """勾选 Web 缓存 → 本地公告自动取消。"""
        h = settings_page._handler
        h._announcement_cb.setChecked(True)
        assert h._announcement_cb.isChecked() is True
        assert h._announce_cache_cb.isChecked() is False

        h._announce_cache_cb.click()

        assert h._announcement_cb.isChecked() is True
        assert h._announce_cache_cb.isChecked() is True
        assert h._announce_url_edit.isEnabled() is True

    def test_check_local_auto_unchecks_cache(self, settings_page):
        """勾选本地公告 → Web 缓存自动取消。"""
        h = settings_page._handler
        h._announce_cache_cb.setChecked(True)
        assert h._announce_cache_cb.isChecked() is True
        assert h._announcement_cb.isChecked() is False

        h._announcement_cb.click()

        assert h._announce_cache_cb.isChecked() is True
        assert h._announcement_cb.isChecked() is True


class TestUncheckDoesNotAffectOther:
    """取消勾选不应影响对方。"""

    def test_uncheck_cache_leaves_local_unchanged(self, settings_page):
        """取消 Web 缓存 → 本地公告状态不变。"""
        h = settings_page._handler
        h._announce_cache_cb.click()
        assert h._announce_cache_cb.isChecked() is True
        assert h._announcement_cb.isChecked() is False

        h._announce_cache_cb.click()

        assert h._announcement_cb.isChecked() is False

    def test_uncheck_local_leaves_cache_unchanged(self, settings_page):
        """取消本地公告 → Web 缓存状态不变。"""
        h = settings_page._handler
        h._announcement_cb.click()
        assert h._announcement_cb.isChecked() is True
        assert h._announce_cache_cb.isChecked() is False

        h._announcement_cb.click()

        assert h._announce_cache_cb.isChecked() is False


class TestConfigPersistence:
    """配置写盘验证。"""

    def test_cache_toggle_writes_config(self, settings_page, cfg):
        """勾选 Web 缓存后配置正确写盘。"""
        settings_page._handler._on_announce_cache_toggled(True)

        assert cfg.get("query.use_announcement_match") is True

    def test_local_toggle_writes_config(self, settings_page, cfg):
        """勾选本地公告后配置正确写盘。"""
        settings_page._handler._on_announcement_toggled(True)

        assert cfg.get("announcement.enabled") is True

    def test_announcement_start_date_default_empty_and_roundtrip(self, settings_page, cfg):
        """WIN-ANN：起始日期默认空=不限；显式设日再清空可保存往返，不改无关开关。"""
        h = settings_page._handler
        h._io.load_all_configs()
        assert cfg.get("announcement.since_date") == ""
        assert h._announce_since_unlimited_cb.isChecked() is True
        assert h._announce_since_date.isEnabled() is False
        h._announce_since_unlimited_cb.setChecked(False)
        h._announce_since_date.setDate(__import__("PyQt6.QtCore", fromlist=["QDate"]).QDate(2026, 1, 15))
        h._io.save_all_configs()
        assert cfg.get("announcement.since_date") == "2026-01-15"
        h._announce_since_unlimited_cb.setChecked(True)
        h._io.save_all_configs()
        assert cfg.get("announcement.since_date") == ""
