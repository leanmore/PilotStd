#!/usr/bin/env python3
"""跨端设计令牌生成器：Web 真相源 → Win（PyQt）可用令牌模块。

输入（只读）：
  web/src/styles/design-tokens.css   尺度/圆角/字重/行高/尺寸/字体族
  web/src/config/themes.ts           四主题颜色（light/dark/green/blue）
输出（只写）：
  pilotstd/ui/tokens_generated.py

约束：
  * 只读源文件，绝不回写；产物为纯数据，不 import Qt；
  * 确定性：两次生成逐字节一致（键排序固定）；
  * 源缺失/解析为空 → exit 1，绝不生成空文件。

QSS 主题映射（v0.263.0）：`pilotstd/ui/themes.py` 的全局 QSS 过去手写 4 主题 × 20 键色值，
与 Web 令牌双源漂移。本脚本按 `QSS_KEY_TO_TOKEN` 显式映射把 Web 主题色组装成
`QSS_COLOR_SCHEMES`（键名 = QSS 模板占位符，主题名 = 配置中文名），themes.py 只消费生成物。
映射表与依据见 docs/architecture/modules/ui.md「主题/QSS 生成链与 QSS 键空间」。

用法：
  python scripts/gen_win_tokens.py            # 生成并写盘
  python scripts/gen_win_tokens.py --check    # 只校验（CI 用）：不一致 exit 1
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOKENS_CSS = ROOT / "web" / "src" / "styles" / "design-tokens.css"
THEMES_TS = ROOT / "web" / "src" / "config" / "themes.ts"
OUT_PY = ROOT / "pilotstd" / "ui" / "tokens_generated.py"

# ── 解析用正则 ─────────────────────────────────────────────
# CSS 变量行：`--name: value;`
# 主题块起始：两空格缩进的 `name: {`
# 颜色行：六空格缩进的 `key: 'value',`
# CSS 变量名 → Python 常量名（连字符转下划线，去掉前导 --）
_CSS_VAR = re.compile(r"^\s*(--[a-z0-9-]+)\s*:\s*([^;]+);\s*$")
# themes.ts 里 `colors: { ... }` 内的 `key: 'value',`
_THEME_START = re.compile(r"^\s{2}(\w+):\s*\{\s*$")
_COLOR_KEY = re.compile(r"^\s{6}([a-zA-Z][a-zA-Z0-9]*):\s*'([^']*)',")
# 主题分类（`type: 'light' | 'dark'`，位于 colors 块之前；用于生成 DARK_THEMES）
_THEME_TYPE = re.compile(r"^\s{4}type:\s*'([^']+)',")

# ── Win 全局 QSS 键空间 → 跨端令牌（显式映射，禁止静默近似） ─────────────
# 键 = `pilotstd/ui/themes.py` 的 COMMON_QSS 占位符；值 = themes.ts colors 的 camelCase 键。
# 语义与取舍（为何 primary_light→primaryHover 等）见 docs/architecture/modules/ui.md。
QSS_KEY_TO_TOKEN: dict[str, str] = {
    "bg": "bg",
    "surface": "surface",
    # QSS `surface_alt`（表头:hover / 次级面）不新增 Web 令牌：四主题下其历史值与
    # themes.ts `surfaceRaised` 逐键相等 ⇒ 直接映射（依据见 ui.md「QSS 键空间」表，
    # 由 tests/test_win_tokens_sync.py 断言四主题相等）。
    "surface_alt": "surfaceRaised",
    "text": "text",
    "text_bright": "textBright",
    "text_dim": "textDim",
    "text_heading": "textHeading",
    "border": "border",
    "border_light": "borderLight",
    # 主色梯度：QSS 按钮用「0→1 渐变更亮」的三个停点，Web 令牌按语义拆成
    # primary(强调文字) / primaryHover(更亮) / primaryFill(主按钮底) / primaryFillHover(更深)。
    "primary": "primary",
    "primary_light": "primaryHover",
    "primary_dark": "primaryFill",
    "primary_darker": "primaryFillHover",
    "primary_bg": "primaryBg",
    "primary_text": "textOnPrimary",
    "disabled_bg": "disabledBg",
    "disabled_text": "disabledText",
    # 以下三键在 Web themes.ts 中为 v0.263.0 新增（原 Web 无同名令牌，曾是第二色源）
    "gridline": "gridline",
    "hover_bg": "hoverBg",
    "log_bg": "logBg",
}

# QSS 模板占位符 → TOKENS 的 CSS 变量名（字体族随尺度令牌同源，不属颜色主题）
QSS_FONT_TOKENS: dict[str, str] = {
    "font_family_base": "--font-family-base",
    "font_family_mono": "--font-family-mono",
}

#: QSS 键空间的固定基数（每主题必须恰好这么多键；themes.py 模板占位符同集）
QSS_KEY_COUNT = 20

# ── legacy 回滚快照（#5 / ledger F.5：受控路径，不得成为第二真相） ──────────
#: v0.262.0 手写 QSS 配色快照（仅 `PILOTSTD_LEGACY_QSS=1` 视觉回滚时生效）
LEGACY_SNAPSHOT = ROOT / "pilotstd" / "ui" / "legacy_qss_colors.json"
#: 快照允许的版本（必须与 `_meta.version` 一致；改快照版本需显式改此常量）
LEGACY_SNAPSHOT_VERSION = "0.262.0"
#: 回滚开关名（`_meta.switch` 必须提到它，避免快照被误当作正常运行路径）
LEGACY_SWITCH_ENV = "PILOTSTD_LEGACY_QSS"
#: 快照 `schemes` 的规范化 JSON sha256：改快照必须显式改本指纹（受控变更）
LEGACY_SNAPSHOT_SCHEMES_SHA256 = "2e0ee349f71c8bdcb3db1a0d263c3e2c7a6fe7751855fe5bfcff10e520b080ec"
#: 合法色值形态（hex 3/6/8 位或 rgb(a)/hsl(a) 函数）
LEGACY_COLOR_RE = re.compile(r"^(#[0-9a-fA-F]{3,8}|rgba?\([^)]*\)|hsla?\([^)]*\))$")


def _fail(msg: str) -> None:
    print(f"[FAIL] {msg}", file=sys.stderr)
    raise SystemExit(1)


def parse_tokens_css() -> dict[str, str]:
    """解析 `:root` 内的尺度令牌（跳过引用型 `var(...)` 与颜色）。"""
    if not TOKENS_CSS.exists():
        _fail(f"令牌源不存在: {TOKENS_CSS}")
    text = TOKENS_CSS.read_text(encoding="utf-8")
    start = text.find(":root")
    if start < 0:
        _fail("design-tokens.css 未找到 :root 块")
    end = text.find("}", start)
    block = text[start:end]

    tokens: dict[str, str] = {}
    for line in block.splitlines():
        m = _CSS_VAR.match(line)
        if not m:
            continue
        name, value = m.group(1), m.group(2).strip()
        # 只收尺度类（像素数值或纯数字倍数），颜色与变量引用留给主题侧
        if value.startswith("#") or value.startswith("var(") or value.startswith("rgb"):
            continue
        tokens[name] = value
    if not tokens:
        _fail("design-tokens.css 未解析出任何尺度令牌")
    return dict(sorted(tokens.items()))


def parse_themes() -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """解析 themes.ts 的四个主题 colors 块与主题分类（light/dark）。"""
    if not THEMES_TS.exists():
        _fail(f"主题源不存在: {THEMES_TS}")
    lines = THEMES_TS.read_text(encoding="utf-8").splitlines()

    themes: dict[str, dict[str, str]] = {}
    types: dict[str, str] = {}
    current: str | None = None
    in_colors = False
    for line in lines:
        m = _THEME_START.match(line)
        if m and m.group(1) in {"light", "dark", "green", "blue"}:
            current = m.group(1)
            continue
        if current:
            tm = _THEME_TYPE.match(line)
            if tm:
                types[current] = tm.group(1)
        if current and line.strip() == "colors: {":
            in_colors = True
            themes.setdefault(current, {})
            continue
        if in_colors:
            if line.strip() == "},":
                in_colors = False
                current = None
                continue
            cm = _COLOR_KEY.match(line)
            if cm:
                themes[current][cm.group(1)] = cm.group(2)
    if len(themes) != 4:
        _fail(f"期望解析出 4 个主题，实际 {len(themes)}: {sorted(themes)}")
    if set(types) != set(themes):
        _fail(f"主题类型解析不完整：themes={sorted(themes)} types={sorted(types)}")
    for name, colors in themes.items():
        if len(colors) < 10:
            _fail(f"主题 {name} 颜色过少（{len(colors)}），疑似解析失败")
    return (
        {k: dict(sorted(v.items())) for k, v in sorted(themes.items())},
        {k: types[k] for k in sorted(types)},
    )


def build_qss_schemes(themes: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """把 Web 主题令牌按 `QSS_KEY_TO_TOKEN` 组装为 Win QSS 配色（主题键 = Web 主题键）。

    产物用 **Web 主题键（light/dark/green/blue）** 分组、保持语言中立；配置页中文主题名
    由 `themes.py` 用 `theme_state.CONFIG_TO_THEME_KEY` 映射（生成物不写死中文，避免 i18n 门禁误报）。
    任何映射键在四主题缺失 → 直接失败：宁可构建红，不允许退化成空串/近似值。
    """
    if len(QSS_KEY_TO_TOKEN) != QSS_KEY_COUNT:
        _fail(f"QSS 键映射应为 {QSS_KEY_COUNT} 键，实际 {len(QSS_KEY_TO_TOKEN)}")
    schemes: dict[str, dict[str, str]] = {}
    for web_key in sorted(themes):
        colors = themes[web_key]
        resolved: dict[str, str] = {}
        for qss_key, token_key in sorted(QSS_KEY_TO_TOKEN.items()):
            value = colors.get(token_key)
            if not value:
                _fail(f"主题 {web_key} 缺少 QSS 键 {qss_key} 所需令牌 {token_key}")
            resolved[qss_key] = value
        schemes[web_key] = resolved
    return schemes


def build_qss_fonts(tokens: dict[str, str]) -> dict[str, str]:
    """从尺度令牌取 QSS 字体栈（字体族与颜色同属生成物，themes.py 不写 family 字面量）。"""
    fonts: dict[str, str] = {}
    for placeholder, css_name in sorted(QSS_FONT_TOKENS.items()):
        value = tokens.get(css_name)
        if not value:
            _fail(f"QSS 字体占位符 {placeholder} 缺少尺度令牌 {css_name}")
        fonts[placeholder] = value
    return fonts


# ── legacy 回滚快照校验（受控路径） ─────────────────────────────────────


def _canonical_schemes_hash(schemes: dict[str, dict[str, str]]) -> str:
    """`schemes` 的规范化 JSON sha256（键排序 + 紧凑分隔符；跨平台/跨次确定）。"""
    payload = json.dumps(schemes, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_legacy_snapshot(
    path: Path, generated_schemes: dict[str, dict[str, str]]
) -> list[str]:
    """校验 legacy QSS 回滚快照；返回错误列表（空 = 通过）。

    判据（ledger F.5「legacy QSS 回滚路径也要纳入生成器校验」）：
    1. 文件存在且 JSON 可解析，`_meta` / `schemes` 结构正确；
    2. `_meta.version` == 固定快照版本；`_meta.switch` 提到回滚环境变量（只能受控启用）；
    3. `schemes` 恰好 4 个 Web 主题 × QSS 20 键（与生成配色同键空间，缺键会让回滚半生效）；
    4. 每个色值形态合法（hex / rgb(a) / hsl(a)）；
    5. `schemes` 规范化 sha256 == 脚本内固定指纹（改快照必须显式改指纹 = 受控变更）；
    6. **快照不得等于生成配色**（否则回滚无意义，说明有人在“同步”第二真相）。
    """
    errors: list[str] = []
    if not path.is_file():
        return [f"回滚快照不存在: {path}"]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"回滚快照无法解析: {exc}"]
    if not isinstance(data, dict):
        return ["回滚快照根节点必须是对象"]

    meta = data.get("_meta")
    if not isinstance(meta, dict):
        errors.append("回滚快照缺少 _meta 对象")
    else:
        if meta.get("version") != LEGACY_SNAPSHOT_VERSION:
            errors.append(
                f"快照版本应为 {LEGACY_SNAPSHOT_VERSION}，实际 {meta.get('version')!r}"
            )
        switch = str(meta.get("switch", ""))
        if LEGACY_SWITCH_ENV not in switch:
            errors.append(f"_meta.switch 必须说明回滚开关 {LEGACY_SWITCH_ENV}")

    schemes = data.get("schemes")
    if not isinstance(schemes, dict):
        return errors + ["回滚快照缺少 schemes 对象"]
    expected_themes = set(generated_schemes)
    if set(schemes) != expected_themes:
        errors.append(f"快照主题集应为 {sorted(expected_themes)}，实际 {sorted(schemes)}")
    expected_keys = set(QSS_KEY_TO_TOKEN)
    for theme, colors in schemes.items():
        if not isinstance(colors, dict):
            errors.append(f"快照 {theme} 值必须是对象")
            continue
        missing = expected_keys - set(colors)
        extra = set(colors) - expected_keys
        if missing:
            errors.append(f"快照 {theme} 缺键: {sorted(missing)}")
        if extra:
            errors.append(f"快照 {theme} 多出未知键: {sorted(extra)}")
        for key, value in colors.items():
            if not isinstance(value, str) or not LEGACY_COLOR_RE.match(value):
                errors.append(f"快照 {theme}.{key} 色值非法: {value!r}")

    if not errors:
        actual_hash = _canonical_schemes_hash(schemes)
        if actual_hash != LEGACY_SNAPSHOT_SCHEMES_SHA256:
            errors.append(
                "回滚快照指纹不匹配（改快照必须显式更新 gen_win_tokens.LEGACY_SNAPSHOT_SCHEMES_SHA256）: "
                f"actual={actual_hash}"
            )
        if schemes == generated_schemes:
            errors.append("回滚快照与生成配色完全相同：回滚失去意义，快照不得成为第二真相")
    return errors



def render(
    tokens: dict[str, str],
    themes: dict[str, dict[str, str]],
    qss_schemes: dict[str, dict[str, str]],
    qss_fonts: dict[str, str],
    dark_names: list[str],
) -> str:
    """生成 Python 模块文本（确定性输出）。"""
    out: list[str] = [
        '"""跨端设计令牌（自动生成，勿手改）。',
        "",
        "来源：Web 端尺度令牌样式表 + 主题配置（由生成脚本读取，勿手改本文件）",
        "生成：python scripts/gen_win_tokens.py",
        "校验：python scripts/gen_win_tokens.py --check（CI 与 check_all.sh 同批）",
        '"""',
        "",
        "from __future__ import annotations",
        "",
        "# ── 尺度令牌 ────────────────────────────────────────────",
        "# 来源：Web 端尺度令牌样式表的根选择器块",
        "# 键名规则：变量名去掉前导双横线后，连字符转下划线",
        "# 用途：Win 端 BaseButton 等控件的尺寸/圆角/字号/字体栈，禁止手写数值",
        "TOKENS: dict[str, str] = {",
    ]
    for name, value in tokens.items():
        py_name = name.lstrip("-").replace("-", "_")
        out.append(f'    "{py_name}": "{value}",')
    out.append("}")
    out.append("")
    out.append("# ── 主题颜色 ────────────────────────────────────────────")
    out.append("# 来源：web/src/config/themes.ts 的 THEMES 对象（四主题）")
    out.append("# 键名与 ThemeConfig.colors 完全一致，便于两端按同名键取值")
    out.append("THEME_COLORS: dict[str, dict[str, str]] = {")
    for theme, colors in themes.items():
        out.append(f'    "{theme}": {{')
        for key, value in colors.items():
            out.append(f'        "{key}": "{value}",')
        out.append("    },")
    out.append("}")
    out.append("")
    out.append("")
    out.append("# ── QSS 配色（Win 全局样式表键空间） ─────────────────────")
    out.append("# 由 Web 主题令牌按 scripts/gen_win_tokens.py 的 QSS_KEY_TO_TOKEN 显式映射组装；")
    out.append("# 键名 = pilotstd/ui/themes.py 的 COMMON_QSS 占位符（20 键/主题）；分组键 = Web 主题键，")
    out.append("# 配置页中文主题名由 themes.py 用 theme_state.CONFIG_TO_THEME_KEY 映射（生成物语言中立）。")
    out.append("# pilotstd/ui/themes.py 只消费本块，禁止再手写色值（G-058 门禁守护）。")
    out.append("QSS_COLOR_SCHEMES: dict[str, dict[str, str]] = {")
    for name, colors in qss_schemes.items():
        out.append(f'    "{name}": {{')
        for key, value in colors.items():
            out.append(f'        "{key}": "{value}",')
        out.append("    },")
    out.append("}")
    out.append("")
    out.append("# 暗色主题键（来源：themes.ts 的 type 字段，驱动标题栏深色模式）")
    out.append("QSS_DARK_THEME_NAMES: tuple[str, ...] = (")
    for name in dark_names:
        out.append(f'    "{name}",')
    out.append(")")
    out.append("")
    out.append("# QSS 字体栈（来源：design-tokens.css 的 --font-family-base / --font-family-mono）")
    out.append("QSS_FONTS: dict[str, str] = {")
    for key, value in qss_fonts.items():
        out.append(f'    "{key}": "{value}",')
    out.append("}")
    out.append("")
    out.append("")
    out.append("def token(name: str, default: str = \"\") -> str:")
    out.append('    """取尺度令牌；名字可用 CSS 形式（--space-8）或 Python 形式（space_8）。"""')
    out.append('    key = name.lstrip("-").replace("-", "_")')
    out.append("    return TOKENS.get(key, default)")
    out.append("")
    out.append("")
    out.append("def color(theme: str, key: str, default: str = \"\") -> str:")
    out.append('    """取指定主题的颜色；主题不存在时回退 light。"""')
    out.append('    return THEME_COLORS.get(theme, THEME_COLORS.get("light", {})).get(key, default)')
    out.append("")
    return "\n".join(out)


