# 模块：项目/扫描/解析器/____脚本
# 标准文件名解析器 — 按代号分流：国内/国际/国外三路解析

import logging
import os
import re
from typing import Dict, Optional

from ...models import ParsedStdInfo
from ..edition_detect import strip_edition
from ._constants import (
    _EDITION_SKIP,
    _ENDORSER,
    _LANG_DETECTOR,
    _NUM,
    _PART_LONG,
    _PART_SHORT,
    _PFX,
    _ROMAN_MAP,
    _SEP,
    _SEP_LAZY,
    _TYPE,
    _YEAR4,
    _YEAR_DB,
    _YEAR_LOOSE,
    API_TYPES,
    CAC_PREFIXES,
    FOREIGN_CODE_SET,
    IEC_TYPES,
    ISO_IEC_SET,
    ITU_CODES,
    MIL_TYPES,
    PRESERVED_MULTI_WORD,
    SAE_PREFIXES,
    _compile,
)
from ._core import ParserCore
from ._exact_matcher import ExactMatcher
from ._file_kind_detector import FileKindDetector
from ._foreign import _post_process_foreign
from ._language_detector import LanguageDetector
from ._number_extractor import NumberExtractor
from ._result_builder import ResultBuilder
from ._text_cleaner import TextCleaner

logger = logging.getLogger(__name__)

# 修改单标识：`第1号修改单` / `第 2 号修改单` / `修改单(第1号)`（D1-2）。
_AMENDMENT_RE = re.compile(r"第\s*(\d+)\s*号\s*修改单")

# 两位年份：`GB1234-20` / `GB/T 1234-86`（D1-1）。只匹配“代号+编号-两位数字”结尾。
_SHORT_YEAR_RE = re.compile(
    r"^(?P<head>[A-Z]{2,}(?:\s*/\s*[A-Z]+)?\s*[\d\.]+\s*-\s*)(?P<yy>\d{2})"
    r"(?P<tail>(?:\s.*)?)$"
)


