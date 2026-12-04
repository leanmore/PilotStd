# tests/unit/core/test_l2_query_candidates.py
"""L2 查询候选（别名归一）与分部回退数据源的单测。

覆盖 v0.265.0 接入点：
- `build_l2_query_item`：canonical 代号交给引擎（ANSI/API→API、NBSHT→NB/SH/T）；
- `build_l2_query_candidates`：**原始写法优先** → canonical → 家族，保序去重；
- `query_l2_candidates`：按候选顺序查询、**查到即止**；
- `make_part_lookup`：只从 DB 已知分部（file_index / standard_validity）取候选，不盲拼；
- 名称回填 `_query_standard_name` 用同一候选序列（NBSHT 行可被 NB/SH/T 命中解救）。
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

from pilotstd.core.status import Status
from pilotstd.core.std_utils import parse_std_number
from pilotstd.core.validity_checker import ValidityChecker
from pilotstd.core.validity_checker_support import (
    build_l2_query_candidates,
    build_l2_query_item,
    make_part_lookup,
    query_l2_candidates,
)
from pilotstd.core.validity_name_backfill import _query_standard_name


def _item(standard_number: str) -> tuple[Any, ...]:
    parsed = parse_std_number(standard_number)
    assert parsed is not None, standard_number
    return build_l2_query_item(parsed)


def _candidates(standard_number: str) -> list[tuple[Any, ...]]:
    parsed = parse_std_number(standard_number)
    assert parsed is not None, standard_number
    return build_l2_query_candidates(parsed)


class TestBuildL2QueryItem:
    def test_gb_slash_code_unchanged(self) -> None:
        assert _item("GB/T 5293-1999") == ("GB/T", 5293, 1999, "", None, "", "")

    def test_dual_system_snaps_to_canonical(self) -> None:
        assert _item("ANSI API 610-2004") == ("API", 610, 2004, "", None, "", "")
        assert _item("ANSI/API 610-2004") == ("API", 610, 2004, "", None, "", "")

    def test_abbrev_snaps_to_canonical(self) -> None:
        assert _item("NBSHT 137-2013") == ("NB/SH/T", 137, 2013, "", None, "", "")
        assert _item("JBZQ 4763-2006") == ("JB/ZQ", 4763, 2006, "", None, "", "")

    def test_part_and_prefix_preserved(self) -> None:
        assert _item("GB/T 1.1-2020") == ("GB/T", 1, 2020, "", 1, "", "")
        assert _item("TSG Z 001-2020") == ("TSG", 1, 2020, "", None, "Z", "")


class TestBuildL2QueryCandidates:
    def test_raw_first_then_canonical(self) -> None:
        candidates = _candidates("NBSHT 137-2013")
        assert [c[0] for c in candidates] == ["NBSHT", "NB/SH/T"]

    def test_dual_system_family_bounded(self) -> None:
        codes = [c[0] for c in _candidates("ANSI API 610-2004")]
        assert codes == ["ANSI API", "API", "ANSI/API"]

    def test_no_alias_single_candidate(self) -> None:
        assert _candidates("GB/T 150-2024") == [("GB/T", 150, 2024, "", None, "", "")]

    def test_limit_respected(self) -> None:
        parsed = parse_std_number("BS EN ISO 16852-2016")
        assert parsed is not None
        assert len(build_l2_query_candidates(parsed, limit=2)) == 2


class _RecordingEngine:
    def __init__(self, found_codes: set[str]) -> None:
        self.found_codes = found_codes
        self.calls: list[list[tuple[Any, ...]]] = []

    def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
        self.calls.append(items)
        code = items[0][0]
        if code in self.found_codes:
            return [SimpleNamespace(standard_name="名称", standard_number=f"{code} 137-2013")]
        return []


class TestQueryL2Candidates:
    def test_stops_at_first_hit(self) -> None:
        engine = _RecordingEngine({"NB/SH/T"})
        parsed = parse_std_number("NBSHT 137-2013")
        assert parsed is not None
        results = query_l2_candidates(engine, parsed)
        assert results and results[0].standard_name == "名称"
        assert [call[0][0] for call in engine.calls] == ["NBSHT", "NB/SH/T"]

    def test_all_miss_returns_empty_after_bounded_calls(self) -> None:
        engine = _RecordingEngine(set())
        parsed = parse_std_number("ANSI API 610-2004")
        assert parsed is not None
        assert query_l2_candidates(engine, parsed) == []
        assert len(engine.calls) == 3

    def test_backfill_uses_same_candidate_order(self) -> None:
        engine = _RecordingEngine({"NB/SH/T"})
        parsed = parse_std_number("NBSHT 137-2013")
        assert parsed is not None
        assert _query_standard_name(engine, parsed) == "名称"
        assert [call[0][0] for call in engine.calls] == ["NBSHT", "NB/SH/T"]


class _FakePartsDB:
    """分部回退 DB 替身：file_index / standard_validity 两类查询各返回固定行。"""

    def __init__(self, file_index_parts: list[int], validity_numbers: list[str]) -> None:
        self.file_index_parts = file_index_parts
        self.validity_numbers = validity_numbers
        self.queries: list[str] = []

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        self.queries.append(sql)
        if "FROM file_index" in sql:
            return [{"part": part} for part in self.file_index_parts]
        if "FROM standard_validity" in sql:
            return [{"standard_number": no} for no in self.validity_numbers]
        return []


class TestMakePartLookup:
    def test_merges_file_index_and_validity_parts(self) -> None:
        db = _FakePartsDB([2, -1], ["GB/T 150.1-2024", "GB/T 150.2-2024"])
        lookup = make_part_lookup(db)
        assert lookup("GB/T", 150) == [1, 2]
        assert any("FROM file_index" in sql for sql in db.queries)
        assert any("FROM standard_validity" in sql for sql in db.queries)

    def test_only_real_parts_no_blind_part_one(self) -> None:
        db = _FakePartsDB([3], ["GB/T 151.3-2024"])
        lookup = make_part_lookup(db)
        assert lookup("GB/T", 151) == [3]

    def test_db_failure_degrades_to_empty(self) -> None:
        db = MagicMock()
        db.fetchall.side_effect = RuntimeError("db down")
        assert make_part_lookup(db)("GB/T", 150) == []

    def test_invalid_inputs_return_empty(self) -> None:
        lookup = make_part_lookup(_FakePartsDB([1], []))
        assert lookup("", 150) == []
        assert lookup("GB/T", 0) == []


class TestCheckL2Alias:
    def test_check_l2_retries_alias_candidate(self) -> None:
        engine = MagicMock()
        missed = MagicMock()
        missed.is_found.return_value = False
        hit = MagicMock()
        hit.is_found.return_value = True
        hit.status = Status.ACTIVE.value
        hit.standard_name = "标准名称"
        engine.query_standards.side_effect = [[missed], [hit]]
        checker = ValidityChecker(MagicMock())
        info = checker._check_l2("NBSHT 137-2013", engine)
        assert info is not None and info["evidence"] == "L2"
        assert engine.query_standards.call_count == 2
        first_item = engine.query_standards.call_args_list[0][0][0][0]
        second_item = engine.query_standards.call_args_list[1][0][0][0]
        assert first_item[0] == "NBSHT" and second_item[0] == "NB/SH/T"
