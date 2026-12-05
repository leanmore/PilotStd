# tests/unit/core/test_validity_name_backfill_rotation.py
"""名称回填轮转的真实 SQLite 契约（v83 + v0.260.0 修复）。

生产实证（2026-12-03，v0.259.0）：同一批 50 条「L2 查不到名称」的行每轮重复处理，
`processed=50, succeeded=0, skipped=50`；364 条空名行永远轮不到（队头饥饿）。
本文件用真实迁移链建库，锁定：每轮选不同批次、查不到名称也推进 attempted_at、
补名成功写 std_name 且不覆盖已有名、dry_run 不写任何列。
"""

from __future__ import annotations

from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.core.validity_name_backfill import backfill_missing_names

_COLUMN = "name_backfill_attempted_at"
_TOTAL = 120
_LIMIT = 50


class _NoNameEngine:
    """L2 引擎替身：永远查不到名称，按调用顺序记录标准号。"""

    def __init__(self) -> None:
        self.numbers: list[str] = []

    def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
        self.numbers.append(str(items[0][1]))
        return []


class _NamedEngine:
    """L2 引擎替身：命中名称时返回 `standard_name`，按编号抛错时模拟网络失败。"""

    def __init__(self, names: dict[str, str] | None = None, fail_numbers: set[int] | None = None) -> None:
        self.names = names or {}
        self.fail_numbers = fail_numbers or set()

    def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
        number = int(items[0][1])
        if number in self.fail_numbers:
            raise RuntimeError("adapter boom")
        name = self.names.get(str(number))
        if not name:
            return []
        return [{"standard_name": name}]


@pytest.fixture()
def db(tmp_path):
    """真实迁移链（含 v83）建库；用例结束关闭所有连接。"""
    database = Database(str(tmp_path / "name_backfill_rotation.db"))
    yield database
    database.close_all()


def _insert_rows(db: Database, count: int, *, prefix: str = "GB/T", year: int = 2020) -> list[int]:
    """插入 `count` 条空名行（created_at 递增，last_checked_at 为 NULL），返回 id 列表。"""
    ids: list[int] = []
    for index in range(count):
        db.execute(
            "INSERT INTO standard_validity"
            " (standard_number, status, last_checked_at, created_at, updated_at, std_name)"
            " VALUES (?, '未知', NULL, ?, ?, '')",
            (f"{prefix} {index + 1}-{year}", f"2026-07-01T00:00:{index:02d}+00:00", "2026-07-01T00:00:00+00:00"),
        )
        rows = db.fetchall(
            "SELECT id FROM standard_validity WHERE standard_number=?", (f"{prefix} {index + 1}-{year}",)
        )
        ids.append(int(rows[0]["id"]))
    return ids


def _ids_with_attempted(db: Database) -> set[int]:
    """返回已推进 attempted_at 的行 id 集合。"""
    rows = db.fetchall(f"SELECT id FROM standard_validity WHERE {_COLUMN} IS NOT NULL")
    return {int(row["id"]) for row in rows}


def test_three_rounds_cover_disjoint_batches(db: Database) -> None:
    """120 条空名行：第一轮 50、第二轮 50、第三轮 20，且同一行未补名前不连续被选。"""
    ids = _insert_rows(db, _TOTAL)
    engine = _NoNameEngine()

    first = backfill_missing_names(db, query_engine=engine, limit=_LIMIT, batch_interval=0)
    after_first = _ids_with_attempted(db)
    second = backfill_missing_names(db, query_engine=engine, limit=_LIMIT, batch_interval=0)
    after_second = _ids_with_attempted(db)
    third = backfill_missing_names(db, query_engine=engine, limit=_LIMIT, batch_interval=0)
    after_third = _ids_with_attempted(db)

    assert first["selected"] == _LIMIT
    assert second["selected"] == _LIMIT
    assert third["selected"] == _TOTAL - 2 * _LIMIT
    assert first["found"] == second["found"] == third["found"] == 0
    assert first["missing"] == _LIMIT

    batch_first = after_first
    batch_second = after_second - after_first
    batch_third = after_third - after_second
    assert len(batch_first) == _LIMIT
    assert len(batch_second) == _LIMIT
    assert len(batch_third) == _TOTAL - 2 * _LIMIT
    # 三轮两两不相交，合起来正好覆盖全部 120 行（一个完整循环，无重复）
    assert not batch_first & batch_second
    assert not batch_first & batch_third
    assert not batch_second & batch_third
    assert batch_first | batch_second | batch_third == set(ids)


def test_full_cycle_allows_retry(db: Database) -> None:
    """全部行循环一轮后（attempted_at 均非 NULL）才允许再试：第四轮重新选 50 条。"""
    _insert_rows(db, _TOTAL)
    engine = _NoNameEngine()

    for _ in range(3):
        backfill_missing_names(db, query_engine=engine, limit=_LIMIT, batch_interval=0)
    fourth = backfill_missing_names(db, query_engine=engine, limit=_LIMIT, batch_interval=0)

    assert fourth["selected"] == _LIMIT, "循环结束后允许回队头重试"
    assert fourth["attempted"] == _LIMIT


