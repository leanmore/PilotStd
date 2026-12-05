# 模块：项目//核心/处理器/查询__引擎脚本
"""QueryFlowEngine — 查询相关的纯逻辑层（无 Qt 依赖）。

所有方法输入/输出均为 Python 原生类型或项目 dataclass，
不依赖任何 Qt 控件、对话框或信号。
"""

from __future__ import annotations

import csv
import logging
import re
from typing import Any, Callable

from pilotstd.core import status as status_dict
from pilotstd.core.status import Status

from ....i18n import _ as tr
from ....models import ParsedStdInfo
from ...table_constants import COL_INPUT_KIND
from ...theme_tokens import token_color
from .query_result_semantics import input_kind_label, work_status_text

logger = logging.getLogger(__name__)

# ──状态→颜色映射（DS 语义色；键全部来自 `Status` 枚举，禁止硬编码旧枚举）──
# 与 Web `web/src/utils/stdStatus.ts` 的严重度分级同口径：
#   现行→`successText` / 即将实施→`infoText` / 废止族(含被代替/过期)→`dangerText` /
#   待确认→`warnText` / 未知→无特殊色。
# 只登记「语义令牌名」，具体色值按当前主题由 `theme_tokens.token_color()` 解析（主题感知）；
# 文字统一用 Web 的 `*Text` 变体（对 surface ≥4.5:1），不用 success/danger/info 等填充基色。
_STATUS_TOKEN_MAP: dict[str, str] = {
    Status.ACTIVE.value: "successText",
    Status.UPCOMING.value: "infoText",
    Status.WITHDRAWN.value: "dangerText",
    Status.WITHDRAWN_NORMALIZED.value: "dangerText",
    # BUG-3：被代替/过期此前缺映射 ⇒ 这两类行不着红（Web 端同为 `danger`）
    Status.SUPERSEDED.value: "dangerText",
    Status.VOIDED.value: "dangerText",
    Status.EXPIRED.value: "dangerText",
    Status.PENDING.value: "warnText",
    # 未知态不着色（与改造前一致：表格默认前景色即"次要"层级）
    Status.UNKNOWN.value: "",
}
_FALLBACK_TOKEN = "warnText"  # 旧 `darkYellow`（不可下载覆盖）→ Web `warnText`
# 「废止族」在不可下载时也保持 `danger` 红（被代替/过期的真实查询结果通常不可下载，
# 若被 `warn` 覆盖就仍看不出"这不现行"——BUG-3 的复现正是这两态）。
# 待确认仍按既有口径排除覆盖（NON_OVERRIDABLE_STATUSES 已含）。
_EXCLUDED_FROM_OVERRIDE = status_dict.NON_OVERRIDABLE_STATUSES | frozenset(
    {Status.SUPERSEDED.value, Status.EXPIRED.value}
)
_WEBSITE_NO_CATEGORY = "网站无此分类"  # i18n-allow: 站点返回值（数据常量，非 UI 文案）


