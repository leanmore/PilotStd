# tests/test_manual_backfill_history.py
"""A 项验收：手动触发名称回填必须在 `task_execution_history` 落 `trigger=manual` 行。

背景（2026-12-05 生产实证，证据等级中高）：v0.266.0 部署后 4 次
`POST /api/validity/name-backfill/run` 均返回 `started=true` 且空名下降，
但 `task_execution_history` 没有任何 manual 行（cron 行正常）。根因链：
`task_status._record()` 里写库异常被 `logger.exception` 静默吞掉、无重试/补偿；
且 `task_history._get_db()` 每次写库都新建 `Database`（后台线程里更脆弱）。

本文件覆盖修复后的契约：
- 真实后台线程（`trigger_name_backfill_now`）跑完后有 manual 行，counts/summary 与 cron 同口径；
- 写库失败链：正常连接失败 → 新连接直写 → 补偿 spool + ERROR（非静默），可补写回库；
- 异常/导入失败路径也一定有 manual error 行（不再出现「跑了但查不到」）；
- cron 触发方式不回归（trigger 仍为 cron）。
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import pytest

import docker.name_backfill_trigger as trigger_mod
import docker.scheduler as scheduler_mod
from pilotstd.core import task_history, task_history_fallback
from pilotstd.core.db import Database
from pilotstd.core.task_history import get_task_runs
from pilotstd.core.task_history_fallback import (
    flush_execution_record_spool,
    spool_path,
)
from pilotstd.core.task_status import get_task_status, observe_task_run

_PART_NAME = "承压设备用钢板和钢带 第1部分：一般要求"


# ── 夹具 ─────────────────────────────────────────────────────
@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库 + task_history 注入（避免触碰仓库 data/）。"""
    database = Database(str(tmp_path / "pilotstd.db"))
    task_history._set_db_override(database)
    try:
        yield database
    finally:
        task_history._set_db_override(None)
        database.close_all()


@pytest.fixture()
def backfill_env(db: Database, monkeypatch: pytest.MonkeyPatch):
    """把调度器/管理器/配置接到测试库与假查询引擎上（真实后台线程可用）。"""
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
        " VALUES ('GB/T 713-2023', '未知', '2026-07-01', '2026-07-01')"
    )

    class _Engine:
        def query_standards(self, items: list[tuple[Any, ...]], **_kwargs: Any) -> list[Any]:
            code, number, year, part = items[0][0], items[0][1], items[0][2], items[0][4]
            if (code, number, year, part) == ("GB/T", 713, 2023, 1):
                import types

                return [types.SimpleNamespace(standard_name=_PART_NAME)]
            return []

    class _Manager:
        query_engine = _Engine()

    class _Config:
        def get(self, key: str, default: Any = None) -> Any:
            values = {
                "validity.name_backfill_enabled": True,
                "validity.name_backfill_limit": 5,
                "validity.batch_interval": 0,
            }
            return values.get(key, default)

    monkeypatch.setattr(scheduler_mod, "_get_db", lambda: db)
    monkeypatch.setattr("docker.manager.get_manager", lambda: _Manager())
    monkeypatch.setattr("pilotstd.core.config.ConfigManager", _Config)
    return db


