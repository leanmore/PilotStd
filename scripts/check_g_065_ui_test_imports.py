#!/usr/bin/env python3
"""G-065：tests/unit/ui 的 PyQt6 依赖必须在导入前 pytest.importorskip，防止 full 后端收集红。"""

from __future__ import annotations

import argparse
import ast
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
# 只扫后端单测目录：GUI 用例在 tests/gui 由独立 GUI 作业装 PyQt6 后真执行。
UI_UNIT = Path("tests/unit/ui")


def _is_pyqt6_import(node: ast.AST) -> bool:
    """仅看真实 import 节点：import PyQt6... / from PyQt6... import ...；不匹配注释或字符串。"""
    if isinstance(node, ast.Import):
        # import PyQt6 / import PyQt6.QtCore 都算直接依赖，必须在模块导入前跳过。
        return any(alias.name == "PyQt6" or alias.name.startswith("PyQt6.") for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        # from PyQt6... import 同样触发收集期 ImportError，不能只检查 import 语句。
        return bool(node.module and (node.module == "PyQt6" or node.module.startswith("PyQt6.")))
    return False


def _is_importorskip_pyqt6(node: ast.AST) -> bool:
    """识别 pytest.importorskip("PyQt6", ...) 或 from pytest import importorskip 后的直接调用。"""
    # 仅调用表达式且首参为常量才可能是守卫；其他节点/动态参数直接返回 False，避免误认跳过。
    if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.Constant):
        return False
    func = node.func
    name = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
    # 仅认 pytest.importorskip/importorskip 的 PyQt6 字面量；字符串里的 PyQt6 不是守卫。
    return name == "importorskip" and node.args[0].value == "PyQt6"


def scan(root: Path) -> tuple[int, list[str]]:
    """扫描 tests/unit/ui 全部 .py；返回检查文件数、每个未守卫 PyQt6 导入的 文件:行 诊断。"""
    base = root / UI_UNIT
    # 受控测试的临时 root 可能故意不含该目录；空范围返回0文件，不把它误判成已检查通过。
    if not base.is_dir():
        return 0, []
    checked = 0
    errors: list[str] = []
    for path in sorted(base.rglob("*.py")):
        checked += 1
        source = path.read_text(encoding="utf-8")
        # 用 AST 比原文位置而非正则 grep，避免注释/字符串提到 PyQt6 被误报。
        tree = ast.parse(source, filename=str(path))
        pyqt_nodes = [node for node in ast.walk(tree) if _is_pyqt6_import(node)]
        if not pyqt_nodes:
            continue
        first_import = min(node.lineno for node in pyqt_nodes)
        guard_lines = [
            # 守卫行号必须严格早于首次 PyQt6 import，写在后面的 importorskip 对收集期无效。
            node.lineno for node in ast.walk(tree) if _is_importorskip_pyqt6(node) and node.lineno < first_import
        ]
        if not guard_lines:
            rel = path.relative_to(root).as_posix()
            errors.append(f"{rel}:{first_import}: PyQt6 导入前缺少 pytest.importorskip(\"PyQt6\", reason=...)")
    return checked, errors


def main(argv: list[str] | None = None) -> int:
    """阻断入口：任何无守卫的 PyQt6 导入 exit1；通过打印扫描计数。"""
    parser = argparse.ArgumentParser(description="G-065 tests/unit/ui PyQt6 导入守卫")
    parser.add_argument("--root", type=Path, default=ROOT)
    args: Any = parser.parse_args(argv)
    checked, errors = scan(args.root.resolve())
    if errors:
        for item in errors:
            print(f"[G-065] FAIL: {item}")
        print(f"[G-065] FAIL：{len(errors)} 个违规，共 {checked} 文件；无 PyQt6 的 full 后端作业会收集失败")
        return 1
    print(f"[G-065] PASS：tests/unit/ui 共 {checked} 文件；所有 PyQt6 导入前均有 importorskip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