class StandardParser:
    """增强型标准文件名解析器，支持精确匹配和模糊匹配，兼容历史两位年份。

    匹配通道委托给 ExactMatcher（组合注入），辅助方法为 staticmethod 绑定。
    """

    # 静态方法代理（供通过._解析器._()回调）
    _clean = staticmethod(TextCleaner.clean)  # type: ignore[assignment]
    _detect_language = staticmethod(LanguageDetector.detect)  # type: ignore[assignment]
    _detect_file_kind = staticmethod(FileKindDetector.detect)  # type: ignore[assignment]
    _normalize_year = staticmethod(NumberExtractor.normalize_year)  # type: ignore[assignment]
    _extract_number = staticmethod(NumberExtractor.extract_number)  # type: ignore[assignment]
    _extract_num_prefix = staticmethod(NumberExtractor.extract_num_prefix)  # type: ignore[assignment]
    _extract_part = staticmethod(NumberExtractor.extract_part)  # type: ignore[assignment]
    _clean_std_name = staticmethod(ResultBuilder.clean_std_name)  # type: ignore[assignment]
    _validate_result = staticmethod(ResultBuilder.validate_result)  # type: ignore[assignment]

    def __init__(self, code_mapping: Dict[str, str], log: logging.Logger | None = None) -> None:
        """初始化标准解析器。
        Args:
            code_mapping: 标准代号映射表（如 {'GB/T': 'GB/T', 'GBT': 'GB/T'}）
            log: 日志记录器，默认使用模块级 logger
        """
        self.code_mapping = code_mapping
        self.log = log or logger
        self._core = ParserCore(code_mapping, lambda: self._current_file_kind)

        # 精确匹配（带年份）—"接口610-2004","1092.1-2018","9001:2015"
        self.regex = _compile(_PFX, _SEP, _NUM, _PART_SHORT, _EDITION_SKIP, _SEP, _YEAR4)
        # 精确匹配（无年份）—"--810"（字母修订版，无年份）
        self.regex_no_year = _compile(_PFX, _SEP, _NUM, _PART_SHORT)
        # 带类型前缀的精确匹配—"/560-1980","接口6-2023","1234-86"
        self.regex_typed = _compile(
            _PFX,
            _ENDORSER,
            r"(?:\s+|(?:\-))",
            _TYPE,
            _NUM,
            _EDITION_SKIP,
            _SEP_LAZY,
            r"[\-]?",
            _YEAR_LOOSE,
            r"?",
            _PART_LONG,
            _SEP,
        )
        # _回退（无分册号）—当因尾部分册号匹配失败时使用
        self.regex_typed_v2 = _compile(
            _PFX,
            _ENDORSER,
            r"(?:\s+|(?:\-))",
            _TYPE,
            _NUM,
            _EDITION_SKIP,
            _SEP_LAZY,
            r"[\-]?",
            _YEAR_LOOSE,
            r"?",
        )
        # 无年份专用（批次10 B-7）：`regex_typed` 的 `[\-]?` 会吞掉分册分隔符，
        # 导致 `API 579-1` 的 part 丢失；年份缺省时优先用本正则（分册号仍用 _PART_LONG）。
        self.regex_typed_no_year = _compile(
            _PFX,
            _ENDORSER,
            r"(?:\s+|(?:\-))",
            _TYPE,
            _NUM,
            _EDITION_SKIP,
            _PART_LONG,
        )
        # 地方标准—"数据库11/1951-2021","数据库3501/002-2023","数据库50/1982-2026"
        self.regex_db = _compile(
            r"DB\s?(?P<code>\d{2,4})",  # DB + 可选空格 + 2~4位行政区划代码
            r"(?:/(?P<type>T))?",  # 可选 /T 推荐性标识
            _SEP,
            r"(?P<number>\d{2,5})",  # 顺序号 2~5位
            _SEP,
            _YEAR_DB,
        )
        # 组合实例（匹配通道委托）
        self._matcher = ExactMatcher(self)

    # ──实例方法代理（委托，供通过._解析器回调）──

    def _trim_prefix(self, prefix: str, text: str) -> str:
        return self._core.trim_prefix(prefix, text)

    def _build_result(
        self,
        text: str,
        match_end: int,
        logical_code: str,
        number: int,
        part: Optional[int],
        year: int,
        num_prefix: str = "",
        num_suffix: str = "",
        raw_number: str = "",
        file_kind: str | None = None,
        require_year: bool = True,
    ) -> Optional[ParsedStdInfo]:
        """委托给 ParserCore 构建 ParsedStdInfo，供 ExactMatcher 内部调用。"""
        return self._core.build_result(
            text,
            match_end,
            logical_code,
            number,
            part,
            year,
            num_prefix,
            num_suffix,
            raw_number,
            file_kind,
            require_year,
        )

    # ──公共接口────────────────────────────────────────────

    def _preprocess_input(self, filename: str) -> tuple[str, str, str, str]:
        """输入规范化：路径→文件名、清理、两位年份展开、语言检测、文件属性标记。
        返回 (cleaned, raw_ext, language, basename)。"""
        basename = os.path.splitext(filename)[0]
        raw_ext = os.path.splitext(filename)[1] or ".pdf"
        # 先剥离英文序数版次（11th / 11th Edition），否则 regex_typed 的两位年份分支
        # 会把 `11` 当 2011（批次10 B-10）；名称信息保留在 basename/语言检测路径。
        cleaned = self._expand_short_year(strip_edition(self._clean(basename)))
        language = self._detect_language(basename)
        self._current_file_kind = self._detect_file_kind(basename)
        return cleaned, raw_ext, language, basename

    @staticmethod
    def _expand_short_year(text: str) -> str:
        """把 `GB1234-20` 这类两位年份展开为四位（D1-1）。

        两位年份按“70 分界”换算（20→2020、86→1986），避免 `normalize_year` 的
        1900+yy 把 2000 年代标准算成 1920。仅在“代号+编号-两位数字结尾”时生效，
        不影响 `1234.5` 这类分部号。
        """
        m = _SHORT_YEAR_RE.match(text)
        if not m:
            return text
        yy = int(m.group("yy"))
        full = 2000 + yy if yy < 70 else 1900 + yy
        return f"{m.group('head')}{full}{m.group('tail')}"

    def _enrich_and_finalize(
        self,
        info: ParsedStdInfo | None,
        raw_ext: str,
        language: str,
        filename: str,
        channel: str,
    ) -> ParsedStdInfo | None:
        """补全元数据 + 日志 + 后处理。info 为 None 时直接返回 None。"""
        if info is None:
            return None
        info.ext = raw_ext
        if language:
            info.language = language
        amendment = _AMENDMENT_RE.search(filename)
        if amendment:
            # 修改单是独立文件（GB/T 19411-2024 第1号修改单），必须与本体可区分：
            # 用 file_kind 承载“第N号修改单”，文件名/索引名都会带上（D1-2）。
            marker = f"第{amendment.group(1)}号修改单"  # i18n-allow: 文件名标识，进 file_kind
            info.file_kind = f"{info.file_kind} {marker}".strip()
        # i18n-allow: 内部调试日志
        logger.debug("解析: %s -> %s %s (%s)", filename, info.logical_code, info.get_full_number(), channel)
        return self._post_process(info)

    def parse(self, filename: str) -> Optional[ParsedStdInfo]:
        """解析文件名，按标准代号分流到对应解析分支。"""
        # 工程图号（45000CV-DP01-0002）不是标准号；DP01/DW01 会被误判为 DP0/DW0
        if re.match(r"^\d{5}[A-Z]{2}-[A-Z]{2}\d{2}-\d{4}", os.path.basename(filename)):
            self.log.info("解析跳过: 工程图号 %s", filename)  # i18n-allow: 内部排障日志
            return None
        cleaned, raw_ext, language, basename = self._preprocess_input(filename)

        channels = [
            (self._matcher._exact_match_db, cleaned, "DB"),
            (self._matcher._exact_match_group, cleaned, "group"),
            (self._matcher._exact_match_bpvc, cleaned, "BPVC"),
            (self._matcher._exact_match_asme_series, cleaned, "ASME"),
            (self._matcher._exact_match_itu, cleaned, "ITU"),
            (self._matcher._exact_match, cleaned, "exact"),
            (self._matcher._exact_match_typed, cleaned, "typed"),
            (self._matcher._fuzzy_match_with_context, basename, "fuzzy"),
            (self._matcher._exact_match_no_year, cleaned, "no_year"),
        ]
        for match_fn, arg, channel in channels:
            result = self._enrich_and_finalize(match_fn(arg), raw_ext, language, filename, channel)
            if result is not None:
                return result

        # B1（0.250.0，Win 输入容错）：严格通道全部失败后，复用 `parse_std_number` 的
        # 混输容错兜底（`TSG 气瓶安全技术规程 23-2021.pdf` 这类「名称+编号」文件名）。
        tolerant = self._parse_tolerant_number(cleaned, os.path.splitext(filename)[0])
        if tolerant is not None:
            return self._enrich_and_finalize(tolerant, raw_ext, language, filename, "tolerant")

        # A-9：统一失败日志为四段键值（与项目既有 "xxx失败: key=%s" 风格一致，见
        # announcement/base.py、core/audit.py、core/cache_manager.py），便于 grep 与排障。
        self.log.info(
            "解析失败: path=%s type=%s error=%s detail=%s",  # i18n-allow: 内部排障日志
            filename,
            raw_ext,
            "no_match",
            f"{len(channels)}_matchers",
        )
        return None

    def _normalize_logical_code(self, raw_code: str) -> str:
        """把 `parse_std_number` 的 `raw_code` 归一为解析器既有 `logical_code` 口径。

        `parse_std_number` 返回 `GB/T` / `DB35/T` 这类带斜杠原形，而解析器内部代号表
        以去斜杠形态为键（`GBT → GB/T`）；两者都查不到时保留原形（如 `TSG`）。
        """
        compact = raw_code.replace(" ", "").replace("/", "")
        return self.code_mapping.get(compact) or self.code_mapping.get(raw_code) or raw_code

    def _parse_tolerant_number(self, text: str, raw_base: str = "") -> Optional[ParsedStdInfo]:
        """名称+编号混输容错兜底：严格通道失败后按 0.241 语义抽取内嵌编号。

        - 只调用 `pilotstd.core.std_utils.parse_std_number`（唯一容错实现），解析器
          不另写正则；命中后用规范编号构造 `ParsedStdInfo`（后续查询直接用规范编号）。
        - `raw_filename` / `source_name` 保留扫描到的原始文件名（不含扩展名），
          供表格/索引展示「原串」，不把混输串当标准名写入 `std_name`。
        - 纯名称/纯数字等无法抽取编号的输入仍返回 `None`，既有失败行为不变。
        """
        if not text:
            return None
        from ...core.std_utils import parse_std_number

        parsed = parse_std_number(text)
        if not parsed:
            return None
        raw_code = str(parsed.get("raw_code") or parsed.get("code") or "").strip()
        number = parsed.get("number")
        year = int(parsed.get("year") or 0)
        if not raw_code or not isinstance(number, int) or number <= 0:
            return None
        info = self._core.build_result(
            text,
            len(text),  # 名称在编号之前/之外时没有可提取的尾部名称
            self._normalize_logical_code(raw_code),
            number,
            parsed.get("part"),
            year,
            num_prefix=str(parsed.get("num_prefix") or ""),
            num_suffix=str(parsed.get("num_suffix") or ""),
            raw_number=str(number),
        )
        if info is None:
            return None
        if raw_base:
            info.raw_filename = raw_base
            info.source_name = raw_base
        return info

    def _classify_code(self, logical_code: str) -> str:
        """按标准代号返回分类: domestic / iso_iec / foreign / unknown。
        内部委托 classify_std_code()，再做返回值映射。"""
        from ...core.std_utils import classify_std_code

        # 带类型前缀（/类型脚本/）按国外标准处理，触发___修正
        parts = logical_code.split()
        if len(parts) > 1 and parts[0].upper() == "IEC" and parts[1].upper() in IEC_TYPES:
            return "foreign"

        cat = classify_std_code(logical_code)
        if cat in ("gb", "industry", "db"):
            return "domestic"
        if cat == "iso_iec":
            return "iso_iec"
        if cat == "foreign":
            return "foreign"
        return "unknown"

    def _post_process(self, info: ParsedStdInfo) -> ParsedStdInfo:
        """根据代号分类做定向后处理，并把代号归一到 canonical（保留原始代号）。

        v0.265.0 别名层：`ANSI API`/`ANSI/API` → `API`、`NBSHT` → `NB/SH/T`、
        `JBZQ` → `JB/ZQ`、`TCCSAS` → `T/CCSAS`（见 `core/std_code_alias.parser_code`）。
        采纳族（`BS EN`/`BS EN ISO` 等）保留原前缀，只把 canonical 写进新字段供检索。
        原始代号写 `raw_logical_code`，源文件名仍在 `raw_filename`/`source_name`，展示不回退。
        """
        from ...core.std_code_alias import canonical_code, parser_code

        if not info.raw_logical_code:
            info.raw_logical_code = info.logical_code
        info.canonical_code = canonical_code(info.logical_code)
        family = self._classify_code(info.logical_code)
        if family == "domestic":
            info.num_prefix = ""
            # 保留 `language`：同一标准的中文版/英文版必须能在索引里区分（D1-3）。
        elif family == "iso_iec":
            pass  # ISO/IEC 保留语言标记
        elif family == "foreign":
            if not info.language:  # parse() 入口未识别到时再尝试
                info.language = self._detect_language(info.raw_filename)
            _post_process_foreign(info)
        info.logical_code = parser_code(info.logical_code)
        return info


__all__ = [
    "StandardParser",
    "PRESERVED_MULTI_WORD",
    "FOREIGN_CODE_SET",
    "ISO_IEC_SET",
    "ITU_CODES",
    "CAC_PREFIXES",
    "API_TYPES",
    "IEC_TYPES",
    "MIL_TYPES",
    "SAE_PREFIXES",
    "_ROMAN_MAP",
    "_LANG_DETECTOR",
]