class QueryFlowEngine:
    """查询相关的纯逻辑层。

    所有方法均为纯函数风格，不持有 Qt 状态。
    """

    def __init__(self, config: Any) -> None:
        self._config = config

    # ═══════════════════════════════════════════════════════════ 分隔
    # 数据校验
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def validate_standard(standard: str) -> bool:
        """校验标准号格式是否合法（非空 + 含数字）。"""
        return bool(standard and standard.strip() and re.search(r"\d", standard))

    # ═══════════════════════════════════════════════════════════ 分隔
    # 状态映射
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def determine_status_color(status: str, is_downloadable: bool) -> str:
        """根据生效状态和可下载性返回**当前主题**下的十六进制前景色（`Status` 枚举为唯一键来源）。

        规则：现行 → successText、即将实施 → infoText、废止/已废止/作废/被代替/过期 → dangerText、
        待确认 → warnText、未知 → 无着色；不可下载且非废止族/待确认 → warnText 覆盖。
        色值按当前主题解析（`theme_tokens.token_color`），主题切换后新绘制的行即跟随。
        """
        token_name = _STATUS_TOKEN_MAP.get(status, "")
        if not is_downloadable and status not in _EXCLUDED_FROM_OVERRIDE:
            token_name = _FALLBACK_TOKEN
        return token_color(token_name) if token_name else ""

    # ═══════════════════════════════════════════════════════════ 分隔
    # 数据转换
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def build_result_cells(
        result: Any,
        parsed: ParsedStdInfo,
        source_label: str,
    ) -> list[tuple[int, str]]:
        """将 QueryResult + ParsedStdInfo 转换为表格单元格列表 [(col, text), ...]。

        字段映射：
          col1 → 工作状态（四分类文案）, col3 → 标准名称（优先共享结果名，其次解析名/扫描原串，
          全空时显示「（名称未获取）」而不是空白）,
          col4 → 生效状态, col5 → 替代标准, col6 → 发布日期, col7 → 实施日期,
          col8 → 归口单位, col9 → 采标标记, col10 → 输入形态（B1 新增）

        四分类/输入形态均消费共享语义（`query_result_semantics`），本函数不重新分类。
        `parsed.source_name` 是扫描解析时保留的原文件名/原串（B1 输入容错），
        网站未返回名称时用它回显，避免行看起来“没有名称”。
        """
        name = result.standard_name or parsed.std_name or getattr(parsed, "source_name", "") or tr("name_not_available")
        return [
            (1, work_status_text(result, source_label)),
            (3, name),
            (4, result.status),
            (5, result.replaces if result.replaces != _WEBSITE_NO_CATEGORY else ""),
            (6, result.publish_date if result.publish_date != _WEBSITE_NO_CATEGORY else ""),
            (7, result.implementation_date if result.implementation_date != _WEBSITE_NO_CATEGORY else ""),
            (8, result.responsible_dept if result.responsible_dept != _WEBSITE_NO_CATEGORY else ""),
            (9, tr("col_adopted") if result.is_adopted else ""),
            (COL_INPUT_KIND, input_kind_label(result)),
        ]

    @staticmethod
    def parse_csv_content(
        csv_path: str,
        parse_fn: Callable[[str], Any],
    ) -> tuple[list[ParsedStdInfo], list[str]]:
        """解析待确认 CSV 文件，返回 (parsed_list, failed_names)。

        CSV 格式要求：
          - UTF-8-BOM 编码
          - 第 1 列：标准编号
          - 第 2 列：标准名称（可选，用于回填 std_name）
          - 第 1 行为表头（自动跳过）
          - 空行自动跳过

        parse_fn: 接收 "标准号.pdf" 字符串，返回 ParsedStdInfo 或 None。
        """
        parsed_list: list[ParsedStdInfo] = []
        failed_names: list[str] = []
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows = list(reader)
        if not rows:
            return parsed_list, failed_names
        for i, row in enumerate(rows):
            if i == 0:
                continue
            if not row or not row[0].strip():
                continue
            std_num = row[0].strip()
            try:
                parsed = parse_fn(std_num + ".pdf")
            except Exception as e:
                logger.warning("解析标准号失败: %s — %s", std_num, e)
                failed_names.append(std_num)
                continue
            if parsed:
                parsed.std_name = row[1].strip() if len(row) > 1 and row[1].strip() else parsed.std_name
                parsed_list.append(parsed)
            else:
                failed_names.append(std_num)
        return parsed_list, failed_names

    # ═══════════════════════════════════════════════════════════ 分隔
    # 数据过滤
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def filter_empty_standards(standards: list[str]) -> list[str]:
        """过滤空标准号和纯空白字符串。"""
        return [s for s in standards if s and s.strip()]

    # ═══════════════════════════════════════════════════════════ 分隔
    # 数据格式化
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def extract_year_from_std_number(std_num: str) -> str:
        """从标准号末尾提取四位年份（如 'GB/T 1.1-2020' → '2020'）。"""
        match = re.search(r"[-–](\d{4})$", std_num)
        return match.group(1) if match else ""

    @staticmethod
    def build_pending_csv_row(row: dict[str, Any]) -> list[str]:
        """将待确认 DB 行转换为 CSV 行数据列表。"""
        std_num = row.get("standard_number", "")
        year = QueryFlowEngine.extract_year_from_std_number(std_num)
        return [
            std_num,
            row.get("std_name", ""),
            row.get("found_name", ""),
            year,
            row.get("found_number", ""),
            row.get("effect_status", ""),
            str(row.get("score", "")),
            row.get("source_site", ""),
        ]

    @staticmethod
    def build_pending_csv_headers() -> list[str]:
        """返回待确认 CSV 表头标签列表。"""
        return [
            tr("query_pending_col_std_number"),
            tr("query_pending_col_source_filename"),
            tr("query_pending_col_web_name"),
            tr("query_pending_col_local_year"),
            tr("query_pending_col_web_number"),
            tr("query_pending_col_status"),
            tr("query_pending_col_confidence"),
            tr("query_pending_col_source_site"),
        ]

    # ═══════════════════════════════════════════════════════════ 分隔
    # 列表操作
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def deduplicate_standards(standards: list[str]) -> list[str]:
        """标准号去重（保持原始顺序）。"""
        seen: set[str] = set()
        result: list[str] = []
        for s in standards:
            if s not in seen:
                seen.add(s)
                result.append(s)
        return result

    # ═══════════════════════════════════════════════════════════ 分隔
    # 批量处理
    # ═══════════════════════════════════════════════════════════ 分隔

    @staticmethod
    def batch_parse_standards(
        standards: list[str],
        parse_fn: Callable[[str], Any],
    ) -> list[dict[str, Any]]:
        """批量解析标准号，返回结构化数据列表。

        每个元素为 {"standard": str, "parsed": ParsedStdInfo | None, "error": str | None}。
        """
        results: list[dict[str, Any]] = []
        for s in standards:
            try:
                parsed = parse_fn(s + ".pdf")
                results.append({"standard": s, "parsed": parsed, "error": None})
            except Exception as e:
                results.append({"standard": s, "parsed": None, "error": str(e)})
        return results
