# tests/test_task_single_flight_runs.py
"""周期任务单飞锁接入统一任务入口的行为契约（2026-12-06）。

生产实证（12-04 三轮交叠 / 12-06 cron 09:31 与 manual 09:32 交叠）证明：
名称回填的 cron 与手动触发会并发写同一批空名行，`found` 与 `remaining` 不可直接相减。
本文件锁定修复后的四类可见行为：

1. 同一任务并发两轮：**一个执行、另一个落 `skipped / reason_code=locked`** 且任务体不执行；
2. cron 正在跑时 manual 触发返回 `started=false / already_running`，**不新增执行记录**；
3. manual 正在跑时 cron 后到：落一条 `skipped=locked` 的 cron 历史，不并发写；
4. 任务异常/超时后锁释放，下一轮可正常执行；不同任务互不阻塞。
"""

from __future__ import annotations

import tempfile
import threading
import time
from typing import Any

import pytest

import docker.name_backfill_trigger as trigger_mod
import docker.scheduler as scheduler_mod
from pilotstd import i18n
from pilotstd.core import task_history, task_single_flight
from pilotstd.core.db import Database
from pilotstd.core.task_history import _set_db_override
from pilotstd.core.task_reason import build_summary, reason_message_key
from pilotstd.core.task_status import (
    TASK_VALIDITY_NAME_BACKFILL,
    TaskSkippedLocked,
    capture_task_error,
    observe_task_run,
    try_observe_task_run,
)


@pytest.fixture(scope="module")
def sf_db():
    """真实迁移链建库（含任务历史表），整文件复用；DB 覆盖供 task_history 使用。"""
    tmpdir = tempfile.mkdtemp(prefix="sf_task_runs_")
    db = Database(tmpdir + "/sf.db")
    _set_db_override(db)
    yield db
    _set_db_override(None)
    db.close_all()


@pytest.fixture()
def db(sf_db: Database):
    """逐用例清空历史、复位清理节流并清空单飞锁注册表，避免用例互相污染。"""
    sf_db.execute("DELETE FROM task_execution_history")
    task_history._write_count = 0
    task_single_flight.reset()
    yield sf_db
    task_single_flight.reset()


def _rows(db: Database, task_name: str) -> list[dict[str, Any]]:
    """按任务名读执行历史（id 升序 = 写入顺序）。"""
    rows = db.fetchall(
        "SELECT * FROM task_execution_history WHERE task_name=? ORDER BY id", (task_name,)
    )
    return [dict(row) for row in rows]


