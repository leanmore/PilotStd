"""notification/manager.py 补测 v3。"""
from datetime import datetime
from unittest.mock import MagicMock, patch

import pytest

from tests.fixtures.engine_mock_tree import ConfigStub


@pytest.fixture
def mgr():
    from pilotstd.core.notification.manager import NotificationManager
    cfg = ConfigStub({"notification.enabled": False, "notification.aggregate_enabled": False})
    db = MagicMock()
    db.fetchone.return_value = None
    db.fetchall.return_value = []
    return NotificationManager(cfg, db, 1)


class TestInit:
    def test_constructor_disabled(self, mgr):
        assert mgr._enabled is False
        assert mgr._user_id == 1
        assert mgr._channels == {}
        assert mgr.aggregator is None

    def test_enabled_property(self, mgr):
        assert mgr.enabled is False


class TestUserEnabledFromDb:
    """阶段一：notification.enabled 数据库优先（user_preferences 覆盖 config.json）。"""

    def _make(self, db_fetchone, cfg_enabled=False):
        from pilotstd.core.notification.manager import NotificationManager

        cfg = ConfigStub({"notification.enabled": cfg_enabled, "notification.aggregate_enabled": False})
        db = MagicMock()
        db.fetchone.return_value = db_fetchone
        return NotificationManager(cfg, db, 1)

    def test_db_missing_falls_back_to_config(self):
        mgr = self._make(None, cfg_enabled=False)
        assert mgr._enabled is False

    # A-28 决策 C 语义变更：旧“偏好覆盖系统” → 新“系统 AND 用户”。
    # 系统关时，偏好 true 也不能打开（对应 A-28 in docs/plans/2026-10-30-a28-phase2-plan.md）。
    def test_system_disabled_wins_over_db_true(self):
        mgr = self._make({"preference_value": "true"}, cfg_enabled=False)
        assert mgr._enabled is False

    def test_db_disabled_overrides_config_enabled(self):
        mgr = self._make({"preference_value": False}, cfg_enabled=True)
        assert mgr._enabled is False

    def test_db_json_string_value(self):
        mgr = self._make({"preference_value": "true"}, cfg_enabled=False)
        assert mgr._enabled is False

    def test_db_non_parseable_string(self):
        # 非 JSON 字符串按布尔语义解析；系统关时仍以系统为准
        mgr = self._make({"preference_value": "true"}, cfg_enabled=False)
        assert mgr._enabled is False
        mgr2 = self._make({"preference_value": "0"}, cfg_enabled=True)
        assert mgr2._enabled is False

    def test_db_mock_value_ignored(self):
        # MagicMock 类型的 value（测试桩场景）视为无记录，回退 config
        mgr = self._make(MagicMock(), cfg_enabled=False)
        assert mgr._enabled is False


class TestQuietHours:
    def test_disabled(self, mgr):
        assert mgr._is_quiet_hours() is False

    def test_cross_midnight(self, mgr):
        mgr._cfg.set("notification.quiet_hours_enabled", True)
        dt = datetime(2026, 1, 15, 23, 30, 0)
        with patch("pilotstd.core.notification._suppression_queue.datetime") as mdt:
            mdt.now.return_value = dt
            mdt.strptime = datetime.strptime
            assert mgr._is_quiet_hours() is True

    def test_daytime(self, mgr):
        mgr._cfg.set("notification.quiet_hours_enabled", True)
        dt = datetime(2026, 1, 15, 12, 0, 0)
        with patch("pilotstd.core.notification._suppression_queue.datetime") as mdt:
            mdt.now.return_value = dt
            mdt.strptime = datetime.strptime
            assert mgr._is_quiet_hours() is False


