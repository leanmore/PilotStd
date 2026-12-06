# tests/unit/core/test_validity_name_backfill.py
"""有效性名称静默回填器单测（mock DB / mock 查询引擎，无网络、无真实库）。

v0.261.0 轮转修复后：选行 SQL 优先 `name_backfill_attempted_at`，每条尝试后批量推进；
dry_run 既不写 `std_name` 也不推进 `attempted_at`。真实 SQLite 的轮转行为见
`test_validity_name_backfill_rotation.py`。
"""

from __future__ import annotations

import types
from typing import Any

import pytest

from pilotstd.core.validity_name_backfill import (
    _apply_row_outcome,
    _new_stats,
    _summary_text,
    backfill_missing_names,
    record_task_outcome,
    run_scheduled_backfill,
)


class _FakeDB:
    """最小 DB 替身：只实现回填器用到的选取/计数/写名/推进轮转四类调用。"""

    def __init__(self, standard_numbers: list[str]) -> None:
        self.rows: list[dict[str, Any]] = [
            {"id": idx + 1, "standard_number": no, "std_name": "", "attempted_at": None}
            for idx, no in enumerate(standard_numbers)
        ]
        self.select_calls: list[tuple[str, tuple[Any, ...]]] = []
        self.updates: list[tuple[str, str]] = []
        self.attempted: list[tuple[str, int]] = []

    def _row(self, standard_number: str) -> dict[str, Any]:
        return next(row for row in self.rows if row["standard_number"] == standard_number)

    def fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        self.select_calls.append((sql, params))
        limit = int(params[0])
        empty = [row for row in self.rows if not row["std_name"]]
        # 两阶段选行替身：首轮只取 never-attempted，重试轮才取全部空名行
        if "name_backfill_attempted_at IS NULL" in sql:
            empty = [row for row in empty if row["attempted_at"] is None]
        return [{"id": row["id"], "standard_number": row["standard_number"]} for row in empty[:limit]]

    def fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, int]:
        assert "COUNT(*)" in sql
        return {"cnt": sum(1 for row in self.rows if not row["std_name"])}

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        name, standard_number = str(params[0]), str(params[1])
        self.updates.append((standard_number, name))
        self._row(standard_number)["std_name"] = name

    def executemany(self, sql: str, seq: list[tuple[Any, ...]]) -> None:
        assert "name_backfill_attempted_at" in sql
        for attempted_at, row_id in seq:
            self.attempted.append((str(attempted_at), int(row_id)))
            next(row for row in self.rows if row["id"] == int(row_id))["attempted_at"] = attempted_at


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
    engine = _FakeQueryEngine({("GB/T", 1234, 2020): "标准甲"})

    result = backfill_missing_names(db, query_engine=engine, limit=10, batch_interval=0)

    assert result["selected"] == 2
    assert result["checked"] == 2
    assert result["found"] == 1
    assert result["missing"] == 1
    assert result["failed"] == 0
    assert result["attempted"] == 2
    assert result["remaining"] == 1
    assert result["dry_run"] is False
    assert result["elapsed_ms"] >= 0
    sql, params = db.select_calls[0]
    # 首轮只选从未尝试的行；重试轮才用 name_backfill_attempted_at 排序（见下个用例）
    assert "name_backfill_attempted_at IS NULL" in sql
    assert "last_checked_at ASC NULLS FIRST, created_at ASC" in sql
    assert "COALESCE(std_name,'')=''" in sql
    assert params == (10,)
    assert db._row("GB/T 1234-2020")["std_name"] == "标准甲"
    assert db._row("GB 50017-2017")["std_name"] == ""
    assert db.updates == [("GB/T 1234-2020", "标准甲")]
    # v0.262.0：引擎条目用 raw_code + 7 元组（code 会被适配器拼成 `GBT 1234-2020` 而查不到）
    assert engine.calls[0] == [("GB/T", 1234, 2020, "", None, "", "")]
    # 两条已尝试行都推进了轮转时间戳（含 missing 行）
    assert [row_id for _ts, row_id in db.attempted] == [1, 2]
    assert [s["status"] for s in result["samples"]] == ["found", "missing"]


def test_l2_query_item_keeps_raw_code_for_db_and_tsg() -> None:
    """DB35/T 保留地方标准 raw_code；TSG Z 系列保留 num_prefix（否则检索词丢 Z）。"""
    db = _FakeDB(["DB35/T 500-2020", "TSG Z 001-2020"])
    engine = _FakeQueryEngine(
        {
            ("DB35/T", 500, 2020): "地方标准",
            ("TSG", 1, 2020): "特种设备安全技术规程",
        }
    )

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["found"] == 2
    assert engine.calls[0] == [("DB35/T", 500, 2020, "", None, "", "")]
    assert engine.calls[1] == [("TSG", 1, 2020, "", None, "Z", "")]
    assert sorted(db.updates) == [("DB35/T 500-2020", "地方标准"), ("TSG Z 001-2020", "特种设备安全技术规程")]


