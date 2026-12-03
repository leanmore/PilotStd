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
"""

from __future__ import annotations

import importlib
import json
import platform
import sys
from pathlib import Path
from typing import Any

SELFCHECK_SCHEMA_VERSION = 1

# 冻结态（onefile → sys._MEIPASS；onedir → exe 同级 `_internal`）与源码态共用的相对路径。
BUNDLE_ROOT_FILES: tuple[str, ...] = (
    "pilotstd/core/topic_index_data.json",
    "pilotstd/core/notification/user_moments_data.json",
    "pilotstd/announcement/data/source_code_corrections.json",
    "config/site_capabilities.yaml",
)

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


def collect_selfcheck_results() -> dict[str, Any]:
    """执行全部自检项并返回结构化报告（不写文件、不碰 Qt）。"""
    from pilotstd import __version__

    root = bundle_root()
    checks: list[dict[str, Any]] = []
    warnings: list[str] = []
    data_checks, data_warnings = _check_data_files(root)
    builder_checks, builder_summary = _check_builders()
    import_checks, import_warnings = _check_imports()
    checks.extend(data_checks)
    checks.extend(builder_checks)
    checks.extend(import_checks)
    warnings.extend(data_warnings)
    warnings.extend(import_warnings)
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
