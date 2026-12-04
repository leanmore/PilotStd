# 模块：项目/查询/_脚本
# 搜索策略 + 查询结果比对

import logging
import re
from typing import Any, List, Tuple

from pilotstd.core.status import Status

logger = logging.getLogger(__name__)


def build_code_variants(
    logical_code: str, number: int, year: int, num_prefix: str = "", part: int | None = None
) -> List[str]:
    """按标准类型生成搜索词变体，补充公共回退中缺失的分类标记。
    所有适配器共享，不绑定特定站点。

    批次10（P1-7.1 B-12 / 报告 §4 G8）：ASME 罗马卷号的变体改为点号写法
    `BPVC.VIII.1`（卷号 + 分册号），修复前把卷号当分册号生成 `BPVC VIII.8`。
    """
    variants = []
    upper = logical_code.upper().replace("/", "")

    # +罗马数字前缀→追加分类标记
    if upper == "ASME" and num_prefix and re.match(r"^[IVXLCDM]+$", num_prefix):
        div = f".{part}" if part else ""
        year_suffix = f"-{year}" if year else ""
        variants.append(f"ASME BPVC.{num_prefix}{div}{year_suffix}")
        variants.append(f"ASME BPVC.{num_prefix}{div}")
        if year:
            # 文字写法兼容（`ASME BPVC VIII-2025`）
            variants.append(f"ASME BPVC {num_prefix}-{year}")

    # 接口→追加/出版类型前缀（year=0 时不追加 `-0`）
    if upper == "API":
        year_suffix = f"-{year}" if year else ""
        variants.append(f"API Std {number}{year_suffix}")
        variants.append(f"API Spec {number}{year_suffix}")

    # （非前缀）→追加变体
    if upper == "DIN" and "EN" not in logical_code.upper():
        year_suffix = f"-{year}" if year else ""
        variants.append(f"DIN EN {number}{year_suffix}")

    # 别名变体（双体系/采纳族/团体缩写）：原始→canonical→家族，最多 3 个代号；
    # 与上面 ASME/API/DIN 变体同口径，只把「代号」换成归一后的站点常见检索写法。
    # 目的是共享查询链路（Web 批量 / Win 单条 / 名称回填）都能按别名命中，见 PITFALLS P-04。
    from ..core.std_code_alias import query_code_candidates

    for alias_code in query_code_candidates(logical_code, limit=3)[1:]:
        alias_term = _format_alias_term(alias_code, number, year, part)
        if alias_term and alias_term not in variants:
            variants.append(alias_term)

    return variants


def _format_alias_term(alias_code: str, number: int, year: int, part: int | None) -> str:
    """别名代号的检索词（不带类型词前缀：`API STD 610` 的规范检索写法是 `API 610`）。"""
    from ..core.std_number_format import format_standard_number

    return format_standard_number(alias_code, number, part, year)


def build_query_target(
    logical_code: str,
    number: int,
    year: int,
    part: int | None = None,
    num_prefix: str = "",
    num_suffix: str = "",
) -> str:
    """构造查询 target（唯一实现）：与编号表示层同口径。

    批次10（P1-7.1 B-12）：修复前 `base.py` / `_single.py` 各自拼接
    `f"{code} {prefix}{number}{suffix}{part}-{year}"`，导致类型词与序号粘连、
    `year=0` 追加 `-0`、BPVC 卷册变成 `VIII8.1`、后缀被忽略（报告 §3.2 R1）。
    """
    from ..core.std_number_format import format_standard_number

    return format_standard_number(
        logical_code,
        number,
        part,
        year,
        num_prefix=num_prefix,
        num_suffix=num_suffix,
    )


def _parse_result_number(num_str: str) -> dict[str, Any]:
    """从标准编号字符串中提取 代号、顺序号、部分号、年份。
    委托 core.std_utils.parse_std_number()。"""
    from ..core.std_utils import parse_std_number

    r = parse_std_number(num_str)
    return r if r else {}


# 代号里的"噪音后缀"：部分站点把标准写成 `API STD 610` / `API RP 520` / `API Spec 610`，
# 解析出的代号可能是 `APISTD`/`APIRP`/`APISPEC`，与用户查询的 `API` 不等。这类出版类型词
# 不改变标准身份，比对前统一剥掉（2026-10-24 起；2026-11-24 补 API 类型词全表，P1-7.1 B-6）。
_CODE_NOISE_SUFFIXES = ("STANDARD", "SPEC", "STD", "BULL", "MPMS", "TDB", "PUBL", "RP", "TR")


