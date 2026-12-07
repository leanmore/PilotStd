#!/usr/bin/env python3
"""G-059 站点能力书一致性门禁：能力书 ↔ 适配器注册表 ↔ BaseAdapter 类属性三方对齐。

## 背景（2026-12-04，v0.266.0 能力书 v3）

`config/site_capabilities.yaml` 被 Web（路由/聚合）与 Win（聚合窗口打包）共用，但 v2 只有 4 个
能力字段，且无门禁核对「24 个生产适配器 ↔ 能力书 ↔ `BaseAdapter` 类属性」。v3 把三条硬约束
钉死：站点集 24/24、每站点 v3 必填字段齐全（值可 `unknown`，**不许缺省**）、
`supports_replaces_detail` 逐站等于类属性。

## 为什么用 AST 静态读取（2026-12-04 PR #155 真实红）

初版 `from pilotstd.query.adapters.registry import ALL_ADAPTERS` 在 CI `repo-compliance`
作业报 `No module named 'httpx'`（该作业无网络库依赖）→ exit 2，把「环境缺依赖」误判成
「能力书不一致」。本版**只读源码 AST、不 import 任何 pilotstd/adapter/网络库**：
registry.py 的 `ALL_ADAPTERS` 字典字面量取 `site_id → 类名`；各 adapter 模块的类定义取
`supports_replaces_detail`（无声明取 base.py 的 `BaseAdapter` 默认值）。静态解析失败
（文件缺失/形态异常/类找不到/属性非字面量布尔）→ exit 2 并逐条打印，**不静默放行**。

## 判定口径

1. `schema_version` 为字符串且 3.x；
2. `book_version` 必填、字符串 `YYYYMMDD.N` 且日期真实存在（N≥1）；v3 schema 向后兼容不变；
3. YAML 站点集 == `ALL_ADAPTERS` 键集（缺/多/未知/重复均阻断）；
4. v3 必填字段齐全（classification/capabilities/constraints/status；`measured_at` 未测为 null）；
5. `supports_replaces_detail` 逐站等于适配器类属性；枚举/类型/`supported_code_systems` 覆盖合法；
6. `measurement_status=measured` 时必须有 `measured_at` 且 `sample_size>0`；测量块
   `measurement_a`/`measurement_b`（v0.272.0，按时间较早/较晚）必须存在且结构合法，
   `a.finished_at <= b.finished_at`；旧字段 `measurement_round1/2` 视为未迁移；
7. `site_id` 不得重复。

> `book_version` 是文件版本契约（容器启动按它比较镜像/卷）；缺省只在**旧卷**上容忍
> （`docker/bootstrap_capabilities.py` 按 0 处理，不拒绝启动），仓库能力书必须携带。

## 用法

```bash
python scripts/check_site_capabilities.py                # 门禁（check_all.sh --fast / CI）
python scripts/check_site_capabilities.py --yaml <path>  # 指定能力书（受控测试/排障）
```

退出码：0 = 通过；1 = 有违规（逐条打印）；2 = 能力书/源码静态解析失败（无法判定）。
"""

from __future__ import annotations

import argparse
import ast
import logging
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]  # PyYAML 无类型存根，项目未引入 types-PyYAML

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_YAML = ROOT / "config" / "site_capabilities.yaml"
DEFAULT_ADAPTERS_DIR = ROOT / "pilotstd" / "query" / "adapters"
logger = logging.getLogger("check_site_capabilities")

# 测量块校验为拆分件（G-010）：主文件只保留门禁编排/能力字段校验
sys.path.insert(0, str(Path(__file__).resolve().parent))
from site_capability_measurement_check import check_measurement_blocks  # noqa: E402

#: 允许的能力书版本主前缀（v3 起扩展字段；旧读取方只读 v2 旧字段，向后兼容）
SCHEMA_MAJOR = "3."

#: book_version 形态：`YYYYMMDD.N`（N 从 1 起；与 docker/bootstrap_capabilities.py 同一契约）
BOOK_VERSION_RE = re.compile(r"^(\d{8})\.(\d+)$")

