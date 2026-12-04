"""Win 视觉令牌对比度契约（v0.263.0，A1~A3）。

## 为什么单独一个文件

`themes.py` 的 QSS 与控件内联样式已全部改为从生成令牌取色（见
`scripts/gen_win_tokens.py`），但**取到色不等于看得清**：Web 的 `success/danger/info`
是填充色（fill），历史上 Win 直接拿它们当表格文字色，白底对比度从 4.0 掉到 3.76/2.28。
本文件锁死取色口径：

1. **文字类语义色只能用 Web 的 `*Text` 变体**（successText / dangerText / infoText / warnText），
   对 `surface` 必须 ≥ 4.5:1（WCAG AA 正文）；
2. 文字梯度 `textHeading / textBright / text / textDim / primary` 对 `surface` ≥ 4.5:1；
3. 主按钮白字（textOnPrimary）对 `primaryFill / primaryFillHover` ≥ 4.5:1；
4. QSS 键空间里做前景色的键（text / text_bright / text_dim / text_heading / primary）
   按四主题逐键验证 —— 防止映射表把 fill 色错映射成前景。

四主题（light / dark / green / blue）逐项断言；令牌来自生成产物，读法绕开
`pilotstd.ui.__init__`（G-053：根目录测试不得模块级 import `pilotstd.ui`）。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOKENS_PATH = ROOT / "pilotstd" / "ui" / "tokens_generated.py"

#: QSS 键空间里当前作为「前景色」使用的键（themes.py COMMON_QSS 的 color: 位置）
QSS_FOREGROUND_KEYS = ("text", "text_bright", "text_dim", "text_heading", "primary")
#: 语义文字令牌（不得用 success/danger/warning/info 基色当文字）
SEMANTIC_TEXT_KEYS = ("successText", "dangerText", "infoText", "warnText")
#: 文字梯度令牌
TEXT_KEYS = ("textHeading", "textBright", "text", "textDim", "primary")
THEME_IDS = ("light", "dark", "green", "blue")
#: QSS 配色按 Web 主题键分组（light/dark/green/blue；配置中文名由 themes.py 映射）
QSS_THEME_KEYS = ("light", "dark", "green", "blue")


def _load_tokens():
    """按文件路径加载生成产物（不 import pilotstd.ui 包，G-053 约束）。"""
    spec = importlib.util.spec_from_file_location("_win_tokens_contrast", TOKENS_PATH)
    assert spec and spec.loader, f"无法加载 {TOKENS_PATH}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


T = _load_tokens()


def srgb(channel: int) -> float:
    """sRGB 单通道 → 线性亮度（WCAG 2.x 公式）。"""
    c = channel / 255
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(hex_color: str) -> float:
    """十六进制颜色相对亮度（只接受 #rrggbb，令牌里的文字色均为该形态）。"""
    h = hex_color.lstrip("#")
    assert len(h) == 6, f"非 #rrggbb 文字色: {hex_color}"
    r, g, b = (int(h[i : i + 2], 16) for i in (0, 2, 4))
    return 0.2126 * srgb(r) + 0.7152 * srgb(g) + 0.0722 * srgb(b)


def contrast(a: str, b: str) -> float:
    """WCAG 对比度（1~21）。"""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


class TestWebThemeTextTokens:
    """四条主题色板的文字令牌对比度。"""

    @pytest.mark.parametrize("theme", THEME_IDS)
    def test_semantic_text_tokens_contrast_on_surface(self, theme: str) -> None:
        """文字类语义色（*Text）对 surface ≥4.5:1 —— 禁止直接用 fill 基色当文字。"""
        colors = T.THEME_COLORS[theme]
        for key in SEMANTIC_TEXT_KEYS:
            ratio = contrast(colors[key], colors["surface"])
            assert ratio >= 4.5, f"{theme}.{key} 对 surface 仅 {ratio:.2f}:1（要求 ≥4.5）"

    @pytest.mark.parametrize("theme", THEME_IDS)
    def test_text_gradient_contrast_on_surface(self, theme: str) -> None:
        """文字梯度令牌对 surface ≥4.5:1。"""
        colors = T.THEME_COLORS[theme]
        for key in TEXT_KEYS:
            ratio = contrast(colors[key], colors["surface"])
            assert ratio >= 4.5, f"{theme}.{key} 对 surface 仅 {ratio:.2f}:1（要求 ≥4.5）"

    @pytest.mark.parametrize("theme", THEME_IDS)
    def test_primary_button_white_text_contrast(self, theme: str) -> None:
        """主按钮白字对 primaryFill / primaryFillHover ≥4.5:1（与 Web theme-spec 同口径）。"""
        colors = T.THEME_COLORS[theme]
        for fill in ("primaryFill", "primaryFillHover"):
            ratio = contrast(colors["textOnPrimary"], colors[fill])
            assert ratio >= 4.5, f"{theme}.textOnPrimary 对 {fill} 仅 {ratio:.2f}:1"

    def test_semantic_text_differs_from_fill_base(self) -> None:
        """文字变体必须存在；浅色主题不得把 fill 基色当文字（深色主题基色本身即浅色，需达标）。"""
        for theme in THEME_IDS:
            colors = T.THEME_COLORS[theme]
            for text_key, fill_key in (
                ("successText", "success"),
                ("dangerText", "danger"),
                ("infoText", "info"),
                ("warnText", "warning"),
            ):
                assert colors[text_key], f"{theme} 缺 {text_key}"
                if colors[text_key] == colors[fill_key]:
                    # 深色主题允许同值：但此时该色必须本身能当文字（对 surface ≥4.5）
                    ratio = contrast(colors[text_key], colors["surface"])
                    assert ratio >= 4.5, (
                        f"{theme}.{text_key} 与填充基色同值且对 surface 仅 {ratio:.2f}:1"
                    )


class TestGeneratedQssContrast:
    """QSS 键空间（Win 全局样式）的前景色对比度。"""

    def test_qss_schemes_cover_four_themes(self) -> None:
        assert set(T.QSS_COLOR_SCHEMES) == set(QSS_THEME_KEYS)

    @pytest.mark.parametrize("qss_theme", QSS_THEME_KEYS)
    def test_qss_foreground_keys_contrast_on_surface(self, qss_theme: str) -> None:
        """QSS 里做前景色的键必须对 surface ≥4.5:1（防止映射把 fill 色当文字）。"""
        scheme = T.QSS_COLOR_SCHEMES[qss_theme]
        surface = scheme["surface"]
        for key in QSS_FOREGROUND_KEYS:
            ratio = contrast(scheme[key], surface)
            assert ratio >= 4.5, f"{qss_theme}.{key} 对 surface 仅 {ratio:.2f}:1（要求 ≥4.5）"

    def test_qss_values_come_from_web_theme_tokens(self) -> None:
        """QSS 每个色值都必须来自对应 Web 主题令牌（证明是生成而非手写近似）。"""
        for theme in QSS_THEME_KEYS:
            allowed = set(T.THEME_COLORS[theme].values())
            for key, value in T.QSS_COLOR_SCHEMES[theme].items():
                assert value in allowed, f"{theme}.{key}={value} 不在 {theme} 令牌集内"

    def test_qss_fonts_come_from_scale_tokens(self) -> None:
        """QSS 字体栈来自尺度令牌（不再写死 'JetBrains Mono', Consolas …）。"""
        assert T.QSS_FONTS["font_family_mono"] == T.TOKENS["font_family_mono"]
        assert T.QSS_FONTS["font_family_base"] == T.TOKENS["font_family_base"]
        assert "Microsoft YaHei" in T.QSS_FONTS["font_family_mono"]