class TestLogMethods:
    def test_unread(self, mgr):
        mgr._db.fetchone.return_value = {"cnt": 5}
        assert mgr.ops.get_unread_count() == 5

    def test_mark_all(self, mgr):
        assert mgr.ops.mark_logs_read(None) == 0

    def test_mark_ids(self, mgr):
        mgr._db.execute.return_value.rowcount = 3
        assert mgr.ops.mark_logs_read([1, 2, 3]) == 3

    def test_cleanup(self, mgr):
        mgr._db.fetchone.return_value = {
            "c": 10,
            "min_ts": "2020-01-01T00:00:00",
            "max_ts": "2020-01-02T00:00:00",
        }
        mgr._db.execute.return_value.rowcount = 10
        assert mgr.ops.cleanup_logs(30) == 10

    def test_get_logs(self, mgr):
        mgr._db.fetchone.return_value = {"cnt": 2}
        mgr._db.fetchall.return_value = [{"id": 1, "event_type": "t"}]
        r = mgr.ops.get_logs()
        assert r["total"] == 2

    def test_get_logs_date_only_covers_whole_day(self, mgr):
        """A-26：只传 YYYY-MM-DD 时补足时间边界，不能把当天记录排除。"""
        mgr._db.fetchone.return_value = {"cnt": 0}
        mgr._db.fetchall.return_value = []
        mgr.ops.get_logs(start_date="2026-10-28", end_date="2026-10-28")
        _, params = mgr._db.fetchall.call_args.args
        assert "2026-10-28T00:00:00" in params
        assert "2026-10-28T23:59:59" in params


class TestLocalSink:
    """W2：桌面端本地信号出口（按端分流）——与渠道开关解耦。"""

    def test_local_sink_receives_event_when_channels_disabled(self, mgr):
        """`_enabled=False`（桌面默认）时，事件仍要落到本地信号，而不是"两头都不落"。"""
        got: list = []
        mgr._enabled = False
        mgr.set_local_sink(got.append)

        mgr.send_event("worker_error", {"worker": "W", "error": "E"})

        assert len(got) == 1
        assert got[0].event_type == "worker_error"

    def test_without_local_sink_nothing_is_built(self, mgr):
        """未注入出口时行为不变：渠道关闭即早退（不构建消息）。"""
        mgr._enabled = False
        mgr._local_sink = None
        mgr.send_event("worker_error", {"worker": "W", "error": "E"})  # 不抛异常即通过

    def test_local_sink_can_be_cleared(self, mgr):
        """传 None 即关闭分流（回退开关的运行时等价物）。"""
        got: list = []
        mgr.set_local_sink(got.append)
        mgr.set_local_sink(None)
        mgr._enabled = False
        mgr.send_event("worker_error", {"worker": "W", "error": "E"})
        assert got == []


class TestTestSend:
    def test_ok(self, mgr):
        with patch("pilotstd.core.notification.manager.do_test_send") as m:
            m.return_value = {"ok": True}
            assert mgr.test_send("tg", MagicMock())["ok"] is True


class TestSendEvent:
    def test_disabled(self, mgr):
        mgr._enabled = False
        mgr.send_event("test", {"k": "v"})

    def test_disabled_logs_debug(self, mgr, caplog):
        """阶段四：通知功能关闭时记录 DEBUG 日志（不再完全静默）。"""
        mgr._enabled = False
        with caplog.at_level("DEBUG", logger="pilotstd.core.notification._dispatcher"):
            mgr.send_event("test_event", {"k": 1})
        assert any("通知功能未启用" in r.message for r in caplog.records)

    def test_no_channels_logs_info(self, mgr, caplog):
        """阶段四：无订阅渠道时记录 INFO 日志。"""
        mgr._enabled = True
        mgr._policy = MagicMock()
        mgr._policy.get_channels_for_event.return_value = []
        with caplog.at_level("INFO", logger="pilotstd.core.notification._dispatcher"):
            mgr.send_event("test_event", {"k": 1})
        assert any("无订阅渠道" in r.message for r in caplog.records)

    def _enable_with_policy(self, mgr):
        mgr._enabled = True
        mgr._policy = MagicMock()
        mgr._policy.get_channels_for_event.return_value = ["wechat"]
        mgr.aggregator = MagicMock()
        return mgr

    def test_bypass_aggregation_sends_now(self, mgr):
        """阶段三：bypass_aggregation=True 跳过聚合缓冲，实时发送。"""
        mgr = self._enable_with_policy(mgr)
        msg = MagicMock()
        with patch.object(mgr, "_build_message", return_value=msg), patch.object(mgr, "_send_now") as m_send:
            mgr.send_event("test_event", {"k": 1}, bypass_aggregation=True)
            m_send.assert_called_once_with(msg, ["wechat"])
            mgr.aggregator.enqueue.assert_not_called()

    def test_default_goes_through_aggregator(self, mgr):
        """默认路径仍走聚合缓冲。"""
        mgr = self._enable_with_policy(mgr)
        msg = MagicMock()
        with patch.object(mgr, "_build_message", return_value=msg):
            mgr.send_event("test_event", {"k": 1})
            mgr.aggregator.enqueue.assert_called_once()
