# tests/unit/core/test_validity_name_backfill.py
"""有效性名称静默回填器单测（mock DB / mock 查询引擎，无网络、无真实库）。"""

from __future__ import annotations

import types
from typing import Any

import pytest

from pilotstd.core.validity_name_backfill import (
    backfill_missing_names,
    run_scheduled_backfill,
)


class _FakeDB:
    """最小 DB 替身：只实现回填器用到的选取/计数/写入三类调用。"""

    def __init__(self, standard_numbers: list[str]) -> None:
        self.names: dict[str, str] = {no: "" for no in standard_numbers}
        self.select_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.updates: list[tuple[str, str]] = []

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, str]]:
        self.select_calls.append((sql, params))
        limit = int(params[0])
        empty = [no for no, name in self.names.items() if not name]
        return [{"standard_number": no} for no in empty[:limit]]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, int]:
        assert "COUNT(*)" in sql
        return {"cnt": sum(1 for name in self.names.values() if not name)}

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        name, standard_number = str(params[0]), str(params[1])
        self.updates.append((standard_number, name))
        self.names[standard_number] = name


class _FakeQueryEngine:
    """L2 查询引擎替身：按（代号, 编号, 年份）返回命中名称，或按编号抛错。"""

    def __init__(
        self,
        names: dict[tuple[str, int, int], str] | None = None,
        fail_numbers: set[int] | None = None,
    ) -> None:
        self.names = names or {}
        self.fail_numbers = fail_numbers or set()
        self.calls: list[list[tuple[Any, ...]]] = []

    def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
        self.calls.append(items)
        code, number, year = items[0][0], items[0][1], items[0][2]
        if number in self.fail_numbers:
            raise RuntimeError("adapter boom")
        name = self.names.get((code, number, year), "")
        if not name:
            return []
        return [types.SimpleNamespace(standard_name=name)]


class _FakeConfig:
    """点分键配置替身。"""

    def __init__(self, values: dict[str, Any] | None = None) -> None:
        self.values = values or {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)


def test_selects_empty_rows_with_limit_and_returns_stats() -> None:
    db = _FakeDB(["GB/T 1234-2020", "GB 50017-2017"])
    engine = _FakeQueryEngine({("GBT", 1234, 2020): "标准甲"})

    result = backfill_missing_names(db, query_engine=engine, limit=10, batch_interval=0)

    assert result["selected"] == 2
    assert result["checked"] == 2
    assert result["found"] == 1
    assert result["missing"] == 1
    assert result["failed"] == 0
    assert result["remaining"] == 1
    assert result["dry_run"] is False
    assert result["elapsed_ms"] >= 0
    sql, params = db.select_calls[0]
    assert "ORDER BY last_checked_at ASC NULLS FIRST" in sql
    assert "COALESCE(std_name,'')=''" in sql
    assert params == (10,)
    assert db.names["GB/T 1234-2020"] == "标准甲"
    assert db.names["GB 50017-2017"] == ""
    assert db.updates == [("GB/T 1234-2020", "标准甲")]
    assert [s["status"] for s in result["samples"]] == ["found", "missing"]


def test_limit_caps_selected_rows() -> None:
    db = _FakeDB(["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"])
    engine = _FakeQueryEngine()

    result = backfill_missing_names(db, query_engine=engine, limit=2, batch_interval=0)

    assert result["selected"] == 2
    assert result["checked"] == 2
    assert len(engine.calls) == 2


def test_found_name_fallback_field_is_used() -> None:
    """L2 结果只有 `found_name` 时也要能取到名称（兼容旧结果字典口径）。"""
    db = _FakeDB(["GB/T 1234-2020"])

    class _FallbackEngine:
        def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
            return [types.SimpleNamespace(standard_name="", found_name="回退名称")]

    result = backfill_missing_names(db, query_engine=_FallbackEngine(), limit=5, batch_interval=0)

    assert result["found"] == 1
    assert db.updates == [("GB/T 1234-2020", "回退名称")]


def test_query_failure_counts_failed_without_write() -> None:
    db = _FakeDB(["GB/T 1234-2020"])
    engine = _FakeQueryEngine(fail_numbers={1234})

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["failed"] == 1
    assert result["found"] == 0
    assert db.updates == []
    assert result["samples"][0]["status"] == "query_failed"


