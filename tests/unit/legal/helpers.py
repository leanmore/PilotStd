"""法规域测试用真实 DOCX 与 flk 行样例（不联网）。"""

from __future__ import annotations

import io
from typing import Any

DOC_BBBS = "ff8081817a66b816017a7956b7db0ad4"


def make_docx(blocks: list[Any]) -> bytes:
    """用 python-docx 生成含段落/表格的真实 DOCX 字节。"""
    from docx import Document

    doc = Document()
    for block in blocks:
        if isinstance(block, str):
            doc.add_paragraph(block)
            continue
        rows: list[list[str]] = block
        width = max(len(r) for r in rows)
        table = doc.add_table(rows=len(rows), cols=width)
        for i, row in enumerate(rows):
            for j, text in enumerate(row):
                table.cell(i, j).text = text
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def sample_docx() -> bytes:
    """一份含目录、章标题、续段、表格、无“第X条”外内容的测试法规。"""
    return make_docx(
        [
            "中华人民共和国测试法",
            "目　　录",
            "第一章　总　　则",
            "第一条　为了测试采集，制定本法。",
            "第二条　生产经营单位应当建立台账。",
            "台账应当保存三年。",
            [["事项", "期限"], ["台账", "三年"]],
            "第二章　附　　则",
            "第三条　本法自2021年9月1日起施行。",
        ]
    )


def sample_list_row() -> dict[str, Any]:
    """实测 12 字段同形行；title 含高亮标签（搜索路径）。"""
    return {
        "bbbs": DOC_BBBS,
        "title": "中华人民共和国<em class='highlight'>安全</em>生产法",
        "titleHightLightList": [{"value": "中华人民共和国安全生产法", "highLight": False}],
        "gbrq": "2021-06-10",
        "sxrq": "2021-09-01",
        "sxx": 3,
        "zdjgName": "全国人民代表大会常务委员会",
        "zdjgCodeId": 1,
        "flxz": "法律",
        "flfgCodeId": 110,
        "score": 0.0,
        "xgzlHighLight": None,
    }


def sample_detail() -> dict[str, Any]:
    """与 `sample_docx` 配套的详情 data；content 明确为 None 以覆盖纠偏口径。"""
    return {
        "bbbs": DOC_BBBS,
        "title": "中华人民共和国安全生产法",
        "flxz": "法律",
        "gbrq": "2021-06-10",
        "sxrq": "2021-09-01",
        "sxx": 3,
        "zdjgName": "全国人民代表大会常务委员会",
        "content": None,
        "lsyg": [
            {"bbbs": DOC_BBBS, "title": "中华人民共和国安全生产法", "gbrq": "2021-06-10"},
            {"bbbs": "old-version", "title": "中华人民共和国安全生产法", "gbrq": "2014-08-31"},
        ],
        "xgwj": [],
        "xgzl": [],
        "ossFile": {
            "ossWordPath": "prod/test/test.docx",
            "ossWordOfdPath": None,
            "ossPdfPath": None,
            "ossPdfOfdPath": None,
            "ossPdfOfdSize": None,
        },
    }