def test_regression_normalized_code_would_miss_but_raw_code_found() -> None:
    """对照修复前：同一引擎下 `GBT` 检索词查不到、`GB/T` 能查到 ⇒ 修复前必然 found=0。

    生产站点按 `GB/T` 写法返回结果；夹具只认 raw_code，等价于生产「拼接 `GBT` 不命中」。
    本用例同时断言回填最终 found=1 且 `write_std_name` 被调用（DB 替身的 execute 记录）。
    """
    db = _FakeDB(["GB/T 5293-1999"])
    engine = _FakeQueryEngine({("GB/T", 5293, 1999): "焊接材料"})

    # 修复前实现（去斜杠 code + 6 元组）的等价调用：无命中
    assert engine.query_standards([("GBT", 5293, 1999, "", None, "")]) == []

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["found"] == 1, "raw_code 修复后必须命中（修复前应为 missing=1）"
    assert result["missing"] == 0
    assert db.updates == [("GB/T 5293-1999", "焊接材料")]


def test_limit_caps_selected_rows() -> None:
    db = _FakeDB(["GB/T 1-2020", "GB/T 2-2020", "GB/T 3-2020"])
    engine = _FakeQueryEngine()

    result = backfill_missing_names(db, query_engine=engine, limit=2, batch_interval=0)

    assert result["selected"] == 2
    assert result["checked"] == 2
    # 每行 2 次调用：基号候选 + v0.267.0 的 `.1` 有界分部候选（下方单独断言）
    assert len(engine.calls) == 4
    base_calls = [call for call in engine.calls if call[0][4] is None]
    part_calls = [call for call in engine.calls if call[0][4] == 1]
    assert len(base_calls) == 2, "基号查询每行一次"
    assert len(part_calls) == 2, "每个未命中行只试一个 `.1` 分部候选"
    assert result["attempted"] == 2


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
    # 失败也算一次尝试：推进 attempted_at，避免该行永久卡在队头
    assert result["attempted"] == 1
    assert db._row("GB/T 1234-2020")["attempted_at"] is not None


def test_unparsable_number_counts_failed_without_query() -> None:
    db = _FakeDB([" 11120-2011"])
    engine = _FakeQueryEngine()

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["failed"] == 1
    assert engine.calls == []
    assert db.updates == []
    assert result["samples"][0]["status"] == "unparsable"
    assert result["attempted"] == 1
    assert db._row(" 11120-2011")["attempted_at"] is not None


def test_no_query_engine_skips_without_touching_rows() -> None:
    db = _FakeDB(["GB/T 1234-2020"])

    result = backfill_missing_names(db, query_engine=None, limit=5)

    assert result["skipped"] == "no_query_engine"
    assert result["checked"] == 0
    assert result["remaining"] == 1
    assert db.select_calls == []


def test_dry_run_queries_but_does_not_write() -> None:
    db = _FakeDB(["GB/T 1234-2020"])
    engine = _FakeQueryEngine({("GB/T", 1234, 2020): "标准甲"})

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0, dry_run=True)

    assert result["found"] == 1
    assert result["dry_run"] is True
    assert result["attempted"] == 0, "dry_run 不得推进轮转时间戳"
    assert db.updates == []
    assert db.attempted == []
    assert db._row("GB/T 1234-2020")["std_name"] == ""
    assert db._row("GB/T 1234-2020")["attempted_at"] is None


def test_second_run_does_not_reprocess_filled_rows() -> None:
    db = _FakeDB(["GB/T 1234-2020", "GB 50017-2017"])
    engine = _FakeQueryEngine({("GB/T", 1234, 2020): "标准甲"})

    first = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)
    second = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert first["checked"] == 2
    assert first["found"] == 1
    assert second["selected"] == 1, "已补名行必须从下一轮选取集合中出队"
    assert second["checked"] == 1
    assert len(db.updates) == 1
    # 全部行尝试过一轮后进入重试轮：按 attempted_at 最久优先（NULLS FIRST 兜底）
    retry_sql = db.select_calls[-1][0]
    assert "ORDER BY name_backfill_attempted_at ASC NULLS FIRST," in retry_sql
    assert "last_checked_at ASC NULLS FIRST, created_at ASC" in retry_sql


def test_single_row_query_exception_does_not_abort_batch() -> None:
    db = _FakeDB(["GB/T 1234-2020", "GB/T 5678-2020"])
    engine = _FakeQueryEngine({("GB/T", 5678, 2020): "标准乙"}, fail_numbers={1234})

    result = backfill_missing_names(db, query_engine=engine, limit=5, batch_interval=0)

    assert result["failed"] == 1
    assert result["found"] == 1
    assert db.updates == [("GB/T 5678-2020", "标准乙")]