def test_never_attempted_rows_win_even_if_created_later(db: Database) -> None:
    """轮转优先级：未尝试行先处理；全部尝试过后重试轮按 attempted_at 最久优先。"""
    ids = _insert_rows(db, 3)
    old_id, middle_id = ids[0], ids[1]
    # 模拟前两行已被尝试过（attempted_at 非空），第三行从未尝试
    db.execute(
        f"UPDATE standard_validity SET {_COLUMN}='2026-12-01T00:00:00+00:00' WHERE id IN (?, ?)",
        (old_id, middle_id),
    )
    engine = _NoNameEngine()

    first = backfill_missing_names(db, query_engine=engine, limit=2, batch_interval=0)

    assert first["selected"] == 1, "一个循环内只处理从未尝试的行（不提前重试旧行）"
    # 每行 2 次查询：基号 1 次 + v0.267.0 有界 `.1` 分部候选 1 次（按编号记录，故重复）
    assert set(engine.numbers) == {"3"}, f"实际查询顺序: {engine.numbers}"
    assert len(engine.numbers) == 2, f"未尝试行只处理一次（含 `.1` 候选）: {engine.numbers}"

    # 全部行都尝试过之后才进入重试轮：按 attempted_at 最久优先（旧行 1 → 2）
    retry = backfill_missing_names(db, query_engine=engine, limit=2, batch_interval=0)
    assert retry["selected"] == 2
    # 过滤掉每行的 `.1` 候选调用后，基号查询顺序应为 3 → 1 → 2
    base_numbers = engine.numbers[::2]
    assert base_numbers == ["3", "1", "2"], f"实际基号查询顺序: {base_numbers}"


def test_found_name_written_without_overwriting_existing(db: Database) -> None:
    """补名成功写 std_name；已有名称的行不参与选行、不被覆盖。"""
    _insert_rows(db, 1)
    db.execute(
        "INSERT INTO standard_validity"
        " (standard_number, status, created_at, updated_at, std_name)"
        " VALUES ('GB/T 999-2020', '现行', '2026-07-01', '2026-07-01', '人工确认名')"
    )
    engine = _NamedEngine(names={"1": "自动解析名"})

    result = backfill_missing_names(db, query_engine=engine, limit=10, batch_interval=0)

    assert result["selected"] == 1, "已有非空名称的行不得再入选（人工名优先级最高）"
    assert result["found"] == 1
    filled = db.fetchone(
        "SELECT std_name, name_backfill_attempted_at FROM standard_validity WHERE standard_number='GB/T 1-2020'"
    )
    assert filled is not None
    assert filled["std_name"] == "自动解析名"
    assert filled["name_backfill_attempted_at"] is not None
    manual = db.fetchone("SELECT std_name FROM standard_validity WHERE standard_number='GB/T 999-2020'")
    assert manual is not None
    assert manual["std_name"] == "人工确认名"


def test_dry_run_writes_nothing(db: Database) -> None:
    """dry_run：查询照常，但 std_name 与 attempted_at 都不写。"""
    _insert_rows(db, 3)
    engine = _NamedEngine(names={"1": "自动解析名"})

    result = backfill_missing_names(db, query_engine=engine, limit=10, batch_interval=0, dry_run=True)

    assert result["found"] == 1
    assert result["dry_run"] is True
    assert result["attempted"] == 0
    rows = db.fetchall(f"SELECT std_name, {_COLUMN} FROM standard_validity")
    assert all(row["std_name"] == "" for row in rows)
    assert all(row[_COLUMN] is None for row in rows)


def test_failure_and_unparsable_advance_attempted_at(db: Database) -> None:
    """解析异常/查询失败/不可解析都推进 attempted_at（否则永远卡在队头）。"""
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at, std_name)"
        " VALUES ('GB/T 1-2020', '未知', 'x', 'x', '')"
    )
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at, std_name)"
        " VALUES (' 11120-2011', '未知', 'x', 'x', '')"
    )
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at, std_name)"
        " VALUES ('GB/T 3-2020', '未知', 'x', 'x', '')"
    )
    engine = _NamedEngine(fail_numbers={1})

    result = backfill_missing_names(db, query_engine=engine, limit=10, batch_interval=0)

    assert result["checked"] == 3
    assert result["failed"] == 2, "查询失败 + 不可解析各计 1 条失败"
    assert result["missing"] == 1
    assert result["attempted"] == 3
    rows = db.fetchall(f"SELECT standard_number, {_COLUMN} FROM standard_validity")
    assert all(row[_COLUMN] is not None for row in rows), "失败/不可解析行也必须推进"


def test_empty_standard_number_advances_attempted_at(db: Database) -> None:
    """空标准号无法查询，但同样推进 attempted_at，避免永久占据队头。"""
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at, std_name)"
        " VALUES ('', '未知', 'x', 'x', '')"
    )
    _insert_rows(db, 1)

    result = backfill_missing_names(db, query_engine=_NoNameEngine(), limit=10, batch_interval=0)

    assert result["selected"] == 2
    assert result["checked"] == 1
    assert result["attempted"] == 2
    empty_row = db.fetchone(
        f"SELECT {_COLUMN} FROM standard_validity WHERE standard_number=''"
    )
    assert empty_row is not None
    assert empty_row[_COLUMN] is not None
