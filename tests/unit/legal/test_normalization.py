"""flk 字段/状态规范化测试。"""

from __future__ import annotations

from datetime import date

import pytest

from tests.unit.legal.helpers import DOC_BBBS, sample_detail, sample_list_row


def test_status_mapping_uses_existing_status_values() -> None:
    from pilotstd.legal.normalization import map_flk_status

    today = date(2026, 12, 19)
    assert map_flk_status(3, "2021-09-01", today) == "现行"
    assert map_flk_status(3, "2027-01-01", today) == "即将实施"
    assert map_flk_status(4, "2027-01-01", today) == "即将实施"
    assert map_flk_status(2, "", today) == "被代替"
    assert map_flk_status(1, "", today) == "废止"
    assert map_flk_status(None, "", today) == "待确认"
    assert map_flk_status("", "", today) == "待确认"
    assert map_flk_status(99, "", today) == "未知"
    assert map_flk_status("bad", "", today) == "未知"
    assert map_flk_status(3, "not-a-date", today) == "待确认"


def test_list_row_cleans_highlight_and_maps_fields() -> None:
    from pilotstd.legal.normalization import document_from_list_row

    rec = document_from_list_row(sample_list_row(), today=date(2026, 12, 19))
    assert rec.source_site == "flk"
    assert rec.source_doc_id == DOC_BBBS
    assert rec.title == "中华人民共和国安全生产法"
    assert rec.doc_type == "法律"
    assert rec.issuing_authority == "全国人民代表大会常务委员会"
    assert rec.publish_date == "2021-06-10"
    assert rec.effective_date == "2021-09-01"
    assert rec.validity_status == "现行"
    assert rec.raw_status_code == "3"
    assert rec.flfg_code_id == "110"
    assert rec.source_url.endswith(f"bbbs={DOC_BBBS}")
    assert rec.content_status == "pending"
    assert rec.jurisdiction == ""
    assert "xgzlHighLight" in rec.meta_json


def test_list_row_allows_null_dates_and_unknown_status() -> None:
    from pilotstd.legal.normalization import document_from_list_row

    row = sample_list_row()
    row.update({"gbrq": None, "sxrq": None, "sxx": None})
    rec = document_from_list_row(row)
    assert rec.publish_date == ""
    assert rec.effective_date == ""
    assert rec.raw_status_code == ""
    assert rec.validity_status == "待确认"


def test_versions_mark_current_from_bbbs_not_highlight_flag() -> None:
    from pilotstd.legal.normalization import versions_from_detail

    versions = versions_from_detail(sample_detail(), DOC_BBBS)
    assert [v.version_key for v in versions] == [DOC_BBBS, "old-version"]
    assert [v.is_current for v in versions] == [True, False]
    assert versions[1].publish_date == "2014-08-31"


def test_versions_fallback_to_current_detail() -> None:
    from pilotstd.legal.normalization import versions_from_detail

    detail = sample_detail()
    detail["lsyg"] = None
    versions = versions_from_detail(detail, DOC_BBBS)
    assert len(versions) == 1
    assert versions[0].is_current is True
    assert versions[0].status == "现行"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("2026-12-09", "2026-12-09"), ("2026-12-09 00:00:00", "2026-12-09"), (None, ""), ("bad", "")],
)
def test_parse_flk_date(value: object, expected: str) -> None:
    from pilotstd.legal.normalization import parse_flk_date

    assert parse_flk_date(value) == expected