def main() -> int:
    """入口：解析两端源文件并生成/校验产物。

    返回 0 表示成功；源缺失或产物不一致时以非零退出，绝不静默通过。
    """
    ap = argparse.ArgumentParser(description="生成 Win 端设计令牌")
    ap.add_argument("--check", action="store_true", help="只校验产物是否与源一致")
    args = ap.parse_args()

    tokens = parse_tokens_css()
    themes, types = parse_themes()
    qss_schemes = build_qss_schemes(themes)
    qss_fonts = build_qss_fonts(tokens)
    dark_names = [key for key, kind in sorted(types.items()) if kind == "dark"]
    if not dark_names:
        _fail("未解析出任何暗色主题：themes.ts 的 type 字段异常")

    # #5 / ledger F.5：legacy 回滚快照纳入生成器校验（可回滚，但不得成为第二真相）
    legacy_errors = validate_legacy_snapshot(LEGACY_SNAPSHOT, qss_schemes)
    if legacy_errors:
        _fail("legacy QSS 回滚快照校验失败:\n  - " + "\n  - ".join(legacy_errors))

    content = render(tokens, themes, qss_schemes, qss_fonts, dark_names)

    if args.check:
        if not OUT_PY.exists():
            _fail(f"产物不存在: {OUT_PY}（先跑 python scripts/gen_win_tokens.py）")
        if OUT_PY.read_text(encoding="utf-8") != content:
            _fail("产物与源不一致：请运行 python scripts/gen_win_tokens.py 后提交")
        print(
            f"[PASS] Win 端令牌与 Web 源一致（{len(tokens)} 个尺度令牌 / {len(themes)} 个主题 / "
            f"{len(qss_schemes)} 套 QSS 配色 × {QSS_KEY_COUNT} 键；legacy 回滚快照受控校验通过）"
        )
        return 0

    OUT_PY.parent.mkdir(parents=True, exist_ok=True)
    OUT_PY.write_text(content, encoding="utf-8", newline="\n")
    print(
        f"[OK] 已生成 {OUT_PY.relative_to(ROOT)}：{len(tokens)} 尺度令牌 / {len(themes)} 主题 / "
        f"{len(qss_schemes)} 套 QSS 配色 × {QSS_KEY_COUNT} 键"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
