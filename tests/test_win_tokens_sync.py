"""跨端令牌一致性守护：Win 端产物必须与 Web 源同步（改了 Web 忘了重新生成 → 红）。

v0.263.0 增补：
- **生成器确定性**：同一源两次渲染逐字节一致，且与入库产物一致（`--check` 的等价断言，
  不写盘，避免测试改仓库文件）；
- **QSS 键空间完整**：`QSS_COLOR_SCHEMES` 四主题 × 20 键、字体栈来自尺度令牌、
  每个色值都来自对应 Web 主题（证明 themes.py 的配色是生成而非手写）。
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "gen_win_tokens.py"
GENERATOR_PATH = SCRIPT

#: QSS 模板的配色键（20 键，与 themes.py 的 COMMON_QSS 占位符对齐）
QSS_COLOR_KEYS = {
    "bg", "surface", "surface_alt", "text", "text_bright", "text_dim", "text_heading",
    "border", "border_light", "primary", "primary_light", "primary_dark", "primary_darker",
    "primary_bg", "primary_text", "disabled_bg", "disabled_text", "gridline", "hover_bg", "log_bg",
}
#: QSS 配色按 Web 主题键分组（light/dark/green/blue），配置中文名由 themes.py 映射
QSS_THEME_KEYS = {"light", "dark", "green", "blue"}


def test_win_tokens_in_sync() -> None:
    """`--check` 模式：产物与 design-tokens.css / themes.ts 逐字节一致。"""
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(ROOT),
    )
    assert result.returncode == 0, (
        "Win 端令牌与 Web 源不一致，请运行 python scripts/gen_win_tokens.py 后提交。\n"
        f"stdout={result.stdout}\nstderr={result.stderr}"
    )


def _load_tokens_module() -> Any:
    """按文件路径加载产物，绕开 `pilotstd.ui.__init__`（G-053：根测试不得 import pilotstd.ui）。"""
    path = ROOT / "pilotstd" / "ui" / "tokens_generated.py"
    spec = importlib.util.spec_from_file_location("_win_tokens_for_test", path)
    assert spec and spec.loader, f"无法加载 {path}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_generator() -> Any:
    """按文件路径加载生成脚本（scripts/ 不是包，避免依赖 cwd）。"""
    spec = importlib.util.spec_from_file_location("_gen_win_tokens_for_test", GENERATOR_PATH)
    assert spec and spec.loader, f"无法加载 {GENERATOR_PATH}"
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_generated_tokens_cover_required_keys() -> None:
    """产物必须包含按钮层级用到的关键键，否则 BaseButton 会在运行时炸。"""
    T = _load_tokens_module()

    assert len(T.TOKENS) >= 50, f"尺度令牌过少：{len(T.TOKENS)}"
    for name in ("btn_height_lg", "btn_height_md", "btn_height_sm", "ds_radius_md", "space_16"):
        assert name in T.TOKENS, f"缺少尺度令牌 {name}"
    # v0.263.0：字体族进尺度令牌（QSS 字体栈单一来源）
    for name in ("font_family_base", "font_family_mono"):
        assert T.TOKENS.get(name), f"缺少字体族令牌 {name}"

    assert set(T.THEME_COLORS) == {"light", "dark", "green", "blue"}
    for theme, colors in T.THEME_COLORS.items():
        for key in ("bg", "surface", "text", "textOnPrimary", "danger", "primaryFill"):
            assert key in colors, f"主题 {theme} 缺少颜色键 {key}"


class TestGeneratorDeterminism:
    """生成器确定性 / 幂等：两次渲染一致，且与入库产物一致。"""

    def test_render_is_deterministic_and_matches_committed_file(self) -> None:
        gen = _load_generator()
        tokens = gen.parse_tokens_css()
        themes, types = gen.parse_themes()
        schemes = gen.build_qss_schemes(themes)
        fonts = gen.build_qss_fonts(tokens)
        dark_names = [key for key, kind in sorted(types.items()) if kind == "dark"]
        first = gen.render(tokens, themes, schemes, fonts, dark_names)
        second = gen.render(tokens, themes, schemes, fonts, dark_names)
        assert first == second, "两次渲染不一致（确定性被破坏：键序/时间戳/随机源）"
        committed = (ROOT / "pilotstd" / "ui" / "tokens_generated.py").read_text(encoding="utf-8")
        assert first == committed, "入库产物与生成器输出不一致：请运行 python scripts/gen_win_tokens.py"


class TestGeneratedQssMapping:
    """QSS 主题映射：键空间完整 + 值来自 Web 主题令牌。"""

    def test_four_themes_with_exact_key_space(self) -> None:
        T = _load_tokens_module()
        assert set(T.QSS_COLOR_SCHEMES) == QSS_THEME_KEYS
        for name, colors in T.QSS_COLOR_SCHEMES.items():
            assert set(colors) == QSS_COLOR_KEYS, f"{name} 键空间不完整：{sorted(QSS_COLOR_KEYS - set(colors))}"
            assert all(value for value in colors.values()), f"{name} 存在空色值"

    def test_qss_values_are_web_theme_tokens(self) -> None:
        T = _load_tokens_module()
        for theme in QSS_THEME_KEYS:
            allowed = set(T.THEME_COLORS[theme].values())
            for key, value in T.QSS_COLOR_SCHEMES[theme].items():
                assert value in allowed, f"{theme}.{key}={value} 不在 {theme} 令牌集内"

    def test_dark_theme_names_match_web_type(self) -> None:
        T = _load_tokens_module()
        assert set(T.QSS_DARK_THEME_NAMES) == {"dark", "blue"}

    def test_qss_fonts_from_scale_tokens(self) -> None:
        T = _load_tokens_module()
        assert T.QSS_FONTS == {
            "font_family_base": T.TOKENS["font_family_base"],
            "font_family_mono": T.TOKENS["font_family_mono"],
        }

    def test_surface_alt_maps_to_surface_raised(self) -> None:
        """QSS `surface_alt` 直接映射 `surfaceRaised`（不新增令牌）：四主题值必须逐键相等。

        这是 ui.md「QSS 键空间」里唯一一个「复用既有令牌」的映射；若哪天 Web 把
        surfaceRaised 改成与 Win 历史 surface_alt 不同，此断言会红，提醒补独立令牌。
        """
        T = _load_tokens_module()
        for theme in QSS_THEME_KEYS:
            assert T.QSS_COLOR_SCHEMES[theme]["surface_alt"] == T.THEME_COLORS[theme]["surfaceRaised"], theme

    def test_legacy_rollback_snapshot_is_valid(self) -> None:
        """回滚快照（保留一版）：4 主题 × 20 键，值均为颜色字面量（按 Web 主题键分组）。"""
        import json

        path = ROOT / "pilotstd" / "ui" / "legacy_qss_colors.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        schemes = data["schemes"]
        assert set(schemes) == QSS_THEME_KEYS
        for name, colors in schemes.items():
            assert set(colors) == QSS_COLOR_KEYS, f"{name} 回滚快照键空间不完整"
