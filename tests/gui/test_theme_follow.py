# tests/gui/test_theme_follow.py
"""BUG-2：四主题切换后 `Base*` 控件必须跟随当前主题。

回归背景（2026-12-01 Win B0）：`base_button/base_input/base_table/base_dialog` 的
`theme` 参数默认硬编码 `"light"`，全仓无调用点传参；`_apply_theme()` 只套全局 QSS
⇒ 切到暗夜黑/护眼绿/科技蓝后窗口变深色，但按钮/表格/弹窗/输入框仍是浅色
（控件级 QSS 优先于应用级）。

修法：`theme_state` 保存当前主题；控件构造时 `theme=None` 跟随它；主题切换后
`refresh_open_widgets()` 给已打开的 `Base*` 重套样式，新控件构造即跟随。
"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from pilotstd.ui import tokens_generated as T  # noqa: E402
from pilotstd.ui.theme_state import (  # noqa: E402
    CONFIG_TO_THEME_KEY,
    THEME_KEYS,
    current_theme,
    refresh_open_widgets,
    resolve_theme,
    set_theme,
)
from pilotstd.ui.widgets.base_button import BaseButton  # noqa: E402
from pilotstd.ui.widgets.base_dialog import BaseDialog  # noqa: E402
from pilotstd.ui.widgets.base_input import BaseInput, BaseSelect  # noqa: E402
from pilotstd.ui.widgets.base_table import BaseTable  # noqa: E402


class TestThemeState:
    def test_default_theme_is_light(self) -> None:
        assert current_theme() == "light"

    @pytest.mark.parametrize(("config_name", "token_key"), sorted(CONFIG_TO_THEME_KEY.items()))
    def test_config_chinese_name_maps_to_token_key(self, config_name: str, token_key: str) -> None:
        assert resolve_theme(config_name) == token_key

    @pytest.mark.parametrize("token_key", THEME_KEYS)
    def test_token_key_roundtrip(self, token_key: str) -> None:
        assert resolve_theme(token_key) == token_key

    def test_none_follows_current(self) -> None:
        set_theme("dark")
        try:
            assert resolve_theme(None) == "dark"
        finally:
            set_theme("light")

    def test_explicit_unknown_theme_raises(self) -> None:
        with pytest.raises(ValueError, match="unknown theme"):
            resolve_theme("solarized")

    def test_set_theme_falls_back_to_light_for_unknown_config_value(self) -> None:
        """启动期配置脏值不能让 UI 起不来：非空非法值回退 light（控件显式传参仍抛错）。"""
        assert set_theme("不存在的主题") == "light"
        assert current_theme() == "light"


class TestWidgetsFollowCurrentTheme:
    @pytest.mark.parametrize("theme_key", THEME_KEYS)
    def test_constructed_widgets_follow_current_theme(self, qapp, theme_key: str) -> None:
        set_theme(theme_key)
        widgets = [
            BaseButton("x"),
            BaseInput("x"),
            BaseSelect(["a"]),
            BaseTable(1, 1),
            BaseDialog(),
        ]
        for widget in widgets:
            name = type(widget).__name__
            assert widget.theme_name == theme_key, f"{name} 未跟随当前主题 {theme_key}"
            # QSS 必须取当前主题的令牌色（浅色主题下 dark 的 surface 不同）
            assert T.color(theme_key, "surface") in widget.styleSheet(), f"{name} QSS 未取当前主题令牌"
        for widget in widgets:
            widget.deleteLater()

    def test_explicit_theme_argument_overrides_current(self, qapp) -> None:
        set_theme("light")
        dialog = BaseDialog(theme="dark")
        try:
            assert dialog.theme_name == "dark"
            assert T.color("dark", "surface") in dialog.styleSheet()
        finally:
            dialog.deleteLater()

    def test_new_dialog_after_switch_follows(self, qapp) -> None:
        """主题切换后**新弹窗**必须直接跟随（无需调用方传 theme=）。"""
        set_theme("green")
        try:
            dialog = BaseDialog()
            assert dialog.theme_name == "green"
            assert T.color("green", "surface") in dialog.styleSheet()
            dialog.deleteLater()
        finally:
            set_theme("light")

    def test_old_widgets_refreshed_on_switch(self, qapp) -> None:
        """已打开控件的处理：`refresh_open_widgets()` 重套样式（最小可行方案，见 ui.md）。"""
        set_theme("light")
        dialog = BaseDialog()
        table = BaseTable(1, 1)
        button = BaseButton("x")
        try:
            assert dialog.theme_name == "light"

            set_theme("blue")
            refreshed = refresh_open_widgets()

            assert refreshed >= 3
            assert dialog.theme_name == "blue"
            assert table.theme_name == "blue"
            assert button.theme_name == "blue"
            assert T.color("blue", "surface") in dialog.styleSheet()
        finally:
            dialog.deleteLater()
            table.deleteLater()
            button.deleteLater()
            set_theme("light")

    def test_refresh_accepts_explicit_theme(self, qapp) -> None:
        widget = BaseButton("x")
        try:
            refresh_open_widgets("dark")
            assert widget.theme_name == "dark"
        finally:
            widget.deleteLater()
            set_theme("light")


class TestNoNewColorLiterals:
    """G-055：主题状态模块不得写死色值（色值只来自令牌产物）。"""

    def test_theme_state_has_no_color_literals(self) -> None:
        import re
        from pathlib import Path

        path = (
            Path(__file__).resolve().parents[2]
            / "pilotstd"
            / "ui"
            / "theme_state.py"
        )
        source = path.read_text(encoding="utf-8")
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d", source)
        assert not literals, f"theme_state 出现字面色值：{literals}"
