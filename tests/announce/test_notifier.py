"""AnnounceNotifier tests -- notification dispatch and cache invalidation."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from pilotstd.announce.notifier import AnnounceNotifier


@pytest.fixture
def notifier():
    mgr = MagicMock()
    db = MagicMock()
    return AnnounceNotifier(notification_mgr=mgr, mgr_db=db)


class TestAfterFetch:
    def test_sends_notification_when_matched_positive(self, notifier):
        result = {"matched": 5, "updated": 2, "total_announcements": 10,
                  "total_standards": 20, "adapters": []}
        notifier.after_fetch(result, source="手动")

        # C-1（批次2）：检查汇总 + 拉取完成各发一条（announcement_fetch_complete 无条件发送）
        calls = notifier.notification_mgr.send_event.call_args_list
        assert len(calls) == 2
        assert calls[0][0][0] == "announcement_check_complete"
        assert calls[0][0][1]["matched"] == 5
        assert calls[0][0][1]["source"] == "手动"
        assert calls[1][0][0] == "announcement_fetch_complete"

    def test_invalidates_cache_when_updated_positive(self, notifier):
        result = {"matched": 0, "updated": 3, "total_announcements": 5,
                  "total_standards": 10, "adapters": []}
        with patch("pilotstd.core.cache_manager.CacheManager") as mock_cm:
            notifier.after_fetch(result)

        mock_cm.assert_called_once_with(notifier.mgr_db)
        mock_cm.return_value.invalidate_by_source.assert_called_once()

    def test_skips_cache_invalidation_when_updated_zero(self, notifier):
        result = {"matched": 1, "updated": 0, "total_announcements": 0,
                  "total_standards": 0, "adapters": []}
        with patch("pilotstd.core.cache_manager.CacheManager") as mock_cm:
            notifier.after_fetch(result)

        mock_cm.assert_not_called()

    def test_no_notification_mgr_is_safe(self, notifier):
        notifier.notification_mgr = None
        result = {"matched": 1, "updated": 1, "total_announcements": 0,
                  "total_standards": 0, "adapters": []}

        notifier.after_fetch(result)  # should not raise

    def test_no_mgr_db_is_safe(self, notifier):
        notifier.mgr_db = None
        result = {"matched": 0, "updated": 1, "total_announcements": 0,
                  "total_standards": 0, "adapters": []}

        notifier.after_fetch(result)  # should not raise


class TestDeadEventsRestored:
    """阶段三：恢复 announcement_fetch_failed / announce_fetch_summary 触发逻辑。"""

    def _events(self, notifier):
        return [c.args[0] for c in notifier.notification_mgr.send_event.call_args_list]

    def test_failed_event_when_all_sites_fail(self, notifier):
        result = {
            "matched": 0, "updated": 0, "total_announcements": 0, "total_standards": 0,
            "adapters": [{"status": "error", "error_msg": "timeout", "count": 0}],
        }
        notifier.after_fetch(result, source="定时")

        events = self._events(notifier)
        assert "announcement_check_complete" in events
        assert "announcement_fetch_failed" in events
        payload = next(
            c.args[1] for c in notifier.notification_mgr.send_event.call_args_list
            if c.args[0] == "announcement_fetch_failed"
        )
        assert payload["error"] == "timeout"
        assert payload["source"] == "定时"

    def test_no_failed_event_when_partial_success(self, notifier):
        result = {
            "matched": 2, "updated": 0, "total_announcements": 2, "total_standards": 2,
            "adapters": [{"status": "success"}, {"status": "error", "error_msg": "boom"}],
        }
        notifier.after_fetch(result)

        assert "announcement_fetch_failed" not in self._events(notifier)

    def test_summary_event_when_adapters_present(self, notifier):
        result = {
            "matched": 3, "updated": 1, "total_announcements": 4, "total_standards": 5,
            "adapters": [
                {"name": "GB", "type": "national", "count": 4, "status": "success", "error_msg": ""},
            ],
        }
        notifier.after_fetch(result, source="手动")

        events = self._events(notifier)
        assert "announce_fetch_summary" in events
        payload = next(
            c.args[1] for c in notifier.notification_mgr.send_event.call_args_list
            if c.args[0] == "announce_fetch_summary"
        )
        assert payload["total_count"] == 4
        assert payload["has_error"] is False

    def test_no_summary_when_adapters_empty(self, notifier):
        result = {"matched": 0, "updated": 0, "total_announcements": 0,
                  "total_standards": 0, "adapters": []}
        notifier.after_fetch(result)

        assert "announce_fetch_summary" not in self._events(notifier)

    def test_failure_count_in_check_complete(self, notifier):
        result = {
            "matched": 0, "updated": 0, "total_announcements": 0, "total_standards": 0,
            "adapters": [
                {"status": "error", "error_msg": "a"}, {"status": "error", "error_msg": "b"},
            ],
        }
        notifier.after_fetch(result)
        payload = next(
            c.args[1] for c in notifier.notification_mgr.send_event.call_args_list
            if c.args[0] == "announcement_check_complete"
        )
        assert payload["failures"] == 2


class TestAnnouncementTitleWindow:
    """修复回归：明细只列本次抓取窗口内新增的公告。

    历史缺陷：查询是全表最近 fetched 的 10 条，与本次是否新增无关，
    导致"新增公告：0"却仍列出历史公告，且每次运行原样复现。
    """

    def _payload(self, notifier):
        return next(
            c.args[1] for c in notifier.notification_mgr.send_event.call_args_list
            if c.args[0] == "announcement_fetch_complete"
        )

    def test_no_titles_when_no_new_announcements(self, notifier):
        """无新增且无失败 ⇒ 不发 announcement_fetch_complete（消除同义双发/空结果噪声）。"""
        result = {"matched": 0, "updated": 0, "total_announcements": 0,
                  "total_standards": 0, "adapters": []}
        notifier.after_fetch(result, source="定时", since="2026-09-13T01:00:00")

        events = [c.args[0] for c in notifier.notification_mgr.send_event.call_args_list]
        assert "announcement_fetch_complete" not in events
        notifier.mgr_db.fetchall.assert_not_called()

    def test_titles_scoped_by_run_window(self, notifier):
        notifier.mgr_db.fetchall.return_value = [
            {"announce_no": "2026年第31号", "announcement_title": "关于批准发布…的公告"}
        ]
        result = {"matched": 0, "updated": 0, "total_announcements": 1,
                  "total_standards": 1, "adapters": []}
        notifier.after_fetch(result, source="定时", since="2026-09-13T01:00:00")

        assert self._payload(notifier)["announcements"][0]["title"] == "关于批准发布…的公告"
        # 只挑明细查询那一次调用（updated>0 时缓存失效也会走 fetchall）
        title_calls = [
            c for c in notifier.mgr_db.fetchall.call_args_list if "fetched_at >= ?" in c.args[0]
        ]
        assert len(title_calls) == 1, "必须按本次抓取窗口过滤"
        assert title_calls[0].args[1][0] == "2026-09-13T01:00:00"

    def test_no_since_means_no_titles(self, notifier):
        """窗口未知时宁缺勿错：不展示任何明细。"""
        result = {"matched": 0, "updated": 0, "total_announcements": 1,
                  "total_standards": 1, "adapters": []}
        notifier.after_fetch(result)

        assert self._payload(notifier)["announcements"] == []
        notifier.mgr_db.fetchall.assert_not_called()


class TestFetchCompleteDivision:
    """2026-11-29 通知颗粒度 P0-2：summary 带计数、complete 只带新增/异常（避免同义双发）。"""

    def _calls(self, notifier):
        return notifier.notification_mgr.send_event.call_args_list

    def _events(self, notifier):
        return [c.args[0] for c in self._calls(notifier)]

    def test_no_complete_when_no_new_and_no_error(self, notifier):
        """逐站有成功但 0 新增、0 失败 ⇒ 只发 check + summary，不发 complete。"""
        result = {
            "matched": 0, "updated": 0, "total_announcements": 0,
            "gb_count": 0, "hb_count": 0, "db_count": 0,
            "adapters": [
                {"name": "samr_gb", "type": "national", "count": 0, "status": "success", "error_msg": ""},
            ],
        }
        notifier.after_fetch(result, source="定时", since="2026-11-29T01:00:00")

        events = self._events(notifier)
        assert "announce_fetch_summary" in events
        assert "announcement_fetch_complete" not in events

    def test_complete_carries_new_count_and_titles_only(self, notifier):
        """有新增 ⇒ complete 只带"新增"计数与标题；逐站抓取计数由 summary 承载。"""
        notifier.mgr_db.fetchall.return_value = [
            {"announce_no": "2026年第31号", "announcement_title": "关于批准…的公告"}
        ]
        result = {
            "matched": 5, "updated": 2, "total_announcements": 7,
            "gb_count": 2, "hb_count": 0, "db_count": 0,
            "adapters": [
                {"name": "samr_gb", "type": "national", "count": 7, "status": "success", "error_msg": ""},
            ],
        }
        notifier.after_fetch(result, source="定时", since="2026-11-29T01:00:00")

        complete = next(c for c in self._calls(notifier) if c.args[0] == "announcement_fetch_complete")
        summary = next(c for c in self._calls(notifier) if c.args[0] == "announce_fetch_summary")
        # complete 的 count 是**新增**（DB 窗口分类计数 2），不是抓取总数 7
        assert complete.args[1]["count"] == 2
        assert complete.args[1]["announcements"][0]["title"] == "关于批准…的公告"
        # summary 才带逐站抓取计数
        assert summary.args[1]["total_count"] == 7

    def test_complete_carries_failed_sites_when_partial_error(self, notifier):
        """部分站点失败且无新增 ⇒ 仍发 complete（异常要可见），正文带失败站点名。"""
        result = {
            "matched": 0, "updated": 0, "total_announcements": 0,
            "adapters": [
                {"name": "samr_gb", "type": "national", "count": 0, "status": "success", "error_msg": ""},
                {"name": "samr_hb", "type": "industry", "count": 0, "status": "error", "error_msg": "timeout"},
            ],
        }
        notifier.after_fetch(result, source="定时")

        complete = next(c for c in self._calls(notifier) if c.args[0] == "announcement_fetch_complete")
        assert complete.args[1]["failed_sites"] == ["samr_hb"]
        assert complete.args[1]["count"] == 0


class TestManualFetchNotifier:
    """手动抓取路径（docker/api/announce.py 调用）与定时路径同一分工。"""

    def test_check_only_when_no_new(self):
        from pilotstd.announce.notifier import notify_manual_fetch

        mgr = MagicMock()
        db = MagicMock()
        stats = {
            "source": "手动", "total_announcements": 0, "gb_count": 0, "hb_count": 0,
            "db_count": 0, "failures": 0,
        }
        notify_manual_fetch(mgr, db, "2026-11-29T01:00:00", stats)

        events = [c.args[0] for c in mgr.send_event.call_args_list]
        assert events == ["announcement_check_complete"]
        db.fetchall.assert_not_called()

    def test_complete_when_new_announcements(self):
        from pilotstd.announce.notifier import notify_manual_fetch

        mgr = MagicMock()
        db = MagicMock()
        db.fetchall.return_value = [
            {"announce_no": "2026年第31号", "announcement_title": "关于批准…的公告"}
        ]
        stats = {
            "source": "手动", "total_announcements": 3, "gb_count": 3, "hb_count": 0,
            "db_count": 0, "failures": 0,
        }
        notify_manual_fetch(mgr, db, "2026-11-29T01:00:00", stats)

        events = [c.args[0] for c in mgr.send_event.call_args_list]
        assert events == ["announcement_check_complete", "announcement_fetch_complete"]
        payload = mgr.send_event.call_args_list[1].args[1]
        assert payload["count"] == 3
        assert payload["announcements"][0]["title"] == "关于批准…的公告"
