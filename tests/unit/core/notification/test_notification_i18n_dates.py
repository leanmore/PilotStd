"""GOV-09：通知构建器日期本地化 + 构建语言（worker/聚合线程）测试。

覆盖审计 C1–C6：
- C1 standard_status_changed.changed_at；C2 聚合 changed_at（不再 `[:16]` 截断）；
- C3 defense_probe_alert.checked_at（UTC→本地）；C4 trust_ip_update.update_time（任意串回退）；
- C5 security_token_refreshed.rotated_at（任意串回退）；C6 favorite_created 预计下载日期；
- 显式构建语言在 worker/聚合线程生效，None 时保持调用线程上下文（服务端语义不变）。
"""

from __future__ import annotations

import threading

import pytest

from pilotstd.core.notification._builders_batch import _build_favorite_created_message
from pilotstd.core.notification._builders_defense import _build_defense_probe_alert_message
from pilotstd.core.notification._builders_system import _build_trust_ip_update_message
from pilotstd.core.notification._builders_system_security import _build_security_token_refreshed_message
from pilotstd.core.notification._builders_validity import _build_standard_status_changed_message
from pilotstd.core.notification._format_utils import format_standard_status_changed_aggregated
from pilotstd.core.notification.aggregate_buffer import NotificationAggregator
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.status import Status
from pilotstd.i18n import get_language, language
from tests.fixtures.engine_mock_tree import ConfigStub


