# tests/gui/test_themes.py
# 测试 themes 模块 — 配色方案、QSS 生成、主题切换、默认主题、生成链与回滚
# v0.263.0：COLOR_SCHEMES 不再手写，而是由 scripts/gen_win_tokens.py 从 Web 主题令牌生成
# （tokens_generated.QSS_COLOR_SCHEMES）；本文件同时守住「生成链」「QSS 键完整」「回滚开关」。

import re
from unittest.mock import MagicMock, patch

from pilotstd.ui import themes as themes_module
from pilotstd.ui import tokens_generated as T
from pilotstd.ui.themes import (
    COLOR_SCHEMES,
    COMMON_QSS,
    DARK_THEMES,
    apply_theme,
    generate_qss,
)


class TestColorSchemes:
    """配色方案字典测试。"""

    REQUIRED_KEYS = [
        "bg",
        "surface",
        "surface_alt",
        "text",
        "text_bright",
        "text_dim",
        "text_heading",
        "border",
        "border_light",
        "primary",
        "primary_light",
        "primary_dark",
        "primary_darker",
        "primary_bg",
        "primary_text",
        "disabled_bg",
        "disabled_text",
        "gridline",
        "hover_bg",
        "log_bg",
    ]

    def test_all_four_themes_exist(self) -> None:
        """四套主题全部存在。"""
        assert "经典白" in COLOR_SCHEMES
        assert "暗夜黑" in COLOR_SCHEMES
        assert "护眼绿" in COLOR_SCHEMES
        assert "科技蓝" in COLOR_SCHEMES

    def test_each_theme_has_all_required_keys(self) -> None:
        """每个主题包含所有必需的配色键。"""
        for name, colors in COLOR_SCHEMES.items():
            missing = [k for k in self.REQUIRED_KEYS if k not in colors]
            assert not missing, f"主题 {name} 缺少键: {missing}"

    def test_each_theme_has_exactly_20_qss_keys(self) -> None:
        """QSS 键空间固定 20 键（多/少都会让模板占位符或生成映射漏项）。"""
        assert len(self.REQUIRED_KEYS) == 20
        for name, colors in COLOR_SCHEMES.items():
            assert set(colors) == set(self.REQUIRED_KEYS), f"{name} 键空间不一致"

    def test_color_schemes_come_from_generated_tokens(self) -> None:
        """COLOR_SCHEMES 必须由生成产物 + CONFIG_TO_THEME_KEY 组装（不再是手写第二色源）。"""
        from pilotstd.ui.theme_state import CONFIG_TO_THEME_KEY

        expected = {
            config_name: T.QSS_COLOR_SCHEMES[web_key]
            for config_name, web_key in CONFIG_TO_THEME_KEY.items()
        }
        assert COLOR_SCHEMES == expected
        for name, colors in COLOR_SCHEMES.items():
            for value in colors.values():
                assert value, f"{name} 存在空色值"

    def test_dark_themes_come_from_web_type(self) -> None:
        """暗色集合由 themes.ts 的 type 字段生成，再映射回配置中文名（不再手写中文名集合）。"""
        from pilotstd.ui.theme_state import THEME_KEY_TO_CONFIG

        assert DARK_THEMES == {THEME_KEY_TO_CONFIG[key] for key in T.QSS_DARK_THEME_NAMES}

    def test_dark_themes_set_correct(self) -> None:
        """暗色主题集合包含暗夜黑和科技蓝。"""
        assert "暗夜黑" in DARK_THEMES
        assert "科技蓝" in DARK_THEMES
        assert "经典白" not in DARK_THEMES
        assert "护眼绿" not in DARK_THEMES


