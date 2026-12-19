# tests/gui/test_settings_defaults_single_source.py
"""设置默认值单源（Win P1-D，v0.269.0）回归测试。

背景：设置页 `SettingsConfigIOEngine.DEFAULT_*` 曾手写一套 30 键默认值，与核心
`pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`（真正出厂默认）全部重叠且
3 键漂移（`storage.root_dir` / `storage.downloads_dir` / `scan.skip_folders`）。
本批让 UI 默认值**从核心派生**（`pilotstd/ui/core/handlers/settings_defaults.py`），
本文件锁定：

1. 单源：UI 30 键全部存在且与核心默认**深比较相等**；3 处漂移回归；
2. 派生逻辑：缺键 / 类型异常 / 重复键显式失败；可变默认值深拷贝不污染核心；
3. 零 Qt + 依赖方向：engine/派生层无 PyQt import；核心默认值模块不 import UI；
4. announcement URL 单一来源：UI 侧不再写死 `http://localhost:9028`；
5. 设置页 load/save 行为：未知路径不覆盖核心默认；自定义可空值（下载目录）往返保持。
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from pilotstd.core.config.defaults import FACTORY_DEFAULTS
from pilotstd.ui.core.handlers import settings_defaults
from pilotstd.ui.core.handlers.settings_defaults import (
    DEFAULT_KEYS,
    UI_DEFAULT_KEYS,
    derive_group_defaults,
)
from pilotstd.ui.core.handlers.settings_io_flow_engine import SettingsConfigIOEngine

ROOT = Path(__file__).resolve().parents[2]
HANDLERS_DIR = ROOT / "pilotstd" / "ui" / "core" / "handlers"
ENGINE_PATH = HANDLERS_DIR / "settings_io_flow_engine.py"
DERIVE_PATH = HANDLERS_DIR / "settings_defaults.py"
SETTINGS_UI_PATH = HANDLERS_DIR / "_settings.py"

# 旧 DEFAULT_* 的 30 键（键集必须与历史完全一致，保证向后兼容）
EXPECTED_KEYS = {
    "general": {
        "appearance.language",
        "appearance.skip_welcome",
        "appearance.hyphen_style",
        "appearance.column_visibility",
    },
    "appearance": {"appearance.theme", "appearance.icon_theme"},
    "library": {
        "storage.root_dir",
        "storage.expire_folder",
        "storage.downloads_dir",
        "organize.auto_clean_source",
        "storage.mirror_skipped_dirs",
        "storage.mirror_fallback",
        "watchdog.enabled",
        "file.clear_readonly",
        "scan.skip_folders",
        "scan.extensions",
        "scan.exclude_patterns",
    },
    "advanced": {
        "network.proxy",
        "network.ua_rotation",
        "announcement.enabled",
        "announcement.since_date",
        "query.use_cache",
        "query.use_announcement_match",
        "query.announcement_url",
        "query.announcement_api_key",
        "ocr.baidu_api_key",
        "ocr.baidu_secret_key",
        "ocr.tencent_secret_id",
        "ocr.tencent_secret_key",
        "ocr.aliyun_access_key_id",
        "ocr.aliyun_access_key_secret",
    },
}

ENGINE_ATTRS = {
    "general": "DEFAULT_GENERAL",
    "appearance": "DEFAULT_APPEARANCE",
    "library": "DEFAULT_LIBRARY",
    "advanced": "DEFAULT_ADVANCED",
}


def _engine_groups() -> dict[str, dict]:
    """返回 {组名: SettingsConfigIOEngine 对应的 DEFAULT_* 字典}。"""
    return {group: getattr(SettingsConfigIOEngine, attr) for group, attr in ENGINE_ATTRS.items()}


# ═══════════════════════════════════════════════════════════════════
# 1. 单源：31 键全部存在且 == FACTORY_DEFAULTS（深比较）
# ═══════════════════════════════════════════════════════════════════


class TestDefaultsSingleSource:
    def test_ui_key_set_is_31_and_unchanged(self):
        """UI 默认值键集=历史30键 + WIN-ANN 起始日期键（默认空，不自动改用户配置）。"""
        flat = set(UI_DEFAULT_KEYS)
        assert len(UI_DEFAULT_KEYS) == 31
        assert len(flat) == 31, "31 键跨组不得重复"
        assert flat == set().union(*EXPECTED_KEYS.values())
        for group, keys in DEFAULT_KEYS.items():
            assert set(keys) == EXPECTED_KEYS[group]

    def test_every_ui_key_exists_in_core(self):
        """31 键必须全部在核心 FACTORY_DEFAULTS 中（不允许 UI 私有默认值）。"""
        missing = [key for key in UI_DEFAULT_KEYS if key not in FACTORY_DEFAULTS]
        assert missing == [], f"UI 默认值键在核心不存在: {missing}"

    def test_each_group_equals_core_deep(self):
        """逐组深比较：UI DEFAULT_* 每个键值 == 核心出厂默认（含 list/dict 深层）。"""
        for group, ui_defaults in _engine_groups().items():
            for key, ui_value in ui_defaults.items():
                assert ui_value == FACTORY_DEFAULTS[key], (
                    f"{group}.{key} 与核心默认值漂移: UI={ui_value!r} core={FACTORY_DEFAULTS[key]!r}"
                )
                # 深比较通过后仍要求类型一致（bool/int、list/str 不得混淆）
                assert type(ui_value) is type(FACTORY_DEFAULTS[key]), (
                    f"{group}.{key} 类型漂移: UI={type(ui_value).__name__} "
                    f"core={type(FACTORY_DEFAULTS[key]).__name__}"
                )

    def test_three_known_drifts_fixed(self):
        """3 处历史漂移的定点回归（审计 §三-D）。"""
        library = SettingsConfigIOEngine.DEFAULT_LIBRARY
        assert library["storage.root_dir"] == os.path.expanduser("~/标准")
        assert library["storage.downloads_dir"] is None
        assert library["scan.skip_folders"] == FACTORY_DEFAULTS["scan.skip_folders"]
        assert library["scan.skip_folders"] == [
            "过期作废",
            "征求意见稿",
            "培训课件",
            "建设项目过程资料及交工资料标准",
            "吊车性能",
            "标准图集",
        ]
        # 核心默认本身未被本批修改（防止"为对齐 UI 而改核心"）
        assert FACTORY_DEFAULTS["storage.root_dir"] == os.path.expanduser("~/标准")
        assert FACTORY_DEFAULTS["storage.downloads_dir"] is None
        assert len(FACTORY_DEFAULTS["scan.skip_folders"]) == 6

    def test_announcement_url_single_source(self):
        """公告服务地址默认值只在核心写一次；UI 默认常量与输入框占位符都取自它。"""
        url = FACTORY_DEFAULTS["query.announcement_url"]
        assert SettingsConfigIOEngine.DEFAULT_ADVANCED["query.announcement_url"] == url
        source = SETTINGS_UI_PATH.read_text(encoding="utf-8")
        ast_tree = ast.parse(source)
        literals = [
            node.value
            for node in ast.walk(ast_tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and "localhost:9028" in node.value
        ]
        assert literals == [], f"UI 侧不得复制公告 URL 字面量: {literals}"
        assert "SettingsConfigIOEngine.DEFAULT_ADVANCED" in source, "占位符应引用核心派生默认值"


# ═══════════════════════════════════════════════════════════════════
# 2. 派生逻辑：缺键 / 类型异常 / 重复键显式失败；深拷贝
# ═══════════════════════════════════════════════════════════════════


class TestDerivationContract:
    def test_missing_core_key_fails_loudly(self):
        """核心缺键 → KeyError（显式失败，绝不静默回退到手写默认值）。"""
        with pytest.raises(KeyError) as excinfo:
            derive_group_defaults("general", ("appearance.language", "appearance.no_such_key"))
        assert "appearance.no_such_key" in str(excinfo.value)

    def test_duplicate_keys_rejected(self):
        """同组重复声明 → ValueError（同一配置项不得有两个回填入口）。"""
        with pytest.raises(ValueError):
            derive_group_defaults("general", ("appearance.language", "appearance.language"))

    def test_unsupported_default_type_fails_loudly(self, monkeypatch):
        """核心默认值类型异常（非 JSON 可承载）→ TypeError。"""
        key = "appearance.__probe_unsupported__"
        monkeypatch.setitem(settings_defaults.FACTORY_DEFAULTS, key, object())
        with pytest.raises(TypeError) as excinfo:
            derive_group_defaults("appearance", (key,))
        assert "unsupported type" in str(excinfo.value)

    def test_mutable_defaults_deep_copied(self):
        """list/dict 默认值必须深拷贝：设置页改动不得污染核心默认值。"""
        derived = derive_group_defaults("general", ("appearance.column_visibility",))
        core_value = FACTORY_DEFAULTS["appearance.column_visibility"]
        assert derived["appearance.column_visibility"] == core_value
        assert derived["appearance.column_visibility"] is not core_value
        derived["appearance.column_visibility"].append(False)
        assert FACTORY_DEFAULTS["appearance.column_visibility"] == [True] * 9

    def test_engine_defaults_are_independent_copies(self):
        """engine 类常量与派生层/核心之间不得共享可变对象（同类深拷贝契约）。"""
        assert (
            SettingsConfigIOEngine.DEFAULT_LIBRARY["scan.skip_folders"]
            is not FACTORY_DEFAULTS["scan.skip_folders"]
        )
        assert (
            SettingsConfigIOEngine.DEFAULT_GENERAL["appearance.column_visibility"]
            is not FACTORY_DEFAULTS["appearance.column_visibility"]
        )


# ═══════════════════════════════════════════════════════════════════
# 3. 零 Qt + 依赖方向（core 不得 import ui）
# ═══════════════════════════════════════════════════════════════════


def _imported_modules(path: Path) -> list[str]:
    """AST 提取模块级/函数级 import 的模块名（含 from-import 的相对层级不展开）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    return modules


