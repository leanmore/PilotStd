#!/usr/bin/env python3
"""A-3：`channel_spec.schema` 与各渠道 `get_config_schema()` 互证门禁。

比较四件事（逐字段）：
- 键集合一致；
- `required` 一致；
- `secret` 与 spec 的 `password` 一致；
- 渠道类存在且其 `get_config_schema()` 可静态判定。

G-062（2026-12）整改：本门禁**不得运行期 import 被测业务代码**，因此不再
`from pilotstd.core.notification.channel_spec import CHANNEL_SPECS` / `from pilotstd.i18n import t`，
改为 AST 静态读取：

- `channel_spec_data.py::CHANNEL_SPECS` 的声明字面量（name/module/cls_name/fields 的
  name/required/password）——这是 schema 的**期望值**（等价旧 `legacy_schema(spec, t)`，
  label 不参与比较，故 i18n 不再需要）；
- `manager.py::_CHANNEL_CLASSES` 必须仍由 `CHANNEL_SPECS` 派生（否则静态互证的前提失效）；
- 各 `channels/<module>.py` 的渠道类：类存在、`name` 属性为声明名的字面量、
  `get_config_schema()` 返回 `legacy_schema(spec_for(self.name), t)`（由 spec 派生 ⇒ 与期望
  同源）或可静态比对的字面量字典——字面量字典逐键比 required/secret。
"""

import ast
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts._gate_ast_read import (  # noqa: E402
    SourceLiteralError,
    class_methods,
    find_assignment,
    literal,
    parse_module,
)

# 事实源：spec 声明在 channel_spec_data.py；实现类在 channels/<module>.py（G-062 只读源码）
SPEC_FILE = ROOT / "pilotstd" / "core" / "notification" / "channel_spec_data.py"
MANAGER_FILE = ROOT / "pilotstd" / "core" / "notification" / "manager.py"
CHANNELS_DIR = ROOT / "pilotstd" / "core" / "notification" / "channels"


def _raw_keyword_nodes(call: ast.Call, where: str) -> dict[str, ast.expr]:
    """取 `Foo(name=..., ...)` 的关键字实参 AST 节点（**不**预先求值嵌套调用）。"""
    # 只保留关键字实参：位置实参在 ChannelSpec/FieldSpec 里不存在，出现即视为结构变化

    kwargs: dict[str, ast.expr] = {}
    for keyword in call.keywords:
        if keyword.arg is None:
            raise SourceLiteralError(f"{where}: 含 ** 解包实参，无法静态判定")
        kwargs[keyword.arg] = keyword.value
    return kwargs


def _as_str(value: Any, where: str) -> str:
    if not isinstance(value, str):
        raise SourceLiteralError(f"{where} 不是字符串字面量")
    return value


def _as_bool(value: Any, where: str) -> bool:
    if not isinstance(value, bool):
        raise SourceLiteralError(f"{where} 不是布尔字面量")
    return value


def parse_specs(path: Path | None = None) -> list[dict[str, Any]]:
    """静态解析 `CHANNEL_SPECS` 声明，返回 [{name, module, cls_name, fields:[{name,required,password}]}]。"""
    tree = parse_module(path or SPEC_FILE)
    node = find_assignment(tree, "CHANNEL_SPECS")
    if not isinstance(node, (ast.Tuple, ast.List)):
        raise SourceLiteralError("channel_spec_data.CHANNEL_SPECS 不是元组/列表字面量")
    # 逐渠道读声明：name/module/cls_name 是字符串常量，fields 是 FieldSpec(...) 元组
    specs: list[dict[str, Any]] = []
    for element in node.elts:
        if not (
            isinstance(element, ast.Call)
            and isinstance(element.func, ast.Name)
            and element.func.id == "ChannelSpec"
        ):
            raise SourceLiteralError("CHANNEL_SPECS 含非 ChannelSpec(...) 元素")
        keyword_nodes = _raw_keyword_nodes(element, "ChannelSpec")
        fields_node = keyword_nodes.get("fields")
        if not isinstance(fields_node, (ast.Tuple, ast.List)):
            raise SourceLiteralError("ChannelSpec.fields 不是元组/列表字面量")
        # 逐字段读 name/required/password（这三项决定 legacy_schema 的键与两项布尔语义）
        fields: list[dict[str, Any]] = []
        for field_element in fields_node.elts:
            if not (
                isinstance(field_element, ast.Call)
                and isinstance(field_element.func, ast.Name)
                and field_element.func.id == "FieldSpec"
            ):
                raise SourceLiteralError("ChannelSpec.fields 含非 FieldSpec(...) 元素")
            field_nodes = _raw_keyword_nodes(field_element, "FieldSpec")
            fields.append(
                {
                    "name": _as_str(literal(field_nodes["name"]), "FieldSpec.name"),
                    "required": _as_bool(
                        literal(field_nodes["required"]) if "required" in field_nodes else False,
                        "FieldSpec.required",
                    ),
                    "password": _as_bool(
                        literal(field_nodes["password"]) if "password" in field_nodes else False,
                        "FieldSpec.password",
                    ),
                }
            )
        specs.append(
            {
                "name": _as_str(literal(keyword_nodes["name"]), "ChannelSpec.name"),
                "module": _as_str(literal(keyword_nodes["module"]), "ChannelSpec.module"),
                "cls_name": _as_str(literal(keyword_nodes["cls_name"]), "ChannelSpec.cls_name"),
                "fields": fields,
            }
        )
    return specs


