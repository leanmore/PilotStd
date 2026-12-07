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


# ── #5/#8（2026-12-07）：四主题逐键映射 + legacy 回滚受控路径 ──────────


def _load_schemes() -> tuple[Any, dict[str, dict[str, str]], dict[str, dict[str, str]]]:
    """返回 (生成器模块, 主题令牌, 生成 QSS 配色)。"""
    gen = _load_generator()
    themes, _types = gen.parse_themes()
    return gen, themes, gen.build_qss_schemes(themes)


class TestQssPerKeyMapping:
    """四主题 × 20 键逐项等于 Web 令牌（#8「四主题色值与 Web 令牌一致」的显式断言）。"""

    def test_every_qss_key_maps_to_exact_web_token(self) -> None:
        gen, themes, schemes = _load_schemes()
        assert len(gen.QSS_KEY_TO_TOKEN) == 20
        for theme in QSS_THEME_KEYS:
            assert set(schemes[theme]) == QSS_COLOR_KEYS
            for qss_key, token_key in gen.QSS_KEY_TO_TOKEN.items():
                assert schemes[theme][qss_key] == themes[theme][token_key], (
                    f"{theme}.{qss_key} 应等于 Web 令牌 {token_key}={themes[theme][token_key]!r}，"
                    f"实际 {schemes[theme][qss_key]!r}"
                )

    def test_committed_product_matches_fresh_mapping(self) -> None:
        """入库产物与「按 Web 源现算的映射」逐键一致（防手改生成物）。"""
        _gen, _themes, schemes = _load_schemes()
        T = _load_tokens_module()
        assert T.QSS_COLOR_SCHEMES == schemes


class TestLegacyRollbackControlled:
    """legacy QSS 回滚快照：可回滚，但纳入生成器校验、不得成为第二真相（ledger F.5）。"""

    def test_snapshot_passes_generator_validation(self) -> None:
        gen, _themes, schemes = _load_schemes()
        errors = gen.validate_legacy_snapshot(gen.LEGACY_SNAPSHOT, schemes)
        assert errors == [], f"回滚快照校验失败: {errors}"

    def test_snapshot_keeps_known_old_drift_values(self) -> None:
        """快照必须是 v0.262.0 旧手写值（与生成值不同），否则回滚无意义。"""
        import json

        gen, _themes, schemes = _load_schemes()
        legacy = json.loads(gen.LEGACY_SNAPSHOT.read_text(encoding="utf-8"))["schemes"]
        # 经典白 primary：旧手写 #6366f1 vs 生成值 = Web primary（#5c5ef2）
        assert legacy["light"]["primary"] == "#6366f1"
        assert schemes["light"]["primary"] != legacy["light"]["primary"]
        # 护眼绿禁用底：旧手写 #bbf7d0 vs 生成 disabledBg（#dcfce7）
        assert legacy["green"]["disabled_bg"] == "#bbf7d0"
        assert schemes["green"]["disabled_bg"] != legacy["green"]["disabled_bg"]

    def test_snapshot_version_and_switch_are_declared(self) -> None:
        import json

        gen, _themes, schemes = _load_schemes()
        data = json.loads(gen.LEGACY_SNAPSHOT.read_text(encoding="utf-8"))
        assert data["_meta"]["version"] == gen.LEGACY_SNAPSHOT_VERSION
        assert gen.LEGACY_SWITCH_ENV in data["_meta"]["switch"]
        assert schemes != data["schemes"], "快照与生成配色相同：回滚失去意义"

    def test_tampered_snapshot_is_rejected(self, tmp_path: Path) -> None:
        """篡改任一色值 → 指纹校验失败（改快照必须显式改脚本指纹=受控变更）。"""
        import json

        gen, _themes, schemes = _load_schemes()
        data = json.loads(gen.LEGACY_SNAPSHOT.read_text(encoding="utf-8"))
        data["schemes"]["light"]["bg"] = "#123456"
        tampered = tmp_path / "legacy_qss_colors.json"
        tampered.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        errors = gen.validate_legacy_snapshot(tampered, schemes)
        assert any("指纹不匹配" in error for error in errors), errors

    def test_missing_key_and_bad_version_are_rejected(self, tmp_path: Path) -> None:
        """缺键/版本非法/色值非法 → 逐条报错（判别力，不只查指纹）。"""
        import json

        gen, _themes, schemes = _load_schemes()
        data = json.loads(gen.LEGACY_SNAPSHOT.read_text(encoding="utf-8"))
        del data["schemes"]["dark"]["primary"]
        data["_meta"]["version"] = "0.999.0"
        data["schemes"]["green"]["text"] = "not-a-color"
        broken = tmp_path / "broken_legacy.json"
        broken.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

        errors = gen.validate_legacy_snapshot(broken, schemes)
        joined = "\n".join(errors)
        assert "缺键" in joined, joined
        assert "快照版本应为" in joined, joined
        assert "色值非法" in joined, joined

    def test_snapshot_equal_to_generated_is_rejected(self, tmp_path: Path) -> None:
        """快照若被“同步”为生成配色 → 判红（回滚路径不得成为第二真相）。"""
        import hashlib
        import json

        gen, _themes, schemes = _load_schemes()
        payload = json.dumps(schemes, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        generated_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        gen.LEGACY_SNAPSHOT_SCHEMES_SHA256 = generated_hash  # 模拟“有人把指纹也同步了”
        try:
            data = json.loads(gen.LEGACY_SNAPSHOT.read_text(encoding="utf-8"))
            data["schemes"] = schemes
            copy = tmp_path / "synced_legacy.json"
            copy.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            errors = gen.validate_legacy_snapshot(copy, schemes)
        finally:
            gen.LEGACY_SNAPSHOT_SCHEMES_SHA256 = (
                "2e0ee349f71c8bdcb3db1a0d263c3e2c7a6fe7751855fe5bfcff10e520b080ec"
            )
        assert any("完全相同" in error for error in errors), errors
