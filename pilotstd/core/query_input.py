# 模块：项目/核心/_工具脚本/查询输入解析
"""查询输入形态识别与容错解析（0.240.0，fix/query-input-classification）。

## 背景（生产真机）

用户粘贴 `TSG 气瓶安全技术规程 23-2021` 时，`parse_std_number` 的解析链要求「代号紧邻编号」，
返回 None ⇒ 查询被静默丢弃、最终被报成「标准查询失败：未找到匹配结果」。同类形态还有：
名称在前（名称+编号）、全角破折号/全角空格/全角数字、噪声前缀（`【公告】GB/T 1234-2020`）、
子类型前缀（`TSG Z 8001-2021`）、纯名称、多行粘贴。

## 本模块的定位（唯一边界）

- `parse_query_input(text)`：把**任意一条**用户输入归一化为 `QueryInput`
  （`parsed` 结构化编号 / `normalized` 规范文本 / `kind` 四形态 / `original` 原文 / `reason` 可读原因）。
- `split_query_inputs(raw)`：多行粘贴逐行解析（每行一个条目，空行丢弃）。
- `extract_std_number_candidates(text)`：给 `std_utils.parse_std_number` 的**容错兜底**用，
  按「NFKC 归一 → 去中文/中文标点 → 正则内嵌搜索」三级降级产出候选文本（不判失败，
  最终仍由既有解析链裁决，避免两套语法定义）。

## 设计取舍

- 归一化只做**字符级/空白级**处理（NFKC + 全角破折号/斜杠/零宽字符），不改写名称内容；
  `original` 始终保留用户原文，供通知回显「原输入」。
- `kind` 决定通知语义：`number`/`mixed_with_name` 可查询；`name_only` 引导名称搜索；
  `unrecognized` 才算「未识别输入」。这样「未收录」「未识别」「站点失败」不再一律变成
  「查询失败」。
- 原因文案走 i18n（`query.input.reason.*`），不写死中文（G-047）。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

from pilotstd.i18n import t

from .std_number_format import format_standard_number
from .std_utils import STD_CODE_TOKEN_PATTERN, normalize_std_code, parse_std_number

# ── 输入形态（QueryInput.kind 的闭集）──
KIND_NUMBER = "number"  # 纯标准编号（含子类型前缀），如 `GB/T 1234-2020`、`TSG Z 8001-2021`
KIND_MIXED = "mixed_with_name"  # 编号外还含名称/噪声文本，如 `TSG 气瓶安全技术规程 23-2021`
KIND_NAME_ONLY = "name_only"  # 不含标准编号的名称（引导名称搜索）
KIND_UNRECOGNIZED = "unrecognized"  # 无法识别（空输入/只有数字/编号不完整）
QUERY_INPUT_KINDS: tuple[str, ...] = (KIND_NUMBER, KIND_MIXED, KIND_NAME_ONLY, KIND_UNRECOGNIZED)
# 可进入结构化查询的形态
QUERYABLE_KINDS: frozenset[str] = frozenset({KIND_NUMBER, KIND_MIXED})

_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
# 中文/全角标点：去噪后仍保留标准号本体（英文代号/数字/连字符/斜杠）
_CJK_PUNCT_RE = re.compile(r"[\u3000-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65]")
_LINE_SPLIT_RE = re.compile(r"[\r\n]+")
_DIGIT_RE = re.compile(r"\d")
_LETTERS_RE = re.compile(r"[A-Za-z]{2,}")
# 形如「代号 + 数字」但缺年份的残缺编号（如 `GB/T 12`、`TSG 23`）⇒ 未识别而非纯名称
_INCOMPLETE_NUMBER_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:/[A-Z0-9]+)?\s+\d")


@dataclass(frozen=True)
class QueryInput:
    """一条查询输入的解析结果。

    字段口径：
    - `original`：用户原文（回显/通知「原输入」用，不改写）；
    - `normalized`：规范文本——能解析时是规范标准号（`format_standard_number` 同口径），
      否则是归一化后的原文；
    - `kind`：`QUERY_INPUT_KINDS` 之一；
    - `parsed`：结构化编号（`parse_std_number` 返回形态），仅可查询形态非空；
    - `reason`：未识别/纯名称时的可读原因（已 i18n）。
    """

    original: str
    normalized: str
    kind: str
    parsed: dict[str, Any] | None = None
    reason: str = ""

    @property
    def queryable(self) -> bool:
        """是否可进入结构化查询（编号或名称+编号混输）。"""
        return self.kind in QUERYABLE_KINDS and self.parsed is not None


def normalize_query_text(text: Any) -> str:
    """查询输入的**展示/比较**归一化：NFKC + 全角破折号/空格/零宽字符 + 空白折叠。

    与 `std_utils.normalize_std_code` 的区别：本函数额外做 NFKC（全角数字/字母 →
    半角），专供**用户输入**；解析链仍以 `normalize_std_code` 为准，避免两套比较口径。
    """
    if text is None:
        return ""
    nfkc = unicodedata.normalize("NFKC", str(text))
    return normalize_std_code(nfkc)


def _strip_cjk_and_punct(text: str) -> str:
    """去掉中文与中文标点（保留英文代号/数字/连字符/斜杠），用于提取内嵌编号。"""
    stripped = _CJK_RE.sub(" ", text)
    stripped = _CJK_PUNCT_RE.sub(" ", stripped)
    return re.sub(r"\s+", " ", stripped).strip()


def has_cjk(text: str) -> bool:
    """文本是否包含中文（判「纯名称」用）。"""
    return bool(_CJK_RE.search(text or ""))


def _format_parsed(parsed: dict[str, Any]) -> str:
    """把结构化编号渲染成规范标准号（`raw_code` 保留 `GB/T`、`DB35/T` 等原形）。"""
    return format_standard_number(
        parsed.get("raw_code") or parsed.get("code") or "",
        parsed.get("number"),
        parsed.get("part"),
        parsed.get("year"),
        num_prefix=str(parsed.get("num_prefix") or ""),
        num_suffix=str(parsed.get("num_suffix") or ""),
    )


def _code_pattern(code: str) -> str:
    """代号 → 容忍空白/斜杠空格的匹配片段（`GB/T` 可匹配 `GB/T`、`GB / T`）。"""
    tokens = [re.escape(token) for token in code.strip().split()]
    return r"\s*".join(tokens).replace(r"\/", r"\s*/\s*")


def is_bare_standard_number(normalized: str, parsed: dict[str, Any]) -> bool:
    """判断输入是否**只**包含标准编号（无名称/噪声文本）。

    判据：归一化文本必须整体匹配「代号 [分类前缀] 编号[.分部][后缀]-年份」。
    匹配不上就按 `mixed_with_name` 处理——只会让 `kind` 更保守，不影响能否查询；
    含中文时直接判混输（名称必然在编号外）。
    """
    if has_cjk(normalized):
        return False
    raw_code = str(parsed.get("raw_code") or parsed.get("code") or "").strip()
    number = str(parsed.get("number") or "").strip()
    if not raw_code or not number:
        return False
    prefix = str(parsed.get("num_prefix") or "").strip()
    suffix = str(parsed.get("num_suffix") or "").strip()
    part = parsed.get("part")
    year = int(parsed.get("year") or 0)
    body = f"{re.escape(number)}" + (rf"\.{int(part)}" if part else "")
    if prefix:
        body = rf"(?:{re.escape(prefix)}\s*)?{body}"
    if suffix:
        body = body + re.escape(suffix)
    tail = rf"\s*[-—–−‑﹣]\s*{year}" if year > 0 else ""
    pattern = rf"^{_code_pattern(raw_code)}\s*{body}{tail}\s*$"
    return bool(re.fullmatch(pattern, normalized, re.IGNORECASE))


def extract_std_number_candidates(text: str) -> list[str]:
    """为 `std_utils.parse_std_number` 产出**容错候选文本**（按优先级去重）。

    三级降级（全部只在「严格解析失败后」被调用）：
    1. NFKC + 全角字符归一后的整串（`TSG 23—2021`、全角数字）；
    2. 去中文/中文标点后的整串（`TSG 气瓶安全技术规程 23-2021` → `TSG 23-2021`）；
    3. 在 1/2 结果里用 `STD_CODE_TOKEN_PATTERN` 搜索内嵌编号（`【公告】GB/T 1234-2020`）。

    返回的候选**不含原文本身**（原文已由调用方严格解析过），避免自递归。
    """
    if not text:
        return []
    raw = str(text).strip()
    if not raw:
        return []

    candidates: list[str] = []
    seen: set[str] = set()

    def _add(candidate: str) -> None:
        """去重追加：跳过空串与原文本身。"""
        value = candidate.strip()
        if value and value != raw and value not in seen:
            seen.add(value)
            candidates.append(value)

    normalized = normalize_query_text(raw)
    _add(normalized)
    stripped = _strip_cjk_and_punct(normalized)
    _add(stripped)
    for source in (stripped, normalized):
        for match in STD_CODE_TOKEN_PATTERN.finditer(source):
            _add(match.group(0))
    return candidates


def _classify_unparsed(original: str, normalized: str) -> QueryInput:
    """严格解析失败后的形态判定：纯名称 / 未识别（附可读原因）。"""
    if has_cjk(normalized):
        return QueryInput(
            original=original,
            normalized=normalized,
            kind=KIND_NAME_ONLY,
            reason=t("query.input.reason.name_only"),
        )
    if _INCOMPLETE_NUMBER_RE.match(normalized):
        return QueryInput(
            original=original,
            normalized=normalized,
            kind=KIND_UNRECOGNIZED,
            reason=t("query.input.reason.incomplete_number"),
        )
    if _DIGIT_RE.search(normalized) and not _LETTERS_RE.search(normalized):
        return QueryInput(
            original=original,
            normalized=normalized,
            kind=KIND_UNRECOGNIZED,
            reason=t("query.input.reason.digits_only"),
        )
    if _LETTERS_RE.search(normalized):
        return QueryInput(
            original=original,
            normalized=normalized,
            kind=KIND_NAME_ONLY,
            reason=t("query.input.reason.name_only"),
        )
    return QueryInput(
        original=original,
        normalized=normalized,
        kind=KIND_UNRECOGNIZED,
        reason=t("query.input.reason.no_std_number"),
    )


def parse_query_input(text: Any) -> QueryInput:
    """把**一条**用户输入归一化为 `QueryInput`（查询输入的唯一边界）。

    覆盖形态见模块 docstring；`parsed` 非空即 `queryable`，调用方不得再自行解析。
    """
    original = "" if text is None else str(text)
    normalized = normalize_query_text(original)
    if not normalized:
        return QueryInput(
            original=original,
            normalized="",
            kind=KIND_UNRECOGNIZED,
            reason=t("query.input.reason.empty"),
        )
    parsed = parse_std_number(original)
    if parsed:
        kind = KIND_NUMBER if is_bare_standard_number(normalized, parsed) else KIND_MIXED
        return QueryInput(
            original=original,
            normalized=_format_parsed(parsed) or normalized,
            kind=kind,
            parsed=parsed,
        )
    return _classify_unparsed(original, normalized)


def split_query_inputs(raw: Any) -> list[QueryInput]:
    """多行粘贴：每行一个条目分别解析（空行丢弃，保持输入顺序）。"""
    if raw is None:
        return []
    lines = [line.strip() for line in _LINE_SPLIT_RE.split(str(raw))]
    return [parse_query_input(line) for line in lines if line]