#: 枚举取值（unknown 一律合法：能力值允许「未确认」，但字段不许缺省）
RELIABILITY_VALUES = {"unknown", "low", "medium", "high"}
AUTH_VALUES = {"none", "cookie", "token", "cookie+token", "unknown"}
ANTI_CRAWL_VALUES = {"none", "cookie", "token", "session", "unknown"}
MEASUREMENT_VALUES = {"measured", "declared", "unknown"}
QUERY_MODE_KEYS = ("number", "name", "aggregate")

#: supports_replaces_detail 在适配器类/基类中的属性名
REPLACES_ATTR = "supports_replaces_detail"

#: supported_types → 标准体系 的归一化映射（行业代号族统一记「行业标准」）
SYSTEM_MAP = {
    "GB": "GB",
    "GB/T": "GB",
    "GB/Z": "GB",
    "DB": "DB",
    "T/": "T/",
    "ISO": "ISO",
    "IEC": "IEC",
    "IEEE": "IEEE",
    "API": "API",
    "ASME": "ASME",
    "JJG": "JJG",
    "JJF": "JJF",
    "CECS": "CECS",
}
INDUSTRY_CODES = {
    "SH", "NB", "HG", "JB", "YB", "SY", "CB", "QB", "FZ", "DL", "NB/T", "DL/T",
    "YD", "SJ", "JT", "JTG", "JTS", "HJ", "DZ", "TD", "TB", "WW",
}  # fmt: skip
ALLOWED_SYSTEMS = set(SYSTEM_MAP.values()) | {"行业标准"}

#: v3 必填字段（路径按段表示；测量日期例外：未测即空）
REQUIRED_SCALARS: tuple[tuple[str, ...], ...] = (
    ("classification", "level1"),
    ("classification", "level2"),
    ("capabilities", "supported_types"),
    ("capabilities", "industries"),
    ("capabilities", "is_international"),
    ("capabilities", "search_reliability"),
    ("capabilities", "query_modes"),
    ("capabilities", "name_search"),
    ("capabilities", "supports_replaces_detail"),
    ("capabilities", "supports_download"),
    ("capabilities", "supported_code_systems"),
    ("capabilities", "auth"),
    ("constraints", "batch_limit"),
    ("constraints", "rate_limit"),
    ("constraints", "concurrency"),
    ("constraints", "timeout_seconds"),
    ("constraints", "anti_crawl"),
    ("status", "historical_hit_rate"),
    ("status", "measurement_status"),
    ("status", "sample_size"),
    ("notes",),
)

#: rate_limit 子字段（v3 必填；值来自 site_config 画像，缺省视为能力书不完整）
RATE_LIMIT_KEYS = ("min_interval_seconds", "daily_limit", "per_round_limit", "cooldown_seconds")


# ── 源码静态读取（语法树解析，不导入任何业务包/网络库）────────────────────────


def _parse_ast(path: Path) -> ast.Module:
    """读源码并解析 AST（解析失败向上抛，由调用方转成「无法判定」）。"""
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def parse_registry(registry_path: Path) -> dict[str, str]:
    """解析 registry.py 的 `ALL_ADAPTERS` 字典字面量，返回 `site_id → 类名`。

    只接受 `ALL_ADAPTERS = { "site": ClassName, ... }` / 带类型注解的同一形态；
    值必须是裸名字（`ast.Name`），否则视为静态解析失败（无法确认类属性归属）。
    """
    tree = _parse_ast(registry_path)
    value: ast.expr | None = None
    for node in tree.body:
        targets: list[ast.expr] = []
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            targets = [node.target]
        elif isinstance(node, ast.Assign):
            targets = list(node.targets)
        if not any(isinstance(t, ast.Name) and t.id == "ALL_ADAPTERS" for t in targets):
            continue
        value = node.value
    if value is None:
        raise ValueError(f"{registry_path.name} 中未找到 ALL_ADAPTERS 赋值")
    if not isinstance(value, ast.Dict):
        raise ValueError("ALL_ADAPTERS 必须是字典字面量（无法静态读取动态构造）")

    mapping: dict[str, str] = {}
    for key_node, value_node in zip(value.keys, value.values):
        if not isinstance(key_node, ast.Constant) or not isinstance(key_node.value, str):
            raise ValueError(f"ALL_ADAPTERS 键必须是字符串字面量（当前 {ast.dump(key_node)[:60]}）")
        if not isinstance(value_node, ast.Name):
            raise ValueError(f"ALL_ADAPTERS[{key_node.value!r}] 必须是裸类名（当前 {ast.dump(value_node)[:60]}）")
        site_id = key_node.value
        if site_id in mapping:
            raise ValueError(f"ALL_ADAPTERS 键重复: {site_id}")
        mapping[site_id] = value_node.id
    if not mapping:
        raise ValueError("ALL_ADAPTERS 字典为空")
    return mapping


