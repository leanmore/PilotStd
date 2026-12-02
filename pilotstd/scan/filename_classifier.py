# 模块：文件系统扫描/未识别文件原因分类
"""扫描"未识别文件"的失败原因分类器（纯函数，无 IO、无 DB）。

## 为什么需要
生产 `scan_complete`（804 文件 / 757 成功 / 29 无法识别）把 PDF/DOC/DOCX 全部写成
"文件格式无法识别"，但这些文件格式其实是被支持的——真实原因是**标准号识别失败**。
把业务判定散落在 UI/manager 里既不可测、也会各处漂移，故收敛为本模块的纯函数：
输入文件名 → 输出**稳定原因码**（i18n 文案由 `reason_text` 统一翻译）。

## 判定顺序（先排除"根本不是标准文件"的噪声，再判标准号缺陷）
1. 扩展名不在支持集合 → `unsupported_extension`（如 .zip/.rar/.xls/.png）；
2. 文件名含公告/文号特征（`〔2024〕`、`第N号`、公告/通知/指导意见/办法）→
   `announcement_document`（这类文件本就不该按标准号识别）；
3. 含"对照表/手册/目录/资料"等资料词且**不含**"代号+编号" → `non_standard_material`；
4. 含"代号+编号"但缺 4 位年份（如 `TSG 21 固定式压力容器…`）→ `missing_year`；
5. 其余 → `unrecognized_standard_number`（兜底，不再冒充"格式问题"）。

## 契约
`classify_reason_code` 纯函数（同输入恒同输出），`reason_text` 只做 i18n 查表；
分类器**不读文件内容、不碰 DB、不依赖 UI**。
"""

from __future__ import annotations

import os
import re
from typing import Iterable

from pilotstd.i18n import t

# 与 `FileScanner` 默认 `scan.extensions` 一致；调用方可传扫描器的实际配置覆盖。
DEFAULT_SUPPORTED_EXTENSIONS: tuple[str, ...] = (".pdf", ".doc", ".docx", ".txt")

# 原因码（稳定机器键；不得直接展示给用户）
REASON_UNSUPPORTED_EXTENSION = "unsupported_extension"
REASON_ANNOUNCEMENT_DOCUMENT = "announcement_document"
REASON_NON_STANDARD_MATERIAL = "non_standard_material"
REASON_MISSING_YEAR = "missing_year"
REASON_UNRECOGNIZED_STANDARD_NUMBER = "unrecognized_standard_number"

# 公告/文号特征：〔2024〕、[2024]、第 5 号
_ANNOUNCEMENT_NO_RE = re.compile(r"〔\s*\d{4}\s*〕|\[\s*\d{4}\s*\]|第\s*\d+\s*号")  # i18n-allow: 文件名匹配模式
# 公告类关键词（匹配文件名用，不是展示文案）
_ANNOUNCEMENT_KEYWORDS: tuple[str, ...] = (  # i18n-allow: 文件名匹配关键词
    "公告",  # i18n-allow: 文件名匹配关键词
    "通知",  # i18n-allow: 文件名匹配关键词
    "指导意见",  # i18n-allow: 文件名匹配关键词
    "办法",  # i18n-allow: 文件名匹配关键词
)
# 资料类关键词：出现且无标准号时判"非标准资料"
_MATERIAL_KEYWORDS: tuple[str, ...] = (  # i18n-allow: 文件名匹配关键词
    "对照表",  # i18n-allow: 文件名匹配关键词
    "手册",  # i18n-allow: 文件名匹配关键词
    "目录",  # i18n-allow: 文件名匹配关键词
    "资料",  # i18n-allow: 文件名匹配关键词
    "汇编",  # i18n-allow: 文件名匹配关键词
    "指南",  # i18n-allow: 文件名匹配关键词
)

# 标准代号 + 编号（如 GB 50517、TSG 21、API 617、SY/T 0001、HG 20592）
_CODE_NUMBER_RE = re.compile(r"(?:^|[^A-Za-z])(?P<code>[A-Z]{2,}(?:\s*/\s*[A-Z]+)?)\s*(?P<num>\d+(?:\.\d+)?)")
# 年份：分隔符 + 4 位年份（`-2010`、`—2010`、`:2010`）
_YEAR_RE = re.compile(r"[-—–－:：]\s*(?:19|20)\d{2}(?!\d)")

_REASON_I18N_KEY: dict[str, str] = {
    REASON_UNSUPPORTED_EXTENSION: "notification.scan.scan_complete.reason.unsupported_extension",
    REASON_ANNOUNCEMENT_DOCUMENT: "notification.scan.scan_complete.reason.announcement_document",
    REASON_NON_STANDARD_MATERIAL: "notification.scan.scan_complete.reason.non_standard_material",
    REASON_MISSING_YEAR: "notification.scan.scan_complete.reason.missing_year",
    REASON_UNRECOGNIZED_STANDARD_NUMBER: "notification.scan.scan_complete.reason.unrecognized_standard_number",
}


def _normalize_extensions(supported_exts: Iterable[str] | None) -> tuple[str, ...]:
    """归一扩展名集合；配置缺失/类型异常时回落默认集合（宁可误判"格式支持"）。"""
    if not supported_exts:
        return DEFAULT_SUPPORTED_EXTENSIONS
    try:
        values = [str(ext).strip().lower() for ext in supported_exts]
    except TypeError:
        return DEFAULT_SUPPORTED_EXTENSIONS
    normalized = tuple(ext if ext.startswith(".") else f".{ext}" for ext in values if ext)
    return normalized or DEFAULT_SUPPORTED_EXTENSIONS


def classify_reason_code(filename: str, supported_exts: Iterable[str] | None = None) -> str:
    """把未识别文件名归类为稳定原因码（纯函数）。

    :param filename: 文件名或完整路径（只看 basename 与扩展名）。
    :param supported_exts: 扫描器支持的扩展名集合（`.pdf` 形式或 `pdf` 形式均可）。
    """
    path = str(filename or "")
    extension = os.path.splitext(path)[1].lower()
    if extension not in _normalize_extensions(supported_exts):
        return REASON_UNSUPPORTED_EXTENSION
    stem = os.path.splitext(os.path.basename(path))[0]
    if _ANNOUNCEMENT_NO_RE.search(stem) or any(keyword in stem for keyword in _ANNOUNCEMENT_KEYWORDS):
        return REASON_ANNOUNCEMENT_DOCUMENT
    has_standard_number = _CODE_NUMBER_RE.search(stem) is not None
    if not has_standard_number and any(keyword in stem for keyword in _MATERIAL_KEYWORDS):
        return REASON_NON_STANDARD_MATERIAL
    if has_standard_number and not _YEAR_RE.search(stem):
        return REASON_MISSING_YEAR
    return REASON_UNRECOGNIZED_STANDARD_NUMBER


def reason_text(reason_code: str) -> str:
    """原因码 → 三语文案；未知原因码回退"未知原因"（不把机器键暴露给用户）。"""
    key = _REASON_I18N_KEY.get(reason_code)
    if not key:
        return t("notification.common.unknown_reason")
    return t(key)


def classify_reason_text(filename: str, supported_exts: Iterable[str] | None = None) -> str:
    """分类并直接返回用户可读原因（`failed_files[].reason` 的唯一写入点）。"""
    return reason_text(classify_reason_code(filename, supported_exts))
