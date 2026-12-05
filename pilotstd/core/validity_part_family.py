# 模块：项目/核心—分部系列族名推导（名称回填 `.1` 语义候选，v0.267.0）
"""分部系列「族名」推导 + 有界 `.1` 语义候选（名称回填链路专用）。

## 为什么需要
v0.265.0 的分部回退只从 DB **已知分部**（`file_index.part` / `standard_validity` 里
`CODE NUMBER.<part>-YEAR` 形态）取候选。生产实测 `file_index` 没有 `GB/T 713` / `GB/T 985`
的分部分行 ⇒ 回退不触发，基号空名查不到名称。

用户拍板（2026-12-05）：**不得**把 `GB/T 713.1-2023`（第1部分）的名称直接写到
`GB/T 713-2023` 基号行上——那会把「第1部分」的语义错误地传播到聚合/通知/导出。允许的
做法只有一种：用**有界**候选（仅 `.1`，不盲拼任意 part 数量）试探一次，命中后从返回名称
**剥离尾部「第N部分…」** 得到族名，并以 `std_name_source='sub_part_inferred'` 标记来源，
可追溯、可回滚（回滚 SQL 见 v84 迁移 docstring 与运行手册）。

## 边界（不可扩）
- **只试 `.1` 一个候选**（`PART_FAMILY_PART = 1`），不试 `.2/.3/...`；候选只在
  「基号无 part 且别的候选链路全部 not_found」后调用一次；
- **语义白名单**：只有 `PART_SERIES_CODE_HINTS` 里的代号族才可能有多部分体系（国标/行标
  常见「第N部分」），其余代号不猜（`reason=not_part_series`，不产生请求）；
- **族名推不出就不写**：返回名称里没有可识别的 `第N部分` / `Part N` 后缀 ⇒
  `reason=sub_part_name_unresolvable`，不写入、不改其他行；
- **候选未命中** ⇒ `reason=index_missing_part`，由回填任务统计与日志**显式**记录，不静默。

## 族名剥离规则
1. `第[一二三四五六七八九十百0-9]+部分[：:、\\s].*$` → 去尾部（含冒号/顿号/空白分隔）；
2. 英文/多语名称的 `Part N[：:、.\\-\\s].*$` → 同理剥离（大小写不敏感）；
3. 仅尾部 `第N部分` / `Part N`（无后续分隔内容）→ 去掉该片段；
4. 剥离后前缀为空、或名称本就没有部分后缀 ⇒ 返回空串（视为不可推导，调用方不写）。
"""

from __future__ import annotations

import re
from typing import Any

from .std_code_alias import canonical_code
from .validity_checker_support import build_l2_query_item

# 分部族名来源标记（写入 `standard_validity.std_name_source`，v84 迁移列）
STD_NAME_SOURCE_SUB_PART_INFERRED = "sub_part_inferred"

# 原因码（回填任务统计/日志/task summary 显式可见；长度 ≤32，满足 task_execution_history.reason_code 语义）
REASON_NOT_PART_SERIES = "not_part_series"
REASON_INDEX_MISSING_PART = "index_missing_part"
REASON_SUB_PART_NAME_UNRESOLVABLE = "sub_part_name_unresolvable"

# 有界候选：只试第一个分部号（用户边界：不盲拼任意 part 数量）
PART_FAMILY_PART = 1

# 语义白名单：这些代号族存在「第N部分」体系（生产实测 0.265 dry-run 的分部系列均为 GB/T、HG/T；
# 国标/行标是「部分」命名的常见来源）。**新增代号必须有真实样本证据**，不做全代号盲拼。
PART_SERIES_CODE_HINTS: tuple[str, ...] = (
    "GB",
    "GB/T",
    "GB/Z",
    "HG/T",
    "SH/T",
    "JB/T",
    "SY/T",
    "NB/SH/T",
    "YB/T",
    "AQ/T",
)

# 中文「第N部分」后缀（数字含中文数字；分隔符：冒号/全角冒号/顿号/空白）
# i18n-allow: 中文语义正则（非 UI 文案）
_CN_PART_SUFFIX_RE = re.compile(r"第[一二三四五六七八九十百0-9]+部分[：:、\s].*$")
# 仅尾部「第N部分」（无后续内容）
_CN_PART_TAIL_RE = re.compile(r"第[一二三四五六七八九十百0-9]+部分$")  # i18n-allow: 中文语义正则（非 UI 文案）
# 英文/多语「Part N」后缀（如 `Plastics — Part 1: Designation system`）
_EN_PART_SUFFIX_RE = re.compile(r"\bpart\s+[0-9]+[a-z]?\s*[：:、.\-]\s*.*$", re.IGNORECASE)
# 仅尾部「Part N」（无后续内容）
_EN_PART_TAIL_RE = re.compile(r"\bpart\s+[0-9]+[a-z]?$", re.IGNORECASE)

