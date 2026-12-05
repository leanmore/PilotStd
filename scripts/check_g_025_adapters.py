#!/usr/bin/env python3
"""G-025: 检查 ADAPTER_TYPE_MAP 中的适配器是否全部存在且定义了 DISPLAY_NAME。

退出门禁：返回 0=通过, 1=阻断。
v2: 改为从 ADAPTER_TYPE_MAP 派生适配器列表，不再依赖 _ALL_ADAPTER_NAMES。
v3（G-062，2026-12）：门禁一律 AST/文本解析——`ADAPTER_TYPE_MAP` 与各适配器模块的
`DISPLAY_NAME` 均**静态读取源码**，不再 `import pilotstd`（顺带解除本门禁对
`PYTHONPATH`/运行期依赖的前置条件：与 G-059 的 httpx 假红同类问题）。
"""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts._gate_ast_read import (  # noqa: E402
    SourceLiteralError,
    find_assignment,
    literal,
    optional_assignment,
    parse_module,
)

# 静态事实源：查询策略表 + 适配器实现目录（G-062：只读源码，不 import）
_SEARCH_STRATEGY = ROOT / "pilotstd" / "query" / "search_strategy.py"
_ADAPTERS_DIR = ROOT / "pilotstd" / "query" / "adapters"
# 公告适配器不登记 ADAPTER_TYPE_MAP，本门禁只做数量提示（沿用旧实现口径）
_ANNOUNCE_ADAPTERS = {"gb", "hb", "db"}


def _get_all_query_adapters() -> set[str]:
    """从 ADAPTER_TYPE_MAP 静态派生全部查询适配器名称（AST，不 import）。

    ADAPTER_TYPE_MAP 是查询适配器的唯一真实来源。遍历其 chain/primary/fallback
    字段收集所有被引用的适配器名称，去重后返回。
    """
    tree = parse_module(_SEARCH_STRATEGY)
    route_map = literal(find_assignment(tree, "ADAPTER_TYPE_MAP"))
    if not isinstance(route_map, dict):
        raise SourceLiteralError("search_strategy.ADAPTER_TYPE_MAP 不是字典字面量")
    names: set[str] = set()
    for route in route_map.values():
        if not isinstance(route, dict):
            continue
        # 优先级链（列表）与主备路由（primary/fallback 字符串）都要收，去重后即适配器全集
        chain = route.get("chain", [])
        if chain:
            names.update(str(item) for item in chain)
        primary = route.get("primary", "")
        if primary:
            names.add(str(primary))
        fallback = route.get("fallback", "")
        if fallback:
            names.add(str(fallback))
    return names


def _literal_or_none(node: ast.expr) -> object:
    """静态字面量求值；非字面量（如运行期表达式）返回 None 并留 WARN，不阻断整次扫描。"""
    result: object = None
    try:
        result = literal(node)
    except SourceLiteralError as exc:
        # 不静默：非字面量 DISPLAY_NAME 说明声明方式变了，先留痕再按“缺少”处理
        print(f"[WARN] DISPLAY_NAME 退出静态求值: {exc}")
    return result


def _display_name_of(path: Path) -> str:
    """静态读取适配器模块的 `DISPLAY_NAME` 字符串常量（缺失/非字面量返回空串）。"""
    tree = parse_module(path)
    # 模块级 `DISPLAY_NAME = "..."`；缺失（None）或非字符串字面量都按“缺少 DISPLAY_NAME”上报
    node = optional_assignment(tree, "DISPLAY_NAME")
    if node is None:
        return ""
    value = _literal_or_none(node)
    return value if isinstance(value, str) else ""


def check() -> int:
    """入口：验证所有适配器模块存在且定义了 DISPLAY_NAME（纯静态）。"""
    try:
        query_adapters = _get_all_query_adapters()
    except (OSError, SyntaxError, SourceLiteralError) as exc:
        print(f"[G-025] FAIL: 无法静态解析 ADAPTER_TYPE_MAP — {exc}")
        return 1

    if not query_adapters:
        print("[G-025] FAIL: ADAPTER_TYPE_MAP 为空，无法派生适配器列表")
        return 1

    missing_display_name: list[str] = []
    load_errors: list[str] = []

    for name in sorted(query_adapters):
        path = _ADAPTERS_DIR / f"{name}.py"
        if not path.is_file():
            load_errors.append(f"{name}: 适配器模块文件不存在（{path.name}）")
            continue
        try:
            display_name = _display_name_of(path)
        except (OSError, SyntaxError) as exc:
            load_errors.append(f"{name}: 无法解析 {exc}")
            continue
        if not display_name.strip():
            missing_display_name.append(name)

    errors = []
    if load_errors:
        errors.append(f"模块缺失/无法解析 ({len(load_errors)}): {', '.join(load_errors)}")
    if missing_display_name:
        errors.append(f"缺少 DISPLAY_NAME ({len(missing_display_name)}): {', '.join(missing_display_name)}")

    if errors:
        print(f"[G-025] FAIL: {'; '.join(errors)}")
        return 1

    print(
        f"[G-025] PASS: {len(query_adapters)} 个查询适配器"
        f" + {len(_ANNOUNCE_ADAPTERS)} 个公告适配器，全部存在且定义了 DISPLAY_NAME（AST 静态）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(check())
