# 模块：项目/核心/标准代号归一与别名层（纯数据 + 纯函数；零 Qt/docker/FastAPI）
"""标准代号**唯一归一层**：双体系署名、EN 采纳族、团体/行业缩写、噪音后缀与脏数据。

## 为什么单独成模块
查询/回填/扫描三条链路都需要「同一标准在不同站点、不同公告写法下的等价代号」，
但 `core/std_utils.py` 已顶到 G-010 警告档（~390 有效行），且它只负责**编号解析**，
不应再塞检索语义。本模块只做**代号粒度**的归一与变体生成，不解析数字、不查库、不联网。

## 归一方向（用户 2026-12-04 确认 + 附录一 §5.2/§5.5）
- **双体系**：`ANSI/API` / `ANSI API` / `API STD` / `API SPEC` → `API`
  （API 610 经 ANSI 承认，正式写法可为 `ANSI/API 610`；`API STD` 是站点噪音，见 P-04）。
- **采纳族**：`BS EN` / `DIN EN` / `NF EN` 各自保留为规范写法（同属 EN 采纳），
  `code_variants()` 给出 `EN` 与其它成员国前缀作为**检索变体**；
  `BS EN ISO` / `DIN EN ISO` 归一到 `EN ISO`，变体含 `ISO`（三段前缀不得拆错，`-1` 是部分号）。
- **团体/行业缩写**：`NBSHT ↔ NB/SH/T`、`JBZQ ↔ JB/ZQ`、`T/CCSAS ↔ TCCSAS`。
  `T/` 与无斜杠互转**只对已知团体代号**启用，避免把任意 `TXXX` 乱配。
- **噪音/脏数据**：`API STD`/`API SPEC` 剥离（P-04 回归）；前导/多余空格、全角破折号
  在解析入口归一；`WORD ` 这类**非法前缀标记 `alias_issue="dirty_prefix"`、不猜标准号**
  （交数据清洗，边界见 `docs/onboarding/08-known-boundaries.md`）。

## 原始值保留
`code_variants()` **保序去重**且原始写法永远排第一：展示/回显用原始写法，检索用后续变体；
DB 键（`standard_validity.standard_number`）不因归一而改写。
"""

from __future__ import annotations

from typing import Any

# ── 归一表：规范化键（大写、单空格、斜杠两侧无空格）→ 规范代号 ─────────────
# 只登记**有依据**的等价写法；未登记代号 canonical_code() 原样（仅做大小写/空白归一）。
_CANONICAL: dict[str, str] = {
    # 双体系署名（ANSI 承认 API；API 610 = ANSI/API 610）
    "ANSI/API": "API",
    "ANSI API": "API",
    "ANSIAPI": "API",
    "API STD": "API",
    "API STANDARD": "API",
    "APISTD": "API",
    "APISPEC": "API",
    "API SPEC": "API",
    # EN 采纳族：成员国前缀是**合法独立写法**，规范代号保留自身；见 _FAMILY 的检索变体
    "BS EN": "BS EN",
    "DIN EN": "DIN EN",
    "NF EN": "NF EN",
    "EN": "EN",
    # EN 等同 ISO：多段前缀归一为 EN ISO（`-1` 是部分号，不参与代号）
    "BS EN ISO": "EN ISO",
    "DIN EN ISO": "EN ISO",
    "NF EN ISO": "EN ISO",
    "EN ISO": "EN ISO",
    # 团体/行业缩写（石油化工推荐性行标、重型机械联合企业标准、化学品安全协会团标）
    "NBSHT": "NB/SH/T",
    "NB/SH/T": "NB/SH/T",
    "JBZQ": "JB/ZQ",
    "JB/ZQ": "JB/ZQ",
    "TCCSAS": "T/CCSAS",
    "T/CCSAS": "T/CCSAS",
}

