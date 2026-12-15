"""WPS/纯文本公告条目的名称与日期字段解析（0.275.x，从 `parser.py` 拆出守 G-010）。"""

from __future__ import annotations

import re

from ..core.status import Status
from ..core.std_utils import STD_CODE_TOKEN_PATTERN

REPLACES_PATTERN = STD_CODE_TOKEN_PATTERN
# 日期与修饰词模式：只认 WPS/纯文本表格里的字段尾，不做自由文本语义推断。
_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_MODIFIER_RE = re.compile(  # i18n-allow: 解析关键字
    r"(?:标准)?(废止日期|作废日期|发布日期|批准日期|实施日期|废止|作废|发布|批准|实施)\s*[:：]?\s*$"
)
_DATE_TAIL_RE = re.compile(
    r"\s*(?:标准)?(?:废止|作废|发布|批准|实施)(?:日期)?\s*[:：]?\s*"  # i18n-allow: 解析关键字
    r"\d{4}-\d{2}-\d{2}(?:\s+\d{1,3})?[\s\S]*$"
)
_BARE_DATE_TAIL_RE = re.compile(r"\s+\d{4}-\d{2}-\d{2}(?:\s+\d{1,3})?\s*$")
# 修饰词 → 字段的显式映射；未列出的修饰词不猜字段。
_MODIFIER_FIELDS = {
    "废止日期": "expiry_date",  # i18n-allow: 解析关键字
    "作废日期": "expiry_date",  # i18n-allow: 解析关键字
    Status.WITHDRAWN.value: "expiry_date",
    Status.VOIDED.value: "expiry_date",
    "发布日期": "publish_date",  # i18n-allow: 解析关键字
    "批准日期": "publish_date",  # i18n-allow: 解析关键字
    "发布": "publish_date",  # i18n-allow: 解析关键字
    "批准": "publish_date",  # i18n-allow: 解析关键字
    "实施日期": "implementation_date",  # i18n-allow: 解析关键字
    "实施": "implementation_date",  # i18n-allow: 解析关键字
}
# 表头/版式噪声词：清理最终名称时去除，保留日期模式时跳过日期列名。
_HEADER_KEYWORDS = (
    "国家标准",  # i18n-allow: 解析关键字
    "行业标准",  # i18n-allow: 解析关键字
    "地方标准",  # i18n-allow: 解析关键字
    "指导性技术文件",  # i18n-allow: 解析关键字
    "标准化指导性技术文件编号",  # i18n-allow: 解析关键字
    "标准化指导性技术文件名称",  # i18n-allow: 解析关键字
    "标准编号",  # i18n-allow: 解析关键字
    "标准名称",  # i18n-allow: 解析关键字
    "代替标准号",  # i18n-allow: 解析关键字
    "实施日期",  # i18n-allow: 解析关键字
    "发布日期",  # i18n-allow: 解析关键字
    "复审结论",  # i18n-allow: 解析关键字
    "标准废止日期",  # i18n-allow: 解析关键字
    "代替文件号",  # i18n-allow: 解析关键字
)  # i18n-allow: 解析关键字
_DATE_HEADER_KEYWORDS = frozenset({"实施日期", "发布日期", "标准废止日期"})  # i18n-allow: 解析关键字


def clean_wps_name(name: str, *, keep_dates: bool = False) -> str:
    """清理 WPS 文本名称；默认剥掉日期尾巴与行号，`keep_dates=True` 供全文拆条保留日期。"""
    text = str(name or "")
    # 页码/页眉噪声先清掉，再处理日期尾巴与表头词，顺序不能反。
    text = re.sub(r"\s*—+\s*PAGE\s*\n?\s*MERGEFORMAT\s*\d*\s*—*\s*", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"PAGE\s*\d+\s*OF\s*\d+", " ", text, flags=re.IGNORECASE)
    text = re.sub(
        r"[^一-鿿　-〿＀-￯"  # i18n-allow: 解析关键字
        r"a-zA-Z0-9\s\-—/\.\(\)（）\d]",
        "",
        text,
    )
    if not keep_dates:
        # 先剥“修饰词 + 日期 + 尾巴”（含第 8 条那种 WPS 二进制残余），再兜底裸日期与行号
        text = _DATE_TAIL_RE.sub(" ", text)
        text = _BARE_DATE_TAIL_RE.sub(" ", text)
    for keyword in _HEADER_KEYWORDS:
        if keep_dates and keyword in _DATE_HEADER_KEYWORDS:
            continue
        text = text.replace(keyword, "")
    return text.strip()


def _modifier_field(prefix: str) -> str:
    """取紧贴日期前的修饰词对应字段；无修饰词返回空串。"""
    match = _DATE_MODIFIER_RE.search(prefix)
    if not match:
        return ""
    return _MODIFIER_FIELDS.get(match.group(1), "")


def parse_entry_dates(field_text: str) -> tuple[str, str, str]:
    """从条目文本提取 (publish_date, implementation_date, expiry_date)。

    日期前的修饰词决定字段；没有修饰词的日期才按原位置兜底（第一/第二个未标记日期
    落到发布/实施）。这样“废止 2026-11-30”不会被误塞进 publish_date。
    """
    matches = list(_DATE_RE.finditer(field_text))
    # 先按修饰词归位；仅无修饰词的日期进入 unlabeled，按原顺序兜底发布/实施。
    values = {"publish_date": "", "implementation_date": "", "expiry_date": ""}
    unlabeled: list[str] = []
    previous_end = 0
    for match in matches:
        prefix = field_text[previous_end : match.start()]
        previous_end = match.end()
        field_name = _modifier_field(prefix)
        if field_name:
            if not values[field_name]:
                values[field_name] = match.group(0)
        else:
            unlabeled.append(match.group(0))
    for field_name in ("publish_date", "implementation_date"):
        if not values[field_name] and unlabeled:
            values[field_name] = unlabeled.pop(0)
    return values["publish_date"], values["implementation_date"], values["expiry_date"]


def parse_entry_fields(field_text: str) -> tuple[str, str, str, str, str]:
    """返回 (std_name, replaces_code, publish_date, implementation_date, expiry_date)。"""
    replaces_code = ""
    # 名称清理与代替标准号抽取都基于原始条目文本，避免互相吞掉。
    std_name = clean_wps_name(field_text)

    replaces_match = REPLACES_PATTERN.search(field_text)
    if replaces_match:
        std_name = clean_wps_name(field_text[: replaces_match.start()])
        replaces_code = replaces_match.group(0)
        field_text = field_text[replaces_match.end() :]

    publish_date, implementation_date, expiry_date = parse_entry_dates(field_text)
    return std_name, replaces_code, publish_date, implementation_date, expiry_date
