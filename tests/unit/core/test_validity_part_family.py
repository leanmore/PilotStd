# tests/unit/core/test_validity_part_family.py
"""分部系列族名推导 + `.1` 有界语义候选（名称回填链路，v0.267.0）。

样本字符串取自生产 dry-run 的口径（`GB/T 713` / `GB/T 985` 分部系列），**不联网**。
"""

from __future__ import annotations

import types
from pathlib import Path
from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.core.validity_checker_support import write_std_name
from pilotstd.core.validity_name_backfill import backfill_missing_names
from pilotstd.core.validity_part_family import (
    PART_FAMILY_PART,
    PART_SERIES_CODE_HINTS,
    REASON_INDEX_MISSING_PART,
    REASON_NOT_PART_SERIES,
    REASON_SUB_PART_NAME_UNRESOLVABLE,
    STD_NAME_SOURCE_SUB_PART_INFERRED,
    build_part_series_candidate,
    derive_part_family_name,
    infer_part_family_name,
)

# 生产口径的分部名称样本（第N部分 后缀，含中英混排）
_NAME_GB713_PART1 = "承压设备用钢板和钢带 第1部分：一般要求"
_NAME_GB985_PART1 = "气焊、手工电弧焊及气体保护焊焊缝坡口的基本形式与尺寸 第1部分：钢、镍及镍合金"
_NAME_MULTILINGUAL = (
    "塑料 聚丙烯(PP)模塑和挤出材料 第1部分：命名系统和分类基础"
    "（Plastics — Polypropylene (PP) moulding and extrusion materials — Part 1: Designation）"
)
_NAME_ENGLISH_ONLY = (
    "Plastics — Polypropylene (PP) moulding and extrusion materials — Part 1: Designation system"
)
_NAME_NO_SUFFIX = "承压设备用钢板和钢带"


# ── 族名剥离 ────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (_NAME_GB713_PART1, "承压设备用钢板和钢带"),
        (_NAME_GB985_PART1, "气焊、手工电弧焊及气体保护焊焊缝坡口的基本形式与尺寸"),
        ("xxx 第12部分 试验方法", "xxx"),
        ("xxx 第十二部分：要求", "xxx"),
        (_NAME_MULTILINGUAL, "塑料 聚丙烯(PP)模塑和挤出材料"),
        (_NAME_ENGLISH_ONLY, "Plastics — Polypropylene (PP) moulding and extrusion materials"),
        # 仅尾部「第N部分」/「Part N」（无后续分隔内容）同样剥离
        ("承压设备用钢板 第2部分", "承压设备用钢板"),
        ("Steel plates Part 2", "Steel plates"),
    ],
)
def test_derive_part_family_name_strips_suffix(name: str, expected: str) -> None:
    assert derive_part_family_name(name) == expected


@pytest.mark.parametrize(
    "name",
    [
        _NAME_NO_SUFFIX,
        "",
        "   ",
        "第1部分：一般要求",  # 后缀在开头 ⇒ 前缀为空，不可推导
        " 第1部分：命名系统",
    ],
)
def test_derive_part_family_name_returns_empty_when_unresolvable(name: str) -> None:
    assert derive_part_family_name(name) == ""


# ── `.1` 有界语义候选 ───────────────────────────────────────
def test_candidate_only_for_part_series_base_without_part() -> None:
    from pilotstd.core.std_utils import parse_std_number

    parsed = parse_std_number("GB/T 713-2023")
    assert parsed is not None
    candidate = build_part_series_candidate(parsed)
    assert candidate is not None
    code, number, year, _name, part, prefix, suffix = candidate
    assert (code, number, year, part, prefix, suffix) == ("GB/T", 713, 2023, PART_FAMILY_PART, "", "")
    assert PART_FAMILY_PART == 1, "用户边界：只试 `.1` 一个候选"


def test_candidate_skipped_for_part_bearing_or_non_part_series() -> None:
    from pilotstd.core.std_utils import parse_std_number

    assert build_part_series_candidate(parse_std_number("GB/T 713.1-2023")) is None
    assert build_part_series_candidate(parse_std_number("Q/ABC 1-2020")) is None
    assert build_part_series_candidate(parse_std_number("ISO 9001-2015")) is None
    assert build_part_series_candidate(parse_std_number("GB/T 713")) is None, "无年份不猜"
    assert build_part_series_candidate(None) is None


def test_part_series_hints_cover_observed_families() -> None:
    assert "GB/T" in PART_SERIES_CODE_HINTS
    assert "HG/T" in PART_SERIES_CODE_HINTS


# ── 候选查询结果 → 族名/原因码 ──────────────────────────────
class _Engine:
    """按 (code, number, year, part) 返回名称的引擎替身。"""

    def __init__(self, names: dict[tuple[str, int, int, int | None], str]) -> None:
        self.names = names
        self.calls: list[list[tuple[Any, ...]]] = []

    def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
        self.calls.append(items)
        code, number, year, part = items[0][0], items[0][1], items[0][2], items[0][4]
        name = self.names.get((code, number, year, part), "")
        return [types.SimpleNamespace(standard_name=name)] if name else []


def _parsed(number: str) -> dict[str, Any]:
    from pilotstd.core.std_utils import parse_std_number

    parsed = parse_std_number(number)
    assert parsed is not None
    return parsed


