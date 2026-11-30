"""通知内容颗粒度 P0/P1（2026-11-29，对应审计 docs/ops/2026-11-29-notification-granularity-audit.md）。

覆盖四组修复，每组都锁"**条数下降 + 信息不丢**"两面：

1. **P0-1 批级汇总**：`archive_complete` / `standard_first_registered` 一批只发 1 条；
   批量链路（`notify=False`）不逐条发；单事件场景仍照发；正文带本批总数/成功/失败/失败号 top3/耗时。
2. **P0-2 公告分工**：`announce_fetch_summary` 带逐站计数、`announcement_fetch_complete` 只带
   新增/异常（详见 `tests/announce/test_notifier.py` 的发送侧用例；本文件锁 builder 侧正文）。
3. **P1 降噪/告警闭环**：投递失败按「渠道 + 错误类型」1 小时窗口聚合并带失败计数；
   渠道恢复后发 1 条恢复通知（一次告警配一条）。
4. **P1 正文信息量**：关键事件正文补 counts / 失败明细 top N，且正文 **≤6 行**。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from pilotstd.manager.facade._organize import OrganizeHandler
from pilotstd.models import ParsedStdInfo

# ════════════════════════════════════════════════════════════════
# 夹具
# ════════════════════════════════════════════════════════════════


def _make_parsed(number: int = 1, year: int = 2020) -> ParsedStdInfo:
    """构造一条归档条目（标准号可预测：GB {number}-{year}）。"""
    return ParsedStdInfo(
        raw_filename=f"GB {number}-{year}.pdf",
        logical_code="GB",
        number=number,
        year=year,
        std_name=f"标准 {number}",
        source_path=f"/src/GB {number}-{year}.pdf",
        found_name="",
    )


def _make_handler(item_count: int) -> tuple[OrganizeHandler, MagicMock]:
    """构造 OrganizeHandler + mock core；organizer 报告 item_count 条全部搬移成功。"""
    core = MagicMock()
    core.db.fetchone.return_value = None
    core.organizer_svc.organize.return_value = {
        "moved": item_count,
        "failed": 0,
        "skipped_exists": 0,
        "word_mirrored": 0,
        "skipped_source": 0,
        "dedup_skipped": 0,
        "details": [f"GB {i}-2020.pdf -> /lib/GB/GB {i}-2020.pdf" for i in range(1, item_count + 1)],
        "failed_items": [],
    }
    core.validity_checker.register_new_standard.return_value = True
    core.notification_mgr = MagicMock()
    core.pending_list = []
    core.pending_svc = None
    return OrganizeHandler(core), core


def _events(core: MagicMock) -> list[str]:
    return [c.args[0] for c in core.notification_mgr.send_event.call_args_list]


def _payload(core: MagicMock, event: str) -> dict:
    return next(
        c.args[1] for c in core.notification_mgr.send_event.call_args_list if c.args[0] == event
    )


# ════════════════════════════════════════════════════════════════
# 1. P0-1 批级汇总：一次归档 = 一条完成 + 一条首次登记
# ════════════════════════════════════════════════════════════════


class TestBatchArchiveAggregation:
    def test_batch_archive_sends_one_complete_and_one_first_registered(self):
        """3 条标准一次归档 ⇒ 各 1 条事件（审计前：3+3=6 条）。"""
        handler, core = _make_handler(3)
        items = [_make_parsed(i) for i in (1, 2, 3)]

        handler.archive_standards(items)

        events = _events(core)
        assert events.count("archive_complete") == 1, f"应只发 1 条归档完成，实际 {events}"
        assert events.count("standard_first_registered") == 1, f"首次登记应批级汇总，实际 {events}"

    def test_archive_complete_payload_has_batch_counts_and_elapsed(self):
        """完成通知载荷带本批口径：total / success / failed / failed_items / elapsed_ms。"""
        handler, core = _make_handler(3)
        handler.archive_standards([_make_parsed(i) for i in (1, 2, 3)])

        payload = _payload(core, "archive_complete")
        assert payload["total"] == 3
        assert payload["success"] == 3
        assert payload["failed"] == 0
        assert payload["failed_items"] == []
        assert isinstance(payload["elapsed_ms"], int)

    def test_first_registered_payload_lists_all_standards(self):
        """首次登记批级载荷带 standards 列表（构建器据此渲染明细）。"""
        handler, core = _make_handler(3)
        handler.archive_standards([_make_parsed(i) for i in (1, 2, 3)])

        payload = _payload(core, "standard_first_registered")
        assert [s["number"] for s in payload["standards"]] == ["GB 1-2020", "GB 2-2020", "GB 3-2020"]
        assert payload["count"] == 3
        # 不得再按标准逐条发
        assert _events(core).count("standard_first_registered") == 1

    def test_only_newly_registered_standards_enter_batch_payload(self):
        """已存在（返回 False）的标准不进首次登记载荷（否则汇总会谎报"新登记"）。"""
        handler, core = _make_handler(3)
        core.validity_checker.register_new_standard.side_effect = [True, False, True]

        handler.archive_standards([_make_parsed(i) for i in (1, 2, 3)])

        payload = _payload(core, "standard_first_registered")
        assert [s["number"] for s in payload["standards"]] == ["GB 1-2020", "GB 3-2020"]

    def test_batch_chain_notify_false_suppresses_per_item_notifications(self):
        """批量下载链（notify=False）：完成/首次登记都不逐条发，由运行汇总承载。"""
        handler, core = _make_handler(3)
        handler.archive_standards([_make_parsed(i) for i in (1, 2, 3)], notify=False)

        events = _events(core)
        assert "archive_complete" not in events
        assert "standard_first_registered" not in events

    def test_single_archive_still_notifies(self):
        """真正的单事件场景仍要发（不得为降噪牺牲单条告警）。"""
        handler, core = _make_handler(1)
        handler.archive_standards([_make_parsed(1)])

        events = _events(core)
        assert events.count("archive_complete") == 1
        assert events.count("standard_first_registered") == 1


class TestFavoriteDownloadNotifyPropagation:
    """收藏下载单条归档：`notify` 必须透传到 `archive_standards`（否则批量链路仍逐条发）。"""

    def test_archive_inbox_file_passes_notify_flag(self):
        from pilotstd.tasks.favorite_download import _archive_inbox_file

        mgr = MagicMock()
        mgr.parse_standard_number.return_value = _make_parsed(1)
        _archive_inbox_file(mgr, Path("/inbox/x.pdf"), "GB 1-2020", notify=False)

        assert mgr.archive_standards.call_args.kwargs["notify"] is False

    def test_archive_inbox_file_defaults_to_notify(self):
        from pilotstd.tasks.favorite_download import _archive_inbox_file

        mgr = MagicMock()
        mgr.parse_standard_number.return_value = _make_parsed(1)
        _archive_inbox_file(mgr, Path("/inbox/x.pdf"), "GB 1-2020")

        assert mgr.archive_standards.call_args.kwargs["notify"] is True


# ════════════════════════════════════════════════════════════════
# 2. P0-2 公告 complete：只带新增/异常；summary 带逐站计数
# ════════════════════════════════════════════════════════════════


class TestAnnounceCompleteContent:
    def _text(self, msg) -> str:
        return "\n".join(getattr(b, "text", "") for b in msg.blocks)

    def test_summary_line_only_when_new_announcements(self):
        from pilotstd.core.notification._builders_batch import (
            _build_announcement_fetch_complete_message,
        )

        msg = _build_announcement_fetch_complete_message(
            {"count": 0, "failed_sites": ["samr_hb"], "failed_count": 1, "source": "定时"}
        )
        text = self._text(msg)
        assert "抓取异常站点" in text and "samr_hb" in text
        # 0 新增时不再输出"新增公告：0"这种同义噪声行
        assert "新增公告：0" not in text

    def test_new_announcement_titles_rendered(self):
        from pilotstd.core.notification._builders_batch import (
            _build_announcement_fetch_complete_message,
        )

        msg = _build_announcement_fetch_complete_message(
            {
                "count": 2,
                "gb_count": 2,
                "source": "定时",
                "announcements": [{"title": "关于批准…的公告"}],
            }
        )
        text = self._text(msg)
        assert "新增公告" in text
        assert "关于批准…的公告" in text


# ════════════════════════════════════════════════════════════════
# 3. P1 投递失败告警：渠道 + 错误类型聚合 + 恢复通知
# ════════════════════════════════════════════════════════════════


def _health(**kwargs):
    from pilotstd.core.notification.delivery_health import NotificationDeliveryHealth

    defaults = dict(
        consecutive_threshold=3,
        min_samples=10,
        window_seconds=3600.0,
        alert_cooldown_seconds=3600.0,
        recovery_success_threshold=2,
    )
    defaults.update(kwargs)
    return NotificationDeliveryHealth(**defaults)


class TestDeliveryHealthAggregation:
    def test_error_type_classification(self):
        from pilotstd.core.notification.delivery_health import classify_error

        assert classify_error("HTTP 429 Too Many Requests") == "rate_limit"
        assert classify_error("invalid token") == "auth"
        assert classify_error("Max retries exceeded HTTPSConnectionPool") == "network"
        assert classify_error("") == "other"
        assert classify_error("unexpected boom") == "other"

    def test_same_channel_and_error_type_alerts_once_per_cooldown(self):
        """连败触发一次告警；同错误类型 1 小时窗口内不再复报（链式告警 3 → 1）。"""
        now = [0.0]
        health = _health()
        health.set_clock(lambda: now[0])
        for _ in range(3):
            health.record("telegram", False, "network")

        first = health.evaluate("telegram")
        assert first is not None and first[0] == "consecutive"
        assert health.last_error_type("telegram") == "network"

        # 继续失败（同错误类型）→ 冷却期内不产生新告警
        health.record("telegram", False, "network")
        assert health.evaluate("telegram") is None
        # 1 小时窗口过后才允许同键再次告警
        now[0] = 3601.0
        health.record("telegram", False, "network")
        assert health.evaluate("telegram") is not None

    def test_alert_episode_counts_tracked_for_recovery(self):
        """告警期累计失败数被记下，用于恢复通知的"丢了多少"。"""
        now = [10.0]
        health = _health()
        health.set_clock(lambda: now[0])
        for _ in range(3):
            health.record("telegram", False, "network")
        assert health.evaluate("telegram") is not None

        now[0] = 30.0
        health.record("telegram", True)
        assert health.take_recovery("telegram") is None  # 1 次成功还不够
        health.record("telegram", True)
        recovery = health.take_recovery("telegram")
        assert recovery is not None
        assert recovery[0] == 3  # 告警期失败 3 次
        assert recovery[1] == 20.0
        # 一次告警只配一条恢复通知
        assert health.take_recovery("telegram") is None


class TestDeliveryAlertDispatch:
    """`_dispatcher.record_delivery`：告警带错误类型；恢复时发 recovered 事件。"""

    def _host(self):
        from pilotstd.core.notification import _dispatcher

        host = SimpleNamespace(
            _channels={"wechat": MagicMock(), "telegram": MagicMock()},
            send_event=MagicMock(),
            delivery_health=_health(),
            _sending_delivery_alert=False,
        )
        host._send_delivery_alert = lambda *a: _dispatcher.send_delivery_alert(host, *a)
        host._send_delivery_recovered = lambda *a: _dispatcher.send_delivery_recovered(host, *a)
        return host

    def test_alert_payload_carries_error_type(self):
        from pilotstd.core.notification._dispatcher import record_delivery

        host = self._host()
        for _ in range(3):
            record_delivery(host, "telegram", False, "network")

        failed_calls = [c for c in host.send_event.call_args_list if c.args[0] == "notification_delivery_failed"]
        assert len(failed_calls) == 1, "连败只应告警一次（链式重复已消除）"
        assert failed_calls[0].args[1]["error_type"] == "network"

    def test_recovery_event_after_alert(self):
        from pilotstd.core.notification._dispatcher import record_delivery

        host = self._host()
        for _ in range(3):
            record_delivery(host, "telegram", False, "network")
        # 恢复：连续 2 次成功（阈值）
        for _ in range(2):
            record_delivery(host, "telegram", True)

        recovered = [c for c in host.send_event.call_args_list if c.args[0] == "notification_delivery_recovered"]
        assert len(recovered) == 1
        payload = recovered[0].args[1]
        assert payload["channel"] == "telegram"
        assert payload["failures"] == 3

    def test_no_recovery_without_alert(self):
        """从未告警的渠道成功投递不产生"已恢复"噪声。"""
        from pilotstd.core.notification._dispatcher import record_delivery

        host = self._host()
        for _ in range(5):
            record_delivery(host, "wechat", True)

        assert not [c for c in host.send_event.call_args_list if c.args[0] == "notification_delivery_recovered"]

    def test_recovered_builder_message(self):
        from pilotstd.core.notification._builders_system_health import (
            _build_notification_delivery_recovered_message,
        )

        msg = _build_notification_delivery_recovered_message(
            {"channel": "telegram", "failures": 7, "downtime_seconds": 1800}
        )
        text = "\n".join(getattr(b, "text", "") for b in msg.blocks)
        assert "已恢复" in text or "恢复投递" in text
        assert "7" in text
        assert "30" in text  # 1800s → 30 分钟


# ════════════════════════════════════════════════════════════════
# 4. P1 正文信息量（counts / 失败明细 top N / 耗时；≤6 行）
# ════════════════════════════════════════════════════════════════


_FAILED_ITEMS = [
    {"standard_number": "GB/T 100-2020", "standard_name": "甲", "error_type": "network", "error_message": "x"},
    {"standard_number": "GB/T 200-2020", "standard_name": "乙", "error_type": "parse", "error_message": "y"},
    {"standard_number": "GB/T 300-2020", "standard_name": "丙", "error_type": "timeout", "error_message": "z"},
    {"standard_number": "GB/T 400-2020", "standard_name": "丁", "error_type": "not_found", "error_message": "w"},
]


class TestBodyInformation:
    def test_archive_body_has_counts_failed_top3_and_elapsed(self):
        from pilotstd.core.notification._builders_system import _build_archive_complete_message

        msg = _build_archive_complete_message(
            {
                "count": 2,
                "total": 6,
                "success": 2,
                "failed": 4,
                "skipped_exists": 0,
                "elapsed_ms": 12400,
                "failed_items": _FAILED_ITEMS,
                "category_stats": {"国标": 6},
                "directories": ["/lib/GB"],
            }
        )
        body = msg.body
        assert body, "归档完成零搬移/有明细时都必须有正文"
        lines = body.splitlines()
        assert len(lines) <= 6, f"正文应 ≤6 行，实际 {len(lines)} 行:\n{body}"
        assert "本批 6 个标准" in body
        assert "失败标准号" in body
        assert "GB/T 100-2020" in body
        # 失败号只列 top3（第 4 条不进正文，但明细表仍在 blocks 里）
        assert "GB/T 400-2020" not in body.split("失败标准号")[1].splitlines()[0]
        assert "耗时" in body and "12.4" in body

    def test_archive_body_zero_moved_still_has_content(self):
        """零搬移也不能只剩标题（历史约束，P1 改动不得回退）。"""
        from pilotstd.core.notification._builders_system import _build_archive_complete_message

        msg = _build_archive_complete_message({"count": 0, "total": 0, "directories": []})
        assert msg.body and "0" in msg.body

    def test_batch_download_body_has_total_elapsed_and_details(self):
        from pilotstd.core.notification._builders_batch_download import (
            _build_batch_download_complete_message,
        )

        msg = _build_batch_download_complete_message(
            {
                "total": 6,
                "success": 3,
                "failed": 2,
                "skipped": 1,
                "elapsed_ms": 6500,
                "details": ["GB/T 1-2020：超时", "GB/T 2-2020：429", "GB/T 3-2020", "GB/T 4-2020", "GB/T 5-2020"],
            }
        )
        text = "\n".join(getattr(b, "text", "") for b in msg.blocks)
        assert "本批 6 条" in text
        assert "耗时" in text and "6.5" in text
        # 有耗时行时明细压到 4 条 → 统计 1 + 耗时 1 + 明细 4 = 6 行
        assert len(text.splitlines()) <= 6, text

    def test_first_registered_batch_body_is_bounded(self):
        """首次登记批级消息：正文带总数 + 前 4 条标准号 + 耗时，且 ≤6 行。"""
        from pilotstd.core.notification._builders_validity import (
            _build_standard_first_registered_message,
        )

        msg = _build_standard_first_registered_message(
            {
                "standards": [{"number": f"GB/T {i}-2020", "name": ""} for i in range(1, 9)],
                "count": 8,
                "elapsed_ms": 2500,
            }
        )
        lines = msg.body.splitlines()
        assert len(lines) <= 6, msg.body
        assert "共 8 条标准完成首次登记" in lines[0]
        assert "GB/T 1-2020" in msg.body and "GB/T 4-2020" in msg.body
        assert "GB/T 5-2020" not in msg.body  # 只列前 4 条，其余由列表块 total 表达
        assert "2500" in msg.body

    def test_daily_aggregate_has_level_counts_and_failed_details(self):
        from pilotstd.core.notification._format_utils import format_daily_aggregated
        from pilotstd.core.notification.channel import NotificationMessage

        entries = [
            (
                NotificationMessage(
                    title="扫描完成", body="共扫描 3 个文件：识别成功 3 个", level="info", event_type="scan_complete"
                ),
                [],
                0.0,
            ),
            (
                NotificationMessage(
                    title="收藏下载失败", body="GB/T 9-2020：归档超时", level="error", event_type="download_failed"
                ),
                [],
                0.0,
            ),
            (
                NotificationMessage(
                    title="收藏下载完成", body="GB/T 8-2020 已归档", level="info", event_type="download_complete"
                ),
                [],
                0.0,
            ),
        ]
        text = format_daily_aggregated("daily", entries, 3)
        lines = text.splitlines()
        assert len(lines) <= 6, text
        # v0.233.0：头行改为**投递口径**（原「日常汇总：N 条通知」删除——它与"总计 0"混排造成歧义；
        # 投递三数之和即聚合条数，信息未丢）。
        assert lines[0].startswith("通知投递：成功 2"), text
        assert "失败 1" in lines[0]
        assert "日常汇总" not in text
        # 失败明细优先展示（可行动信息）
        assert "GB/T 9-2020" in text

    def test_daily_aggregate_folds_announcement_entries_into_one_segment(self):
        """公告族条目折叠成**一条**「公告抓取」语义段，不与投递条数混排（2026-11-30 用户裁定）。"""
        from pilotstd.core.notification._format_utils import format_daily_aggregated
        from pilotstd.core.notification.channel import NotificationMessage

        entries = [
            (
                NotificationMessage(
                    title="公告检查完成（来源：手动）",
                    body="公告抓取：新增 0 条\n分类：国标 0 · 行标 0 · 地标 0 · 涉及标准 0 项",
                    level="info",
                    event_type="announcement_check_complete",
                ),
                [],
                0.0,
            ),
            (
                NotificationMessage(
                    title="公告抓取完成",
                    body="公告抓取: 新增 0 条\n国标: 0 条",
                    level="info",
                    event_type="announce_fetch_summary",
                ),
                [],
                0.0,
            ),
        ]
        text = format_daily_aggregated("daily", entries, 2)
        lines = text.splitlines()
        assert len(lines) <= 6, text
        assert lines[0].startswith("通知投递：成功 2"), text
        # 折叠：两条公告族消息只贡献一行"公告抓取"语义段（逐站明细仍在合并后的 blocks 里）
        assert text.count("公告抓取") == 1, text
        assert "总计" not in text, f"不得再出现歧义「总计」行: {text}"