def test_unparsable_number_counts_failed_without_query() -> None:
    db = _FakeDB([" 11120-2011"])
    engine = _FakeQueryEngine()

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["failed"] == 1
    assert engine.calls == []
    assert db.updates == []
    assert result["samples"][0]["status"] == "unparsable"


def test_no_query_engine_skips_without_touching_rows() -> None:
    db = _FakeDB(["GB/T 1234-2020"])

    result = backfill_missing_names(db, query_engine=None, limit=5)

    assert result["skipped"] == "no_query_engine"
    assert result["checked"] == 0
    assert result["remaining"] == 1
    assert db.select_calls == []


def test_dry_run_queries_but_does_not_write() -> None:
    db = _FakeDB(["GB/T 1234-2020"])
    engine = _FakeQueryEngine({("GBT", 1234, 2020): "标准甲"})

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0, dry_run=True)

    assert result["found"] == 1
    assert result["dry_run"] is True
    assert db.updates == []
    assert db.names["GB/T 1234-2020"] == ""


def test_second_run_does_not_reprocess_filled_rows() -> None:
    db = _FakeDB(["GB/T 1234-2020", "GB 50017-2017"])
    engine = _FakeQueryEngine({("GBT", 1234, 2020): "标准甲"})

    first = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)
    second = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert first["checked"] == 2
    assert first["found"] == 1
    assert second["selected"] == 1, "已补名行必须从下一轮选取集合中出队"
    assert second["checked"] == 1
    assert len(db.updates) == 1


def test_single_row_query_exception_does_not_abort_batch() -> None:
    db = _FakeDB(["GB/T 1234-2020", "GB/T 5678-2020"])
    engine = _FakeQueryEngine({("GBT", 5678, 2020): "标准乙"}, fail_numbers={1234})

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["failed"] == 1
    assert result["found"] == 1
    assert db.updates == [("GB/T 5678-2020", "标准乙")]


def test_total_timeout_stops_remaining_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """总预算到达后停止处理，未处理行留待下一轮（返回 timed_out）。"""
    db = _FakeDB(["GB/T 1-2020", "GB/T 2-2020"])
    engine = _FakeQueryEngine()
    ticks = iter([0.0, 0.0, 100.0, 100.0])

    fake_time = types.SimpleNamespace(
        monotonic=lambda: next(ticks),
        sleep=lambda _seconds: None,
    )
    monkeypatch.setattr("pilotstd.core.validity_name_backfill.time", fake_time)

    result = backfill_missing_names(db, query_engine=engine, limit=5, timeout_seconds=10, batch_interval=0)

    assert result["timed_out"] is True
    assert result["checked"] == 1, "预算耗尽后不得再处理后续行"
    assert len(engine.calls) == 1


def test_run_scheduled_backfill_disabled_returns_skipped() -> None:
    result = run_scheduled_backfill(
        db=None, query_engine=object(), config=_FakeConfig({"validity.name_backfill_enabled": False})
    )

    assert result["skipped"] == "disabled"
    assert result["checked"] == 0


def test_run_scheduled_backfill_reads_limit_from_config() -> None:
    db = _FakeDB(["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"])
    result = run_scheduled_backfill(
        db=db,
        query_engine=_FakeQueryEngine(),
        config=_FakeConfig(
            {
                "validity.name_backfill_enabled": True,
                "validity.name_backfill_limit": 1,
                "validity.batch_interval": 0,
            }
        ),
    )

    assert result["selected"] == 1
    assert db.select_calls[0][1] == (1,)


def test_run_scheduled_backfill_without_engine_skips() -> None:
    result = run_scheduled_backfill(db=None, query_engine=None, config=_FakeConfig({}))

    assert result["skipped"] == "no_query_engine"


def test_module_has_no_notification_imports() -> None:
    """静默边界：回填器不得引入通知模块（否则未来可能误发通知）。"""
    import pilotstd.core.validity_name_backfill as module

    assert module.__file__ is not None
    with open(module.__file__, encoding="utf-8") as handle:
        text = handle.read()
    assert "notification" not in text
