# 模块：项目//__解析器脚本
# 附件解析与正文提取—从解析器脚本拆分

import logging
import re
from io import BytesIO
from typing import Any, Optional, cast

from bs4 import BeautifulSoup

from ._wps_utils import _clean_wps_fulltext, _split_wps_entries

logger = logging.getLogger(__name__)


def parse_attachment_text(attachment_bytes: bytes, filename: str = "") -> str:
    """根据附件文件名后缀选择合适的解析方法，提取纯文本。"""
    name_lower = filename.lower()
    if name_lower.endswith(".wps"):
        return parse_wps_text(attachment_bytes)
    if name_lower.endswith(".pdf"):
        return _parse_pdf_text(attachment_bytes)
    if name_lower.endswith(".doc"):
        # 部分备案公告把 Word 97(.doc) 当 WPS 文本容器；优先按 UTF-16 文本提取
        text = parse_wps_text(attachment_bytes)
        if text:
            return text
        return _parse_docx_text(attachment_bytes)
    if name_lower.endswith(".docx"):
        return _parse_docx_text(attachment_bytes)
    # 文件类型未知时依次尝试所有解析器，取首个有意义的输出
    # NEW-11：每个解析器失败都要留痕，否则"三种全失败"时只剩末尾一句
    # 「无法解析附件：未知格式」，看不到是哪个解析器、什么异常，无法定位问题。
    errors: list[str] = []
    for parser in (parse_wps_text, _parse_pdf_text, _parse_docx_text):
        try:
            text = parser(attachment_bytes)
            if text and len(text) > 20:  # 仅未知后缀走此回退链；不足 20 字的输出被跳过，阈值依据待作者确认
                return text
        except Exception as e:  # 单个解析器异常只记入 errors 并继续试下一个；三种都无有效输出才返回空串
            # 解析器可能是测试替身（Mock），没有 __name__ —— 用安全取名兜底
            parser_name = getattr(parser, "__name__", None) or type(parser).__name__
            errors.append(f"{parser_name}: {type(e).__name__}: {e}")
            logger.warning("附件解析器 %s 失败: %s", parser_name, e)  # i18n-allow: 内部运维日志
    logger.warning(
        "无法解析附件：未知格式（已尝试 %d 个解析器，失败详情: %s）",  # i18n-allow: 内部运维日志
        len(errors),
        " | ".join(errors) if errors else "无异常但均无有效输出",
    )
    return ""


def parse_wps_text(raw_bytes: bytes) -> str:
    """从 .wps 文件的原始字节中提取可读文本。

    .wps 文件是 OLE2 容器内包 UTF-16LE 编码的文本。
    直接按 UTF-16LE 解码，清洗格式标记后按标准号切分条目。
    """
    from .parser import STD_CODE_PATTERN, _clean_wps_name

    try:
        text = raw_bytes.decode("utf-16-le", errors="ignore")
    # 正常 bytes 用 errors="ignore" 解码不会抛，只有异常输入才走到这里；WPS 解码失败只告警并返回空串。
    # .doc 路径会继续试 DOCX、未知后缀继续试后面的解析器；.wps 路径由调用方按空正文处理。
    except Exception as e:
        # i18n-allow: 内部运维日志
        logger.warning("附件解析失败（WPS 解码）: %s", e)
        return ""

    text = _clean_wps_fulltext(text)
    entries = _split_wps_entries(text, STD_CODE_PATTERN)

    cleaned = []
    for entry in entries:
        # 去除不可打印字符，保留换行制表符
        chars = [ch for ch in entry if ch.isprintable() or ch in "\n\r\t"]
        entry = "".join(chars)
        entry = _clean_wps_name(entry, keep_dates=True)
        if entry:
            cleaned.append(entry)

    return "\n".join(cleaned)


def _parse_pdf_text(raw_bytes: bytes) -> str:
    """从 PDF 原始字节中提取纯文本（使用 pypdf）。"""
    from pypdf import PdfReader

    try:
        reader = PdfReader(BytesIO(raw_bytes))
        pages = []
        for page in reader.pages:
            text = page.extract_text()
            if text:
                pages.append(text)
        return "\n".join(pages)
    # PDF 解析异常只告警并返回空串，一个损坏文件不会打断公告解析；.pdf 附件随后还有 OCR 兜底（若配置了 provider），
    # 未知后缀则在回退链里继续试 DOCX。
    except Exception as e:
        # i18n-allow: 内部运维日志
        logger.warning("附件解析失败（PDF）: %s", e)
        return ""


def _parse_docx_text(raw_bytes: bytes) -> str:
    """从 DOCX 原始字节中提取纯文本（使用 python-docx）。
    优先提取表格文本（公告标准清单通常在表格中），无表格则提取段落。
    """
    from docx import Document

    try:
        doc = Document(BytesIO(raw_bytes))
        lines = []
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(c for c in cells):
                    lines.append("\t".join(cells))
        if not lines:
            for para in doc.paragraphs:
                text = para.text.strip()
                if text:
                    lines.append(text)
        return "\n".join(lines)
    except Exception as e:
        # `.doc`（OLE2）python-docx 不支持 → 显式告警（原为调试：正文静默变空，人无从察觉）
        # 「引入 antiword/textract 解析器」仍登记在台账观察项，本处只消除静默失败
        logger.warning("附件正文解析失败（若为 .doc/OLE2 则正文为空）: %s", e, exc_info=True)
        return ""


def find_attachment_url(html: str) -> Optional[str]:
    """从公告详情页 HTML 中提取附件下载链接（支持 .wps / .docx / .doc / .pdf）。"""
    # 优先匹配标准公告附件链接，其次匹配通用文件下载链接
    for pattern in [
        r'href="(http://zxd\.sacinfo\.org\.cn/gb_notice/[^"]+)"',
        r'href="(https?://(?:dbba|hbba)\.sacinfo\.org\.cn/attachment/[^"]+)"',
        r'href="(https?://[^"]+\.(?:wps|docx?|pdf))"',
    ]:
        m = re.search(pattern, html, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def download_attachment(url: str, _http: Any = None) -> Optional[bytes]:
    """下载附件文件 (.wps)。返回原始字节，失败返回 None。"""
    from ..query.network import safe_raw_get

    if _http is not None:
        resp = _http.get(url)
        if resp is not None and getattr(resp, "status_code", 0) == 200:
            return cast("bytes | None", resp.content)
        return None
    resp = safe_raw_get(url, "announcement_attachment", timeout=60)
    if resp and resp.status_code == 200:
        return cast("bytes | None", resp.content)
    return None


def extract_content(html: str) -> str:
    """从公告详情页 HTML 中提取正文内容。DOM剪枝：先移除表格节点，再从剩余元素提取文本。"""
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")

    for table in soup.find_all("table"):
        table.decompose()

    # 提取所有段落文本；无段落时回退到关键词匹配的/元素
    all_p = soup.find_all("p")
    if all_p:
        return "\n\n".join(p.get_text(strip=True) for p in all_p)

    keywords = ["批准", "发布", "现予以", "公告如下"]
    candidates = [
        tag
        for tag in soup.find_all(["div", "p"])
        # 只有详情页完全没有 <p> 时才进入这个关键词候选分支；含关键词但去空白后不足 50 字的候选会被排除，
        # 阈值依据待作者确认（若全部被排除则返回空串）。
        if any(kw in tag.get_text() for kw in keywords) and len(tag.get_text(strip=True)) > 50
    ]
    if candidates:
        best_match = max(candidates, key=lambda x: len(x.get_text()))
        return cast(str, best_match.get_text(strip=True))

    return ""
