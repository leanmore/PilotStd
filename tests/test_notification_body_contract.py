"""通知正文（body）契约：**不得以标题 / 级别前缀开头**（2026-11-30，v0.240.0）。

## 背景（生产取证，近 30 天 `notification_log`）

`body` 首行以 `title` 开头的条数：`batch_summary` 1238、`security_alert` 253、`daily` 39、
`task_result` 24、`anomaly_alert` 14、`favorite_created` 2、`scan_empty` 2。实例：
`batch_query_summary` 的 body == `⚠️ 警告\\n标准查询完成\\n\\n查询完成，共 367 条结果`
（级别前缀行 + 标题都进了 body）。

0.237.0 修了「聚合单条摘要用 `render()` 含标题」与「企微 app 文本去重」，但**body 契约本身**
仍允许标题/级别前缀进入 body ⇒ 日志「内容摘要」列重复、markdown 渠道重复、历史数据脏。

## 本文件锁定的契约（由 `renderer_base.ensure_body` 统一保证）

1. **统一出口**：构建出口 `manager._build_message`、发送出口 `_dispatcher.send_now`、
   落库出口 `NotificationOps.log` 三处都执行 `ensure_body`，任何路径的 body 都过同一道闸。
2. **剥离**：body 开头与 `title` 相同的行（含 `## title` / `# title` / `**title**` / `*title*`
   等渲染器等价形式；可连续多行）、与 `level_prefix(level)` 相同的行；剥后为空用
   `notification.body.title_only_fallback` 兜底，**绝不为空、绝不回退成标题**。
3. **上限不变**：≤6 行 / ≤2000 字符（`MAX_BODY_LINES` / `MAX_BODY_CHARS`）。
4. **历史脏数据不回填**：本契约只保证**新写入**的 `notification_log.body` 不再重复标题。

## 覆盖

- A. 表驱动：`EVENT_SPECS` 派生的**全部 47 个构建器**（经 `_EVENT_BUILDERS` 黑盒遍历，
  不直接 import `event_spec`，避免触发 `test_event_spec.py` 的规格消费方白名单）：
  `ensure_body` 后 body 非空、不以标题开头、不含级别前缀行、≤6 行 / ≤2000 字符。
- B. 已知命中事件（batch_summary / security_alert / daily / task_result / anomaly_alert /
  favorite_created / scan_empty）：按生产 body 形态（级别前缀 + 标题 + 正文）逐个精确断言。
- C. `ensure_body` 自身边界：标题等价形式、连续重复、无过度剥离、空 body 兜底、幂等。
- D. 落库出口 `NotificationOps.log`：写入的 `notification_log.body` 满足契约。
- E. 发送出口 `_dispatcher.send_now`：渠道收到的消息与落库 body 都满足契约。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.core.notification._dispatcher import send_now
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.notification.manager import NotificationManager
from pilotstd.core.notification.renderer_base import (
    MAX_BODY_CHARS,
    MAX_BODY_LINES,
    ensure_body,
    level_prefix,
    text_body,
)
from tests.test_notification_stage2b_enable_grey import ALL_EVENT_PAYLOADS

# 通用最小载荷（与 `test_notification_stage2b_enable_grey.ALL_EVENT_PAYLOADS` 同口径兜底）
_DEFAULT_PAYLOAD = {"total": 1, "success": 1, "failed": 0, "count": 1}


def _plain_heading(line: str) -> str:
    """测试侧归一化：剥 markdown 标题 / 粗体 / 斜体装饰（与渲染器标题形态对齐）。"""
    text = str(line or "").strip()
    if text.startswith("#"):
        text = text.lstrip("#").strip()
    for mark in ("**", "*"):
        if len(text) > 2 * len(mark) and text.startswith(mark) and text.endswith(mark):
            return text[len(mark) : -len(mark)].strip()
    return text


# ════════════════════════════════════════════════════════════════════
# 夹具：不经 DB / 渠道的构建出口（manager._build_message 只依赖构建器表与 _cfg）
# ════════════════════════════════════════════════════════════════════


def _manager_shell() -> NotificationManager:
    mgr = NotificationManager.__new__(NotificationManager)
    mgr._cfg = {}
    mgr._init_event_builders()
    return mgr


def _build(event_type: str, payload: dict | None = None) -> NotificationMessage:
    data = dict(ALL_EVENT_PAYLOADS.get(event_type) or _DEFAULT_PAYLOAD)
    data.update(payload or {})
    return _manager_shell()._build_message(event_type, data)


def _assert_body_contract(msg: NotificationMessage, case: str) -> None:
    """断言 body 契约：非空、不以标题开头、无级别前缀行、≤6 行 / ≤2000 字符。"""
    body = str(msg.body or "")
    assert body.strip(), f"{case}: body 为空（日志/仅正文渠道将只剩标题）"
    lines = body.splitlines()
    # d) 上限：≤6 行 / ≤2000 字符
    assert len(lines) <= MAX_BODY_LINES, f"{case}: body 超 {MAX_BODY_LINES} 行:\n{body}"
    assert len(body) <= MAX_BODY_CHARS, f"{case}: body 超 {MAX_BODY_CHARS} 字符"
    # b) 首行归一化后不得等于标题（标题可带 ## / ** / * 装饰）
    title = str(getattr(msg, "title", "") or "").strip()
    if title:
        first = _plain_heading(lines[0])
        assert first != _plain_heading(title), f"{case}: body 首行重复标题 {title!r}:\n{body}"
    # c) 不得含级别前缀行（warning/error；info 无前缀）
    prefix = level_prefix(str(getattr(msg, "level", "") or ""))
    if prefix:
        offending = [line for line in lines if line.strip() == prefix]
        assert not offending, f"{case}: body 含级别前缀行 {prefix!r}:\n{body}"


# ════════════════════════════════════════════════════════════════════
# A. 表驱动：全部构建器 → ensure_body → 契约
# ════════════════════════════════════════════════════════════════════


def _all_event_types() -> list[str]:
    """全部已登记事件（经构建器注册表黑盒遍历，键集与 `EVENT_MAPPINGS` 同源）。"""
    return sorted(_manager_shell()._EVENT_BUILDERS)


@pytest.mark.parametrize("event_type", _all_event_types())
def test_builder_body_contract_after_ensure_body(event_type: str) -> None:
    """每个构建器（最小合法载荷）经 `ensure_body` 后满足正文契约。"""
    mgr = _manager_shell()
    payload = dict(ALL_EVENT_PAYLOADS.get(event_type) or _DEFAULT_PAYLOAD)
    # 直接跑构建器（不经 manager 出口）再走统一规范化：锁定的正是 `ensure_body` 这道闸。
    msg = ensure_body(mgr._EVENT_BUILDERS[event_type](payload))
    _assert_body_contract(msg, event_type)
    # 幂等：发送出口/落库出口会对同一条消息重复执行 ensure_body
    before = msg.body
    ensure_body(msg)
    assert msg.body == before, f"{event_type}: ensure_body 非幂等:\n{before!r} -> {msg.body!r}"


def test_builder_registry_matches_all_events() -> None:
    """表驱动必须覆盖全部事件：构建器表 == `EVENT_MAPPINGS`（独立来源交叉校验）。"""
    from pilotstd.core.notification.mapping import EVENT_MAPPINGS

    keys = set(_manager_shell()._EVENT_BUILDERS)
    assert keys == set(EVENT_MAPPINGS), f"事件表不一致: builders-only={keys - set(EVENT_MAPPINGS)}"


# ════════════════════════════════════════════════════════════════════
# B. 已知命中事件：按生产 body 形态（级别前缀 + 标题 + 正文）逐个精确断言
# ════════════════════════════════════════════════════════════════════


def _production_dirty_body(msg: NotificationMessage) -> str:
    """复刻生产 `notification_log.body` 的脏形态（0.240.0 前的聚合/渲染出口）。

    warning/error 消息：`⚠️ 警告 / 标题 / 空行 / 正文`；info：`标题 / 空行 / 正文`。
    """
    prefix = level_prefix(str(getattr(msg, "level", "") or ""))
    parts = [part for part in (prefix, str(msg.title or ""), "") if part]
    parts.append(str(msg.body or ""))
    return "\n".join(parts)


# (用例名, 事件类型, 额外载荷, 剥后正文必须保留的内容)
_KNOWN_HIT_CASES = [
    (
        "batch_summary",
        "batch_query_summary",
        {
            "total": 367,
            "found": 360,
            "pending": 0,
            "failed": 7,
            "failed_items": [{"standard_number": "GB/T 9-2020", "error_type": "network"}],
        },
        "367",
    ),
    (
        "security_alert",
        "security_login_failed",
        ALL_EVENT_PAYLOADS["security_login_failed"],
        "同一来源",
    ),
    (
        "task_result",
        "scan_complete",
        {"total": 12, "success": 10, "failed": 2, "failed_files": []},
        "共扫描",
    ),
    (
        "anomaly_alert",
        "task_execution_failed",
        {"task_name": "auto_health_check", "error": "连接超时"},
        "重试",
    ),
    (
        "favorite_created",
        "favorite_created",
        ALL_EVENT_PAYLOADS["favorite_created"],
        "标准号",
    ),
    (
        "scan_empty",
        "scan_empty",
        {"path": "/data/inbox"},
        "未发现新文件",
    ),
]


@pytest.mark.parametrize(
    ("category", "event_type", "payload", "must_keep"),
    [case for case in _KNOWN_HIT_CASES],
    ids=[case[0] for case in _KNOWN_HIT_CASES],
)
def test_known_hit_body_contract_exact(
    category: str, event_type: str, payload: dict, must_keep: str
) -> None:
    """生产确实命中过「body 以 title/级别前缀开头」的事件：脏 body 经统一出口被剥离。"""
    msg = _build(event_type, payload)
    clean_body = msg.body
    assert clean_body, f"{category}: 前置条件——构建器应已产出正文"

    dirty = _production_dirty_body(msg)
    msg.body = dirty
    # 先证明这是**生产形态**（修复前 ensure_body 不剥离，该断言与契约断言同时红）
    title = str(msg.title or "")
    prefix = level_prefix(str(msg.level or ""))
    assert dirty.startswith(title) or (prefix and dirty.startswith(prefix)), (
        f"{category}: 用例未复刻生产脏形态:\n{dirty}"
    )

    ensure_body(msg)

    _assert_body_contract(msg, category)
    assert must_keep in msg.body, f"{category}: 剥离不得吞掉业务正文（缺 {must_keep!r}）:\n{msg.body}"
    assert title not in msg.body.splitlines()[0], f"{category}: 首行仍含标题:\n{msg.body}"
    assert clean_body.splitlines()[0] in msg.body, (
        f"{category}: 剥后正文应保留原正文首行:\n原={clean_body!r}\n现={msg.body!r}"
    )


def test_daily_bucket_dirty_body_stripped() -> None:
    """`daily`（日常桶聚合）：生产 39 条 body 以标题开头——聚合消息在发送出口被剥离。"""
    from pilotstd.core.notification._format_utils import format_daily_aggregated
    from pilotstd.core.notification.aggregate_buffer import NotificationAggregator

    received: list[NotificationMessage] = []
    agg = NotificationAggregator(
        lambda msg, _channels: received.append(msg), window_seconds=60.0, batch_size=10
    )
    agg.register_formatter("daily", format_daily_aggregated)

    for event_type, payload in (
        (
            "announcement_check_complete",
            {
                "source": "手动",
                "total_announcements": 0,
                "gb_count": 0,
                "hb_count": 0,
                "db_count": 0,
                "total_standards": 0,
                "failures": 0,
            },
        ),
        (
            "announce_fetch_summary",
            {
                "adapters": [{"name": "samr_gb", "status": "success", "count": 0}],
                "total_count": 0,
                "has_error": False,
            },
        ),
    ):
        msg = _build(event_type, payload)
        msg.notify_event = "user_activity"  # 生产由 `NotificationOps.apply_mapping` 回填（日常桶分组键）
        agg.enqueue(msg, ["wechat"])
    agg.flush("daily")

    assert len(received) == 1
    merged = received[0]
    assert merged.aggregated_count == 2
    _assert_body_contract(merged, "daily(未脏)")
    merged.body = _production_dirty_body(merged)
    ensure_body(merged)

    _assert_body_contract(merged, "daily")
    assert "通知投递" in merged.body and "公告抓取" in merged.body, merged.body


# ════════════════════════════════════════════════════════════════════
# C. ensure_body 自身边界（标题等价形式 / 连续重复 / 无过度剥离 / 兜底 / 幂等）
# ════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    ("level", "dirty_head"),
    [
        ("info", "标题"),
        ("info", "## 标题"),
        ("info", "# 标题"),
        ("info", "### 标题"),
        ("info", "**标题**"),
        ("info", "*标题*"),
        ("warning", "⚠️ 警告\n标题"),
        ("warning", "## 标题\n⚠️ 警告\n标题"),
        ("error", "❌ 错误\n\n标题\n\n## 标题"),
    ],
)
def test_ensure_body_strips_title_equivalents(level: str, dirty_head: str) -> None:
    """标题的渲染器等价形式（markdown 标题 / 粗体 / 斜体）与级别前缀都被剥掉。"""
    msg = NotificationMessage(title="标题", body=f"{dirty_head}\n\n业务正文", level=level)
    ensure_body(msg)
    assert msg.body == "业务正文", f"未剥净: {msg.body!r}"


def test_ensure_body_does_not_over_strip() -> None:
    """只剥「相同」行：标题是正文前缀但不相同时必须保留（防止吞业务内容）。"""
    msg = NotificationMessage(title="扫描完成", body="扫描完成，共 3 个文件\n明细", level="info")
    ensure_body(msg)
    assert msg.body.startswith("扫描完成，共 3 个文件")


def test_ensure_body_title_only_falls_back_outside_title() -> None:
    """body 只有标题（或级别前缀）时：用标题之外的兜底文案，绝不为空、绝不回退标题。"""
    msg = NotificationMessage(title="仅有标题", body="", level="warning")
    ensure_body(msg)
    assert msg.body.strip(), "body 不得为空"
    assert msg.body != "仅有标题"
    assert _plain_heading(msg.body.splitlines()[0]) != "仅有标题"
    assert level_prefix("warning") not in msg.body


def test_ensure_body_strip_is_idempotent() -> None:
    """重复执行不改变结果（发送/落库出口会对同一条消息各执行一次）。"""
    msg = NotificationMessage(title="标题", body="## 标题\n⚠️ 警告\n\n业务正文", level="warning")
    ensure_body(msg)
    once = msg.body
    ensure_body(msg)
    assert msg.body == once == "业务正文", (once, msg.body)


def test_text_body_contract_unchanged_for_no_blocks() -> None:
    """`text_body()`（无块回退）仍返回标题——剥离只发生在 `ensure_body`（保持既有语义）。"""
    msg = NotificationMessage(title="仅有标题的事件")
    assert text_body(msg) == "仅有标题的事件"


# ════════════════════════════════════════════════════════════════════
# D. 落库出口：notification_log.body 满足契约
# ════════════════════════════════════════════════════════════════════


def _ops(tmp_path):
    from pilotstd.core.db import Database
    from pilotstd.core.notification._manager_ops import NotificationOps

    db = Database(str(tmp_path / "notif_body_contract.db"))
    return db, NotificationOps(SimpleNamespace(_db=db))


def test_log_strips_title_duplicate_before_insert(tmp_path) -> None:
    """脏 body（级别前缀 + 标题 + 正文）落库前被剥净：日志「内容摘要」列不再重复标题。"""
    db, ops = _ops(tmp_path)
    try:
        msg = _build(
            "batch_query_summary",
            {"total": 367, "found": 360, "failed": 7, "failed_items": [{"standard_number": "GB/T 9-2020"}]},
        )
        msg.body = _production_dirty_body(msg)
        assert msg.body.startswith(msg.title) or msg.body.startswith(level_prefix(msg.level))

        log_id = ops.log("batch_query_summary", "wechat", msg, "success", "", "2026-11-30T10:00:00")
        assert log_id
        row = db.fetchone("SELECT body FROM notification_log WHERE id = ?", (log_id,))
        stored = row["body"]
        _assert_body_contract(
            NotificationMessage(title=msg.title, body=stored, level=msg.level), "log(batch_query_summary)"
        )
        assert "367" in stored
        assert stored.splitlines()[0] != msg.title, stored
    finally:
        db.close()


def test_log_title_only_body_is_not_title(tmp_path) -> None:
    """title-only 消息落库：body 为兜底文案而非标题（旧行为会写空 → 日志列只剩标题）。"""
    db, ops = _ops(tmp_path)
    try:
        msg = NotificationMessage(title="仅有标题的事件", event_type="scan_empty")
        log_id = ops.log("scan_empty", "wechat", msg, "success", "", "2026-11-30T10:00:00")
        assert log_id
        stored = db.fetchone("SELECT body FROM notification_log WHERE id = ?", (log_id,))["body"]
        assert stored.strip(), "落库 body 不得为空"
        assert stored != "仅有标题的事件"
        assert _plain_heading(stored.splitlines()[0]) != "仅有标题的事件"
    finally:
        db.close()


# ════════════════════════════════════════════════════════════════════
# E. 发送出口：_dispatcher.send_now 送出的消息满足契约
# ════════════════════════════════════════════════════════════════════


class _CapturingChannel:
    """渠道替身：记录收到的消息，不发网络请求。"""

    def __init__(self) -> None:
        self.sent: list[NotificationMessage] = []
        self.last_error = ""

    def send(self, message: NotificationMessage) -> bool:
        self.sent.append(message)
        return True


def test_send_now_normalizes_body_for_channel_and_log() -> None:
    """发送出口：渠道收到的 body 与落库 body 都不以标题/级别前缀开头（含聚合摘要消息）。"""
    channel = _CapturingChannel()
    logged: list[NotificationMessage] = []

    host = SimpleNamespace(
        _user_id=1,
        _channels={"wechat": channel},
        _cfg={},
        ops=SimpleNamespace(update_log_fields=lambda *_a, **_k: None),
        _log=lambda _event, _ch, msg, _status, _err, _sent_at: (logged.append(msg), 1)[1],
        _record_delivery=lambda *_a, **_k: None,
    )

    msg = _build(
        "batch_query_summary",
        {"total": 367, "found": 360, "failed": 7, "failed_items": [{"standard_number": "GB/T 9-2020"}]},
    )
    msg.body = _production_dirty_body(msg)
    msg.delivery_user_id = 1
    send_now(host, msg, ["wechat"])

    assert len(channel.sent) == 1, "消息应投递到渠道替身"
    sent_msg = channel.sent[0]
    _assert_body_contract(sent_msg, "send_now(channel)")
    assert "367" in sent_msg.body
    assert logged, "先落库占位：应调用 _log"
    _assert_body_contract(logged[0], "send_now(log)")

