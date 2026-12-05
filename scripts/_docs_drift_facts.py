#!/usr/bin/env python3
"""G-052 文档漂移门禁的事实源静态读取（G-062：门禁不得运行期 import 被测业务代码）。

从 `scripts/check_docs_drift.py` 拆出（G-010 规模控制）：i18n 叶子键 / 监控默认键 /
配置键 / 通知事件键 / 状态枚举值——全部 **AST/文本静态读取**，不 import `pilotstd`。
本模块只依赖标准库与本目录 `_gate_ast_read`，供 `check_docs_drift.py` 组装 facts。
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

from scripts._gate_ast_read import (
    SourceLiteralError,
    enum_string_values,
    find_assignment,
    literal,
    module_string_constants,
    parse_module,
    string_sequence,
)

# 默认以仓库根为事实源根；函数都接受 root 参数，受控测试可指向临时树
ROOT = Path(__file__).resolve().parent.parent


def i18n_keys(root: Path = ROOT) -> set[str]:
    """收集三语 JSON 的全部叶子键，用于把“文案键”与“配置键”区分开。"""
    # 三语 JSON 按「点分叶子键」展开，用于区分文案键与配置键
    keys: set[str] = set()
    for path in (root / "pilotstd" / "i18n").glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"[WARN] i18n 文件读取失败，跳过该文件: {path}: {e}", file=sys.stderr)
            continue
        stack = [(None, data)]
        while stack:
            prefix, node = stack.pop()
            if isinstance(node, dict):
                for key, value in node.items():
                    stack.append(((prefix + "." if prefix else "") + key, value))
            elif prefix:
                keys.add(prefix)
    return keys


def monitor_default_keys(root: Path = ROOT) -> set[str]:
    """从 `pilotstd/monitor/config.py::DEFAULTS` 静态提取 DB 侧配置键（`monitor.*`）。

    文件监控配置存在数据库 `cache_config` 表，不在 `ConfigManager` 的 JSON 配置里；
    若只把 `FACTORY_DEFAULTS` 当事实源，一旦 `monitor` 命名空间被登记，
    历史文档里的 `monitor.*` 会被误报为"未知配置键"（2026-11-29 实测 7 处）。
    用 AST 读取而非 import：该包入口会拉起 watchdog 调度链路，门禁不应依赖运行时组件。
    """
    config_py = root / "pilotstd" / "monitor" / "config.py"
    try:
        tree = ast.parse(config_py.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as e:
        print(f"[WARN] monitor 配置默认值读取失败，跳过该来源: {e}", file=sys.stderr)
        return set()
    # monitor 配置是 DB 侧（cache_config 表），不参与 ConfigManager 的 JSON 默认值
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "DEFAULTS" for t in node.targets):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError) as e:
                print(f"[WARN] monitor.DEFAULTS 无法静态求值，跳过该来源: {e}", file=sys.stderr)
                return set()
            if isinstance(value, dict):
                return {f"monitor.{key}" for key in value}
    return set()


def subscription_rule_keys(root: Path = ROOT) -> set[str]:
    """复算 `FACTORY_DEFAULTS` 里由事件规格派生的订阅规则键。

    源码写法（defaults.py）：
    `**{f"notification.rules.{s.key}": list(s.default_channels) for s in EVENT_SPECS if s.default_channels}`
    等价语义 = 「default_channels 非空的事件」各一个 `notification.rules.<key>`。这里静态读取
    `event_spec_data.py::EVENT_SPECS` 的 `key` / `default_channels` 字面量复算（不 import）。
    """
    tree = parse_module(root / "pilotstd" / "core" / "notification" / "event_spec_data.py")
    node = find_assignment(tree, "EVENT_SPECS")
    if not isinstance(node, (ast.Tuple, ast.List)):
        raise SourceLiteralError("event_spec_data.EVENT_SPECS 不是元组/列表字面量")
    # 事件规格是订阅规则键的唯一声明源：default_channels 非空才生成 notification.rules.<key>
    keys: set[str] = set()
    for element in node.elts:
        if not (
            isinstance(element, ast.Call)
            and isinstance(element.func, ast.Name)
            and element.func.id == "EventSpec"
        ):
            raise SourceLiteralError("EVENT_SPECS 含非 EventSpec(...) 元素")
        kwargs = {kw.arg: kw.value for kw in element.keywords if kw.arg}
        if "key" not in kwargs or "default_channels" not in kwargs:
            raise SourceLiteralError("EventSpec 缺少 key/default_channels 关键字实参")
        event_key = literal(kwargs["key"])
        channels = literal(kwargs["default_channels"])
        if not isinstance(event_key, str) or not isinstance(channels, (tuple, list)):
            raise SourceLiteralError(f"EventSpec({event_key!r}) 的 key/default_channels 不是字面量")
        if channels:
            keys.add(f"notification.rules.{event_key}")
    return keys


def config_keys(root: Path = ROOT) -> set[str]:
    """AST 读取配置键事实源（G-062：门禁不得运行期 import 被测业务代码）。

    等价于旧实现的 `from pilotstd.core.config.defaults import FACTORY_DEFAULTS` +
    `from ...scope import SYSTEM_KEYS/SYSTEM_PREFIXES/USER_KEYS/USER_PREFIXES`：只读源码常量。
    """
    defaults_tree = parse_module(root / "pilotstd" / "core" / "config" / "defaults.py")
    node = find_assignment(defaults_tree, "FACTORY_DEFAULTS")
    if not isinstance(node, ast.Dict):
        raise SourceLiteralError("config.defaults.FACTORY_DEFAULTS 不是字典字面量")
    # 字典字面量键 = 出厂默认配置键；`**{...}` 展开（订阅规则）单独复算
    keys: set[str] = set()
    for key in node.keys:
        if key is None:
            continue  # `**{...}` 展开：由 `subscription_rule_keys()` 按声明源复算，不猜
        key_value = literal(key)
        if not isinstance(key_value, str):
            raise SourceLiteralError("FACTORY_DEFAULTS 含非字符串字面量键")
        keys.add(key_value)
    keys |= subscription_rule_keys(root)
    try:
        # scope.py 是通知配置分层归属的声明源：精确键 + 前缀（旧实现按 `{p}x` 表示“该前缀全体”）
        scope_tree = parse_module(root / "pilotstd" / "core" / "config" / "scope.py")
        keys |= set(string_sequence(scope_tree, "SYSTEM_KEYS"))
        keys |= set(string_sequence(scope_tree, "USER_KEYS"))
        prefixes = string_sequence(scope_tree, "SYSTEM_PREFIXES")
        prefixes += string_sequence(scope_tree, "USER_PREFIXES")
        keys |= {f"{p}x" for p in prefixes}
    except (OSError, SyntaxError, SourceLiteralError) as e:
        # 可选来源不可用时少收一批配置键 → 留痕，否则漂移会静默少报（与旧 import 版同口径）
        print(f"[WARN] 配置键来源不可用，跳过该检查项: {e}", file=sys.stderr)
    return keys


def event_keys(root: Path = ROOT) -> set[str]:
    """AST 读取通知事件键：`ALL_EVENTS = [EventDef(EVENT_X), EventDef("literal"), ...]`。"""
    tree = parse_module(root / "pilotstd" / "core" / "notification" / "events.py")
    constants = module_string_constants(tree)
    node = find_assignment(tree, "ALL_EVENTS")
    if not isinstance(node, ast.List):
        raise SourceLiteralError("events.ALL_EVENTS 不是列表字面量")
    # ALL_EVENTS 元素固定为 EventDef(<字面量 string> 或 <模块常量名>)
    keys: set[str] = set()
    for element in node.elts:
        if not (
            isinstance(element, ast.Call)
            and isinstance(element.func, ast.Name)
            and element.func.id == "EventDef"
            and element.args
        ):
            raise SourceLiteralError(f"ALL_EVENTS 含非 EventDef(...) 元素: {ast.unparse(element)[:60]}")
        argument = element.args[0]
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            keys.add(argument.value)
        elif isinstance(argument, ast.Name) and argument.id in constants:
            keys.add(constants[argument.id])
        else:
            raise SourceLiteralError(f"EventDef 参数无法静态求值: {ast.unparse(argument)[:60]}")
    return keys


def status_values(root: Path = ROOT) -> set[str]:
    """AST 读取 `pilotstd.core.status.Status` 的字符串成员值（等价 `{s.value for s in Status}`）。"""
    tree = parse_module(root / "pilotstd" / "core" / "status.py")
    return enum_string_values(tree, "Status")