def _strip_code_noise(code: str) -> str:
    """去掉代号尾部的出版类型噪音，便于与用户输入比对。

    仅当剥离后仍保留 ≥2 字符基础代号时才剥，避免把 `ARP`/`TR` 这类真正的短代号剥没。
    """
    c = code.replace(" ", "").upper()
    for suffix in _CODE_NOISE_SUFFIXES:
        if c.endswith(suffix) and len(c) - len(suffix) >= 2:
            return c[: -len(suffix)]
    return c


def _code_match(parsed: dict[str, Any], local_code_clean: str, local_code: str) -> bool:
    """代号比对：剥噪音后缀后相等，或**归一后**相等（`ANSI/API`↔`API`、`NBSHT`↔`NB/SH/T`）。

    别名归一是 P-04 的补丁：站点把同一标准写成 `ANSI/API 610` / `API STD 610` 时，
    旧实现剥完噪音仍与本地 `API` 不等 → 整个结果被判 mismatch。归一后两者等价。
    """
    if _strip_code_noise(parsed.get("code", "")) == _strip_code_noise(local_code_clean):
        return True
    result_raw = str(parsed.get("raw_code") or parsed.get("code") or "")
    if not result_raw:
        return False
    from ..core.std_code_alias import canonical_code

    return canonical_code(result_raw) == canonical_code(local_code)


def _is_code_variant(code1: str, code2: str) -> bool:
    """两个代号是否为变体关系（如 GB ↔ GB/T）。

    仅当两者共享同一基础代号、一个有斜杠后缀一个没有时返回 True。
    例如: GB↔GB/T、GA↔GA/T、SH↔SH/T。
    国外标准无此概念（如 ISO ↔ ISO/T 不存在），不会误匹配。
    """
    if code1 == code2:
        return False

    def _split(c: str) -> tuple[str, str]:
        """拆分代号为 (基础代号, 后缀)，如 'GB/T' → ('GB', 'T')，'GB' → ('GB', '')。"""
        c = c.upper()
        if "/" in c:
            base, suffix = c.split("/", 1)
            return base, suffix
        return c, ""

    b1, s1 = _split(code1)
    b2, s2 = _split(code2)
    return b1 == b2 and bool(s1) != bool(s2)


# ── 前缀变体 ────────────────────────────────────────────────

# 存在推荐性/强制性变体关系的代号对（2017年1077项→/转换公告）
_VARIANT_PAIRS = [
    ("GB", "GB/T"),
    ("GA", "GA/T"),
    ("SH", "SH/T"),
]


def _exact_parse_match(
    result_number_str: str,
    local_code_clean: str,
    local_code: str,
    local_number: int,
    local_year: int,
    local_part: int | None,
) -> Tuple[bool, str] | None:
    """精确解析路径：解析标准编号后逐字段比对代号、顺序号、年份、部分号。
    返回匹配结果；解析失败时返回 None 以触发模糊回退。"""
    parsed = _parse_result_number(result_number_str)
    if not parsed:
        return None
    code_match = _code_match(parsed, local_code_clean, local_code)
    num_exact = parsed.get("number") == local_number
    result_part = parsed.get("part")
    if local_part is not None and result_part is not None:
        part_match = result_part == local_part
    else:
        part_match = True
    result_year = parsed.get("year")
    if not num_exact:
        return False, "mismatch"
    if not part_match:
        return False, "mismatch"
    code_variant = False
    if not code_match:
        result_raw = parsed.get("raw_code", "")
        local_upper = local_code.upper()
        if result_raw and _is_code_variant(local_upper, result_raw):
            code_variant = True
    if code_match or code_variant:
        if result_year and result_year == local_year:
            return True, "exact"
        if result_year and result_year > local_year:
            return True, "newer"
        if result_year and result_year < local_year:
            return True, "older"
        return True, "exact"
    return (True, "code_only") if code_match else (False, "mismatch")


