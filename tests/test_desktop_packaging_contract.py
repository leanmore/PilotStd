"""Win 打包产物形态契约：onedir + zip + 关键运行时数据（2026-12-03，v0.258.0）。

背景：v0.257.1 的 `--onefile` 发布包在用户机器上"启动慢 / 易被 AV 拦 / 运行时缺模块与
数据文件"。本次改为 PyInstaller **onedir** + `Compress-Archive` 打 zip。onefile 与 onedir
的 spec 结构差异（EXE 直接内嵌 binaries 还是交给 COLLECT）**没有运行时测试能发现**——
只有真正构建/用户运行才会暴露，故这里做静态契约：

1. spec 必须是 onedir 结构：`EXE(exclude_binaries=True)` + `COLLECT(exe, a.binaries, a.zipfiles, a.datas)`；
2. 关键 hiddenimports 与运行时数据文件必须登记（否则 collect 静默漏掉时无人发现）；
3. `event_spec` 的所有动态 `builder_ref` 模块必须真实存在于 `pilotstd/core/notification/`
   （PyInstaller 静态分析看不到字符串引用，靠 `collect_submodules("pilotstd")` 兜底，
   这里显式核对每个模块文件存在，防止将来新增 builder 但 spec 未覆盖）；
4. CI exe 作业上传的是 zip、且包含数据文件存在性校验（见 `tests/test_ci_workflow_contract.py`）。

> 已查阅：`desktop/PilotStd.spec` 现状（onefile 时代）、`pilotstd/core/notification/event_spec_data.py`、
> `docs/architecture/modules/ui.md`「桌面宿主底座」、`docs/ops/2026-12-03-win-onedir-packaging.md`。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "desktop" / "PilotStd.spec"
EVENT_SPEC_DATA = ROOT / "pilotstd" / "core" / "notification" / "event_spec_data.py"

# v0.258.0 用户日志实测缺失/必须显式登记的两项
REQUIRED_HIDDENIMPORTS = {
    "pilotstd.core.notification._builders_defense",
    "ctypes.wintypes",
}

# 运行时由模块级 import 读取的数据文件（漏打包 = 启动/聚合直接降级）
REQUIRED_DATAS = {
    "../pilotstd/core/topic_index_data.json",
    "../pilotstd/core/notification/user_moments_data.json",
    "../pilotstd/announcement/data/source_code_corrections.json",
}

BUILDER_MODULE_PREFIX = "pilotstd.core.notification."


def _spec_tree() -> ast.Module:
    return ast.parse(SPEC.read_text(encoding="utf-8"))


def _call_names(tree: ast.Module) -> dict[str, list[ast.Call]]:
    calls: dict[str, list[ast.Call]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            calls.setdefault(node.func.id, []).append(node)
    return calls


def _assigned_strings(tree: ast.Module, name: str) -> set[str]:
    """收集 `name = [...]` / `name += [...]` 列表字面量里的字符串元素。"""
    found: set[str] = set()
    for node in ast.walk(tree):
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.List):
            targets, value = list(node.targets), node.value
        elif isinstance(node, ast.AugAssign) and isinstance(node.value, ast.List):
            targets, value = [node.target], node.value
        if not any(isinstance(t, ast.Name) and t.id == name for t in targets):
            continue
        assert value is not None
        for element in value.elts:
            if isinstance(element, ast.Constant) and isinstance(element.value, str):
                found.add(element.value)
    return found


def _datas_sources(tree: ast.Module) -> set[str]:
    """收集 `datas` 列表字面量中每个 `(源路径, 目标目录)` 元组的源路径。"""
    sources: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.List):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "datas" for t in node.targets):
            continue
        for element in node.value.elts:
            if isinstance(element, ast.Tuple) and element.elts:
                first = element.elts[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    sources.add(first.value)
    return sources


# ════════════════════════════════════════════════════════════════
# 1. onedir 结构
# ════════════════════════════════════════════════════════════════


def test_exe_is_onedir_not_onefile():
    """EXE 必须 `exclude_binaries=True` 且不再内嵌 `a.binaries`（onedir 的关键判据）。"""
    calls = _call_names(_spec_tree())
    assert "COLLECT" in calls, "onedir spec 必须声明 COLLECT(a.binaries, a.zipfiles, a.datas)"
    exe = calls["EXE"][0]
    kwargs = {kw.arg: kw.value for kw in exe.keywords if kw.arg}
    assert isinstance(kwargs.get("exclude_binaries"), ast.Constant)
    assert kwargs["exclude_binaries"].value is True

    embedded = [
        arg.attr
        for arg in exe.args
        if isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "a"
    ]
    assert "binaries" not in embedded, "onedir 的 EXE 不得内嵌 a.binaries（那是 onefile 形态）"


def test_collect_collects_binaries_and_datas():
    """COLLECT 必须收 binaries/zipfiles/datas，否则 dist/PilotStd/_internal 缺文件。"""
    calls = _call_names(_spec_tree())
    collect = calls["COLLECT"][0]
    collected = {
        arg.attr
        for arg in collect.args
        if isinstance(arg, ast.Attribute) and isinstance(arg.value, ast.Name) and arg.value.id == "a"
    }
    assert {"binaries", "zipfiles", "datas"} <= collected
    kwargs = {kw.arg: kw.value for kw in collect.keywords if kw.arg}
    assert kwargs.get("name") is not None


# ════════════════════════════════════════════════════════════════
# 2. 关键 hiddenimports / datas
# ════════════════════════════════════════════════════════════════


def test_required_hiddenimports_declared():
    tree = _spec_tree()
    declared = _assigned_strings(tree, "hiddenimports")
    missing = REQUIRED_HIDDENIMPORTS - declared
    assert not missing, f"spec 缺少显式 hiddenimports: {sorted(missing)}"


def test_required_runtime_datas_declared():
    sources = _datas_sources(_spec_tree())
    missing = REQUIRED_DATAS - sources
    assert not missing, f"spec datas 缺少运行时数据文件: {sorted(missing)}"

    for rel in REQUIRED_DATAS:
        assert (SPEC.parent / rel).resolve().is_file(), f"datas 声明的源文件不存在: {rel}"


def test_datas_do_not_ship_whole_pilotstd_tree():
    """datas 里不得整目录打包 `../pilotstd` 根（会把源码/大文件全塞进包；按文件/子目录登记）。"""
    sources = _datas_sources(_spec_tree())
    assert "../pilotstd" not in sources
    for src in sources:
        if src.startswith("../pilotstd/"):
            assert (SPEC.parent / src).exists(), f"datas 登记的源路径不存在: {src}"


# ════════════════════════════════════════════════════════════════
# 3. event_spec 动态 builder_ref 覆盖
# ════════════════════════════════════════════════════════════════


def test_every_builder_ref_module_exists_on_disk():
    """所有 `builder_ref` 的模块部分必须真实存在（collect_submodules 才收得到）。"""
    tree = ast.parse(EVENT_SPEC_DATA.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == "builder_ref" and isinstance(kw.value, ast.Constant):
                    module, _, _func = str(kw.value.value).partition(":")
                    modules.add(module)
    assert modules, "event_spec_data 未解析出 builder_ref"

    for module in sorted(modules):
        assert module.startswith(BUILDER_MODULE_PREFIX), f"builder_ref 模块越界: {module}"
        rel = module.replace(".", "/") + ".py"
        assert (ROOT / rel).is_file(), f"builder_ref 指向不存在的模块文件: {module} ({rel})"

    assert "pilotstd.core.notification._builders_defense" in modules, (
        "_builders_defense 仍是动态 builder_ref 目标，spec 必须显式登记"
    )