def _is_legacy_schema_return(value: ast.expr) -> bool:
    """`return legacy_schema(spec_for(self.name), t)` ⇒ schema 由 spec 派生。"""
    # 派生形态：键/required/secret 与 spec 同源，故期望值即实际值，无需再比字面量

    return (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "legacy_schema"
    )


def _name_property_value(method: ast.FunctionDef | None) -> str | None:
    """取渠道类 `name` 属性返回的字符串字面量（非字面量返回 None）。"""
    # name 不对会导致运行期 spec_for(self.name) 抛 KeyError，因此必须静态核对

    if method is None:
        return None
    for node in ast.walk(method):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Constant):
            if isinstance(node.value.value, str):
                return node.value.value
    return None


def _literal_schema(method: ast.FunctionDef) -> dict[str, dict[str, bool]] | None:
    """`get_config_schema()` 直接返回字面量字典时，静态构造 {字段: {required, secret}}。"""
    # 兼容旧式字面量返回：只取 return 里的字典字面量，逐键归一为 required/secret 两个布尔

    for node in ast.walk(method):
        if not (isinstance(node, ast.Return) and isinstance(node.value, ast.Dict)):
            continue
        try:
            returned = literal(node.value)
        except SourceLiteralError as exc:
            print(f"[WARN] get_config_schema() 返回字典无法静态求值: {exc}", file=sys.stderr)
            return None
        if not isinstance(returned, dict):
            return None
        schema: dict[str, dict[str, bool]] = {}
        for key, value in returned.items():
            if not isinstance(value, dict):
                return None
            schema[str(key)] = {
                "required": bool(value.get("required")),
                "secret": bool(value.get("secret")),
            }
        return schema
    return None


def _class_info(channels_dir: Path, spec: dict[str, Any]) -> dict[str, Any]:
    """静态解析一个渠道类的 name 属性与 get_config_schema()，返回互证所需信息。"""
    # 实现类按 spec 的 module/cls_name 定位：文件缺失/类缺失即等价旧实现的 channel_class 解析失败
    path = channels_dir / f"{spec['module']}.py"
    if not path.is_file():
        return {"missing": f"渠道模块文件不存在（{path.name}）"}
    methods = class_methods(parse_module(path), spec["cls_name"])
    name_value = _name_property_value(methods.get("name"))
    if name_value != spec["name"]:
        return {"missing": f"get_config_schema() 调用失败: 渠道类 name={name_value!r} != 声明 {spec['name']!r}"}
    method = methods.get("get_config_schema")
    if method is None:
        return {"missing": "get_config_schema() 缺失"}
    if any(
        isinstance(node, ast.Return) and node.value is not None and _is_legacy_schema_return(node.value)
        for node in ast.walk(method)
    ):
        return {"derived": True}
    schema = _literal_schema(method)
    if schema is None:
        return {"missing": "无法静态判定 get_config_schema() 返回（需 legacy_schema(...) 或字面量字典）"}
    return {"derived": False, "schema": schema}


