# 模块：测试/下载失败重试队列脚本
"""重试队列：退避调度（mock 时间 30s/2min/10min）、到期 drain、持久化与手动重试重置。

队列状态复用 `task_queue`（task_type=download）的 result_json，不新增表/依赖；
消费入口是 `docker/scheduler.py` 的每分钟 interval job → `drain_due_retries`。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from pilotstd.download.engine import DownloadEngine
from pilotstd.download.failure_queue import (
    drain_due_retries,
    list_failures,
    prepare_task_for_persist,
    retry_failures_now,
)
from pilotstd.download.failures import (
    ALL_REASONS,
    REASON_NETWORK,
    REASON_NO_ADAPTER,
    REASON_OTHER,
)
from pilotstd.download.models import DownloadStatus, DownloadTask

# 固定「当前时间」用于断言退避时刻（UTC+8，与项目 ISO 口径一致）
NOW = datetime(2026, 11, 29, 12, 0, 0, tzinfo=timezone(timedelta(hours=8)))


class _FakeDb:
    """最小 Database 替身：记录 execute、按配置返回 fetchall 行。"""

    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = []

    def execute(self, sql, params=()):
        self.executed.append((sql, tuple(params)))
        return type("_C", (), {"rowcount": 1})()

    def fetchall(self, sql, params=()):
        return self.rows


def _engine(db=None, tmp_path=None) -> DownloadEngine:
    return DownloadEngine([], MagicMock(), save_root=str(tmp_path or "."), db=db)


def _failed(number: str = "GB/T 1-2020", message: str = "connection reset by peer", **kwargs) -> DownloadTask:
    return DownloadTask(
        standard_number=number,
        status=DownloadStatus.FAILED,
        error_message=message,
        **kwargs,
    )


def _row(number: str, *, reason: str, next_retry_at: str, queue_attempts: int = 0, status: str = "failed"):
    payload = {
        "standard_number": number,
        "source_site": "openstd_download",
        "standard_name": f"{number} 名称",
        "retry_count": 0,
        "max_retries": 3,
        "error_message": "connection reset by peer",
        "reason_code": reason,
        "retryable": True,
        "next_retry_at": next_retry_at,
        "queue_attempts": queue_attempts,
    }
    return {
        "task_id": f"download:{number}",
        "status": status,
        "result_json": json.dumps(payload, ensure_ascii=False),
        "error_log": payload["error_message"],
        "updated_at": NOW.isoformat(timespec="seconds"),
    }


# ── 退避调度（mock 时间）──


def test_prepare_first_failure_schedules_30s() -> None:
    task = _failed(queue_attempts=0)
    prepare_task_for_persist(task, now=NOW)
    assert task.reason_code == REASON_NETWORK
    assert task.retryable is True
    assert task.next_retry_at == (NOW + timedelta(seconds=30)).isoformat(timespec="seconds")


def test_prepare_second_and_third_failure_backoff_2min_10min() -> None:
    second = _failed(queue_attempts=1)
    prepare_task_for_persist(second, now=NOW)
    assert second.next_retry_at == (NOW + timedelta(seconds=120)).isoformat(timespec="seconds")

    third = _failed(queue_attempts=2)
    prepare_task_for_persist(third, now=NOW)
    assert third.next_retry_at == (NOW + timedelta(seconds=600)).isoformat(timespec="seconds")


def test_prepare_is_terminal_after_max_attempts() -> None:
    task = _failed(queue_attempts=3)
    prepare_task_for_persist(task, now=NOW)
    assert task.retryable is True  # 瞬时故障，但预算已用尽
    assert task.next_retry_at == ""  # 终态，不再排队


def test_prepare_non_retryable_reason_never_enqueues() -> None:
    task = _failed(message="非国标标准（代号=AQ/T），无下载适配器")
    prepare_task_for_persist(task, now=NOW)
    assert task.reason_code == REASON_NO_ADAPTER
    assert task.retryable is False
    assert task.next_retry_at == ""


def test_prepare_clears_schedule_for_success_and_adopted_skip() -> None:
    success = DownloadTask(
        standard_number="GB/T 1-2020",
        status=DownloadStatus.SUCCESS,
        next_retry_at=(NOW + timedelta(seconds=60)).isoformat(timespec="seconds"),
    )
    prepare_task_for_persist(success, now=NOW)
    assert success.next_retry_at == ""
    assert success.reason_code == ""

    adopted = DownloadTask(
        standard_number="GB/T 1-2020",
        status=DownloadStatus.SKIPPED,
        error_message="采标标准，版权受限，自动跳过",
        next_retry_at=(NOW + timedelta(seconds=60)).isoformat(timespec="seconds"),
    )
    prepare_task_for_persist(adopted, now=NOW)
    assert adopted.reason_code == "adopted"
    assert adopted.next_retry_at == ""


# ── 到期 drain ──


def test_drain_runs_only_due_retryable_tasks(tmp_path) -> None:
    due = _row("GB/T 1-2020", reason=REASON_NETWORK, next_retry_at=(NOW - timedelta(seconds=60)).isoformat())
    future = _row("GB/T 2-2020", reason=REASON_NETWORK, next_retry_at=(NOW + timedelta(seconds=60)).isoformat())
    non_retryable = _row(
        "AQ/T 9-2019", reason=REASON_NO_ADAPTER, next_retry_at=(NOW - timedelta(seconds=60)).isoformat()
    )
    terminal = _row(
        "GB/T 3-2020",
        reason=REASON_NETWORK,
        next_retry_at=(NOW - timedelta(seconds=60)).isoformat(),
        queue_attempts=3,
    )
    engine = _engine(db=_FakeDb([due, future, non_retryable, terminal]), tmp_path=tmp_path)
    engine.download_batch = MagicMock(return_value=([], MagicMock()))

    count = drain_due_retries(engine, limit=10, now=NOW)

    assert count == 1
    tasks = engine.download_batch.call_args[0][0]
    assert [t.standard_number for t in tasks] == ["GB/T 1-2020"]
    assert tasks[0].queue_attempts == 1, "队列级 attempts 在消费时 +1"
    assert tasks[0].status == DownloadStatus.PENDING
    assert tasks[0].reason_code == "", "重新尝试时清空上次分类，按本次结果重新判定"


def test_drain_noop_without_db() -> None:
    engine = DownloadEngine([], MagicMock(), save_root=".")
    engine.download_batch = MagicMock()
    assert drain_due_retries(engine, now=NOW) == 0
    engine.download_batch.assert_not_called()


def test_drain_noop_when_nothing_due(tmp_path) -> None:
    future = _row("GB/T 2-2020", reason=REASON_NETWORK, next_retry_at=(NOW + timedelta(seconds=60)).isoformat())
    engine = _engine(db=_FakeDb([future]), tmp_path=tmp_path)
    engine.download_batch = MagicMock()
    assert drain_due_retries(engine, now=NOW) == 0
    engine.download_batch.assert_not_called()


# ── 持久化 / 手动重试 / 失败统计 ──


def test_persist_payload_carries_failure_fields(tmp_path) -> None:
    db = _FakeDb()
    engine = _engine(db=db, tmp_path=tmp_path)
    task = _failed()
    engine._persist_task(task)
    sql, params = db.executed[0]
    assert "task_queue" in sql
    payload = json.loads(params[6])
    assert payload["reason_code"] == REASON_NETWORK
    assert payload["retryable"] is True
    assert payload["next_retry_at"], "可重试失败必须带下次重试时间"
    assert payload["queue_attempts"] == 0


def test_manual_retry_resets_budgets_and_runs_now(tmp_path) -> None:
    row = _row(
        "GB/T 5-2020",
        reason=REASON_NETWORK,
        next_retry_at=(NOW + timedelta(seconds=600)).isoformat(),
        queue_attempts=2,
    )
    engine = _engine(db=_FakeDb([row]), tmp_path=tmp_path)
    done = _failed("GB/T 5-2020")
    engine.download_batch = MagicMock(return_value=([done], MagicMock()))

    results = retry_failures_now(engine, engine._task_store._db, ["download:GB/T 5-2020"])

    assert results == [done]
    tasks = engine.download_batch.call_args[0][0]
    assert tasks[0].retry_count == 0
    assert tasks[0].queue_attempts == 0
    assert tasks[0].reason_code == ""
    assert tasks[0].status == DownloadStatus.PENDING


def test_list_failures_counts_global_and_recent_filtered(tmp_path) -> None:
    rows = [
        _row("GB/T 1-2020", reason=REASON_NETWORK, next_retry_at=""),
        _row("GB/T 2-2020", reason=REASON_NETWORK, next_retry_at=""),
        _row("AQ/T 9-2019", reason=REASON_NO_ADAPTER, next_retry_at=""),
    ]
    # 历史行无 reason_code：按 error_message 兜底分类
    legacy_payload = {"standard_number": "GB/T 3-2020", "error_message": "Read timed out"}
    rows.append(
        {
            "task_id": "download:legacy",
            "status": "failed",
            "result_json": json.dumps(legacy_payload),
            "error_log": "",
            "updated_at": NOW.isoformat(timespec="seconds"),
        }
    )
    report = list_failures(_FakeDb(rows), limit=2, reason=REASON_NETWORK)

    assert set(report["counts"]) == set(ALL_REASONS), "counts 固定含全部枚举键"
    assert report["total"] == 4
    assert report["counts"][REASON_NETWORK] == 3  # 2 显式 + 1 legacy 兜底
    assert report["counts"][REASON_NO_ADAPTER] == 1
    assert len(report["recent"]) == 2
    assert all(item["reason"] == REASON_NETWORK for item in report["recent"])
    assert all(item["reason_text"] for item in report["recent"])


def test_list_failures_without_db_returns_empty_shape() -> None:
    report = list_failures(None)
    assert report["total"] == 0
    assert report["recent"] == []
    assert set(report["counts"]) == set(ALL_REASONS)


def test_unknown_failure_group_falls_back_to_other(tmp_path) -> None:
    engine = _engine(db=_FakeDb(), tmp_path=tmp_path)
    task = _failed(message="完全未知的异常")
    engine._persist_task(task)
    assert task.reason_code == REASON_OTHER
    assert task.retryable is True
    assert task.next_retry_at