class TestGenerateQss:
    """QSS 生成测试。"""

    def test_generate_qss_valid_theme_returns_non_empty(self) -> None:
        """有效主题名生成非空 QSS。"""
        qss = generate_qss("经典白")
        assert len(qss) > 0
        assert "QMainWindow" in qss

    def test_generate_qss_all_themes_succeed(self) -> None:
        """四套主题均能生成有效 QSS 且包含基本选择器。"""
        for name in COLOR_SCHEMES:
            qss = generate_qss(name)
            assert len(qss) > 0, f"主题 {name} 生成的 QSS 为空"
            assert "QPushButton" in qss
            assert "QLineEdit" in qss

    def test_generate_qss_invalid_theme_returns_empty(self) -> None:
        """无效主题名返回空字符串。"""
        qss = generate_qss("不存在的主题")
        assert qss == ""

    def test_generate_qss_substitutes_colors(self) -> None:
        """生成的 QSS 中不含模板占位符（如 {bg}）。"""
        qss = generate_qss("暗夜黑")
        assert "{bg}" not in qss
        assert "{surface}" not in qss

    def test_common_qss_template_has_all_placeholders(self) -> None:
        """COMMON_QSS 模板中的占位符与 COLOR_SCHEMES 键 + QSS_FONTS + QSS_DIMS 匹配。"""
        placeholders = set(re.findall(r"\{(\w+)\}", COMMON_QSS))
        sample = COLOR_SCHEMES["经典白"]
        for ph in placeholders:
            assert ph in sample or ph in T.QSS_FONTS or ph in themes_module.QSS_DIMS, f"占位符 {ph} 找不到取值"

    def test_common_qss_has_no_color_literals(self) -> None:
        """全局 QSS 模板本身不得写死色值（配色只能来自生成令牌）。"""
        assert re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d", COMMON_QSS) == []

    def test_generate_qss_uses_generated_fonts(self) -> None:
        """QSS 字体栈来自生成令牌（font_family_mono/base），不再写死字体族。"""
        qss = generate_qss("经典白")
        assert T.QSS_FONTS["font_family_mono"] in qss
        assert T.QSS_FONTS["font_family_base"] in qss
        assert "'JetBrains Mono', Consolas" not in qss  # 旧手写栈不该原样残留


class TestLegacyRollback:
    """回滚开关（保留一版）：PILOTSTD_LEGACY_QSS=1 使用 v0.262.0 手写快照。"""

    def test_legacy_switch_uses_snapshot_colors(self, monkeypatch) -> None:
        monkeypatch.setenv(themes_module.LEGACY_QSS_ENV, "1")
        legacy = themes_module.active_color_schemes()
        assert legacy is not COLOR_SCHEMES
        # 经典白 primary_light：旧手写 #818cf8 vs 生成 primaryHover #4f46e5（用户可感知差异项）
        assert legacy["经典白"]["primary_light"] == "#818cf8"
        assert generate_qss("经典白").count("#818cf8") >= 1
        assert COLOR_SCHEMES["经典白"]["primary_light"] == T.color("light", "primaryHover")

    def test_legacy_switch_off_by_default(self, monkeypatch) -> None:
        monkeypatch.delenv(themes_module.LEGACY_QSS_ENV, raising=False)
        assert themes_module.active_color_schemes() is COLOR_SCHEMES
        assert "#818cf8" not in generate_qss("经典白")

    def test_legacy_snapshot_has_all_four_themes(self) -> None:
        legacy = themes_module._load_legacy_schemes()
        assert set(legacy) == set(COLOR_SCHEMES)
        for name, colors in legacy.items():
            assert set(colors) == set(COLOR_SCHEMES[name]), f"{name} 快照键空间不一致"


class TestGeneratedChain:
    """生成链守护：themes.py 不得再手写色值/字体族（G-058 门禁的同批单测）。"""

    def test_themes_module_has_no_color_literals(self) -> None:
        from pathlib import Path

        source = Path(themes_module.__file__).read_text(encoding="utf-8")
        literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d", source)
        assert not literals, f"themes.py 出现字面色值：{literals}"

    def test_four_themes_render_distinct_qss(self) -> None:
        qss_list = [generate_qss(name) for name in COLOR_SCHEMES]
        assert len(set(qss_list)) == 4, "四主题生成的 QSS 不应完全相同"
        assert all(qss_list), "存在空 QSS"


class TestThemeTokens:
    """`theme_tokens`（控件内联样式取色入口）：按当前主题解析语义令牌，Qt-free 辅助函数。"""

    def test_token_color_follows_current_theme(self) -> None:
        from pilotstd.ui.theme_state import set_theme
        from pilotstd.ui.theme_tokens import token_color

        set_theme("dark")
        try:
            assert token_color("dangerText") == T.color("dark", "dangerText")
            set_theme("light")
            assert token_color("dangerText") == T.color("light", "dangerText")
        finally:
            set_theme("light")

    def test_explicit_theme_argument(self) -> None:
        from pilotstd.ui.theme_tokens import token_color

        assert token_color("warnText", "green") == T.color("green", "warnText")

    def test_qss_foreground_and_badge_use_tokens(self) -> None:
        from pilotstd.ui.theme_tokens import qss_badge, qss_color, qss_foreground, token_color

        assert qss_color("textDim", "light") == f"color: {T.color('light', 'textDim')};"
        assert qss_foreground("successText", "font-size: 9pt;", "light") == (
            f"color: {T.color('light', 'successText')}; font-size: 9pt;"
        )
        badge = qss_badge("warnText", "warningBg", "warning", "light")
        assert T.color("light", "warnText") in badge
        assert T.color("light", "warningBg") in badge
        assert T.color("light", "warning") in badge
        assert token_color("surface", "light") == T.color("light", "surface")


