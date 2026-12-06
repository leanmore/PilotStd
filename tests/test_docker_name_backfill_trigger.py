# tests/test_docker_name_backfill_trigger.py
"""`docker/name_backfill_trigger.py` — 名称回填手动触发（后台单飞，v0.262.0）。"""

from __future__ import annotations

import threading
import time
from unittest.mock import patch

import pytest

import docker.name_backfill_trigger as trigger_mod


def _wait_idle(timeout: float = 5.0) -> None:
    """等待后台回填线程结束（锁释放即视为结束）；超时视为线程泄漏。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not trigger_mod.is_running():
            return
        time.sleep(0.01)
    raise AssertionError("名称回填后台线程未在超时内结束")


@pytest.fixture(autouse=True)
def _ensure_no_leaked_thread() -> None:
    _wait_idle()
    yield
    _wait_idle()


def test_idle_by_default() -> None:
    assert trigger_mod.is_running() is False


def test_trigger_delegates_to_scheduler_with_manual_trigger() -> None:
    """执行口径复用定时任务函数（不另写一套选行/补名），任务历史标 manual。

    `lock_held=True`（2026-12-06 单飞统一）：全局锁已在请求线程获取，调度入口只做观测，
    不再二次获取同一把非重入锁（避免误落 skipped=locked）。
    """
    with patch("docker.scheduler._backfill_validity_names") as job:
        result = trigger_mod.trigger_name_backfill_now()
        assert result == {"started": True, "reason": ""}
        _wait_idle()

    job.assert_called_once_with(trigger="manual", lock_held=True)


def test_second_trigger_while_running_returns_started_false() -> None:
    entered = threading.Event()
    release = threading.Event()

    def _blocking_run() -> None:
        entered.set()
        release.wait(5)

    with patch.object(trigger_mod, "_run_once", _blocking_run):
        first = trigger_mod.trigger_name_backfill_now()
        assert first == {"started": True, "reason": ""}
        assert entered.wait(5), "后台线程未进入执行体"
        second = trigger_mod.trigger_name_backfill_now()
        assert second == {"started": False, "reason": "already_running"}
        assert trigger_mod.is_running() is True
        release.set()
        _wait_idle()


def test_background_exception_swallowed_and_lock_released() -> None:
    """后台线程异常不得冒泡；锁必须释放，否则后续手动触发永久 skipped。"""
    with patch("docker.scheduler._backfill_validity_names", side_effect=RuntimeError("boom")):
        assert trigger_mod.trigger_name_backfill_now()["started"] is True
        _wait_idle()

    assert trigger_mod.is_running() is False
    with patch("docker.scheduler._backfill_validity_names"):
        assert trigger_mod.trigger_name_backfill_now()["started"] is True
        _wait_idle()