def test_infer_hit_returns_family_name() -> None:
    engine = _Engine({("GB/T", 713, 2023, 1): _NAME_GB713_PART1})

    family, matched, reason = infer_part_family_name(engine, _parsed("GB/T 713-2023"))

    assert (family, matched, reason) == ("承压设备用钢板和钢带", _NAME_GB713_PART1, "")
    assert engine.calls == [[("GB/T", 713, 2023, "", 1, "", "")]], "只发一次 `.1` 请求"


def test_infer_hit_without_suffix_is_unresolvable_and_not_written() -> None:
    engine = _Engine({("GB/T", 713, 2023, 1): _NAME_NO_SUFFIX})

    family, matched, reason = infer_part_family_name(engine, _parsed("GB/T 713-2023"))

    assert family == ""
    assert matched == _NAME_NO_SUFFIX
    assert reason == REASON_SUB_PART_NAME_UNRESOLVABLE


def test_infer_miss_records_index_missing_part() -> None:
    engine = _Engine({})

    family, matched, reason = infer_part_family_name(engine, _parsed("GB/T 713-2025"))

    assert (family, matched) == ("", "")
    assert reason == REASON_INDEX_MISSING_PART
    assert len(engine.calls) == 1


def test_infer_skips_non_part_series_without_request() -> None:
    engine = _Engine({})

    family, matched, reason = infer_part_family_name(engine, _parsed("ISO 9001-2015"))

    assert (family, matched, reason) == ("", "", REASON_NOT_PART_SERIES)
    assert engine.calls == [], "非语义白名单不产生请求（不盲拼）"


# ── 真实 SQLite：回填链路写族名 + 来源标记 / 不写不可推导 / 原因码可见 ──
@pytest.fixture()
def db(tmp_path: Path):
    database = Database(str(tmp_path / "part_family.db"))
    try:
        yield database
    finally:
        database.close_all()


def _insert_empty(db: Database, standard_number: str) -> int:
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
        " VALUES (?, '未知', '2026-07-01', '2026-07-01')",
        (standard_number,),
    )
    row = db.fetchone("SELECT id FROM standard_validity WHERE standard_number=?", (standard_number,))
    assert row is not None
    return int(row["id"])


def _row(db: Database, standard_number: str) -> dict[str, Any]:
    row = db.fetchone(
        "SELECT std_name, std_name_source FROM standard_validity WHERE standard_number=?",
        (standard_number,),
    )
    assert row is not None
    return dict(row)


def test_backfill_writes_family_name_and_marker(db: Database) -> None:
    _insert_empty(db, "GB/T 713-2023")
    engine = _Engine({("GB/T", 713, 2023, 1): _NAME_GB713_PART1})

    stats = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert stats["checked"] == 1
    assert stats["found"] == 1
    assert stats["part_inferred"] == 1
    assert stats["reason_codes"] == {}
    row = _row(db, "GB/T 713-2023")
    assert row["std_name"] == "承压设备用钢板和钢带", "只写族名，不写「第1部分…」语义"
    assert row["std_name_source"] == STD_NAME_SOURCE_SUB_PART_INFERRED


def test_backfill_does_not_write_when_family_unresolvable(db: Database) -> None:
    _insert_empty(db, "GB/T 713-2023")
    engine = _Engine({("GB/T", 713, 2023, 1): _NAME_NO_SUFFIX})

    stats = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert stats["found"] == 0
    assert stats["missing"] == 1
    assert stats["reason_codes"] == {REASON_SUB_PART_NAME_UNRESOLVABLE: 1}
    row = _row(db, "GB/T 713-2023")
    assert row["std_name"] == ""
    assert row["std_name_source"] in (None, "")


def test_backfill_missing_part_counted_and_visible_in_summary(db: Database) -> None:
    _insert_empty(db, "GB/T 713-2025")
    engine = _Engine({})

    stats = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert stats["missing"] == 1
    assert stats["reason_codes"] == {REASON_INDEX_MISSING_PART: 1}
    from pilotstd.core.validity_name_backfill import _summary_text

    summary = _summary_text(stats)
    assert "index_missing_part" in summary, "原因码必须在任务摘要里可见（不静默失败）"
    assert summary.startswith("处理 1 条")


def test_backfill_dry_run_does_not_write_family_name(db: Database) -> None:
    _insert_empty(db, "GB/T 985-2008")
    engine = _Engine({("GB/T", 985, 2008, 1): _NAME_GB985_PART1})

    stats = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0, dry_run=True)

    assert stats["part_inferred"] == 1
    row = _row(db, "GB/T 985-2008")
    assert row["std_name"] == ""
    assert row["std_name_source"] in (None, "")


def test_write_std_name_never_overwrites_existing_name(db: Database) -> None:
    """来源标记只随“填空”写入；人工/已有名称必须原样保留。"""
    _insert_empty(db, "GB/T 713-2023")
    db.execute(
        "UPDATE standard_validity SET std_name='人工名称', std_name_source='manual'"
        " WHERE standard_number='GB/T 713-2023'"
    )

    write_std_name(db, "GB/T 713-2023", "族名", source=STD_NAME_SOURCE_SUB_PART_INFERRED)

    row = _row(db, "GB/T 713-2023")
    assert row["std_name"] == "人工名称"
    assert row["std_name_source"] == "manual"


def test_write_std_name_without_source_keeps_legacy_sql_shape(db: Database) -> None:
    """缺省 source 走改造前 SQL（不依赖 v84 列），source=NULL 由迁移默认值保证。"""
    _insert_empty(db, "GB/T 985-2008")

    write_std_name(db, "GB/T 985-2008", "手工补名")

    row = _row(db, "GB/T 985-2008")
    assert row["std_name"] == "手工补名"
    assert row["std_name_source"] is None