def _fuzzy_text_match(
    result_name: str, result_number_str: str, local_code_clean: str, local_number: int, local_year: int
) -> Tuple[bool, str]:
    """模糊回退：文本中匹配代号、顺序号、年份，数字用词边界避免子串误匹配。"""
    combined = f"{result_name} {result_number_str}".upper()
    code_match = local_code_clean in combined
    num_str = str(local_number)
    num_match = bool(re.search(rf"(?<!\d){re.escape(num_str)}(?!\d)", combined))
    year_str = str(local_year)
    year_match = year_str in combined
    if code_match and num_match and year_match:
        return True, "exact"
    if code_match and num_match:
        years_in_result = re.findall(r"\b(19\d{2}|20\d{2})\b", combined)
        if years_in_result:
            result_year = max(int(y) for y in years_in_result)
            if result_year > local_year:
                return True, "newer"
            elif result_year < local_year:
                return True, "older"
        return True, "exact"
    if code_match:
        return True, "code_only"
    return False, "mismatch"


def match_result(
    local_code: str,
    local_number: int,
    local_year: int,
    result_name: str = "",
    result_number_str: str = "",
    local_part: int | None = None,
) -> Tuple[bool, str]:
    """将网站返回结果与本地解析信息比对，优先解析标准编号精确对比。

    返回 (是否匹配, 匹配状态):
        "exact"     — 代号、顺序号、年份全部一致（含部分号）
        "newer"     — 代号和顺序号一致，年份更新
        "older"     — 代号和顺序号一致，年份更早
        "code_only" — 仅代号匹配
        "mismatch"  — 都不匹配

    当本地与结果代号为变体关系（如 GB ↔ GB/T）且顺序号一致时，
    视为代号匹配，纳入 exact/newer/older 正常评分。
    """
    if not result_name and not result_number_str:
        return False, "mismatch"

    local_code_clean = local_code.replace("/", "").upper()

    exact = _exact_parse_match(result_number_str, local_code_clean, local_code, local_number, local_year, local_part)
    if exact is not None:
        return exact

    return _fuzzy_text_match(result_name, result_number_str, local_code_clean, local_number, local_year)


# ── 共享工具函数 ────────────────────────────────────────────

MATCH_SCORE = {
    "exact": 100,
    "newer": 80,
    "older": 50,
    "code_only": 20,
    "mismatch": 0,
}
# 别名，入口_两处引用使用不同名称
CONFIDENCE_SCORE = MATCH_SCORE

# 匹配分数阈值：代号+编号确认（等同号或新版号），达到此分数即可停止宽搜
MATCH_SCORE_CONFIRMED = 50
# 低于此分数标记为"待确认"，高于此分数视为高置信度
MATCH_SCORE_HIGH_CONFIDENCE = 80

STATUS_MAP = [
    (Status.ACTIVE.value, Status.ACTIVE.value),
    (Status.UPCOMING.value, Status.UPCOMING.value),
    (Status.WITHDRAWN.value, Status.WITHDRAWN.value),
    (Status.VOIDED.value, Status.WITHDRAWN.value),
    (Status.WITHDRAWN_NORMALIZED.value, Status.WITHDRAWN.value),
    ("未实施", "未实施"),
    (Status.SUPERSEDED.value, Status.SUPERSEDED.value),
    # 国外标准英文状态映射（365返回英文，返回中文；两者都覆盖）
    ("Active", Status.ACTIVE.value),
    ("active", Status.ACTIVE.value),
    ("Withdrawn", Status.WITHDRAWN.value),
    ("withdrawn", Status.WITHDRAWN.value),
    ("Superseded", Status.SUPERSEDED.value),
    ("superseded", Status.SUPERSEDED.value),
    ("Obsolete", Status.WITHDRAWN.value),
    ("obsolete", Status.WITHDRAWN.value),
    ("Replaced", Status.SUPERSEDED.value),
    ("replaced", Status.SUPERSEDED.value),
    ("Cancelled", Status.WITHDRAWN.value),
    ("cancelled", Status.WITHDRAWN.value),
]


def map_status(text: str) -> str:
    """统一的状态文本映射。"""
    for kw, st in STATUS_MAP:
        if kw in str(text):
            return st
    return str(text) if text else Status.UNKNOWN.value


def ts_to_date(ts: Any) -> str:
    """毫秒时间戳 → 日期字符串（固定按中国标准时间 UTC+8，避免 CI/服务器时区漂移）。"""
    from datetime import datetime, timedelta, timezone

    if not ts:
        return ""
    try:
        china_tz = timezone(timedelta(hours=8))
        return datetime.fromtimestamp(int(ts) / 1000, tz=china_tz).strftime("%Y-%m-%d")
    except (ValueError, OSError, OverflowError):
        return ""