# ── 检索变体族：规范代号 → 同族其它写法（顺序即检索优先级）──────────────────
# 只用于**有界重试**（单条最多 2~3 个变体），不是无限扩写；原始写法由 code_variants() 置首。
_FAMILY: dict[str, tuple[str, ...]] = {
    "API": ("ANSI/API", "API STD"),
    "BS EN": ("EN", "DIN EN", "NF EN"),
    "DIN EN": ("EN", "BS EN", "NF EN"),
    "NF EN": ("EN", "BS EN", "DIN EN"),
    "EN": ("BS EN", "DIN EN", "NF EN"),
    "EN ISO": ("ISO", "BS EN ISO", "DIN EN ISO"),
    "NB/SH/T": ("NBSHT",),
    "JB/ZQ": ("JBZQ",),
    "T/CCSAS": ("TCCSAS",),
}

# 采纳族规范代号：这些是**合法独立写法**（英国 BS 采纳 EN/EN ISO），扫描入库保留原前缀，
# 只在检索时用家族变体；不把 `BS EN ISO` 改写成 `EN ISO` 以免既有 DB 键/归档名漂移。
ADOPTION_KEEP_CODES: frozenset[str] = frozenset({"EN", "EN ISO", "BS EN", "DIN EN", "NF EN"})

# 非法前缀（不是标准代号）：只标记、不猜编号——数据清洗/人工处置。
# `WORD` 来自文件名里的 "WORD" 字样（行业映射表历史上把它当企业标准，实际不是代号）。
_DIRTY_PREFIXES = frozenset({"WORD"})

# 变体上限：单次查询最多用 canonical 后的 2 个额外代号重试（避免放大站点请求）。
MAX_ALIAS_RETRY = 2
# 分部回退上限：基号无 part 且 not_found 时最多试 2 个已知分部。
MAX_PART_RETRY = 2

# 全角/长破折号等（仅用于 alias_issue 判定；真正的归一是 std_utils.normalize_std_code_text）
_DASH_RE = r"[\u2014\u2013\u2212\uff0d]"  # — – − －


def _norm_key(raw_code: Any) -> str:
    """代号归一键：去首尾空白、斜杠两侧空格、折叠多空格、统一大写。"""
    import re

    text = re.sub(r"\s+", " ", str(raw_code or "").strip())
    text = re.sub(r"\s*/\s*", "/", text)
    return text.upper()


def canonical_code(raw_code: str) -> str:
    """返回标准代号的规范写法（未知代号只做大小写/空白归一，不改语义）。

    `canonical_code("ANSI API") == "API"`、`canonical_code("NBSHT") == "NB/SH/T"`、
    `canonical_code("BS EN ISO") == "EN ISO"`；`canonical_code("GB/T") == "GB/T"`。
    """
    key = _norm_key(raw_code)
    if not key:
        return ""
    return _CANONICAL.get(key, key)


def code_variants(raw_code: str) -> tuple[str, ...]:
    """检索变体：**保序去重**，原始写法永远第一，其后 canonical、再家族变体。

    `code_variants("ANSI API")` → `("ANSI API", "API", "ANSI/API", "API STD")`；
    `code_variants("BS EN ISO")` → `("BS EN ISO", "EN ISO", "ISO", "DIN EN ISO")`。
    """
    original = str(raw_code or "").strip()
    if not original:
        return ()
    ordered: list[str] = [original]

    def _add(code: str) -> None:
        if code and code not in ordered:
            ordered.append(code)

    canonical = canonical_code(original)
    _add(canonical)
    for family_code in _FAMILY.get(canonical, ()):
        _add(family_code)
    return tuple(ordered)


def alias_issue(original_text: str, raw_code: str = "") -> str:
    """脏数据/别名标记（空串=无需特殊处理；不改变解析结果，只用于运维分类）。

    - `dirty_prefix`：非法前缀（`WORD 3503-2017`）——**不猜标准号**，交数据清洗；
    - `dirty_spacing`：前导/尾随/连续空格；
    - `dirty_dash`：全角破折号等非标准连接符（解析器可容错，但留痕备查）；
    - `alias`：命中归一表且规范代号与原写法不同（如 `NBSHT → NB/SH/T`）；
    - `adoption_family`：采纳族成员（如 `BS EN`，规范写法不变但存在检索家族）。
    """
    import re

    text = str(original_text or "")
    key = _norm_key(raw_code)
    if key:
        first = re.split(r"[\s/]", key)[0]
        if first in _DIRTY_PREFIXES:
            return "dirty_prefix"
    if text and (text != text.strip() or re.search(r"\S {2,}\S", text)):
        return "dirty_spacing"
    if text and re.search(_DASH_RE, text):
        return "dirty_dash"
    if key and key in _CANONICAL and canonical_code(key) != key:
        return "alias"
    if canonical_code(key) in ADOPTION_KEEP_CODES:
        return "adoption_family"
    return ""