# 结果名称字段优先级（与 validity_name_backfill._RESULT_NAME_FIELDS 同口径）
_RESULT_NAME_FIELDS = ("standard_name", "found_name", "name")


def is_part_series_code(raw_code: str) -> bool:
    """代号是否属「可能有多部分体系」的语义白名单（按归一后代号判定）。"""
    code = canonical_code(str(raw_code or "").strip()) or str(raw_code or "").strip()
    return code in PART_SERIES_CODE_HINTS


def _strip_family_prefix(text: str) -> str:
    """取后缀前的族名并为空/仅分隔符时返回空串。"""
    family = text.rstrip(" \t：:、-—")
    return family.strip()


def derive_part_family_name(name: str) -> str:
    """从分部名称推导族名；无可识别的部分后缀返回空串（不猜、不截断无依据的内容）。"""
    text = str(name or "").strip()
    if not text:
        return ""
    for pattern in (_CN_PART_SUFFIX_RE, _EN_PART_SUFFIX_RE):
        match = pattern.search(text)
        if match and match.start() > 0:
            family = _strip_family_prefix(text[: match.start()])
            if family:
                return family
    for pattern in (_CN_PART_TAIL_RE, _EN_PART_TAIL_RE):
        match = pattern.search(text)
        if match and match.start() > 0:
            family = _strip_family_prefix(text[: match.start()])
            if family:
                return family
    return ""


def build_part_series_candidate(parsed: dict[str, Any] | None) -> tuple[Any, ...] | None:
    """构造**唯一** `.1` 语义候选（7 元组）；不满足语义/解析条件返回 None。

    条件：解析结果存在、基号无 part、编号与年份为正、代号在白名单内。
    候选复用 `build_l2_query_item()` 的代号归一/7 元组口径（唯一实现），仅把 part 置 1。
    """
    if not isinstance(parsed, dict):
        return None
    if parsed.get("part") is not None:
        return None
    raw_code = str(parsed.get("raw_code") or parsed.get("code") or "").strip()
    if not is_part_series_code(raw_code):
        return None
    item = build_l2_query_item(parsed)
    if int(item[1]) <= 0 or int(item[2]) <= 0:
        return None
    return (item[0], item[1], item[2], item[3], PART_FAMILY_PART, item[5], item[6])


def _result_name(result: Any) -> str:
    """从单条 L2 结果取名称（兼容对象/字典；全空返回空串）。"""
    for field in _RESULT_NAME_FIELDS:
        value = result.get(field) if isinstance(result, dict) else getattr(result, field, "")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _result_found(result: Any) -> bool:
    """结果是否命中：优先 `is_found()`；测试替身/dict 按名称字段降级判定。"""
    checker = getattr(result, "is_found", None)
    if callable(checker):
        return bool(checker())
    return bool(_result_name(result))


def infer_part_family_name(query_engine: Any, parsed: dict[str, Any] | None) -> tuple[str, str, str]:
    """查一次 `.1` 候选并推导族名，返回 `(族名, 命中名称, 原因码)`。

    - 非分部系列/不满足语义条件 ⇒ `("", "", not_part_series)`（不发请求）；
    - 候选未命中 ⇒ `("", "", index_missing_part)`；
    - 命中但名称无部分后缀 ⇒ `("", 命中名称, sub_part_name_unresolvable)`；
    - 命中且可推导 ⇒ `(族名, 命中名称, "")`。
    单条查询异常向上抛（调用方按 `query_failed` 计入失败，与本行其它查询异常同口径）。
    """
    candidate = build_part_series_candidate(parsed)
    if candidate is None:
        return "", "", REASON_NOT_PART_SERIES
    results = query_engine.query_standards([candidate])
    found = [result for result in results or [] if _result_found(result)]
    if not found:
        return "", "", REASON_INDEX_MISSING_PART
    matched = _result_name(found[0])
    family = derive_part_family_name(matched)
    if not family:
        return "", matched, REASON_SUB_PART_NAME_UNRESOLVABLE
    return family, matched, ""


__all__ = [
    "PART_FAMILY_PART",
    "PART_SERIES_CODE_HINTS",
    "REASON_INDEX_MISSING_PART",
    "REASON_NOT_PART_SERIES",
    "REASON_SUB_PART_NAME_UNRESOLVABLE",
    "STD_NAME_SOURCE_SUB_PART_INFERRED",
    "build_part_series_candidate",
    "derive_part_family_name",
    "infer_part_family_name",
    "is_part_series_code",
]
