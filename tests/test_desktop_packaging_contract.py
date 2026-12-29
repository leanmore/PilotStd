"""Win 打包产物形态契约（v0.260.0：默认 onefile 发布 + onedir 调试）。

背景：v0.259.0 Release exe 启动即 `ModuleNotFoundError: _builders_monitor`。根因在
**打包环境/产物**，源码测试与旧契约测试都发现不了：

1. CI exe job 未 `pip install -e .` → `collect_submodules("pilotstd")` 在隔离子进程
   import 失败、静默返回 []；
2. spec 用 `__file__`/cwd 拼 `..` 注入路径，CI 下插到 repo 父目录；
3. PyInstaller 静态分析看不到 `builder_ref` 字符串目标。

本契约把修好的约束钉死：
- spec 必须用 `SPECPATH` 定位 repo 根，并打印/校验 collect 数量（0 或 <400 → 构建失败）；
- `pilotstd/platform/win_required_modules.py` 显式清单（14 构建器 + 设置页 + 任务链 + 渠道…）
  必须并入 hiddenimports；
- 默认产物是 onefile（EXE 内嵌 binaries/zipfiles/datas）；`PILOTSTD_ONEDIR=1` 才走
  COLLECT 调试目录，绝不混用；
- 关键运行时数据文件登记齐全（含 Qt 翻译 / i18n / site_capabilities）。

> 已查阅：`desktop/PilotStd.spec`、`pilotstd/core/notification/event_spec_data.py`、
> `docs/architecture/modules/ui.md`「桌面宿主底座」、`docs/ops/2026-12-03-win-onedir-packaging.md`。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from pilotstd.platform.win_required_modules import REQUIRED_MODULES

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "desktop" / "PilotStd.spec"
SPEC_TEXT = SPEC.read_text(encoding="utf-8")
EVENT_SPEC_DATA = ROOT / "pilotstd" / "core" / "notification" / "event_spec_data.py"

BUILDER_PREFIX = "pilotstd.core.notification._builders_"


def _spec_tree() -> ast.Module:
    return ast.parse(SPEC_TEXT)


def _call_names(tree: ast.Module) -> dict[str, list[ast.Call]]:
    calls: dict[str, list[ast.Call]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.setdefault(node.func.id, []).append(node)
    return calls


def _required_modules() -> list[str]:
    return list(REQUIRED_MODULES)


# ════════════════════════════════════════════════════════════════
# 1. 路径注入与 collect 自证（v0.259.0 崩溃根因 1/2）
# ════════════════════════════════════════════════════════════════


def test_spec_uses_specpath_not_cwd_parent_guess() -> None:
    """repo 根必须由 PyInstaller 注入的 `SPECPATH` 推导；禁止 `__file__`/cwd 猜。"""
    assert "SPECPATH" in SPEC_TEXT, "spec 必须用 PyInstaller 注入的 SPECPATH 定位 desktop/"
    code = "\n".join(line.split("#", 1)[0] for line in SPEC_TEXT.splitlines())
    assert "NameError" not in code, "不得再用 `except NameError: os.getcwd()` 兜底"
    assert 'os.path.join(_spec_dir, "..")' not in code
    assert "_PROJECT_ROOT = _SPEC_DIR.parent" in code


def test_spec_prints_and_guards_collect_count() -> None:
    """collect_submodules 数量必须打印且纳入构建期硬失败（0 或 <400 拒绝出包）。"""
    assert 'collect_submodules("pilotstd")' in SPEC_TEXT
    assert "[BUILD] collect_submodules(pilotstd)=" in SPEC_TEXT
    assert "[BUILD] sys.path[:3]=" in SPEC_TEXT
    assert "len(_collected_pilotstd) == 0" in SPEC_TEXT
    assert "len(_collected_pilotstd) < 400" in SPEC_TEXT
    assert SPEC_TEXT.count("SystemExit") >= 3, "构建期自证失败必须 SystemExit，不能只打印警告"


def test_build_time_builder_ref_assertion() -> None:
    """14 构建器 + builder_ref 模块必须在构建期解析并断言（缺一即失败）。"""
    assert "_parse_builder_ref_modules" in SPEC_TEXT
    assert "len(_BUILDER_MODULES_ON_DISK) != 14" in SPEC_TEXT
    assert "builder_ref 模块不在显式清单中" in SPEC_TEXT
    assert "[BUILD] builder_ref modules (" in SPEC_TEXT
    assert "[BUILD] collected builder modules (" in SPEC_TEXT


# ════════════════════════════════════════════════════════════════
# 2. 关键动态模块清单（v0.259.0 缺 45 个动态模块的防线）
# ════════════════════════════════════════════════════════════════


def test_required_module_list_contains_14_builders_and_key_dynamic_modules() -> None:
    modules = _required_modules()
    builders = [m for m in modules if m.startswith(BUILDER_PREFIX) and not m.endswith("_builders_registry")]
    assert len(builders) == 14, f"关键模块清单必须含 14 个构建器，实际 {len(builders)}"
    for key_module in (
        "pilotstd.manager.settings_manager",
        "pilotstd.core.task_history",
        "pilotstd.core.task_status",
        "pilotstd.core.security",
        "pilotstd.announcement.monitor",
        "pilotstd.announcement.reconcile",
        "pilotstd.monitor.data_reconcile",
        "pilotstd.monitor.data_repair",
        "pilotstd.core.notification.security_notifier",
        "pilotstd.core.notification.progress_reporter",
        "pilotstd.core.notification.user_moments",
        "pilotstd.core.validity_name_backfill",
        "pilotstd.core.notification.channels.dingtalk",
    ):
        assert key_module in modules, f"关键动态模块清单缺少: {key_module}"


def test_required_modules_all_exist_on_disk() -> None:
    for module in _required_modules():
        rel = module.replace(".", "/")
        assert (ROOT / f"{rel}.py").is_file() or (ROOT / rel / "__init__.py").is_file(), (
            f"清单登记的模块不存在: {module}"
        )


def test_spec_merges_required_modules_into_hiddenimports() -> None:
    """清单放 `pilotstd/platform/win_required_modules.py`（repo-compliance 白名单内，非 desktop/*.txt）。"""
    assert "from pilotstd.platform.win_required_modules import REQUIRED_MODULES" in SPEC_TEXT
    assert "_REQUIRED_MODULES" in SPEC_TEXT
    assert "hiddenimports = list(dict.fromkeys(_collected_pilotstd + list(_REQUIRED_MODULES)))" in SPEC_TEXT
    assert "desktop/win_required_modules.txt" not in SPEC_TEXT
    assert not (ROOT / "desktop" / "win_required_modules.txt").exists()
    assert "pilotstd.core.notification._builders_registry" in SPEC_TEXT
    assert "ctypes.wintypes" in SPEC_TEXT
    assert "win32crypt" in SPEC_TEXT


# ════════════════════════════════════════════════════════════════
# 3. 产物形态：默认 onefile；PILOTSTD_ONEDIR=1 才 onedir
# ════════════════════════════════════════════════════════════════


def test_default_release_mode_is_onefile() -> None:
    """默认（不设环境变量）走 onefile：EXE 内嵌 binaries/zipfiles/datas，无 COLLECT。"""
    assert 'os.environ.get("PILOTSTD_ONEDIR") == "1"' in SPEC_TEXT
    calls = _call_names(_spec_tree())
    exe_calls = calls["EXE"]
    assert len(exe_calls) == 2, "spec 应有 onefile / onedir 两个 EXE 分支"

    onefile_exe = [exe for exe in exe_calls if not any(kw.arg == "exclude_binaries" for kw in exe.keywords)]
    assert len(onefile_exe) == 1, "必须存在 onefile EXE 分支（不设置 exclude_binaries）"
    embedded = {
        arg.attr
        for arg in onefile_exe[0].args
        if isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "a"
    }
    assert {"binaries", "zipfiles", "datas"} <= embedded, "onefile EXE 必须内嵌 binaries/zipfiles/datas"


def test_onedir_is_env_gated_debug_mode_only() -> None:
    """onedir 分支必须由 PILOTSTD_ONEDIR=1 控制，且 COLLECT 收 binaries/zipfiles/datas。"""
    calls = _call_names(_spec_tree())
    onedir_exe = [exe for exe in calls["EXE"] if any(kw.arg == "exclude_binaries" for kw in exe.keywords)]
    assert len(onedir_exe) == 1
    kwargs = {kw.arg: kw.value for kw in onedir_exe[0].keywords if kw.arg}
    assert isinstance(kwargs["exclude_binaries"], ast.Constant)
    assert kwargs["exclude_binaries"].value is True

    collect = calls["COLLECT"][0]
    collected = {
        arg.attr
        for arg in collect.args
        if isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "a"
    }
    assert {"binaries", "zipfiles", "datas"} <= collected


# ════════════════════════════════════════════════════════════════
# 4. 运行时数据文件与 builder_ref 模块存在性
# ════════════════════════════════════════════════════════════════


def test_required_runtime_datas_registered() -> None:
    """关键运行时数据文件必须登记（绝对路径从 _PROJECT_ROOT/_SPEC_DIR 派生）。"""
    for fragment in (
        'pilotstd" / "i18n',
        'config" / "site_capabilities.yaml',
        'pilotstd" / "core" / "topic_index_data.json',
        'pilotstd" / "core" / "db" / "migration_checksums.json',
        'pilotstd" / "core" / "notification" / "user_moments_data.json',
        'pilotstd" / "announcement" / "data" / "source_code_corrections.json',
        'pilotstd" / "llm" / "prompts',
        "qt_translations",
    ):
        assert fragment in SPEC_TEXT, f"spec datas 缺少: {fragment}"
    for rel in (
        "pilotstd/core/topic_index_data.json",
        "pilotstd/core/db/migration_checksums.json",
        "pilotstd/core/notification/user_moments_data.json",
        "pilotstd/announcement/data/source_code_corrections.json",
        "config/site_capabilities.yaml",
        "pilotstd/llm/prompts/terminal_words.json",
        "pilotstd/llm/prompts/review_basis_v1.json",
        "pilotstd/llm/prompts/review_basis_v2.json",
    ):
        assert (ROOT / rel).is_file(), f"datas 声明的源文件不存在: {rel}"


def test_every_builder_ref_module_exists_on_disk_and_in_required_list() -> None:
    """所有 `builder_ref` 模块真实存在，且都在显式清单里（否则构建期断言会失败）。"""
    tree = ast.parse(EVENT_SPEC_DATA.read_text(encoding="utf-8"))
    ref_modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "builder_ref" and isinstance(kw.value, ast.Constant):
                    ref_modules.add(str(kw.value.value).partition(":")[0])
    assert ref_modules, "event_spec_data 未解析出 builder_ref"
    required = set(_required_modules())
    for module in sorted(ref_modules):
        rel = module.replace(".", "/") + ".py"
        assert (ROOT / rel).is_file(), f"builder_ref 指向不存在模块: {module}"
        assert module in required, f"builder_ref 模块未进显式清单: {module}"
    assert f"{BUILDER_PREFIX}monitor" in ref_modules, "_builders_monitor 必须是动态 ref 目标"


# ════════════════════════════════════════════════════════════════
# 5. A4 系统级显示：Windows manifest（PerMonitorV2 DPI，v0.263.0）
# ════════════════════════════════════════════════════════════════

MANIFEST = ROOT / "desktop" / "PilotStd.manifest"


def test_windows_manifest_declares_per_monitor_v2() -> None:
    """manifest 必须存在并声明 PerMonitorV2（逐显示器 DPI），否则 Qt 走 per-system 近似。"""
    assert MANIFEST.is_file(), "缺少 desktop/PilotStd.manifest（A4 DPI awareness）"
    text = MANIFEST.read_text(encoding="utf-8")
    assert re.search(r"<dpiAware[^>]*>true/pm</dpiAware>", text), "manifest 缺 dpiAware=true/pm"
    assert re.search(r"<dpiAwareness[^>]*>PerMonitorV2</dpiAwareness>", text), "manifest 缺 PerMonitorV2"
    assert "longPathAware" in text, "manifest 缺 longPathAware（便携深目录）"
    assert 'requestedExecutionLevel level="asInvoker"' in text, "manifest 必须 asInvoker（不请求提权）"


def test_spec_embeds_manifest_in_exe_and_bundle() -> None:
    """spec 必须 `EXE(manifest=...)` 引用 manifest（自定义 manifest 会整体替换默认），且 datas 进包根。"""
    assert "PerMonitorV2" in SPEC_TEXT, "spec 构建期必须断言 manifest 含 PerMonitorV2"
    assert "_MANIFEST" in SPEC_TEXT
    assert "manifest=str(_MANIFEST)" in SPEC_TEXT, "EXE 必须显式引用 manifest"
    calls = _call_names(_spec_tree())
    assert len(calls["EXE"]) == 2
    for exe in calls["EXE"]:
        # 两个 EXE 分支都通过 `**_exec_common` 带上 manifest
        has_common = any(
            kw.arg is None and isinstance(kw.value, ast.Name) and kw.value.id == "_exec_common"
            for kw in exe.keywords
        )
        assert has_common, "EXE 分支缺少 **_exec_common（manifest 在其中）"
    # datas：manifest 落包根（--selfcheck 从 bundle_root()/PilotStd.manifest 读回）
    assert '(str(_SPEC_DIR / "PilotStd.manifest"), ".")' in SPEC_TEXT
    # datas：视觉回滚快照落 pilotstd/ui/（PILOTSTD_LEGACY_QSS=1 时 themes.py 同级读取）
    assert 'legacy_qss_colors.json"), "pilotstd/ui"' in SPEC_TEXT
    assert (ROOT / "pilotstd" / "ui" / "legacy_qss_colors.json").is_file()
