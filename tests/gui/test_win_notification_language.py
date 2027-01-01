"""Win 通知构建语言传播与历史正文快照契约（GOV-09）。

- `_apply_language` / `_wire_tray_event_sink` 把 UI 语言显式交给通知管理器；
- worker 线程（默认 zh_CN）构建的通知仍按 UI 语言与日期格式输出；
- `notification_log.title/body` 是创建时语言的快照：切语言后历史行不重绘。
"""

from __future__ import annotations

import threading

from pilotstd import i18n


def _text(msg) -> str:
    """把 title 与各 block 的可见字段摊平成文本，便于断言内容。"""
    parts = [msg.title]
    for block in msg.blocks:
        for attr in ("text", "key", "value", "old_value", "new_value", "title"):
            value = getattr(block, attr, None)
            if isinstance(value, str) and value:
                parts.append(value)
    return "\n".join(parts)


_PAYLOAD = {
    "standard_number": "GB/T 1-2024",
    "old_status": "现行",
    "new_status": "废止",
    "is_expired": True,
    "changed_at": "2026-01-15T10:00:00+08:00",
}


def test_apply_language_syncs_notification_build_language(window, qtbot, monkeypatch) -> None:
    """窗口切到 en 后，通知管理器显式构建语言同步为 en；worker 线程按 en 构建。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")
    window._config.set("appearance.language", "en")
    window._apply_language()
    nm = window._mgr.notification_mgr
    assert nm._build_language == "en"

    result: dict[str, object] = {}

    def _worker() -> None:
        result["msg"] = nm._build_message("standard_status_changed", dict(_PAYLOAD))

    thread = threading.Thread(target=_worker)
    thread.start()
    thread.join(timeout=10)
    text = _text(result["msg"])
    assert "01/15/2026 10:00:00" in text
    assert "2026/01/15" not in text

    # 可切回 zh_CN（不是一次性设置）
    window._config.set("appearance.language", "zh_CN")
    window._apply_language()
    assert nm._build_language == "zh_CN"


def test_wire_tray_event_sink_syncs_build_language(window, qtbot) -> None:
    """接本地托盘的路径也显式同步构建语言（即使托盘缺失/开关关闭也先同步）。"""
    window._config.set("appearance.language", "en")
    window._wire_tray_event_sink()
    assert window._mgr.notification_mgr._build_language == "en"


def test_notification_log_body_is_language_snapshot(window, qtbot, monkeypatch) -> None:
    """notification_log.title/body 是创建时语言快照：切语言后历史行不重绘。"""
    monkeypatch.setenv("TZ", "Asia/Shanghai")
    nm = window._mgr.notification_mgr
    nm.set_build_language("en")
    msg = nm._build_message("standard_status_changed", dict(_PAYLOAD))
    log_id = nm._log(
        "standard_status_changed", "wechat", msg, "success", "", "2026-01-15T10:00:01+08:00"
    )
    assert log_id is not None
    row = window._mgr.db.fetchone("SELECT title, body FROM notification_log WHERE id=?", (log_id,))
    assert row is not None
    snap_title, snap_body = row["title"], row["body"]
    assert snap_title == msg.title
    assert "01/15/2026 10:00:00" in snap_body

    # 切回 zh_CN：已落库的历史 body 保持创建时快照，不重绘
    nm.set_build_language("zh_CN")
    with i18n.language("zh_CN"):
        again = window._mgr.db.fetchone(
            "SELECT title, body FROM notification_log WHERE id=?", (log_id,)
        )
    assert again["title"] == snap_title
    assert again["body"] == snap_body
    assert "2026/01/15" not in again["body"]

    # 新建通知才用当前语言
    with i18n.language("zh_CN"):
        fresh = nm._build_message("standard_status_changed", dict(_PAYLOAD))
    assert "2026/01/15 10:00:00" in _text(fresh)
