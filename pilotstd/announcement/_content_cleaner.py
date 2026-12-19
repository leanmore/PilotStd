# 模块：项目//__清理器脚本
# 公告正文清洗—从匹配器脚本拆分

import logging
import re

logger = logging.getLogger(__name__)

# ── 常量 ──────────────────────────────────────────────

# 标准号行首正则（防误伤正文中的字母组合）
_STD_CODE_LINE_PATTERN = re.compile(
    r"^(GB|GB/T|GB/Z|HG|HG/T|JB|JB/T|SN|SN/T|WS|WS/T|MH|MH/T|"
    r"YB|YB/T|YS|YS/T|JT|JT/T|TY|TY/T|DB|DB/T|DY|DY/T|"
    r"FZ|QB|QC|SJ|WJ|YD|GY|LY|MT|NB|YC|JR|DZ|HY/T|HY|TD|"
    r"DL|TB|YY|AQ)\s*[\d ]"
)

# 通用标准号行首兜底：2+大写字母+可选数字(地区码)+可选/或/+空格+数字
# 匹配未被____白名单覆盖的行业/地方标准前缀（如/、数据库44/）
_GENERIC_STD_CODE_LINE = re.compile(r"^[A-Z]{2,}\d*(?:/[A-Z])?\s+\d")

# 统计汇总表 + 标准清单表列名关键词
_STATS_COLUMN_KEYWORDS = [
    # 统计汇总表（备案月报）
    "标准发布部门",
    "省市区",
    "行业领域",
    "备案数量",
    "发布部门",
    "备案单位",
    "统计",
    "合计",
    # 标准清单表（国标/行标/地标公告）
    "标准编号",
    "标准名称",
    "代替标准",
    "实施日期",
    "发布日期",
    "作废日期",
    "废止日期",
    "主管部门",
    "代替标准号",
    "备案号",
    "复审结论",
]

# 公告引言段落模式（退出表格区块的信号）
_ANNOUNCEMENT_INTRO_PATTERN = re.compile(r"\d{4}年\d{1,2}月.*(?:共(?:发布|废止)|批准|公告如下|现予以|现发布)\d*项?")

# 独立日期行模式
_DATE_LINE_PATTERN = re.compile(r"^\d{4}[-年]\d{1,2}[-月]\d{1,2}日?$")

# 附表标题模式
_APPENDIX_TITLE_PATTERN = re.compile(r"^附表\d+")

# 落款日期拆分模式：末尾 "机关名称 日期"
_SIGNATURE_DATE_PATTERN = re.compile(
    r"(.{4,}(?:委员会|管理局|总局|部|厅|局|院|中心|公司|协会))\s+(\d{4}[-年]\d{1,2}[-月]\d{1,2}日?)$"
)

# 公告标题行精确匹配集合
_HEADING_LINES = {
    "公告", "备案月报",
    "中华人民共和国国家标准",
    "中华人民共和国行业标准",
    "中华人民共和国地方标准",
    "行业标准公告", "行业标准备案公告",
    "地方标准公告",
}

# 动态文号模式：2026年第31号、2025年第8号、2026年第5号（总第313号）等
# 括号兼容全角（（总第…号））与半角（(总第…号)），源站两种混用
_ISSUE_NO_PATTERN = re.compile(r"^\d{4}年第\d+号(?:[（(]总第\d+号[）)])?$")

# 防退化保险：标题集合缺失关键首行时仅告警，不运行时改常量
_REQUIRED_HEADINGS = {"中华人民共和国行业标准", "中华人民共和国地方标准"}
_missing = _REQUIRED_HEADINGS - _HEADING_LINES
if _missing:
    logger.warning("_HEADING_LINES 缺失关键标题: %s，请补全常量", _missing)

# 落款机关后缀模式（阶段：扩展规则）
_ORG_SUFFIX_PATTERN = re.compile(r"(?:委员会|管理局|总局|部|厅|局|院|中心|公司|协会)$")


# ──公开接口──────────────────────────────────────────


