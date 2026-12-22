"""官方 DOCX 正文 → 条款列表。

flk 详情接口的 `content.children` 实测只有标题/章节目录（无正文文本），
因此正文解析以官方下载的 DOCX 为准；本模块只做纯解析，不发起网络请求。
"""

# 解析约定：
# 一、以“第 X 条”（含“第 X 条之一”）为条款边界，同条续段并入同一条。
# 二、章、节、编标题只做结构分隔，不单独作为可引用条款。
# 三、表格逐行转文本，归属于其出现位置之前的当前条。
# 四、没有条号的决定类文书按大写序号分块或全文保留，不丢正文。

from __future__ import annotations

import hashlib
import io
import re
from collections.abc import Iterable

from .models import ParsedClause

# i18n-allow: 中文法规条号的字符集常量，不是界面文案
_NUM = r"[零〇一二三四五六七八九十百千万两\d]+"
# i18n-allow: 中文法规“第 X 条”语法正则，不是界面文案
_ARTICLE_RE = re.compile(rf"^第(?P<num>{_NUM})条(?:之(?P<sub>{_NUM}))?(?=[\s]|$)")
# i18n-allow: 中文法规“第 X 章/节/编”语法正则，不是界面文案
_CHAPTER_RE = re.compile(rf"^第(?:{_NUM})[编章节](?=[\s]|$)")
# i18n-allow: 中文文书大写序号语法正则，不是界面文案
_ITEM_RE = re.compile(r"^(?P<num>[一二三四五六七八九十百]+)、")


class DocxParseError(ValueError):
    """官方 DOCX 无法读取或没有可入库正文。"""


def _clean(text: str) -> str:
    """把全角空格/NBSP 归一到普通空格，保留正文标点。"""
    return text.replace("\u3000", " ").replace("\xa0", " ").strip()


def _table_lines(table: object) -> list[str]:
    """把一张文档表格逐行序列化为可入库的文本行。"""
    lines: list[str] = []
    for row in getattr(table, "rows", []):
        cells: list[str] = []
        for cell in getattr(row, "cells", []):
            cell_text = " ".join(p.text.strip() for p in getattr(cell, "paragraphs", []) if p.text.strip())
            cells.append(cell_text)
        line = " | ".join(cells).strip(" |")
        if line:
            lines.append(line)
    return lines


def _article_no(match: re.Match[str]) -> str:
    sub = match.group("sub")
    # i18n-allow: 中文法规条号（如“第十条之一”），不是界面文案
    return f"第{match.group('num')}条" + (f"之{sub}" if sub else "")


def _parse_articles(lines: list[str]) -> list[ParsedClause]:
    clauses: list[ParsedClause] = []
    current_no = ""
    current_parts: list[str] = []

    def flush() -> None:
        """把当前条的累计段落封口为一条 ParsedClause。"""
        nonlocal current_no, current_parts
        if current_no and current_parts:
            clauses.append(ParsedClause(clause_no=current_no, text="\n".join(current_parts), ordinal=len(clauses)))
        current_no = ""
        current_parts = []

    for line in lines:
        if _CHAPTER_RE.match(line):
            # 章标题只分隔结构；不并入前一条正文，否则引用条款会混入章标题。
            flush()
            continue
        article = _ARTICLE_RE.match(line)
        if article:
            flush()
            current_no = _article_no(article)
            current_parts = [line]
            continue
        if current_no:
            current_parts.append(line)
    flush()
    return clauses


def _parse_fallback(lines: list[str]) -> list[ParsedClause]:
    """无"第 X 条"结构的决定/修改类文书：按大写序号分块，否则全文一条。"""
    blocks: list[tuple[str, list[str]]] = []
    preamble: list[str] = []
    for line in lines:
        marker = _ITEM_RE.match(line)
        if marker:
            blocks.append((f"{marker.group('num')}、", [line]))
        elif blocks:
            blocks[-1][1].append(line)
        else:
            preamble.append(line)
    if not blocks:
        # 修改决定/公告常没有条号：退成全文一条，保证正文不丢且引用可回查。
        # i18n-allow: 条款标签“全文”，不是界面文案
        return [ParsedClause(clause_no="全文", text="\n".join(lines), ordinal=0)] if lines else []
    result: list[ParsedClause] = []
    if preamble:
        # i18n-allow: 条款标签“序言”，不是界面文案
        result.append(ParsedClause(clause_no="序言", text="\n".join(preamble), ordinal=0))
    for clause_no, parts in blocks:
        result.append(ParsedClause(clause_no=clause_no, text="\n".join(parts), ordinal=len(result)))
    return result


def parse_docx_clauses(data: bytes) -> list[ParsedClause]:
    """解析官方 DOCX 字节为条款列表。

    正文存在"第 X 条"时按条聚合（同条续段用换行连接）；章/节/编标题只作
    结构分隔，不单独作为可引用条款。表格逐行转文本并归属当前条。
    无条款结构的修改决定退回"序号分块/全文一条"，不丢弃正文。
    """
    # 空字节不可能是合法文档，直接拒绝以免把底层库异常当成可解析的空文档。
    if not data:
        raise DocxParseError("empty docx payload")
    try:
        from docx import Document
        from docx.table import Table

        doc = Document(io.BytesIO(data))
    except Exception as exc:
        # 官方文件损坏或非压缩包格式属外部输入异常；统一转显式解析失败，避免把库内部多种异常泄漏给采集层。
        raise DocxParseError(f"cannot read docx: {type(exc).__name__}") from exc

    lines: list[str] = []
    for item in doc.iter_inner_content():
        if isinstance(item, Table):
            lines.extend(_table_lines(item))
        else:
            text = _clean(item.text)
            if text:
                lines.append(text)
    # 全篇没有段落/表格文本时回空列表，由采集器标 unparsed；不能当成功正文。
    if not lines:
        return []
    clauses = _parse_articles(lines)
    return clauses or _parse_fallback(lines)


def parse_text_clauses(lines: Iterable[str]) -> list[ParsedClause]:
    """从已抽取的文本行解析条款（HTML/PDF 正文共用；规则与 DOCX 一致）。"""
    cleaned: list[str] = []
    for raw in lines:
        line = _clean(str(raw))
        # HTML 段落可能把“第一条”和正文连在同一文本节点；补一个空格才能被条号正则识别。
        line = re.sub(rf"^(第(?:{_NUM})条(?:之(?:{_NUM}))?)(?=\S)", r"\1 ", line)  # i18n-allow: 中文法规条号语法正则
        line = re.sub(rf"^(第(?:{_NUM})[编章节])(?=\S)", r"\1 ", line)  # i18n-allow: 中文法规章节语法正则
        if line:
            cleaned.append(line)
    # 空正文直接返回空，由调用方标 unparsed；不能伪造全文一条。
    if not cleaned:
        return []
    return _parse_articles(cleaned) or _parse_fallback(cleaned)


def clauses_text_hash(clauses: Iterable[ParsedClause]) -> str:
    """整篇文档规范化正文的 SHA-256（用于内容变更检测）。"""
    joined = "\n".join(f"{c.clause_no}\n{c.text}" for c in clauses)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()
