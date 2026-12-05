#!/usr/bin/env python3
"""门禁 AST 静态读取工具（G-062：门禁只读源码，禁止运行期 import 被测代码）。

## 为什么存在

门禁/门禁测试在运行时 import 被测业务代码，会把「环境缺依赖」放大成「检查失败」：
2026-12 两次真实事故——G-059 的 import 适配器缺 `httpx`、i18n 完整性测试 import UI 缺
`PyQt6`，都让与业务无关的门禁作业假红。G-062 把「门禁一律 AST/文本解析」规矩化，
本模块提供共用的「从源码里把常量/字面量读出来」能力，替代 `from pilotstd... import ...`。

## 口径

- 只做**静态字面量**求值：`Constant` / 容器字面量 / `frozenset(...)` 包装 / 模块级常量引用；
- 遇到无法静态求值的表达式一律 `ValueError`（**不静默返回空值**，避免门禁假绿）；
- 不 import 任何被检代码，也不执行被检文件。

## 允许的读取方式（G-062 文档同步）

`ast` / `json` / `re` / `pathlib` 等标准库；需要业务事实时静态解析源码。
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any


class SourceLiteralError(ValueError):
    """源码里的目标常量不是可静态求值的字面量（门禁无法判定，应显式报错）。"""


def parse_module(path: Path) -> ast.Module:
    """读取并 AST 解析一个 Python 源文件；文件缺失/语法错误向上抛出。"""
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def optional_assignment(tree: ast.Module, name: str) -> ast.expr | None:
    """取模块级 `name = <expr>` / `name: T = <expr>` 的右值；不存在返回 None。"""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
                return node.value
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == name and node.value is not None:
                return node.value
    return None


def find_assignment(tree: ast.Module, name: str) -> ast.expr:
    """取模块级 `name = <expr>` / `name: T = <expr>` 的右值；找不到抛 `SourceLiteralError`。"""
    value = optional_assignment(tree, name)
    if value is None:
        raise SourceLiteralError(f"未找到模块级常量 {name}")
    return value


def literal(node: ast.AST) -> Any:
    """把 AST 表达式求值为 Python 字面量；无法静态求值抛 `SourceLiteralError`。

    支持：`ast.literal_eval` 覆盖的全部字面量，以及 `frozenset({...})` / `set(...)` /
    `tuple(...)` / `list(...)` / `dict(...)` 这类“容器构造函数 + 字面量参数”的写法。
    """
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in (
        "frozenset",
        "set",
        "tuple",
        "list",
        "dict",
    ):
        if len(node.args) != 1 or node.keywords:
            raise SourceLiteralError(f"不支持的容器构造: {ast.unparse(node)[:80]}")
        inner = literal(node.args[0])
        try:
            return {"frozenset": frozenset, "set": set, "tuple": tuple, "list": list, "dict": dict}[
                node.func.id
            ](inner)
        except TypeError as exc:
            raise SourceLiteralError(f"容器构造参数非法: {exc}") from exc
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError) as exc:
        raise SourceLiteralError(f"不是可静态求值的字面量: {ast.unparse(node)[:80]}") from exc


def dict_keys(tree: ast.Module, name: str) -> set[str]:
    """取模块级字典常量的**键**集合（值可以无法静态求值，只要键是字符串字面量）。"""
    node = find_assignment(tree, name)
    if not isinstance(node, ast.Dict):
        raise SourceLiteralError(f"{name} 不是字典字面量")
    keys: set[str] = set()
    for key in node.keys:
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str):
            raise SourceLiteralError(f"{name} 含非字符串字面量键")
        keys.add(key.value)
    return keys


def string_sequence(tree: ast.Module, name: str) -> list[str]:
    """取模块级「字符串序列」常量的值（tuple/list/set 字面量或 frozenset(...) 包装）。"""
    value = literal(find_assignment(tree, name))
    if not isinstance(value, (list, tuple, set, frozenset)):
        raise SourceLiteralError(f"{name} 不是字符串序列")
    items = list(value)
    if not all(isinstance(item, str) for item in items):
        raise SourceLiteralError(f"{name} 含非字符串元素")
    return [str(item) for item in items]


def module_string_constants(tree: ast.Module) -> dict[str, str]:
    """收集模块级「字符串字面量常量」（`NAME = "..."`），供解析 `EventDef(CONST)` 这类引用。"""
    constants: dict[str, str] = {}
    for node in tree.body:
        target: ast.expr | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target, value = node.targets[0], node.value
        elif isinstance(node, ast.AnnAssign):
            target, value = node.target, node.value
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            constants[target.id] = value.value
    return constants


def enum_string_values(tree: ast.Module, class_name: str) -> set[str]:
    """取 `class <class_name>(...Enum...)` 中所有「字符串字面量成员值」。"""
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != class_name:
            continue
        values: set[str] = set()
        for item in node.body:
            if (
                isinstance(item, ast.Assign)
                and len(item.targets) == 1
                and isinstance(item.targets[0], ast.Name)
                and isinstance(item.value, ast.Constant)
                and isinstance(item.value.value, str)
            ):
                values.add(item.value.value)
        return values
    raise SourceLiteralError(f"未找到枚举类 {class_name}")


def class_methods(tree: ast.Module, class_name: str) -> dict[str, ast.FunctionDef]:
    """取模块级类的方法定义字典（类不存在时抛 `SourceLiteralError`）。"""
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {item.name: item for item in node.body if isinstance(item, ast.FunctionDef)}
    raise SourceLiteralError(f"未找到类 {class_name}")
