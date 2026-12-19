# 模块：项目/核心//_自检脚本
"""打包产物自检（`PilotStd.exe --selfcheck`）——不启动 GUI 的发布级冒烟。

## 为什么需要它（v0.260.0 Win 启动崩溃）

v0.259.0 源码测试全绿、CI 全绿，但 Release exe 启动即
`ModuleNotFoundError: pilotstd.core.notification._builders_monitor`——**只有打包产物级
检查才能发现**。本模块在冻结/源码态都能跑，覆盖三类最容易"打包后裸奔"的东西：

1. **构建器注册表**：14/14 `_builders_*` 模块可解析、47 条 `builder_ref` 0 缺失；
2. **运行时数据文件**：`topic_index_data.json` / `user_moments_data.json` /
   `source_code_corrections.json` / `config/site_capabilities.yaml` 存在且可读；
3. **关键模块 import**：设置页 `pilotstd.manager.settings_manager`、`ctypes.wintypes`；
   `win32crypt`（pywin32 可选依赖）缺失记为 warning 而非失败。

## 硬约束

- **必须在 Qt 初始化之前返回**：不 import/构造 `QApplication`，不弹窗；
- **不写业务数据**：只允许写 `--report` 指定路径（CI 用 `dist/selfcheck.json`）；
- 失败退出码 **2**（`main.py` 直接 return 给 `sys.exit`），成功 0。

## v0.263.0 增补：主题/QSS 生成产物 + Windows manifest

- `theme:generated`：`pilotstd.ui.tokens_generated` 的 QSS 配色/字体与 `pilotstd.ui.themes`
  的模板必须自洽（4 主题 × 20 键、模板占位符全覆盖、QSS 无残留占位符）——防止打包漏带/
  产物过期（`pilotstd/ui/__init__.py` 已改惰性导入，故本检查不会拉起 PyQt6）；
- `manifest:dpi`：包内 `PilotStd.manifest` 必须声明 PerMonitorV2 DPI awareness（A4 系统级显示；
  源码态读 `desktop/PilotStd.manifest`，冻结态读 `_MEIPASS/PilotStd.manifest`）；
- 回滚快照 `pilotstd/ui/legacy_qss_colors.json` 缺失只记 warning（不影响正常发布）。
"""

from __future__ import annotations

import importlib
import json
import platform
import re
import sys
from pathlib import Path
from typing import Any

# 这是自检报告 JSON 的 schema 字段值，标识报告字段布局；结构有不兼容变更时应递增，
# 避免读取方把新报告当旧格式解析（它不是自检项结果，也与产品版本无关）。
# 仓内目前只有测试断言相等，递增约定是否有下游消费者待作者确认。
SELFCHECK_SCHEMA_VERSION = 1

# 冻结态（onefile → sys._MEIPASS；onedir → exe 同级 `_internal`）与源码态共用的相对路径。
BUNDLE_ROOT_FILES: tuple[str, ...] = (
    "pilotstd/core/topic_index_data.json",
    "pilotstd/core/notification/user_moments_data.json",
    "pilotstd/announcement/data/source_code_corrections.json",
    "config/site_capabilities.yaml",
)

# Windows manifest（A4：DPI awareness）。打包时 datas 放到包根；源码态在 desktop/ 下。
MANIFEST_CANDIDATES: tuple[str, ...] = ("PilotStd.manifest", "desktop/PilotStd.manifest")
# PerMonitorV2 双声明：`dpiAware`（系统级兜底 true/pm）+ `dpiAwareness`（Win10+ 逐显示器 v2）。
# 用正则容忍元素上的 xmlns 属性（两段声明分属 2005/2016 两套命名空间，必须写在元素上）。
MANIFEST_REQUIRED: tuple[str, ...] = (
    r"<dpiAware[^>]*>true/pm</dpiAware>",
    r"<dpiAwareness[^>]*>PerMonitorV2</dpiAwareness>",
)

# 回滚快照（保留一版；缺失只 warning）
LEGACY_QSS_SNAPSHOT = "pilotstd/ui/legacy_qss_colors.json"

# 关键 import 检查：设置页模块缺失 = 用户「设置打不开」；wintypes 缺失 = DPAPI 凭据链路异常。
REQUIRED_IMPORTS: tuple[str, ...] = (
    "pilotstd.manager.settings_manager",
    "ctypes.wintypes",
)
OPTIONAL_IMPORTS: tuple[str, ...] = ("win32crypt",)