def _wait_idle(timeout: float = 10.0) -> None:
    """等待后台名称回填线程结束（锁释放即视为结束）；超时视为线程泄漏。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not trigger_mod.is_running():
            return
        time.sleep(0.01)
    raise AssertionError("名称回填后台线程未在超时内结束")


# ── 1. 同一任务并发：一个执行、另一个 skipped=locked ──────────


def test_overlapping_cron_runs_record_one_skipped_locked(db: Database) -> None:
    entered = threading.Event()
    release = threading.Event()
    executed: list[int] = []

    @capture_task_error("auto_scan")
    def job():
        executed.append(1)
        entered.set()
        release.wait(5)
        return {"indexed": 2}

    first = threading.Thread(target=job, name="sf-first-cron")
    first.start()
    try:
        assert entered.wait(5), "第一轮未进入任务体"
        # 第二轮（模拟同任务 cron 又触发一次）：拿不到锁 → 不执行任务体
        assert job() is None
    finally:
        release.set()
        first.join(10)

    assert not first.is_alive()
    rows = _rows(db, "auto_scan")
    assert len(rows) == 2, "并发两轮各落一条历史（后到者为 skipped）"
    statuses = [row["status"] for row in rows]
    assert statuses.count("success") == 1
    assert statuses.count("skipped") == 1
    skipped = next(row for row in rows if row["status"] == "skipped")
    assert skipped["reason_code"] == "locked"
    assert skipped["trigger"] == "cron"
    assert "locked" in (skipped["summary"] or "")
    assert skipped["processed_count"] is None, "被跳过的一轮未处理任何条目，不得伪造 0"
    assert executed == [1], "任务体只执行一次"


def test_running_task_does_not_block_other_tasks(db: Database) -> None:
    entered = threading.Event()
    release = threading.Event()

    @capture_task_error("task_hold")
    def hold_job():
        entered.set()
        release.wait(5)

    @capture_task_error("task_other")
    def other_job():
        return {"indexed": 1}

    thread = threading.Thread(target=hold_job, name="sf-hold")
    thread.start()
    try:
        assert entered.wait(5)
        assert other_job() == {"indexed": 1}, "不同任务必须互不阻塞"
    finally:
        release.set()
        thread.join(10)

    other = _rows(db, "task_other")
    assert [row["status"] for row in other] == ["success"]


# ── 2. 异常/超时后锁释放，下一轮可执行 ──────────────────────


def test_lock_released_after_task_exception(db: Database) -> None:
    @capture_task_error("flaky_task")
    def job(should_fail: bool):
        if should_fail:
            raise TimeoutError("connect timeout after 30s")
        return {"indexed": 1}

    assert job(True) is None
    assert job(False) == {"indexed": 1}, "异常后锁必须释放，下一轮正常执行（不得 locked）"

    rows = _rows(db, "flaky_task")
    assert [row["status"] for row in rows] == ["error", "success"]
    assert rows[0]["reason_code"] == "timeout"
    assert all(row["reason_code"] != "locked" for row in rows)


# ── 3. observe_task_run / try_observe_task_run 的锁语义 ──────


def test_try_observe_skips_body_and_records_locked(db: Database) -> None:
    calls: list[int] = []
    assert task_single_flight.acquire("validity_name_backfill") is True
    try:
        ran, result = try_observe_task_run(
            "validity_name_backfill", lambda: calls.append(1), trigger="manual"
        )
    finally:
        task_single_flight.release("validity_name_backfill")

    assert ran is False
    assert result is None
    assert calls == [], "拿不到锁时 body 不得执行"
    rows = _rows(db, "validity_name_backfill")
    assert len(rows) == 1
    assert rows[0]["status"] == "skipped"
    assert rows[0]["reason_code"] == "locked"
    assert rows[0]["trigger"] == "manual"


def test_try_observe_runs_body_when_free(db: Database) -> None:
    ran, result = try_observe_task_run(
        "maintenance_op_dry_run", lambda: {"processed": 2}, trigger="manual"
    )
    assert ran is True
    assert result == {"processed": 2}
    rows = _rows(db, "maintenance_op_dry_run")
    assert [row["status"] for row in rows] == ["success"]
    assert rows[0]["trigger"] == "manual"


def test_observe_task_run_raises_before_body_when_locked(db: Database) -> None:
    calls: list[int] = []
    assert task_single_flight.acquire("backup_drill") is True
    try:
        with pytest.raises(TaskSkippedLocked):
            with observe_task_run("backup_drill", trigger="manual"):
                calls.append(1)
    finally:
        task_single_flight.release("backup_drill")

    assert calls == [], "with 块（任务体）不得执行"
    rows = _rows(db, "backup_drill")
    assert [row["status"] for row in rows] == ["skipped"]
    assert rows[0]["reason_code"] == "locked"


# ── 4. cron + manual 真实线程互斥（名称回填）─────────────────


class _Manager:
    """最小管理器替身：名称回填只读 `query_engine`，真正回填函数在用例里打桩。"""

    query_engine = object()


@pytest.fixture()
def backfill_env(db: Database, monkeypatch: pytest.MonkeyPatch) -> Database:
    """把调度器接到测试库 + 假管理器；回填实现逐用例 monkeypatch。"""
    monkeypatch.setattr(scheduler_mod, "_get_db", lambda: db)
    monkeypatch.setattr("docker.manager.get_manager", lambda: _Manager())
    return db


def _stats(*, found: int = 0, remaining: int = 0) -> dict[str, Any]:
    """构造一轮回填统计（字段与 `validity_name_backfill.backfill_missing_names` 同形）。"""
    return {
        "checked": found,
        "found": found,
        "missing": 0,
        "failed": 0,
        "attempted": found,
        "remaining": remaining,
        "skipped": "",
        "elapsed_ms": 1,
        "timed_out": False,
        "dry_run": False,
        "part_inferred": 0,
        "reason_codes": {},
        "failed_reasons": {},
    }


@pytest.fixture(autouse=True)
def _ensure_manual_idle() -> None:
    """每个用例前确保没有遗留的手动回填线程（锁未释放会让后续用例误判 locked）。"""
    _wait_idle()
    yield
    _wait_idle()


def test_cron_running_rejects_manual_trigger(backfill_env: Database, monkeypatch) -> None:
    """cron 正在跑：manual 返回 started=false/already_running，**不新增执行记录**。"""
    db = backfill_env
    entered = threading.Event()
    release = threading.Event()

    def _blocking_run(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        entered.set()
        release.wait(10)
        return _stats(remaining=9)

    monkeypatch.setattr("pilotstd.core.validity_name_backfill.run_scheduled_backfill", _blocking_run)
    cron = threading.Thread(target=scheduler_mod._backfill_validity_names, name="sf-cron")
    cron.start()
    try:
        assert entered.wait(5), "cron 轮未进入回填体"
        assert trigger_mod.is_running() is True
        assert trigger_mod.trigger_name_backfill_now() == {
            "started": False,
            "reason": "already_running",
        }
        # 被拒绝的 manual 不落执行历史；cron 本轮尚未结束
        assert _rows(db, TASK_VALIDITY_NAME_BACKFILL) == []
    finally:
        release.set()
        cron.join(10)

    rows = _rows(db, TASK_VALIDITY_NAME_BACKFILL)
    assert [row["trigger"] for row in rows] == ["cron"]
    assert [row["status"] for row in rows] == ["success"]
    assert trigger_mod.is_running() is False


def test_manual_running_skips_cron_run(backfill_env: Database, monkeypatch) -> None:
    """manual 正在跑：cron 后到落 skipped=locked，且本轮回填体不执行。"""
    db = backfill_env
    entered = threading.Event()
    release = threading.Event()
    backfill_calls: list[int] = []

    def _blocking_manual() -> None:
        entered.set()
        release.wait(10)

    def _should_not_run(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        backfill_calls.append(1)
        return _stats()

    monkeypatch.setattr(trigger_mod, "_run_once", _blocking_manual)
    monkeypatch.setattr("pilotstd.core.validity_name_backfill.run_scheduled_backfill", _should_not_run)
    assert trigger_mod.trigger_name_backfill_now() == {"started": True, "reason": ""}
    try:
        assert entered.wait(5), "手动后台线程未进入执行体"
        assert trigger_mod.is_running() is True
        scheduler_mod._backfill_validity_names()  # cron 后到
        rows = _rows(db, TASK_VALIDITY_NAME_BACKFILL)
        assert len(rows) == 1, "cron 后到只落一条 skipped，不重复记录"
        assert rows[0]["status"] == "skipped"
        assert rows[0]["reason_code"] == "locked"
        assert rows[0]["trigger"] == "cron"
        assert backfill_calls == [], "cron 本轮不得执行回填体（不得并发写）"
    finally:
        release.set()
    _wait_idle()
    assert trigger_mod.is_running() is False


def test_manual_and_cron_each_record_one_row(backfill_env: Database, monkeypatch) -> None:
    """串行手动 + 定时各跑一轮：各落一条历史，不因装饰器/上下文叠加而双写。"""
    db = backfill_env
    calls: list[int] = []

    def _fast_run(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        calls.append(1)
        return _stats(found=1, remaining=8)

    monkeypatch.setattr("pilotstd.core.validity_name_backfill.run_scheduled_backfill", _fast_run)
    assert trigger_mod.trigger_name_backfill_now() == {"started": True, "reason": ""}
    _wait_idle()
    scheduler_mod._backfill_validity_names()

    rows = _rows(db, TASK_VALIDITY_NAME_BACKFILL)
    assert [row["trigger"] for row in rows] == ["manual", "cron"]
    assert [row["status"] for row in rows] == ["success", "success"]
    assert len(calls) == 2
    assert all(row["succeeded_count"] == 1 for row in rows)


# ── 5. i18n / 前端 reason key ────────────────────────────────


def test_locked_summary_uses_dedicated_template() -> None:
    """skipped=locked 用专用摘要模板（三语），而不是退化成「本次执行被跳过：locked」。"""
    texts = {}
    for lang in i18n.SUPPORTED_LANGUAGES:
        with i18n.language(lang):
            text = build_summary("skipped", skip_reason="locked")
            assert text and "task_run.summary" not in text, f"{lang} 缺 task_run.summary.locked"
            assert "locked" in text
            texts[lang] = text
    assert len(set(texts.values())) == len(i18n.SUPPORTED_LANGUAGES), "三语摘要不得完全相同"


def test_locked_reason_exposes_frontend_key() -> None:
    assert reason_message_key("locked") == "monitor_tasks.run_reason.locked"