def load_channel_classes(root: Path, specs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """逐渠道静态解析实现类信息（键=渠道名）；不 import 任何渠道实现。"""
    # channels_dir 与 spec.module 一一对应；解析失败记成 missing，由 collect_mismatches 统一上报

    channels_dir = root / "pilotstd" / "core" / "notification" / "channels"
    classes: dict[str, dict[str, Any]] = {}
    for spec in specs:
        try:
            classes[spec["name"]] = _class_info(channels_dir, spec)
        except (OSError, SyntaxError, SourceLiteralError) as exc:
            classes[spec["name"]] = {"missing": f"渠道类无法静态解析（{exc}）"}
    return classes


def check_manager_derivation(root: Path) -> str | None:
    """校验 `manager._CHANNEL_CLASSES` 仍由 `CHANNEL_SPECS` 派生（静态互证的前提）。"""
    # 期望形态：{s.name: channel_class(s) for s in CHANNEL_SPECS}；变形态则本门禁的静态假设失效

    path = root / "pilotstd" / "core" / "notification" / "manager.py"
    try:
        node = find_assignment(parse_module(path), "_CHANNEL_CLASSES")
    except (OSError, SyntaxError, SourceLiteralError) as exc:
        return f"manager._CHANNEL_CLASSES 无法静态读取: {exc}"
    if not isinstance(node, ast.DictComp):
        return "manager._CHANNEL_CLASSES 不再由 CHANNEL_SPECS 派生（门禁无法静态互证）"
    generators = node.generators
    if not generators or not isinstance(generators[0].iter, ast.Name):
        return "manager._CHANNEL_CLASSES 推导式结构不符合预期（门禁无法静态互证）"
    if generators[0].iter.id != "CHANNEL_SPECS":
        return "manager._CHANNEL_CLASSES 的迭代源不再是 CHANNEL_SPECS（门禁无法静态互证）"
    value = node.value
    if not (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "channel_class"):
        return "manager._CHANNEL_CLASSES 不再经由 channel_class(spec) 解析实现类（门禁无法静态互证）"
    return None


def _expected_schema(spec: dict[str, Any]) -> dict[str, dict[str, bool]]:
    """由 spec 字段派生期望 schema（等价旧 `legacy_schema(spec, t)` 的 required/secret）。"""
    return {
        field["name"]: {"required": field["required"], "secret": field["password"]}
        for field in spec["fields"]
    }


def collect_mismatches(
    specs: list[dict[str, Any]] | None = None,
    classes: dict[str, dict[str, Any]] | None = None,
    root: Path | None = None,
) -> list[str]:
    """逐渠道比对 spec 派生 schema 与渠道类自述 schema，返回问题清单。"""
    # 先取「期望」（spec 派生）与「实际」（渠道类自述）两侧，再逐渠道逐字段比对
    specs = specs if specs is not None else parse_specs()
    classes = classes if classes is not None else load_channel_classes(root or ROOT, specs)
    problems: list[str] = []
    for spec in specs:
        name = spec["name"]
        info = classes.get(name)
        if info is None:
            problems.append(f"{name}: 渠道类缺失")
            continue
        if info.get("missing"):
            problems.append(f"{name}: {info['missing']}")
            continue
        expected = _expected_schema(spec)
        if info.get("derived"):
            continue  # 由 spec 派生 ⇒ 键/required/secret 与 expected 同源
        actual = info.get("schema") or {}
        if set(actual) != set(expected):
            problems.append(
                f"{name}: 键集合不一致 actual={sorted(actual)} expected={sorted(expected)}"
            )
            continue
        for key, exp in expected.items():
            act = actual[key]
            if bool(act.get("required")) != bool(exp.get("required")):
                problems.append(f"{name}.{key}: required 不一致")
            if bool(act.get("secret")) != bool(exp.get("secret")):
                problems.append(f"{name}.{key}: secret/password 不一致")
    return problems


def main() -> int:
    # 门禁入口：无差异返回 0，有差异打印并返回 1
    try:
        specs = parse_specs()
        problems = collect_mismatches(specs=specs)
    except (OSError, SyntaxError, SourceLiteralError) as exc:
        print(f"[FAIL] 门禁无法判定（静态解析失败）: {exc}", file=sys.stderr)
        return 2
    manager_problem = check_manager_derivation(ROOT)
    if manager_problem:
        problems.append(manager_problem)
    if problems:
        for problem in problems:
            print(f"[FAIL] {problem}")
        return 1
    print(f"[PASS] {len(specs)} 个渠道 schema 与 get_config_schema() 一致（AST 静态）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
