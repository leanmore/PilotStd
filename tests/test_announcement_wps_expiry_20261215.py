"""C：2026年第49号附件文本 —— 废止日期识别与名称清理（0.275.x）。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.announcement.parser import (
    _clean_wps_name,
    _parse_entry_fields,
    parse_text_table,
    parse_wps_text,
)

SAMPLE = Path(__file__).parent / "fixtures" / "announcements" / "2026_49_wps_text.txt"


def test_2026_49_expiry_and_clean_std_name() -> None:
    rows = parse_text_table(SAMPLE.read_text(encoding="utf-8"))
    assert len(rows) == 8
    for row in rows:
        assert row["expiry_date"] == "2026-11-30"
        # 附件的废止日期不是标准发布日期；不能因“只有一个日期”落回 publish_date
        assert row["publish_date"] == ""
        name = row["std_name"]
        assert "废止" not in name
        assert "2026-11-30" not in name
        assert not name.endswith((" 2", " 3", " 4", " 5", " 6", " 7", " 8"))
    # 第 8 条尾部 WPS 二进制乱码必须被清掉
    assert rows[-1]["std_name"] == "视觉模组光电性能的图像式检测方法"
    assert all("悆" not in row["std_name"] and "桰" not in row["std_name"] for row in rows)


def test_parse_wps_text_keeps_dates_for_downstream_parser() -> None:
    raw = SAMPLE.read_text(encoding="utf-8").encode("utf-16-le")
    text = parse_wps_text(raw)
    rows = parse_text_table(text)
    assert len(rows) == 8
    assert rows[-1]["expiry_date"] == "2026-11-30"
    assert rows[-1]["std_name"] == "视觉模组光电性能的图像式检测方法"


def test_parse_entry_fields_modifier_matrix() -> None:
    name, replaces, publish, implementation, expiry = _parse_entry_fields(
        "测试标准 废止日期 2026-11-30 实施日期 2026-12-01"
    )
    assert name == "测试标准"
    assert replaces == ""
    assert (publish, implementation, expiry) == ("", "2026-12-01", "2026-11-30")

    name, _, publish, implementation, expiry = _parse_entry_fields(
        "另一个标准 批准 2026-01-01 实施 2026-02-01"
    )
    assert name == "另一个标准"
    assert (publish, implementation, expiry) == ("2026-01-01", "2026-02-01", "")

    # 无修饰词：保留原 dates[0]/[1] 位置兜底
    _, _, publish, implementation, expiry = _parse_entry_fields("兜底标准 2020-03-31 2020-09-01")
    assert (publish, implementation, expiry) == ("2020-03-31", "2020-09-01", "")


def test_clean_wps_name_strips_date_tail_and_row_number() -> None:
    assert _clean_wps_name("氮氧化物卫生标准 废止 2026-11-30  2") == "氮氧化物卫生标准"
    assert _clean_wps_name("视觉模组方法 作废日期：2026-11-30 8 垃圾尾巴") == "视觉模组方法"
    assert _clean_wps_name("氮氧化物卫生标准 2026-11-30 2") == "氮氧化物卫生标准"
    assert _clean_wps_name("标准编号 标准名称 GB/T 1.1 测试") == "GB/T 1.1 测试"


def test_write_parsed_records_uses_expiry_date() -> None:
    from docker.api._announce_detail_parse import _write_parsed_records

    class _FakeDB:
        def __init__(self) -> None:
            self.rows = None

        def executemany(self, _sql, rows):
            self.rows = list(rows)

    db = _FakeDB()
    _write_parsed_records(
        db,
        announcement_id=1,
        announce_no="2026年第49号",
        source_site="announcement_gb",
        pid="p1",
        items=[
            {
                "std_code": "GB/T 17096-1997",
                "std_name": "室内空气中氮氧化物卫生标准",
                "publish_date": "",
                "implementation_date": "",
                "expiry_date": "2026-11-30",
                "replaces_code": "",
            }
        ],
        meta={},
        now="2026-12-15T00:00:00+00:00",
    )
    assert db.rows is not None
    # 列顺序：announcement_id, announce_no, row_index, standard_number, std_name,
    # publish_date, implement_date, expiry_date, superseded_by, ...
    assert db.rows[0][7] == "2026-11-30"