def _wait_idle(timeout: float = 20.0) -> None:
    """等待手动回填后台线程结束；超时视为线程泄漏。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not trigger_mod.is_running():
            return
        time.sleep(0.01)
    raise AssertionError("名称回填后台线程未在超时内结束")


@pytest.fixture(autouse=True)
def _ensure_thread_idle() -> None:
    _wait_idle()
    yield
    _wait_idle()


def _rows(db: Database, task_name: str = "validity_name_backfill") -> list[dict[str, Any]]:
    rows = db.fetchall(
        "SELECT * FROM task_execution_history WHERE task_name=? ORDER BY id", (task_name,)
    )
    return [dict(row) for row in rows]


# ── 1. 真实后台线程：manual 行必须落库 ───────────────────────
@pytest.mark.usefixtures("backfill_env")
def test_manual_trigger_background_thread_persists_manual_row(db: Database) -> None:
    assert trigger_mod.trigger_name_backfill_now() == {"started": True, "reason": ""}
    _wait_idle()

    rows = _rows(db)
    assert len(rows) == 1, "手动触发必须且只落一条执行历史"
    row = rows[0]
    assert row["task_name"] == "validity_name_backfill"
    assert row["trigger"] == "manual"
    assert row["status"] == "success"
    assert row["processed_count"] == 1
    assert row["succeeded_count"] == 1
    assert row["failed_count"] == 0
    assert row["skipped_count"] == 0
    assert "补名 1" in (row["summary"] or "")
    # 名称本身也写入了（族名 + 来源标记）
    std = db.fetchone(
        "SELECT std_name, std_name_source FROM standard_validity WHERE standard_number='GB/T 713-2023'"
    )
    assert std is not None
    assert std["std_name"] == "承压设备用钢板和钢带"
    assert std["std_name_source"] == "sub_part_inferred"


@pytest.mark.usefixtures("backfill_env")
def test_manual_and_cron_rows_share_caliber(db: Database) -> None:
    """同一实现两种触发方式：trigger 不同，counts/summary 口径一致。"""
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
        " VALUES ('GB/T 985-2008', '未知', '2026-07-01', '2026-07-01')"
    )
    scheduler_mod._backfill_validity_names()  # cron 默认
    scheduler_mod._backfill_validity_names(trigger="manual")

    rows = _rows(db)
    assert [row["trigger"] for row in rows] == ["cron", "manual"]
    for row in rows:
        assert row["status"] == "success"
        for column in (
            "processed_count",
            "succeeded_count",
            "failed_count",
            "skipped_count",
        ):
            assert isinstance(row[column], int), f"{column} 与 cron 同口径（不得 NULL）"
        assert (row["summary"] or "").startswith("处理 ")


# ── 2. 写库失败兜底链 ────────────────────────────────────────
def test_write_failure_spools_and_logs_error_not_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """正常连接 + 新连接都失败：记录进 spool + ERROR（不静默、不抛出）。"""
    db_path = str(tmp_path / "spool.db")
    database = Database(db_path)  # 建好表结构，供后续补写
    original_direct = task_history_fallback.insert_execution_record_direct
    try:
        monkeypatch.setattr(task_history, "get_db_path", lambda: db_path)

        def _boom() -> Database:
            raise RuntimeError("database is locked (simulated)")

        monkeypatch.setattr(task_history, "_get_db", _boom)
        monkeypatch.setattr(
            task_history_fallback, "insert_execution_record_direct", lambda *_a, **_k: False
        )
        with caplog.at_level(logging.ERROR, logger="pilotstd.core.task_history"):
            persisted = task_history.write_execution_record(
                "validity_name_backfill", "error", "boom", trigger="manual"
            )
        assert persisted is False
        assert "write FAILED" in caplog.text, "彻底失败必须 ERROR 留痕（不得静默）"
        path = spool_path(db_path)
        assert os.path.exists(path)
        content = open(path, encoding="utf-8").read()
        assert '"trigger": "manual"' in content

        # 恢复直连后补写：spool 记录（含 trigger=manual）回到库、spool 清空
        monkeypatch.setattr(
            task_history_fallback,
            "insert_execution_record_direct",
            original_direct,
        )
        assert flush_execution_record_spool(db_path) == 1
        rows = database.fetchall(
            "SELECT task_name, trigger, status FROM task_execution_history WHERE task_name='validity_name_backfill'"
        )
        assert [dict(row) for row in rows] == [
            {"task_name": "validity_name_backfill", "trigger": "manual", "status": "error"}
        ]
    finally:
        database.close_all()


def test_write_failure_recovers_via_fresh_connection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """正常连接失败但库可写：新独立连接直写成功（返回 True，不落 spool）。"""
    db_path = str(tmp_path / "recover.db")
    database = Database(db_path)
    try:
        monkeypatch.setattr(task_history, "get_db_path", lambda: db_path)

        def _boom() -> Database:
            raise RuntimeError("Database.__init__ failed (simulated)")

        monkeypatch.setattr(task_history, "_get_db", _boom)
        persisted = task_history.write_execution_record(
            "validity_name_backfill", "success", trigger="manual"
        )
        assert persisted is True
        assert not os.path.exists(spool_path(db_path))
        row = database.fetchone("SELECT trigger, status FROM task_execution_history")
        assert row is not None
        assert (row["trigger"], row["status"]) == ("manual", "success")
    finally:
        database.close_all()


def test_observe_task_run_failure_in_thread_is_not_silent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """后台线程里写库彻底失败：observe_task_run 不抛异常，但 ERROR + spool + 缓存标记。"""
    db_path = str(tmp_path / "thread_fail.db")
    Database(db_path).close_all()
    monkeypatch.setattr(task_history, "get_db_path", lambda: db_path)

    def _boom() -> Database:
        raise RuntimeError("simulated db init failure")

    monkeypatch.setattr(task_history, "_get_db", _boom)
    monkeypatch.setattr(task_history_fallback, "insert_execution_record_direct", lambda *_a, **_k: False)
    errors: list[BaseException] = []

    def _run() -> None:
        try:
            with observe_task_run("validity_name_backfill", trigger="manual"):
                pass
        except BaseException as exc:  # pragma: no cover - 断言线程里不抛
            errors.append(exc)

    with caplog.at_level(logging.ERROR, logger="pilotstd.core.task_status"):
        thread = threading.Thread(target=_run)
        thread.start()
        thread.join(10)
    assert not thread.is_alive()
    assert errors == []
    assert "NOT persisted" in caplog.text
    cached = get_task_status("validity_name_backfill")
    assert cached is not None
    assert cached["history_write_ok"] is False
    assert os.path.exists(spool_path(db_path)), "失败记录必须可从 spool 追溯"


# ── 3. 手动入口兜底：调度器异常/导入失败也必须有 manual error 行 ──
def test_manual_trigger_fallback_records_error_row_on_scheduler_exception(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(_trigger: str = "cron") -> None:
        raise RuntimeError("scheduler blew up")

    monkeypatch.setattr(scheduler_mod, "_backfill_validity_names", _boom)
    assert trigger_mod.trigger_name_backfill_now()["started"] is True
    _wait_idle()

    rows = _rows(db)
    assert len(rows) == 1, "失败也必须有且只有一条 manual 行（兜底记录不重复）"
    assert rows[0]["trigger"] == "manual"
    assert rows[0]["status"] == "error"
    assert "manual trigger failed" in (rows[0]["error_message"] or "")


def test_manual_trigger_fallback_records_error_row_on_import_failure(
    db: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    monkeypatch.setitem(sys.modules, "docker.scheduler", None)  # 让 `from .scheduler import` 失败

    assert trigger_mod.trigger_name_backfill_now()["started"] is True
    _wait_idle()

    rows = _rows(db)
    assert len(rows) == 1
    assert rows[0]["trigger"] == "manual"
    assert rows[0]["status"] == "error"


# ── 4. 只读查询口径（API 侧读取同一路径） ────────────────────
@pytest.mark.usefixtures("backfill_env")
def test_get_task_runs_exposes_manual_trigger(db: Database) -> None:
    trigger_mod.trigger_name_backfill_now()
    _wait_idle()

    page = get_task_runs("validity_name_backfill")
    assert page["total"] == 1
    item = page["items"][0]
    assert item["trigger"] == "manual"
    assert item["summary"]
