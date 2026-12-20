"""官方 DOCX 正文 → 条款解析测试。"""

from __future__ import annotations

import io

import pytest

from tests.unit.legal.helpers import make_docx, sample_docx


def test_parse_real_docx_groups_articles_continuation_and_table() -> None:
    from pilotstd.legal.docx_clauses import parse_docx_clauses

    clauses = parse_docx_clauses(sample_docx())
    assert [c.clause_no for c in clauses] == ["第一条", "第二条", "第三条"]
    assert clauses[0].text.startswith("第一条 为了测试采集")
    assert "台账应当保存三年。" in clauses[1].text
    assert "事项 | 期限" in clauses[1].text
    assert "台账 | 三年" in clauses[1].text
    assert "第二章" not in clauses[1].text
    assert clauses[2].ordinal == 2


def test_chapter_heading_is_not_an_article_and_stops_previous_article() -> None:
    from pilotstd.legal.docx_clauses import parse_docx_clauses

    data = make_docx(["第一章 总则", "第一条 第一条正文。", "第二章 后面无条目的章说明"])
    clauses = parse_docx_clauses(data)
    assert len(clauses) == 1
    assert clauses[0].clause_no == "第一条"
    assert "章说明" not in clauses[0].text


def test_fallback_decision_document_splits_by_chinese_item_number() -> None:
    from pilotstd.legal.docx_clauses import parse_docx_clauses

    data = make_docx(["关于修改某法的决定", "一、将第一条修改为……", "二、将第二条修改为……"])
    clauses = parse_docx_clauses(data)
    assert [c.clause_no for c in clauses] == ["序言", "一、", "二、"]
    assert clauses[1].text.startswith("一、")
    assert clauses[2].text.startswith("二、")


def test_fallback_without_any_structure_is_single_full_text_clause() -> None:
    from pilotstd.legal.docx_clauses import parse_docx_clauses

    data = make_docx(["简则", "本规定自发布之日起施行。"])
    clauses = parse_docx_clauses(data)
    assert len(clauses) == 1
    assert clauses[0].clause_no == "全文"
    assert "本规定自发布之日起施行" in clauses[0].text


def test_article_with_branch_suffix_is_recognized() -> None:
    from pilotstd.legal.docx_clauses import parse_docx_clauses

    data = make_docx(["第十条之一 这是补充条文。", "续段。"])
    clauses = parse_docx_clauses(data)
    assert len(clauses) == 1
    assert clauses[0].clause_no == "第十条之一"
    assert "续段" in clauses[0].text


def test_invalid_docx_raises_explicit_error_and_empty_returns_empty() -> None:
    from pilotstd.legal.docx_clauses import DocxParseError, parse_docx_clauses

    with pytest.raises(DocxParseError):
        parse_docx_clauses(b"not a zip docx")
    with pytest.raises(DocxParseError):
        parse_docx_clauses(b"")
    empty = io.BytesIO()
    from docx import Document

    Document().save(empty)
    assert parse_docx_clauses(empty.getvalue()) == []


def test_clause_text_hash_is_stable_sha256() -> None:
    from pilotstd.legal.docx_clauses import clauses_text_hash, parse_docx_clauses

    clauses = parse_docx_clauses(sample_docx())
    assert clauses_text_hash(clauses) == clauses_text_hash(parse_docx_clauses(sample_docx()))
    assert len(clauses[0].text_hash()) == 64