def bundle_root() -> Path:
    """返回包内只读资源根目录：冻结态 `_MEIPASS`/exe 同级，源码态仓库根。"""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(str(meipass))
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[2]


def _check_data_files(root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """检查运行时数据文件存在且可读；JSON 额外做解析校验。"""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    for rel in BUNDLE_ROOT_FILES:
        path = root / rel
        if not path.is_file():
            checks.append(  # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
                {"name": f"data:{rel}", "ok": False, "detail": f"文件不存在: {path}"}
            )
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            checks.append(  # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
                {"name": f"data:{rel}", "ok": False, "detail": f"读取失败: {exc}"}
            )
            continue
        detail = f"{path} ({len(text)} chars)"
        if rel.endswith(".json"):
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                checks.append(  # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
                    {"name": f"data:{rel}", "ok": False, "detail": f"JSON 解析失败: {exc}"}
                )
                continue
        checks.append({"name": f"data:{rel}", "ok": True, "detail": detail})
    return checks, warnings


def _check_builders() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """检查构建器静态注册表：14 模块 + 47 ref 全部可解析。"""
    from .notification._builders_registry import (
        assert_all_builders_resolvable,
        builder_module_names,
        missing_builder_refs,
    )

    checks: list[dict[str, Any]] = []
    modules = builder_module_names()
    checks.append(
        {
            "name": "builders:modules",
            # builder_module_names() 返回静态名单，固定期望 14 个是防止清单漏登记或被截断；实际 import 能力由下方
            # assert_all_builders_resolvable() 检查。
            # 新增或删除 _builders_* 模块时要同改这个期望值和注册表名单。
            "ok": len(modules) == 14,
            "detail": f"{len(modules)}/14: {modules}",
        }
    )
    missing = missing_builder_refs()
    checks.append(  # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        {"name": "builders:refs", "ok": not missing, "detail": f"缺失 {missing}"}
    )
    try:
        assert_all_builders_resolvable()
        checks.append(  # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
            {"name": "builders:resolve", "ok": True, "detail": "全部可解析"}
        )
    except Exception as exc:  # noqa: BLE001 — 自检边界：任何解析失败都转成检查项
        checks.append({"name": "builders:resolve", "ok": False, "detail": str(exc)})
    summary = {"builder_modules": modules, "missing_builder_refs": missing}
    return checks, summary


def _check_imports() -> tuple[list[dict[str, Any]], list[str]]:
    """关键模块 import 检查；可选依赖缺失只记 warning。"""
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    for module_name in REQUIRED_IMPORTS:
        try:
            importlib.import_module(module_name)
        except Exception as exc:  # noqa: BLE001 — 自检边界：import 失败转检查项
            checks.append({"name": f"import:{module_name}", "ok": False, "detail": str(exc)})
        else:
            checks.append({"name": f"import:{module_name}", "ok": True, "detail": "ok"})
    for module_name in OPTIONAL_IMPORTS:
        try:
            importlib.import_module(module_name)
        except Exception as exc:  # noqa: BLE001 — 可选依赖：缺失记 warning 不失败
            warnings.append(  # i18n-allow: 自检报告警告（面向日志/CI，不进 UI）
                f"可选依赖 {module_name} 不可用: {exc}"
            )
    return checks, warnings


# QSS 模板占位符（`{name}`）；QSS 自身的块括号是 `{{`/`}}`，用零宽断言排除
_QSS_PLACEHOLDER = re.compile(r"(?<!\{)\{([a-z_]+)\}(?!\})")
#: QSS 结构模板中的 px 字面量（#8：除结构允许清单外应全部走生成尺寸令牌）
_QSS_PX_LITERAL = re.compile(r"\d+(?:\.\d+)?px")


def _check_theme_artifacts() -> tuple[list[dict[str, Any]], list[str]]:
    """主题/QSS 生成产物自洽检查（纯数据，不 import PyQt6）。

    断言四件事：① 生成物含 4 主题 × 20 键的 QSS 配色；② QSS 模板占位符全部能由
    配色+字体填满；③ 四主题 `generate_qss()` 均非空且无残留 `{占位符}`；④ 暗色主题集合非空。
    """
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    try:
        tokens = importlib.import_module("pilotstd.ui.tokens_generated")
        themes = importlib.import_module("pilotstd.ui.themes")
    except Exception as exc:  # noqa: BLE001 — 自检边界：产物缺失/损坏转检查项
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        detail = f"import 失败: {exc}"
        checks.append({"name": "theme:generated", "ok": False, "detail": detail})
        return checks, warnings

    schemes: dict[str, dict[str, str]] = getattr(tokens, "QSS_COLOR_SCHEMES", {})
    fonts: dict[str, str] = getattr(tokens, "QSS_FONTS", {})
    dims: dict[str, str] = getattr(themes, "QSS_DIMS", {})
    placeholders = set(_QSS_PLACEHOLDER.findall(getattr(themes, "COMMON_QSS", "")))
    scheme_keys = set(next(iter(schemes.values()), {}))
    key_counts = {len(colors) for colors in schemes.values()}
    missing = sorted(placeholders - scheme_keys - set(fonts) - set(dims))
    checks.append(
        {
            "name": "theme:qss-keys",
            # 这组硬编码是主题生成产物的固定契约：4 套主题、每套 20 个 QSS 颜色键，模板占位符还必须非空且全部有来源。
            # 缺任一条说明 tokens/themes 生成物过期、缺键或模板漂移，对应主题会渲不完整，所以打包冒烟必须当场失败。
            "ok": len(schemes) == 4 and key_counts == {20} and bool(placeholders) and not missing,
            "detail": (
                f"{len(schemes)} 主题 / 键数 {sorted(key_counts)} / "  # i18n-allow: 自检报告细节
                f"模板占位符 {len(placeholders)} / 尺寸 {len(dims)} / 缺键 {missing}"  # i18n-allow: 自检报告细节
            ),
        }
    )
    # #8：布局尺寸占位符必须逐项等于生成尺度令牌；模板只允许 0/0.5/5px 结构性字面量
    scale_tokens: dict[str, str] = getattr(tokens, "TOKENS", {})
    dim_mismatch = sorted(
        name for name, value in dims.items() if scale_tokens.get(name) != value
    )
    literal_px = set(_QSS_PX_LITERAL.findall(getattr(themes, "COMMON_QSS", "")))
    extra_literals = sorted(literal_px - {"0px", "0.5px", "5px"})
    checks.append(
        {
            "name": "theme:qss-dims",
            "ok": bool(dims) and not dim_mismatch and not extra_literals,
            "detail": (
                f"尺寸令牌 {len(dims)} / 不一致 {dim_mismatch} / "  # i18n-allow: 自检报告细节
                f"未令牌化 px {extra_literals}"  # i18n-allow: 自检报告细节
            ),
        }
    )

    render_errors: list[str] = []
    # generate_qss 的入参是「配置页中文主题名」，故按 themes.COLOR_SCHEMES 的键遍历
    for name in getattr(themes, "COLOR_SCHEMES", schemes):
        qss = themes.generate_qss(name)
        if not qss:
            render_errors.append(f"{name}:空")  # i18n-allow: 自检报告细节
        elif _QSS_PLACEHOLDER.search(qss):
            render_errors.append(f"{name}:残留占位符")  # i18n-allow: 自检报告细节
    # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
    render_detail = f"失败 {render_errors}"
    checks.append(
        {"name": "theme:qss-render", "ok": not render_errors, "detail": render_detail}
    )
    dark_names = list(getattr(tokens, "QSS_DARK_THEME_NAMES", ()))
    checks.append(
        {
            "name": "theme:dark-names",
            "ok": bool(dark_names) and set(dark_names) <= set(schemes),
            "detail": f"{dark_names}",
        }
    )

    legacy_path = Path(__file__).resolve().parents[1] / "ui" / "legacy_qss_colors.json"
    if not legacy_path.is_file():
        warnings.append(  # i18n-allow: 自检报告警告（面向日志/CI，不进 UI）
            f"回滚配色快照缺失（仅影响视觉回滚）: {legacy_path}"
        )
    return checks, warnings


def _check_capability_book_version(root: Path) -> list[dict[str, Any]]:
    """#7：包内能力书必须带合法 `book_version`（Win 启动比对的包内一侧契约）。

    缺失/不可解析/版本非法都失败——打包产物里能力书损坏时启动比对会拒绝启动，
    自检必须在 CI/发布前先红，而不是等用户双击 exe 才发现。
    """
    from .capability_book_version import format_book_version, parse_book_version

    rel = "config/site_capabilities.yaml"
    path = root / rel
    if not path.is_file():
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        return [{"name": "capability_book:version", "ok": False, "detail": f"文件不存在: {path}"}]
    try:
        import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML

        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 — 自检边界：任何解析失败都转成检查项
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        return [{"name": "capability_book:version", "ok": False, "detail": f"解析失败: {exc}"}]
    if not isinstance(payload, dict):
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        return [{"name": "capability_book:version", "ok": False, "detail": "根节点不是映射"}]
    raw = payload.get("book_version")
    version = parse_book_version(raw)
    if version is None:
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        return [
            {
                "name": "capability_book:version",
                "ok": False,
                "detail": f"book_version 缺失或非法: {raw!r}（应为 YYYYMMDD.N）",  # i18n-allow: 自检报告细节
            }
        ]
    # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
    return [
        {
            "name": "capability_book:version",
            "ok": True,
            "detail": f"book_version={format_book_version(version)}",
        }
    ]


def _check_manifest(root: Path) -> list[dict[str, Any]]:
    """A4：包内 Windows manifest 必须声明 PerMonitorV2 DPI awareness。"""
    for rel in MANIFEST_CANDIDATES:
        path = root / rel
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
            return [{"name": "manifest:dpi", "ok": False, "detail": f"读取失败: {exc}"}]
        missing = [snippet for snippet in MANIFEST_REQUIRED if not re.search(snippet, text)]
        if missing:
            return [
                {
                    "name": "manifest:dpi",
                    "ok": False,
                    "detail": f"{rel} 缺少 DPI 声明: {missing}",  # i18n-allow: 自检报告细节
                }
            ]
        # i18n-allow: 自检报告细节（面向日志/CI，不进 UI）
        return [{"name": "manifest:dpi", "ok": True, "detail": f"{rel} PerMonitorV2 已声明"}]
    return [
        {
            "name": "manifest:dpi",
            "ok": False,
            "detail": f"包内未找到 manifest（候选 {MANIFEST_CANDIDATES}）",  # i18n-allow: 自检报告细节
        }
    ]


def collect_selfcheck_results() -> dict[str, Any]:
    """执行全部自检项并返回结构化报告（不写文件、不碰 Qt）。"""
    from pilotstd import __version__

    root = bundle_root()
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    data_checks, data_warnings = _check_data_files(root)
    builder_checks, builder_summary = _check_builders()
    import_checks, import_warnings = _check_imports()
    theme_checks, theme_warnings = _check_theme_artifacts()
    capability_checks = _check_capability_book_version(root)
    manifest_checks = _check_manifest(root)
    checks.extend(data_checks)
    checks.extend(builder_checks)
    checks.extend(import_checks)
    checks.extend(theme_checks)
    checks.extend(capability_checks)
    checks.extend(manifest_checks)
    warnings.extend(data_warnings)
    warnings.extend(import_warnings)
    warnings.extend(theme_warnings)
    ok = all(check["ok"] for check in checks)
    return {
        "schema": SELFCHECK_SCHEMA_VERSION,
        "ok": ok,
        "version": __version__,
        "frozen": bool(getattr(sys, "frozen", False)),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "executable": sys.executable,
        "bundle_root": str(root),
        "checks": checks,
        "warnings": warnings,
        **builder_summary,
    }


def _emit(line: str) -> None:
    """输出一行自检摘要。

    windowed exe（console=False）下 `sys.stdout` 可能为 None，不能依赖 print；
    CI/用户以**退出码 + JSON 报告文件**为判据，stdout 只是可选便利输出。
    """
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(f"{line}\n")
        stream.flush()
    except OSError:
        # 无控制台/管道断开属预期环境差异，不影响自检判定（exit code + 报告文件才是判据）
        stream = None


def run_selfcheck(report_path: str | None = None) -> int:
    """入口：执行自检、写 JSON 报告、stdout 摘要；成功 0 / 失败 2。"""
    report = collect_selfcheck_results()
    ok = bool(report["ok"])
    target = Path(report_path) if report_path else Path.cwd() / "selfcheck.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as exc:
        # 报告写不进去也算自检失败（CI 以报告文件为判据）；stdout 在 windowed exe 下不可靠
        _emit(f"[SELFCHECK][ERROR] 写入报告失败 {target}: {exc}")  # i18n-allow: 自检控制台诊断
        return 2
    for check in report["checks"]:
        status = "OK  " if check["ok"] else "FAIL"
        _emit(f"[SELFCHECK] {status} {check['name']}: {check['detail']}")
    for warning in report["warnings"]:
        _emit(f"[SELFCHECK] WARN {warning}")
    _emit(f"[SELFCHECK] {'PASS' if ok else 'FAIL'} report={target.resolve()}")
    return 0 if ok else 2