class TestApplyTheme:
    """apply_theme 函数测试（mock Qt app）。"""

    def test_apply_theme_sets_stylesheet_for_valid_theme(self) -> None:
        """有效主题名设置非空样式表。"""
        app = MagicMock()
        apply_theme(app, "经典白")
        app.setStyle.assert_called_once()
        app.setStyleSheet.assert_called_once()
        qss = app.setStyleSheet.call_args[0][0]
        assert len(qss) > 0

    def test_apply_theme_with_invalid_theme_name(self) -> None:
        """无效主题名清空样式表。"""
        app = MagicMock()
        apply_theme(app, "未知主题")
        app.setStyleSheet.assert_called_once_with("")

    def test_apply_dark_theme_calls_titlebar(self) -> None:
        """暗色主题自动设置标题栏为深色模式。"""
        app = MagicMock()
        mock_widget = MagicMock()
        mock_widget.isWindow.return_value = True
        mock_widget.winId.return_value = 12345
        app.topLevelWidgets.return_value = [mock_widget]

        with patch("pilotstd.ui.themes._set_titlebar_dark_mode") as mock_set:
            apply_theme(app, "暗夜黑")
            mock_set.assert_called_once()

    def test_apply_light_theme_calls_light_titlebar(self) -> None:
        """浅色主题设置标题栏为浅色模式。"""
        app = MagicMock()
        mock_widget = MagicMock()
        mock_widget.isWindow.return_value = True
        mock_widget.winId.return_value = 12345
        app.topLevelWidgets.return_value = [mock_widget]

        with patch("pilotstd.ui.themes._set_titlebar_dark_mode") as mock_set:
            apply_theme(app, "经典白")
            mock_set.assert_called_once_with(12345, False)


# ════════════════════════════════════════════════════════════
# #8（2026-12-07）：QSS 布局尺寸走生成令牌（视觉零变化的机械收敛）
# ════════════════════════════════════════════════════════════


class TestQssLayoutDims:
    """COMMON_QSS 的 padding/radius/spacing 取自生成 TOKENS，而非手写字面量。"""

    #: 无等价 Web 令牌、明确保留在结构模板里的 px 值（0 清除边距 / 0.5 字距 / 5 进度条圆角）
    ALLOWED_LITERAL_PX = {"0px", "0.5px", "5px"}

    def test_layout_px_literals_are_allowlisted(self) -> None:
        """模板里只允许 0/0.5/5px 字面量；其余 px 必须走 QSS_DIMS 令牌占位符。"""
        literals = set(re.findall(r"\d+(?:\.\d+)?px", COMMON_QSS))
        assert literals <= self.ALLOWED_LITERAL_PX, f"未令牌化的布局 px: {sorted(literals - self.ALLOWED_LITERAL_PX)}"

    def test_qss_dims_come_from_generated_tokens(self) -> None:
        """QSS_DIMS 的每个值都逐字等于生成产物 TOKENS（单一来源，不手写）。"""
        assert themes_module.QSS_DIMS, "QSS_DIMS 不应为空"
        for name, value in themes_module.QSS_DIMS.items():
            assert value == T.TOKENS[name], f"QSS_DIMS[{name}]={value!r} 与 TOKENS[{name}]={T.TOKENS[name]!r} 不一致"

    def test_generated_qss_contains_token_layout_values(self) -> None:
        """实际渲染的 QSS 使用令牌值（padding/圆角），且不残留模板占位符。"""
        qss = generate_qss("经典白")
        assert "padding: {space_8}" not in qss
        assert f"padding: {T.TOKENS['space_8']} {T.TOKENS['space_18']}" in qss  # QPushButton
        assert f"border-radius: {T.TOKENS['ds_radius_md']}" in qss

    def test_qss_dims_are_numeric_px_tokens(self) -> None:
        """尺寸令牌必须是 `Npx` 形态（防止有人把颜色/字体令牌混进来）。"""
        for name, value in themes_module.QSS_DIMS.items():
            assert value.endswith("px"), (name, value)
            float(value[:-2])  # 非数值直接抛 ValueError
