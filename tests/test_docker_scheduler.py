# tests/test_docker_scheduler.py
"""docker/scheduler.py 定时任务模块测试"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from docker.scheduler import (
    _backfill_validity_names,
    _job_funcs,
    register_job_func,
    scheduler,
    start_scheduler,
    stop_scheduler,
    update_job,
)
from pilotstd.core.task_status import get_task_status


class TestSchedulerModule(unittest.TestCase):
    def setUp(self):
        _job_funcs.clear()
        # 暂停调度器并移除所有任务（避免 shutdown 导致无法重启）
        if scheduler.running:
            scheduler.pause()
        for job in scheduler.get_jobs():
            scheduler.remove_job(job.id)

    def tearDown(self):
        # 暂停 + 清空，不调用 shutdown（shutdown 后无法重启）
        if scheduler.running:
            scheduler.pause()
        for job in scheduler.get_jobs():
            scheduler.remove_job(job.id)
        _job_funcs.clear()

    def test_register_job_func_stores_callable(self):
        func = MagicMock()
        register_job_func("test_job", func)
        self.assertIn("test_job", _job_funcs)
        stored = _job_funcs["test_job"]
        self.assertTrue(callable(stored), "注册后的函数应可调用")
        # 验证包装后的函数执行原逻辑（不抛异常即通过）
        func.return_value = 42
        result = stored()
        func.assert_called_once()
        self.assertEqual(result, 42)

    def test_register_job_func_overwrites_existing(self):
        func1 = MagicMock()
        func2 = MagicMock()
        register_job_func("test_job", func1)
        register_job_func("test_job", func2)
        # Phase1 装饰器包装后不再直接持有原始引用，验证可调用 + 最新函数被执行
        stored = _job_funcs["test_job"]
        self.assertTrue(callable(stored))
        func1.return_value = "old"
        func2.return_value = "new"
        result = stored()
        self.assertFalse(func1.called, "func1 不应被调用")
        self.assertTrue(func2.called, "func2 应被调用")
        self.assertEqual(result, "new")

    def test_job_func_not_called_on_register(self):
        """注册只存储，不立即执行"""
        func = MagicMock()
        register_job_func("test_job", func)
        func.assert_not_called()

    @patch("docker.scheduler.ConfigManager")
    def test_start_scheduler_adds_enabled_jobs(self, mock_cfg):
        mock_cfg.return_value.get.side_effect = lambda key, default: {
            "tasks.auto_scan_enabled": True,
            "tasks.auto_scan_cron": "0 3 * * *",
            "tasks.auto_announce_enabled": False,
            "tasks.auto_announce_cron": "0 1 * * *",
        }.get(key, default)

        func = MagicMock()
        register_job_func("auto_scan", func)
        start_scheduler()

        # 只有 auto_scan 注册了，因为 enabled=True
        self.assertTrue(any(j.id == "auto_scan" for j in scheduler.get_jobs()))

    @patch("docker.scheduler.ConfigManager")
    @patch.object(scheduler, "start")  # 避免前一个测试已启动导致 SchedulerAlreadyRunningError
    def test_start_scheduler_no_enabled_jobs_does_nothing(self, mock_start, mock_cfg):
        mock_cfg.return_value.get.return_value = False
        start_scheduler()
        self.assertEqual(len(scheduler.get_jobs()), 0)

    @patch("docker.scheduler._add_cron_job")
    @patch("docker.scheduler._acquire_scheduler_lock", return_value=True)
    @patch.object(scheduler, "start")
    @patch("docker.scheduler.ConfigManager")
    def test_auto_announce_fallback_cron_is_0100(self, mock_cfg, mock_start, _mock_lock, mock_add):
        """auto_announce 未显式配置 cron 时，fallback 应为 0 1 * * *（避免与整点健康检查撞车）。"""
        mock_cfg.return_value.get.side_effect = lambda key, default: {
            "tasks.auto_announce_enabled": True,
        }.get(key, default)

        register_job_func("auto_announce", MagicMock())
        start_scheduler()

        announce_calls = [c for c in mock_add.call_args_list if c[0][0] == "auto_announce"]
        self.assertEqual(len(announce_calls), 1)
        self.assertEqual(announce_calls[0][0][1], "0 1 * * *")

    def test_update_job_adds_when_not_exists(self):
        func = MagicMock()
        register_job_func("auto_scan", func)
        update_job("auto_scan", "0 3 * * *", True)
        self.assertTrue(any(j.id == "auto_scan" for j in scheduler.get_jobs()))

    def test_update_job_removes_when_disabled(self):
        func = MagicMock()
        register_job_func("auto_scan", func)
        update_job("auto_scan", "0 3 * * *", True)  # add first
        update_job("auto_scan", "0 3 * * *", False)  # then disable
        self.assertFalse(any(j.id == "auto_scan" for j in scheduler.get_jobs()))

    def test_update_job_does_nothing_for_unknown_job(self):
        update_job("nonexistent", "0 3 * * *", True)
        self.assertFalse(any(j.id == "nonexistent" for j in scheduler.get_jobs()))

    @patch.object(scheduler, "shutdown")
    def test_stop_scheduler_shuts_down(self, mock_shutdown):
        """stop_scheduler 应调用 scheduler.shutdown()，此处用 mock 避免真销毁"""
        stop_scheduler()
        mock_shutdown.assert_called_once()

    def test_date_reminder_wrapper_raises_on_failure(self):
        """_date_reminder_wrapper 应在 date_reminder 失败时冒泡异常，避免假 success。"""
        from docker.scheduler import _date_reminder_wrapper

        with patch("docker.scheduler.run_date_reminder", side_effect=Exception("SQL error")):
            with self.assertRaises(Exception):
                _date_reminder_wrapper(notification_mgr=MagicMock())


class TestNameBackfillJob(unittest.TestCase):
    """v0.257.0 静默名称回填：调度注册 / 配置关闭跳过 / 任务历史留痕。"""

    def setUp(self):
        _job_funcs.clear()
        if scheduler.running:
            scheduler.pause()
        for job in scheduler.get_jobs():
            scheduler.remove_job(job.id)

    def tearDown(self):
        if scheduler.running:
            scheduler.pause()
        for job in scheduler.get_jobs():
            scheduler.remove_job(job.id)
        _job_funcs.clear()

    def _cfg_stub(self, values):
        cfg = MagicMock()
        cfg.get.side_effect = lambda key, default=None: values.get(key, default)
        return cfg

    @patch("docker.scheduler._acquire_scheduler_lock", return_value=True)
    @patch.object(scheduler, "start")
    @patch("docker.scheduler.ConfigManager")
    def test_registers_interval_job_when_enabled(self, mock_cfg, _mock_start, _mock_lock):
        mock_cfg.return_value = self._cfg_stub(
            {
                "validity.name_backfill_enabled": True,
                "validity.name_backfill_interval_hours": 6,
            }
        )
        start_scheduler()
        job = scheduler.get_job("validity_name_backfill")
        self.assertIsNotNone(job, "开启时调度器必须注册名称回填任务")
        self.assertEqual(int(job.trigger.interval.total_seconds()), 6 * 3600)
        # 启动错峰：首轮至少延后约 5 分钟，避免与有效性/备份任务同时打网络
        self.assertGreater(job.trigger.start_date.timestamp(), time.time() + 240)

    @patch("docker.scheduler._acquire_scheduler_lock", return_value=True)
    @patch.object(scheduler, "start")
    @patch("docker.scheduler.ConfigManager")
    def test_skips_job_when_disabled(self, mock_cfg, _mock_start, _mock_lock):
        mock_cfg.return_value = self._cfg_stub({"validity.name_backfill_enabled": False})
        start_scheduler()
        self.assertIsNone(scheduler.get_job("validity_name_backfill"))

    @patch("pilotstd.core.task_history.write_execution_record")
    @patch("docker.scheduler._get_db")
    @patch("pilotstd.core.validity_name_backfill.run_scheduled_backfill")
    def test_job_records_counts_as_partial(self, mock_run, mock_db, mock_write):
        mock_run.return_value = {
            "checked": 5,
            "found": 3,
            "missing": 1,
            "failed": 1,
            "skipped": "",
        }
        with patch("docker.manager.get_manager", return_value=SimpleNamespace(query_engine=object())):
            _backfill_validity_names()
        status = get_task_status("validity_name_backfill")
        self.assertEqual(status["last_run_status"], "partial")
        # v0.261.0 口径：succeeded=found、failed=failed、skipped=missing（严格守恒）
        self.assertEqual(
            status["last_counts"],
            {"processed": 5, "succeeded": 3, "failed": 1, "skipped": 1},
        )
        self.assertIn("补名 3", status["last_summary"])
        self.assertEqual(mock_write.call_args.kwargs["trigger"], "cron")

    @patch("pilotstd.core.task_history.write_execution_record")
    @patch("docker.scheduler._get_db")
    @patch("pilotstd.core.validity_name_backfill.run_scheduled_backfill")
    def test_job_marks_skipped_when_config_disabled(self, mock_run, mock_db, mock_write):
        mock_run.return_value = {
            "skipped": "disabled",
            "checked": 0,
            "found": 0,
            "missing": 0,
            "failed": 0,
        }
        with patch("docker.manager.get_manager", return_value=SimpleNamespace(query_engine=object())):
            _backfill_validity_names()
        status = get_task_status("validity_name_backfill")
        self.assertEqual(status["last_run_status"], "skipped")

    @patch("pilotstd.core.task_history.write_execution_record")
    @patch("docker.scheduler._get_db")
    def test_job_swallows_unexpected_exception(self, mock_db, mock_write):
        """静默边界：异常不得冒泡到调度器错误监听器（那会发用户通知）。"""
        with patch(
            "pilotstd.core.validity_name_backfill.run_scheduled_backfill",
            side_effect=RuntimeError("boom"),
        ):
            with patch(
                "docker.manager.get_manager", return_value=SimpleNamespace(query_engine=object())
            ):
                _backfill_validity_names()
        status = get_task_status("validity_name_backfill")
        self.assertEqual(status["last_run_status"], "error")


class TestSchedulerErrorListener(unittest.TestCase):
    """B 修复回归：错误监听器必须挂在 EVENT_JOB_ERROR 上。

    历史缺陷：mask 写成字面量 2**0（=1=EVENT_SCHEDULER_STARTED），
    导致每次调度器启动误发一条"定时任务执行失败/任务：unknown"，
    而真实的 job 级异常从不通知。
    """

    def test_listener_mask_is_job_error_not_scheduler_started(self):
        """掩码须含 EVENT_JOB_ERROR 且不含 EVENT_SCHEDULER_STARTED。"""
        from apscheduler.events import EVENT_JOB_ERROR, EVENT_SCHEDULER_STARTED

        from docker.scheduler_events import _scheduler_error_listener

        masks = [m for cb, m in scheduler._listeners if cb is _scheduler_error_listener]
        self.assertEqual(len(masks), 1, "错误监听器应且仅应注册一次")
        self.assertTrue(masks[0] & EVENT_JOB_ERROR, "必须监听 EVENT_JOB_ERROR")
        self.assertFalse(masks[0] & EVENT_SCHEDULER_STARTED, "不得监听 EVENT_SCHEDULER_STARTED")

    def test_job_error_event_notifies_with_job_id(self):
        """真实任务异常事件 → 携带 job_id 发送 task_execution_failed。"""
        from datetime import datetime as _dt

        from apscheduler.events import EVENT_JOB_ERROR, JobExecutionEvent

        from docker.scheduler_events import _scheduler_error_listener

        mgr = MagicMock()
        event = JobExecutionEvent(
            EVENT_JOB_ERROR, "auto_announce", "default", _dt.now(), exception=RuntimeError("boom")
        )
        with patch("docker.manager.get_manager", return_value=mgr):
            _scheduler_error_listener(event)

        event_type, payload = mgr.notification_mgr.send_event.call_args[0]
        self.assertEqual(event_type, "task_execution_failed")
        self.assertEqual(payload["task_name"], "auto_announce")
        self.assertIn("boom", payload["error"])

    def test_missing_job_id_falls_back_to_unknown(self):
        """事件缺 job_id 时兜底 unknown，且不得抛异常。"""
        from docker.scheduler_events import _scheduler_error_listener

        mgr = MagicMock()
        with patch("docker.manager.get_manager", return_value=mgr):
            _scheduler_error_listener(None)

        event_type, payload = mgr.notification_mgr.send_event.call_args[0]
        self.assertEqual(event_type, "task_execution_failed")
        self.assertEqual(payload["task_name"], "unknown")