# 采标关键词（2026-11-04 收紧）：原实现用裸子串，`MODBUS`/`采用…方法` 全部误判为采标，
# 命中后下载被永久跳过（engine.download_single → SKIPPED）。改为：
#   1) 英文标记要求词边界（前后不能是字母），避免 MODBUS/ISO9000 这类粘连词误伤；
#   2) 中文只认“采标 / 采用国际标准 / 采用国外标准”，不再单认“采用”。
_ADOPTION_RE = re.compile(r"(?<![A-Za-z0-9])(?:ISO|IEC|IDT|MOD|EQV)(?![A-Za-z0-9])")
_ADOPTION_CN = ("采标", "采用国际标准", "采用国外标准")


def is_adopted(name: str, en_name: str = "") -> bool:
    """统一的采标判定：中文名命中采标短语，或英文名出现带词边界的 ISO/IEC/IDT/MOD/EQV。"""
    text = f"{name} {en_name}"
    if any(keyword in text for keyword in _ADOPTION_CN):
        return True
    return bool(_ADOPTION_RE.search(text.upper()))


# ── 查询调度：按标准类型映射适配器优先级 ────────────────────
# 键=标准代号（小写）或__()分类标签
# 值={"":主适配器,"回退":兜底适配器}
# 设计目标：动态评分 + 实时负载感知替代固定优先级路由

ADAPTER_TYPE_MAP: dict[str, dict[str, str | list[str] | list[int]]] = {
    # 类→:_:365:=30:40:25:5加权分配
    "gb": {
        "chain": ["ahbz", "std_gov", "njbz365", "csres"],
        "weights": [30, 40, 25, 5],
    },
    # 行标类→专业平台，365二线，兜底
    "industry": {"chain": ["cssn", "miit", "hbba", "njbz365", "csres"]},
    # 地标类→专业平台
    "db": {"primary": "dbba", "fallback": "csres"},
    "db11": {"primary": "dbba", "fallback": "csres"},
    "db31": {"primary": "dbba", "fallback": "csres"},
    "db50": {"primary": "cqis", "fallback": "dbba"},
    # 国际标准→_
    "iso": {"primary": "iso_gov", "fallback": "csres"},
    "iec": {"primary": "iso_gov", "fallback": "csres"},
    "ieee": {"primary": "iso_gov", "fallback": "csres"},
    "iso_iec": {"primary": "iso_gov", "fallback": "csres"},
    # 国外标准 → 通用路由
    "astm": {"primary": "iso_gov", "fallback": "csres"},
    "asme": {"primary": "asme", "fallback": "iso_gov"},
    "api": {"primary": "api_webstore", "fallback": "iso_gov"},
    "foreign": {"primary": "njbz365", "fallback": "ahbz"},
    # 团体标准→专业平台（=5），365兜底
    "group": {"primary": "ttbz", "fallback": "ahbz"},
    # 生态环境标准→官网优先，_兜底
    "env": {"primary": "mee", "fallback": "std_gov"},
    # 自然资源标准→官网优先，兜底
    "natural_resources": {"primary": "nrsis", "fallback": "hbba"},
    # 交通运输标准→官网优先，_兜底
    "transport": {"primary": "jtst", "fallback": "std_gov"},
    # 工程建设标准→官网优先，_兜底
    "construction": {"primary": "ccsn", "fallback": "std_gov"},
    # 计量技术规范→官网优先，_兜底
    "measurement": {"primary": "jjg", "fallback": "std_gov"},
    # 食品安全国家标准→官网优先，_兜底
    "food_safety": {"primary": "sppt", "fallback": "std_gov"},
    # 食品安全地方标准→_官网优先
    "food_safety_local": {"primary": "sppt_local", "fallback": "sppt"},
    "construction_std": {"primary": "gongbiaoku", "fallback": "std_gov"},
    "energy": {"primary": "energy", "fallback": "std_gov"},
    "railway": {"primary": "tdpress", "fallback": "std_gov"},
    "cultural": {"primary": "ncha", "fallback": "std_gov"},
}


def is_recently_published(pub_date_str: str, window_days: int = 28) -> bool:
    """判断发布时间是否在指定天数内（不满 window_days 天返回 True）。
    用于决定是否允许下载。
    """
    from datetime import datetime, timedelta

    if not pub_date_str:
        return False
    try:
        pub_date = datetime.strptime(pub_date_str, "%Y-%m-%d")
        return datetime.now() - pub_date < timedelta(days=window_days)
    except (ValueError, TypeError):
        return False