class TestDependencyDirection:
    @pytest.mark.parametrize("path", [ENGINE_PATH, DERIVE_PATH])
    def test_no_qt_import(self, path):
        """engine 与派生层必须零 Qt 依赖（纯逻辑，可离线单测）。"""
        qt_imports = [mod for mod in _imported_modules(path) if mod.startswith(("PyQt", "PySide"))]
        assert qt_imports == [], f"{path.name} 出现 Qt 依赖: {qt_imports}"

    def test_engine_source_mentions_core_defaults(self):
        """engine 的默认值来自核心派生层（不是手写常量）。"""
        imports = _imported_modules(ENGINE_PATH)
        assert "settings_defaults" in imports

    def test_core_defaults_does_not_import_ui(self):
        """反向依赖守卫：`pilotstd.core.config.defaults` 不得拉起任何 `pilotstd.ui` 模块。"""
        code = (
            "import sys\n"
            "from pilotstd.core.config.defaults import FACTORY_DEFAULTS\n"
            "ui = sorted(m for m in sys.modules if m == 'pilotstd.ui' or m.startswith('pilotstd.ui.'))\n"
            "assert not ui, ui\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert proc.returncode == 0, f"core defaults 反向拉起 UI: {proc.stderr}"


# ═══════════════════════════════════════════════════════════════════
# 4. 引擎可空默认值语义（storage.downloads_dir）
# ═══════════════════════════════════════════════════════════════════


class TestNullableDefault:
    def test_user_value_preserved_for_nullable_key(self):
        """默认 None 的键不约束类型：用户显式路径不得被静默替换成 None。"""
        result = SettingsConfigIOEngine.deserialize_library({"storage.downloads_dir": "/data/dl"})
        assert result["storage.downloads_dir"] == "/data/dl"

    def test_none_remains_none(self):
        result = SettingsConfigIOEngine.deserialize_library({"storage.downloads_dir": None})
        assert result["storage.downloads_dir"] is None

    def test_missing_nullable_key_falls_back_to_core_none(self):
        result = SettingsConfigIOEngine.deserialize_library({})
        assert result["storage.downloads_dir"] is None

    def test_serialize_empty_means_default(self):
        """保存空串 = 未设置 → 回写 None（与核心默认同语义）。"""
        result = SettingsConfigIOEngine.serialize_library({"storage.downloads_dir": None})
        assert result["storage.downloads_dir"] is None


# ═══════════════════════════════════════════════════════════════════
# 5. 设置页 load/save：未改保存不反向覆盖核心默认值
# ═══════════════════════════════════════════════════════════════════


@pytest.fixture
def temp_cfg():
    """临时文件 ConfigManager（每次独立，走首次运行默认值填充）。"""
    from pilotstd.core.config import ConfigManager

    tmp = tempfile.mkdtemp(prefix="pilotstd_defaults_src_")
    mgr = ConfigManager(filepath=os.path.join(tmp, "config.json"))
    try:
        yield mgr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def settings_page(qapp, temp_cfg):
    """真实 SettingsPage：走 __init__ + load_all_configs（同既有 settings 测试）。"""
    from pilotstd.ui.pages.settings._core import SettingsPage

    page = SettingsPage(temp_cfg)
    try:
        yield page
    finally:
        page.close()
        page.deleteLater()


class TestSettingsPageNoReverseOverwrite:
    def test_save_without_changes_keeps_core_defaults(self, settings_page, temp_cfg):
        """用户"打开设置页 → 不修改 → 保存"后，30 键仍等于核心出厂默认。

        历史缺陷：UI 用旧默认值回填并写盘，会把核心值反向覆盖（如 skip_folders 6→1）。
        """
        settings_page.save_to_config()
        for key in UI_DEFAULT_KEYS:
            assert temp_cfg.get(key) == FACTORY_DEFAULTS[key], f"未改保存反向覆盖核心默认值: {key}"

    def test_load_shows_core_defaults(self, settings_page):
        """设置页回填值取自核心默认（含 3 处历史漂移）。"""
        handler = settings_page._handler
        assert handler._root_dir.text() == os.path.expanduser("~/标准")
        assert handler._downloads_dir.text() == ""
        assert handler._skip_folders.text() == ", ".join(FACTORY_DEFAULTS["scan.skip_folders"])
        assert handler._announce_url_edit.text() == FACTORY_DEFAULTS["query.announcement_url"]

    def test_announce_url_placeholder_is_core_default(self, settings_page):
        handler = settings_page._handler
        assert handler._announce_url_edit.placeholderText() == FACTORY_DEFAULTS["query.announcement_url"]

    def test_custom_downloads_dir_survives_load_save(self, settings_page, temp_cfg):
        """用户自定义下载目录：load 显示、save 保持（可空键不被 None 覆盖）。"""
        custom = os.path.join(tempfile.gettempdir(), "pilotstd_dl_probe")
        handler = settings_page._handler
        handler._downloads_dir.setText(custom)
        settings_page.save_to_config()
        assert temp_cfg.get("storage.downloads_dir") == custom
        handler.load_all_configs()
        assert handler._downloads_dir.text() == custom