def enrich_parsed(parsed: dict[str, Any], original_text: str = "") -> dict[str, Any]:
    """给 `parse_std_number` 结果补归一字段（旧键原样保留、不改语义）。

    新增：`canonical_code` / `code_variants` / `alias_issue`（+ 调用方如需 `input_normalized`）。
    `parse_std_number` 的唯一接入点；本函数**不再解析编号**，避免递归。
    """
    out = dict(parsed)
    raw_code = str(out.get("raw_code") or out.get("code") or "").strip()
    out["canonical_code"] = canonical_code(raw_code)
    out["code_variants"] = code_variants(raw_code)
    out["alias_issue"] = alias_issue(original_text, raw_code)
    return out


def canonicalize_std_number(text: str) -> dict[str, Any] | None:
    """标准号字符串 → 结构化字段 + 归一字段（复用 `parse_std_number`，旧键不变）。

    与 `parse_std_number` 的区别：先做**长度保持**字符归一与比较级空白归一
    （全角破折号/前导空格），返回同一份结构；无法解析返回 None（不猜）。
    """
    if not text:
        return None
    from .std_utils import normalize_std_code, parse_std_number

    cleaned = str(text)
    normalized = normalize_std_code(cleaned)
    parsed = parse_std_number(normalized) or parse_std_number(cleaned)
    if parsed is None:
        return None
    # 归一字段按**原始文本**重算（异常空格/全角破折号要留痕，不能因为先归一而丢失）。
    out = enrich_parsed(parsed, cleaned)
    stripped = cleaned.strip()
    if normalized != stripped:
        out["input_normalized"] = normalized
    return out


def parser_code(raw_code: str) -> str:
    """扫描/入库用代号：只把**双体系署名/团体缩写**归一到 canonical。

    采纳族（`BS EN`/`BS EN ISO` 等）保留原前缀——它们是合法独立写法，也是既有 DB 键，
    改写会造成归档名/索引键漂移；检索时用 `code_variants()` 的家族变体覆盖 EN/ISO 写法。
    """
    canonical = canonical_code(raw_code)
    if canonical in ADOPTION_KEEP_CODES:
        return str(raw_code or "").strip()
    return canonical


def query_code_candidates(raw_code: str, limit: int = 3) -> tuple[str, ...]:
    """检索用代号候选（原始→canonical→家族），最多 `limit` 个；无别名时仅 1 个。"""
    variants = code_variants(raw_code)
    if limit > 0:
        return variants[:limit]
    return variants


def part_fallback_candidates(known_parts: Any) -> tuple[int, ...]:
    """从 DB 已知分部号生成**受限**回退候选：优先 `.1`，否则最小分部；最多 2 个。

    只接受正整数；传入空/None/非法值返回空元组（调用方据此不重试，绝不盲拼任意基号）。
    `GB/T 150-2024` 命中 `GB/T 150.1-2024` 即此函数产生的候选之一。
    """
    parts: list[int] = []
    if known_parts is None or not hasattr(known_parts, "__iter__"):
        return ()
    for value in known_parts:
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            continue
        if value not in parts:
            parts.append(value)
    if not parts:
        return ()
    parts.sort()
    ordered: list[int] = [1] if 1 in parts else []
    for value in parts:
        if value not in ordered:
            ordered.append(value)
    return tuple(ordered[:MAX_PART_RETRY])


__all__ = [
    "ADOPTION_KEEP_CODES",
    "MAX_ALIAS_RETRY",
    "MAX_PART_RETRY",
    "alias_issue",
    "canonical_code",
    "canonicalize_std_number",
    "code_variants",
    "enrich_parsed",
    "parser_code",
    "part_fallback_candidates",
    "query_code_candidates",
]
