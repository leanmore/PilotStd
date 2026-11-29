"""适配器解析契约快照的共用工具（**非测试模块**，pytest 不收集，供 `test_adapter_contract_*` 复用）。

设计目标（2026-11-29）：
1. **失败可读**：站点改版时，失败信息必须指名「哪个站点 / 哪个 selector / 哪个字段缺失」，
   而不是一句 `assert False`。所有断言都走本模块的 `ContractDrift`。
2. **只做结构断言**（CSS selector / JSON 字段名 / 解析出的关键字段），不做 fixture 全文 diff——
   页面里的时间戳、二维码、统计脚本等噪声不应导致假红。
3. **fixture 可复抓**：fixture 由 `scripts/ops/capture_adapter_fixtures.py --live` 生成，
   缺失时本模块给出重抓命令。

与抗造防线的关系见 `docs/plans/2026-11-29-adapter-contract-snapshots.md`：
`defense_probe.schema_drop` 是第一道在线信号（结果条数骤降），本契约是第二道离线结构信号。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "adapters"

# 重抓命令模板：失败信息里直接给出，避免维护者翻文档
_REFRESH_HINT = "python scripts/ops/capture_adapter_fixtures.py --site {site} --live"


class ContractDrift(AssertionError):
    """解析契约漂移：fixture 结构或解析结果与快照不一致（站点改版 / 解析逻辑变更）。"""


def fixture_path(site: str, name: str) -> Path:
    """返回 fixture 绝对路径（不校验存在性，便于失败信息展示期望路径）。"""
    return FIXTURE_ROOT / site / name


def load_text(site: str, name: str) -> str:
    """读取文本 fixture（统一 UTF-8，抓取脚本已把 GBK 转码）；缺失即判契约漂移。"""
    path = fixture_path(site, name)
    if not path.exists():
        raise ContractDrift(
            f"[契约漂移] {site}: 缺少 fixture {path.name}（期望 {path}）；"
            f"请先运行 {_REFRESH_HINT.format(site=site)}"
        )
    return path.read_text(encoding="utf-8")


def load_json(site: str, name: str) -> Any:
    """读取 JSON fixture；JSON 非法同样判契约漂移（站点返回错误页的典型形态）。"""
    try:
        return json.loads(load_text(site, name))
    except ValueError as e:
        raise ContractDrift(f"[契约漂移] {site}: fixture {name} 不是合法 JSON: {e}") from e


def require_keys(obj: Any, keys: Iterable[str], site: str, where: str) -> None:
    """断言 JSON 对象包含指定字段（字段名变化 = 站点 API 改版的最强信号）。"""
    missing = [k for k in keys if not isinstance(obj, dict) or k not in obj]
    if missing:
        raise ContractDrift(
            f"[契约漂移] {site}: {where} 缺少字段 {missing}（站点可能改了字段名；"
            f"如确认改版，请重抓后同步解析函数：{_REFRESH_HINT.format(site=site)}）"
        )


def select_one(scope: Any, selector: str, site: str, field: str) -> Any:
    """按 CSS selector 取单个节点；未命中时指名 selector 与目标字段。"""
    node = scope.select_one(selector)
    if node is None:
        raise ContractDrift(
            f"[契约漂移] {site}: 选择器 {selector!r} 未命中，无法提取「{field}」（站点 DOM 结构可能改版）"
        )
    return node


def select_all(scope: Any, selector: str, site: str, field: str, min_count: int = 1) -> list[Any]:
    """按 CSS selector 取多个节点；数量不足时指名 selector、期望/实际数量与目标字段。"""
    nodes = scope.select(selector)
    if len(nodes) < min_count:
        raise ContractDrift(
            f"[契约漂移] {site}: 选择器 {selector!r} 命中 {len(nodes)} 个，期望 ≥{min_count}"
            f"（无法提取「{field}」；站点 DOM 结构可能改版）"
        )
    return nodes


def assert_field(actual: Any, expected: Any, site: str, field: str) -> None:
    """断言解析字段与快照一致；不一致时同时给出期望值与实际值，便于判断是改版还是解析 bug。"""
    if actual != expected:
        raise ContractDrift(
            f"[契约漂移] {site}: 字段「{field}」期望 {expected!r}，实际 {actual!r}"
            "（站点字段内容变了，或解析函数回归）"
        )


def require(condition: bool, site: str, message: str) -> None:
    """布尔契约断言；失败信息强制带站点名，避免多站并行时不知道是谁漂了。"""
    if not condition:
        raise ContractDrift(f"[契约漂移] {site}: {message}")