def _class_attr_bool(class_node: ast.ClassDef, attr: str) -> bool | None:
    """在类体内查找 `attr = True/False` / `attr: bool = True/False`；无声明返回 None。

    非字面量布尔（变量/表达式）无法静态确认 → 抛 ValueError（不猜测）。
    """
    for stmt in class_node.body:
        target: ast.expr | None = None
        value: ast.expr | None = None
        if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
            target, value = stmt.target, stmt.value
        elif isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            target, value = stmt.targets[0], stmt.value
        if not (isinstance(target, ast.Name) and target.id == attr):
            continue
        if isinstance(value, ast.Constant) and isinstance(value.value, bool):
            return value.value
        raise ValueError(f"类 {class_node.name} 的 {attr} 不是字面量布尔（无法静态确认）")
    return None


def parse_base_default(base_path: Path) -> bool:
    """读取 `BaseAdapter.supports_replaces_detail` 默认值；无声明按 False（Python 类属性默认）。"""
    tree = _parse_ast(base_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "BaseAdapter":
            declared = _class_attr_bool(node, REPLACES_ATTR)
            return bool(declared) if declared is not None else False
    raise ValueError(f"{base_path.name} 中未找到 class BaseAdapter")


def parse_adapter_flags(adapters_dir: Path, base_default: bool) -> dict[str, bool]:
    """扫描适配器目录所有 `.py` 的类定义，返回 `类名 → supports_replaces_detail`。"""
    flags: dict[str, bool] = {}
    files = sorted(p for p in adapters_dir.glob("*.py") if p.name != "__init__.py")
    if not files:
        raise ValueError(f"适配器目录为空: {adapters_dir}")
    for path in files:
        tree = _parse_ast(path)
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            declared = _class_attr_bool(node, REPLACES_ATTR)
            flag = base_default if declared is None else declared
            if flags.get(node.name, flag) != flag:
                raise ValueError(f"类名 {node.name} 在多处声明且 supports_replaces_detail 冲突")
            flags[node.name] = flag
    return flags


def load_expected(
    registry_path: Path | None = None,
    adapters_dir: Path | None = None,
) -> tuple[dict[str, bool], list[str]]:
    """静态读取「站点 → supports_replaces_detail 期望值」；返回 (期望值, 错误列表)。

    不 import 任何 `pilotstd`/adapter/网络库：registry.py 只解析 `ALL_ADAPTERS` 字面量，
    类属性从各 adapter 模块源码读取，基类默认值从 base.py 读取。
    """
    adapters_dir = adapters_dir or DEFAULT_ADAPTERS_DIR
    registry_path = registry_path or adapters_dir / "registry.py"
    errors: list[str] = []
    try:
        base_default = parse_base_default(adapters_dir / "base.py")
        registry = parse_registry(registry_path)
        flags = parse_adapter_flags(adapters_dir, base_default)
    except (OSError, SyntaxError, ValueError) as exc:
        return {}, [f"源码静态解析失败: {exc}"]

    expected: dict[str, bool] = {}
    for site_id, class_name in registry.items():
        if class_name not in flags:
            errors.append(f"注册表站点 {site_id} 的类 {class_name} 在适配器源码中未找到")
            continue
        expected[site_id] = flags[class_name]
    return expected, errors


# ── 能力书校验（纯数据，不依赖上面的静态读取）──────────────────────────────


def normalize_systems(types: list[Any]) -> list[str]:
    """把 `supported_types` 归一化为标准体系列表（保序去重，供一致性校验）。"""
    systems: list[str] = []
    for raw in types:
        std_type = str(raw)
        mapped = SYSTEM_MAP.get(std_type)
        if mapped is None:
            mapped = "行业标准" if std_type in INDUSTRY_CODES else f"unknown:{std_type}"
        if mapped not in systems:
            systems.append(mapped)
    return systems


def _get(entry: dict[str, Any], path: tuple[str, ...]) -> Any:
    """按字段路径取值；任一层缺失返回 None（由调用方统一判「缺省」）。"""
    current: Any = entry
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def _check_schema_version(data: dict[str, Any], violations: list[str]) -> None:
    """校验 schema_version 为 3.x 字符串。"""
    version = data.get("schema_version")
    if not isinstance(version, str):
        violations.append(f"schema_version 必须是字符串（当前 {version!r}）")
        return
    if not version.startswith(SCHEMA_MAJOR):
        violations.append(f"schema_version={version!r} 非法：本门禁要求 {SCHEMA_MAJOR}x")


def parse_book_version(value: Any) -> tuple[date, int] | None:
    """解析 `YYYYMMDD.N` 能力书版本；非法/日期不存在返回 None（不抛异常）。"""
    if not isinstance(value, str):
        return None
    match = BOOK_VERSION_RE.match(value.strip())
    if not match:
        return None
    try:
        day = date(int(match.group(1)[:4]), int(match.group(1)[4:6]), int(match.group(1)[6:]))
    except ValueError:
        # i18n-allow: 门禁内部诊断日志（非 UI 文案）
        logger.info("book_version 日期非法（按缺失处理）: %r", value)
        return None
    number = int(match.group(2))
    if number < 1:
        return None
    return day, number


def _check_book_version(data: dict[str, Any], violations: list[str]) -> None:
    """校验顶层 `book_version` 必填、`YYYYMMDD.N` 且日期真实存在（N≥1）。"""
    value = data.get("book_version")
    if value is None:
        violations.append("缺顶层 book_version（必填，格式 YYYYMMDD.N）")
        return
    if not isinstance(value, str):
        violations.append(f"book_version 必须是字符串（当前 {value!r}）")
        return
    if parse_book_version(value) is None:
        violations.append(f"book_version={value!r} 非法：必须为 YYYYMMDD.N（真实日期 + N≥1）")


def _check_site_set(
    sites: list[dict[str, Any]], expected: dict[str, bool], violations: list[str]
) -> dict[str, dict[str, Any]]:
    """校验站点集与注册表一致（缺/多/重复），返回 site_id → 条目映射。"""
    by_id: dict[str, dict[str, Any]] = {}
    for site in sites:
        site_id = str(site.get("site_id") or "")
        if not site_id:
            violations.append("存在缺少 site_id 的站点条目")
            continue
        if site_id in by_id:
            violations.append(f"[{site_id}] site_id 重复")
            continue
        by_id[site_id] = site
    for site_id in sorted(set(expected) - set(by_id)):
        violations.append(f"缺站点：注册表有 {site_id}，能力书未声明")
    for site_id in sorted(set(by_id) - set(expected)):
        violations.append(f"多站点/未知站点：能力书声明了 {site_id}，注册表无此适配器")
    return by_id


def _check_required_fields(entry: dict[str, Any], site_id: str, violations: list[str]) -> None:
    """校验 v3 必填字段齐全（值可为 unknown，但 key 不许缺省）。"""
    for path in REQUIRED_SCALARS:
        if _get(entry, path) is None:
            violations.append(f"[{site_id}] 缺 v3 必填字段 {'.'.join(path)}")
    rate_limit = _get(entry, ("constraints", "rate_limit"))
    if isinstance(rate_limit, dict):
        for key in RATE_LIMIT_KEYS:
            if rate_limit.get(key) is None:
                violations.append(f"[{site_id}] 缺 v3 必填字段 constraints.rate_limit.{key}")
    elif rate_limit is not None:
        violations.append(f"[{site_id}] constraints.rate_limit 必须是映射（当前 {type(rate_limit).__name__}）")


def _check_capability_values(entry: dict[str, Any], site_id: str, violations: list[str]) -> None:
    """校验能力字段的枚举/类型与 code_systems 覆盖关系。"""
    caps = entry.get("capabilities") or {}
    reliability = caps.get("search_reliability")
    if reliability not in RELIABILITY_VALUES:
        violations.append(f"[{site_id}] search_reliability={reliability!r} 不在 {sorted(RELIABILITY_VALUES)}")
    auth = caps.get("auth")
    if auth not in AUTH_VALUES:
        violations.append(f"[{site_id}] auth={auth!r} 不在 {sorted(AUTH_VALUES)}")
    for key in ("name_search", "supports_replaces_detail", "is_international"):
        if not isinstance(caps.get(key), bool):
            violations.append(f"[{site_id}] capabilities.{key} 必须是布尔（当前 {caps.get(key)!r}）")
    download = caps.get("supports_download")
    if download not in (True, False, "unknown"):
        violations.append(f"[{site_id}] supports_download 必须是 true/false/unknown（当前 {download!r}）")
    modes = caps.get("query_modes")
    if not isinstance(modes, dict):
        violations.append(f"[{site_id}] capabilities.query_modes 必须是映射")
    else:
        for key in QUERY_MODE_KEYS:
            if not isinstance(modes.get(key), bool):
                violations.append(f"[{site_id}] query_modes.{key} 必须是布尔（当前 {modes.get(key)!r}）")
        extra_modes = sorted(set(modes) - set(QUERY_MODE_KEYS))
        if extra_modes:
            violations.append(f"[{site_id}] query_modes 含未知键 {extra_modes}")
    systems = caps.get("supported_code_systems")
    if not isinstance(systems, list):
        violations.append(f"[{site_id}] supported_code_systems 必须是列表")
        return
    bad = [s for s in systems if s not in ALLOWED_SYSTEMS]
    if bad:
        violations.append(f"[{site_id}] supported_code_systems 含非法体系 {bad}（允许 {sorted(ALLOWED_SYSTEMS)}）")
    types = caps.get("supported_types")
    if isinstance(types, list):
        expected = normalize_systems(types)
        uncovered = [s for s in expected if s not in systems]
        if uncovered:
            violations.append(f"[{site_id}] supported_code_systems 未覆盖 supported_types 推导值 {uncovered}")


def _check_constraints(entry: dict[str, Any], site_id: str, violations: list[str]) -> None:
    """校验 constraints 的数值/枚举口径。"""
    cons = entry.get("constraints") or {}
    batch = cons.get("batch_limit")
    if not isinstance(batch, int) or isinstance(batch, bool) or batch <= 0:
        violations.append(f"[{site_id}] batch_limit 必须是正整数（当前 {batch!r}）")
    timeout = cons.get("timeout_seconds")
    if timeout != "unknown" and (not isinstance(timeout, int) or isinstance(timeout, bool) or timeout <= 0):
        violations.append(f"[{site_id}] timeout_seconds 必须是正整数或 unknown（当前 {timeout!r}）")
    concurrency = cons.get("concurrency")
    if concurrency != "unknown" and (not isinstance(concurrency, int) or isinstance(concurrency, bool)):
        violations.append(f"[{site_id}] concurrency 必须是整数或 unknown（当前 {concurrency!r}）")
    anti = cons.get("anti_crawl")
    if anti not in ANTI_CRAWL_VALUES:
        violations.append(f"[{site_id}] anti_crawl={anti!r} 不在 {sorted(ANTI_CRAWL_VALUES)}")
    rate = cons.get("rate_limit")
    if isinstance(rate, dict):
        for key in ("min_interval_seconds", "cooldown_seconds"):
            value = rate.get(key)
            if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
                violations.append(f"[{site_id}] rate_limit.{key} 必须是非负数（当前 {value!r}）")
        for key in ("daily_limit", "per_round_limit"):
            value = rate.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
                violations.append(f"[{site_id}] rate_limit.{key} 必须是正整数（当前 {value!r}）")


def _check_status(entry: dict[str, Any], site_id: str, violations: list[str]) -> None:
    """校验 status 测量口径（measured 必须有日期与样本量）。"""
    status = entry.get("status") or {}
    rate = status.get("historical_hit_rate")
    if not isinstance(rate, (int, float)) or isinstance(rate, bool) or not 0.0 <= float(rate) <= 1.0:
        violations.append(f"[{site_id}] historical_hit_rate 必须是 0~1（当前 {rate!r}）")
    measurement = status.get("measurement_status")
    if measurement not in MEASUREMENT_VALUES:
        violations.append(f"[{site_id}] measurement_status={measurement!r} 不在 {sorted(MEASUREMENT_VALUES)}")
    sample = status.get("sample_size")
    if not isinstance(sample, int) or isinstance(sample, bool) or sample < 0:
        violations.append(f"[{site_id}] sample_size 必须是非负整数（当前 {sample!r}）")
    measured_at = status.get("measured_at")
    if measurement == "measured":
        if not isinstance(measured_at, str) or not measured_at.strip():
            violations.append(f"[{site_id}] measurement_status=measured 但 measured_at 为空")
        if not isinstance(sample, int) or sample <= 0:
            violations.append(f"[{site_id}] measurement_status=measured 但 sample_size<=0")
    elif measured_at is not None and not isinstance(measured_at, str):
        violations.append(f"[{site_id}] measured_at 必须是 YYYY-MM-DD 字符串或 null")


def _check_replaces_flag(
    entry: dict[str, Any], site_id: str, expected: dict[str, bool], violations: list[str]
) -> None:
    """校验 supports_replaces_detail 与静态读出的类属性一致。"""
    declared = (entry.get("capabilities") or {}).get("supports_replaces_detail")
    if declared is not expected[site_id]:
        violations.append(
            f"[{site_id}] supports_replaces_detail={declared!r} != 适配器类属性={expected[site_id]!r}"
        )


def validate(data: Any, expected: dict[str, bool]) -> list[str]:
    """校验能力书数据，返回违规列表（空列表 = 通过）。

    `expected` 为「站点 → supports_replaces_detail 期望值」；其键集即注册表站点集。
    """
    violations: list[str] = []
    if not isinstance(data, dict):
        return ["能力书根节点必须是映射"]
    _check_schema_version(data, violations)
    _check_book_version(data, violations)
    sites = data.get("sites")
    if not isinstance(sites, list):
        return violations + ["sites 必须是列表"]
    by_id = _check_site_set(sites, expected, violations)
    for site_id, entry in by_id.items():
        _check_required_fields(entry, site_id, violations)
        _check_capability_values(entry, site_id, violations)
        _check_constraints(entry, site_id, violations)
        _check_status(entry, site_id, violations)
        check_measurement_blocks(entry, site_id, violations)
        if site_id in expected:
            _check_replaces_flag(entry, site_id, expected, violations)
    return violations


def main(argv: list[str] | None = None) -> int:
    """CLI 入口：静态读取源码期望值 + 加载能力书 → 校验 → 逐条打印结论。"""
    parser = argparse.ArgumentParser(description="G-059 站点能力书一致性门禁（纯 AST 静态，不 import adapter）")
    parser.add_argument("--yaml", type=Path, default=DEFAULT_YAML, help="能力书路径（默认 config/）")
    parser.add_argument("--adapters-dir", type=Path, default=DEFAULT_ADAPTERS_DIR, help="适配器源码目录")
    args = parser.parse_args(argv)

    if not args.yaml.is_file():
        print(f"[FAIL] 能力书不存在: {args.yaml}", file=sys.stderr)
        return 2
    try:
        data = yaml.safe_load(args.yaml.read_text(encoding="utf-8")) or {}
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
        print(f"[FAIL] 能力书无法解析: {exc}", file=sys.stderr)
        return 2

    expected, static_errors = load_expected(adapters_dir=args.adapters_dir)
    if static_errors:
        print(f"[FAIL] 门禁无法判定（适配器源码静态解析失败 {len(static_errors)} 处）:", file=sys.stderr)
        for item in static_errors:
            print(f"  - {item}", file=sys.stderr)
        return 2

    violations = validate(data, expected)
    if violations:
        print(f"[FAIL] G-059 站点能力书一致性：{len(violations)} 处违规", file=sys.stderr)
        for item in violations:
            print(f"  - {item}", file=sys.stderr)
        print(
            "\n修复：编辑 config/site_capabilities.yaml（v3 必填字段可填 unknown，但不许缺省）；"
            "站点集必须与 pilotstd/query/adapters/registry.py::ALL_ADAPTERS 一致。",
            file=sys.stderr,
        )
        return 1

    print(
        f"[PASS] G-059 站点能力书一致性：{len(expected)}/{len(expected)} 站点与注册表对齐，"
        f"schema_version={data.get('schema_version')}，book_version={data.get('book_version')}，"
        "supports_replaces_detail 逐站一致（AST 静态读取）"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