def clean_announcement_content(content: str) -> str:
    """状态机清洗公告正文：剥离标准清单表格，保留公文引言和废止段落。

    逐行处理，三种状态转移：
      - 进入表格：序号+统计列名 / 附表标题 / 标准号行首 / "中文名称："
      - 退出表格：公告引言段落 / 独立日期行
      - 正常文本：保留

    输出：包裹 <p> 标签的 HTML 字符串，落款日期自动拆分右对齐。
    """
    if not content:
        return ""

    lines = content.split("\n")
    result: list[str] = []
    in_table = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            if not in_table:
                result.append("")
            continue

        if _is_table_entry(stripped):
            in_table = True
            continue
        if in_table and _is_table_exit(stripped):
            in_table = False
            result.append(stripped)
            continue
        if in_table:
            continue

        result.append(stripped)

    # ──后处理：包裹<>标签──
    paragraphs: list[str] = []
    current: list[str] = []
    for line in result:
        if line == "":
            if current:
                paragraphs.append(" ".join(current))
                current = []
        else:
            current.append(line)
    if current:
        paragraphs.append(" ".join(current))

    if not paragraphs:
        return ""

    # ── 落款日期拆分 ──
    if paragraphs:
        last = paragraphs[-1]
        m = _SIGNATURE_DATE_PATTERN.search(last)
        if m:
            org = m.group(1).strip()
            date_str = m.group(2).strip()
            prefix = last[: m.start()].strip()
            if prefix:
                paragraphs[-1] = prefix
                paragraphs.append(org)
            else:
                paragraphs[-1] = org
            paragraphs.append(date_str)

    html_parts = [_build_paragraph_tag(p) for p in paragraphs]

    return "\n".join(html_parts)


# ── 内部辅助 ──────────────────────────────────────────


def _classify_paragraph(text: str) -> str:
    """段落语义分类，按优先级匹配（命中即停）。
    优先级：date > heading > issue_no > signature > body
    """
    stripped = text.strip()
    if _DATE_LINE_PATTERN.match(stripped):
        return "announce-date"
    if stripped in _HEADING_LINES:
        return "announce-heading"
    if _ISSUE_NO_PATTERN.match(stripped):
        return "announce-heading"
    # 国标主标题：以"关于"开头、以"公告/通知/决定"结尾、长度≤80字
    if len(stripped) <= 80 and re.match(r"^关于.{2,76}(公告|通知|决定)$", stripped):
        return "announce-heading"
    # 取最后一个空格分隔片段，判断是否以机关后缀结尾
    segments = stripped.split()
    if segments and _ORG_SUFFIX_PATTERN.search(segments[-1]):
        return "announce-signature"
    return "announce-body"


def _build_paragraph_tag(text: str) -> str:
    """根据语义分类构建带 class 的 <p> 标签。"""
    cls = _classify_paragraph(text)
    return f'<p class="{cls}">{text}</p>'


def _is_table_entry(stripped: str) -> bool:
    """检测是否进入表格区块。"""
    if stripped.startswith("序号"):
        if any(kw in stripped for kw in _STATS_COLUMN_KEYWORDS):
            return True
    if re.match(r"^\d+\s+[A-Z]+[/\s]", stripped):
        return True
    if _APPENDIX_TITLE_PATTERN.match(stripped):
        return True
    if _STD_CODE_LINE_PATTERN.match(stripped):
        return True
    if _GENERIC_STD_CODE_LINE.match(stripped) and len(stripped) < 80:
        # 兜底：匹配白名单遗漏的标准号行首，长度限制防误伤长文本
        return True
    if stripped.startswith("中文名称：") or stripped.startswith("中文名称:"):
        return True
    # 普通正文只出现一两个统计列名不会命中；同一行含至少 3 个不同统计列名才判为表格入口，从该行起整段内容被丢弃直到
    # _is_table_exit 命中。
    # 阈值取 3 的依据待作者确认。
    if sum(1 for kw in _STATS_COLUMN_KEYWORDS if kw in stripped) >= 3:
        return True
    return False


def _is_table_exit(stripped: str) -> bool:
    """检测是否退出表格区块。"""
    if _ANNOUNCEMENT_INTRO_PATTERN.search(stripped):
        return True
    if _DATE_LINE_PATTERN.match(stripped):
        return True
    # 这个退出判断只在已处于表格状态时生效；带序号但长度不超过 10 的行不会结束表格状态，仍会被当表格内容丢弃，阈值 10
    # 的依据待作者确认。
    if re.match(r"^[一二三四五六七八九十\d]+[、．.]", stripped) and len(stripped) > 10:
        return True
    # 同样只在表格状态内判断；无制表符、含句读但长度不超过 20 的行不会结束表格，仍被当表格内容丢弃，阈值 20
    # 的依据待作者确认。
    if "\t" not in stripped and re.search(r"[。；，、]", stripped) and len(stripped) > 20:
        return True
    return False