@pytest.fixture(autouse=True)
def _fixed_local_tz(monkeypatch):
    """固定本地时区，避免 CI 容器与 Windows 开发机时区差异导致期望漂移。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")


def _text(msg: NotificationMessage) -> str:
    """把 title 与各 block 的可见字段摊平成文本，便于断言渲染内容。"""
    parts = [msg.title]
    for block in msg.blocks:
        for attr in ("text", "label", "key", "value", "old_value", "new_value", "title"):
            value = getattr(block, attr, None)
            if isinstance(value, str) and value:
                parts.append(value)
    return "\n".join(parts)


def _changed_payload(changed_at: str = "2026-01-15T10:00:00+08:00") -> dict:
    return {
        "standard_number": "GB/T 1-2024",
        "old_status": Status.ACTIVE.value,
        "new_status": Status.WITHDRAWN_NORMALIZED.value,
        "is_expired": True,
        "changed_at": changed_at,
    }


def _make_entry(changed_at: str = "2026-01-15T10:30:45+08:00"):
    msg = NotificationMessage(title="t", body="b", event_type="standard_status_changed")
    msg.standard_number = "GB/T 1"
    msg.standard_name = "标准1"
    msg.new_status = Status.WITHDRAWN.value
    msg.old_status = Status.ACTIVE.value
    msg.changed_at = changed_at
    return (msg, "wechat", "ts")


class TestBuilderDateLocalization:
    @pytest.mark.parametrize(
        ("locale", "expected"),
        [("zh_CN", "2026/01/15 10:00:00"), ("zh_TW", "2026/01/15 10:00:00"), ("en", "01/15/2026 10:00:00")],
    )
    def test_c1_status_changed_date_follows_language(self, locale: str, expected: str) -> None:
        with language(locale):
            text = _text(_build_standard_status_changed_message(_changed_payload()))
        assert expected in text

    def test_c1_non_iso_changed_at_keeps_raw(self) -> None:
        with language("en"):
            text = _text(_build_standard_status_changed_message(_changed_payload("大约2026年1月")))
        assert "大约2026年1月" in text

    @pytest.mark.parametrize(
        ("locale", "expected"),
        [("zh_CN", "2026/01/15 10:30:45"), ("en", "01/15/2026 10:30:45")],
    )
    def test_c2_aggregated_changed_at_is_not_truncated(self, locale: str, expected: str) -> None:
        """聚合 changed_at 不再 `[:16]` + T→space；秒与本地化格式保留。"""
        with language(locale):
            text = format_standard_status_changed_aggregated("", [_make_entry()], 1)
        assert expected in text

    @pytest.mark.parametrize(
        ("locale", "expected"),
        [("zh_CN", "2026/11/29 08:00:00"), ("en", "11/29/2026 08:00:00")],
    )
    def test_c3_defense_probe_checked_at_utc_to_local(self, locale: str, expected: str) -> None:
        payload = {
            "alert_count": 1,
            "total": 3,
            "checked_at": "2026-11-29T00:00:00+00:00",
            "sites": [{"site": "samr_gb", "error_class": "blocked", "detail": "403"}],
            "summary": "{}",
        }
        with language(locale):
            text = _text(_build_defense_probe_alert_message(payload))
        assert expected in text

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("2026-10-22 12:30:00", "2026/10/22 12:30:00"), ("t", "t")],
    )
    def test_c4_trust_ip_update_time_localized_or_raw(self, raw: str, expected: str) -> None:
        payload = {"title": "t", "body": "b", "ip": "1.2.3.4", "update_time": raw, "status": "ok"}
        with language("zh_CN"):
            text = _text(_build_trust_ip_update_message(payload))
        assert expected in text

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [("2026-10-02T10:00:00", "2026/10/02 10:00:00"), ("t", "t")],
    )
    def test_c5_token_rotated_at_localized_or_raw(self, raw: str, expected: str) -> None:
        payload = {"rotated_at": raw, "from_ip": "127.0.0.1", "db_synced": True}
        with language("zh_CN"):
            text = _text(_build_security_token_refreshed_message(payload))
        assert expected in text

    @pytest.mark.parametrize(
        ("locale", "expected"),
        [("zh_CN", "2026/10/30"), ("en", "10/30/2026")],
    )
    def test_c6_expected_download_date_localized(self, locale: str, expected: str) -> None:
        payload = {
            "standard_no": "GB/T 1-2024",
            "standard_name": "标准",
            "standard_type": "NationalStd",
            "publish_date": "2026-10-02",
        }
        with language(locale):
            text = _text(_build_favorite_created_message(payload))
        assert expected in text


def _manager(aggregate_enabled: bool = False):
    """构造禁用投递/渠道的通知管理器；只用于构建与日志逻辑。"""
    from pilotstd.core.notification.manager import NotificationManager

    cfg = ConfigStub(
        {
            "notification.enabled": False,
            "notification.aggregate_enabled": aggregate_enabled,
            "notification.aggregate_window_seconds": 5,
            "notification.aggregate_max_events": 50,
        }
    )
    db = __import__("unittest.mock", fromlist=["MagicMock"]).MagicMock()
    db.fetchone.return_value = None
    db.fetchall.return_value = []
    return NotificationManager(cfg, db, 1)


class TestBuildLanguagePropagation:
    def test_worker_thread_uses_explicit_build_language(self) -> None:
        """worker 线程默认语言为 zh_CN（不继承 UI 线程），但管理器显式构建语言 = en 生效。"""
        mgr = _manager()
        mgr.set_build_language("en")
        result: dict[str, object] = {}

        def _worker() -> None:
            result["default_lang"] = get_language()
            result["msg"] = mgr._build_message("standard_status_changed", _changed_payload())

        thread = threading.Thread(target=_worker)
        thread.start()
        thread.join(timeout=10)
        assert result["default_lang"] == "zh_CN"
        text = _text(result["msg"])  # type: ignore[arg-type]
        assert "01/15/2026 10:00:00" in text
        assert "2026/01/15" not in text

    def test_none_build_language_keeps_caller_context(self) -> None:
        """未显式设置构建语言时沿用调用线程语言（服务端既有语义不变）。"""
        mgr = _manager()
        result: dict[str, object] = {}

        def _worker() -> None:
            with language("zh_TW"):
                result["msg"] = mgr._build_message(
                    "standard_status_changed",
                    _changed_payload("2026-01-15T10:00:00+08:00"),
                )

        thread = threading.Thread(target=_worker)
        thread.start()
        thread.join(timeout=10)
        assert "2026/01/15 10:00:00" in _text(result["msg"])  # type: ignore[arg-type]

    def test_set_build_language_propagates_to_aggregator(self) -> None:
        mgr = _manager(aggregate_enabled=True)
        assert mgr.aggregator is not None
        mgr.set_build_language("en")
        assert mgr.aggregator.build_language == "en"

    def test_aggregator_timer_thread_uses_build_language(self) -> None:
        """聚合摘要（含事件格式化器）在定时器线程按管理器构建语言生成。"""
        seen: dict[str, str] = {}
        merged: list[object] = []

        def _formatter(_event_type: str, _entries: list, _count: int) -> str:
            seen["lang"] = get_language()
            return "summary"

        agg = NotificationAggregator(
            lambda msg, _channels: merged.append(msg),
            window_seconds=5,
            batch_size=10,
            bypass_events=set(),
        )
        agg.register_formatter("standard_status_changed", _formatter)
        agg.build_language = "en"
        msg = NotificationMessage(title="t", body="b", event_type="standard_status_changed")
        entries = [(msg, ["wechat"], "ts")]

        def _timer() -> None:
            agg._send_merged("standard_status_changed", entries)

        thread = threading.Thread(target=_timer)
        thread.start()
        thread.join(timeout=10)
        assert seen["lang"] == "en"
        assert merged and getattr(merged[0], "body", "") == "summary"