def test_total_timeout_stops_remaining_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    """总预算到达后停止处理，未处理行留待下一轮（返回 timed_out，且不推进其 attempted_at）。"""
    db = _FakeDB(["GB/T 1-2020", "GB/T 2-2020"])
    engine = _FakeQueryEngine()
    ticks = iter([0.0, 0.0, 100.0, 100.0, 100.0])

    fake_time = types.SimpleNamespace(
        monotonic=lambda: next(ticks),
        sleep=lambda _seconds: None,
    )
    monkeypatch.setattr("pilotstd.core.validity_name_backfill.time", fake_time)

    result = backfill_missing_names(db, query_engine=engine, limit=5, timeout_seconds=10, batch_interval=0)

    assert result["timed_out"] is True
    assert result["checked"] == 1, "预算耗尽后不得再处理后续行"
    # 1 行 = 基号候选 1 次 + `.1` 有界分部候选 1 次（v0.267.0）；不处理第 2 行
    assert len(engine.calls) == 2
    assert result["attempted"] == 1, "只推进已尝试行，未处理行保持 NULL"


def test_run_scheduled_backfill_disabled_returns_skipped() -> None:
    result = run_scheduled_backfill(
        db=None, query_engine=object(), config=_FakeConfig({"validity.name_backfill_enabled": False})
    )

    assert result["skipped"] == "disabled"
    assert result["checked"] == 0
    assert result["attempted"] == 0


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


def test_record_task_outcome_maps_counts_and_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    """任务历史口径：succeeded=found、failed=failed、skipped=missing（严格守恒），摘要用新格式。"""
    import pilotstd.core.task_status as task_status

    captured: dict[str, Any] = {}
    monkeypatch.setattr(task_status, "mark_task_counts", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(task_status, "mark_task_skipped", lambda reason: captured.update(skip=reason))

    stats = {
        "checked": 50,
        "found": 3,
        "missing": 45,
        "failed": 2,
        "remaining": 364,
        "skipped": "",
    }
    record_task_outcome(stats)

    assert captured["processed"] == 50
    assert captured["succeeded"] == 3
    assert captured["failed"] == 2
    assert captured["skipped"] == 45, "skipped 只含无名称，不含失败（严格守恒）"
    assert captured["processed"] == captured["succeeded"] + captured["failed"] + captured["skipped"]
    assert captured["summary"] == "处理 50 条：补名 3 / 无名称 45 / 失败 2 / 剩余 364"
    assert "skip" not in captured


def test_summary_includes_failed_reasons() -> None:
    """生产故障观测缺口：failed>0 时摘要必须带失败原因（如 unparsable）。"""
    stats = _new_stats(False, [])
    _apply_row_outcome(stats, [], " 19001-2020", "unparsable", "")
    assert stats["failed"] == 1
    assert stats["failed_reasons"] == {"unparsable": 1}
    stats["remaining"] = 9
    text = _summary_text(stats)
    assert "失败原因" in text
    assert "unparsable=1" in text


def test_record_task_outcome_zero_found_is_conserved(monkeypatch: pytest.MonkeyPatch) -> None:
    """生产主场景（50 条全部无名称）也必须守恒：0 + 0 + 50 = 50。"""
    import pilotstd.core.task_status as task_status

    captured: dict[str, Any] = {}
    monkeypatch.setattr(task_status, "mark_task_counts", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(task_status, "mark_task_skipped", lambda reason: captured.update(skip=reason))

    record_task_outcome({"checked": 50, "found": 0, "missing": 50, "failed": 0, "remaining": 364})

    assert captured["succeeded"] == 0
    assert captured["failed"] == 0
    assert captured["skipped"] == 50
    assert captured["processed"] == 50
    assert captured["summary"] == "处理 50 条：补名 0 / 无名称 50 / 失败 0 / 剩余 364"


def test_record_task_outcome_keeps_skipped_reason_for_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    import pilotstd.core.task_status as task_status

    captured: dict[str, Any] = {}
    monkeypatch.setattr(task_status, "mark_task_counts", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(task_status, "mark_task_skipped", lambda reason: captured.update(skip=reason))

    record_task_outcome({"skipped": "disabled", "checked": 0, "found": 0, "missing": 0, "failed": 0})

    assert captured["skip"] == "disabled"
    assert captured["skipped"] == 0


def test_module_has_no_notification_imports() -> None:
    """静默边界：回填器不得引入通知模块（否则未来可能误发通知）。"""
    import pilotstd.core.validity_name_backfill as module

    assert module.__file__ is not None
    with open(module.__file__, encoding="utf-8") as handle:
        text = handle.read()
    assert "notification" not in text
