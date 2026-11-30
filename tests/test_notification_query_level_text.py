"""标准查询汇总通知：级别语义 + 企微文本路径去重（2026-11-30 真机缺陷回归）。

证据（用户真机截图，企微纯文本）：
```
标准查询完成
⚠️ 警告
标准查询完成
查询完成，共 8 条结果
点击查看：http://192.168.1.18:9028/notification-logs
```
两个问题、两条根因：
1. **级别错误**：`_builders_batch._build_batch_query_summary_message` 把 `pending`
   （需人工确认的标准数，不是失败）当失败映射为 warning；
2. **标题重复**：`aggregate_buffer._build_summary` 单条聚合把 `BlockRenderer.render()`
   （含 `⚠️ 警告` 前缀 + 标题行）当 `body`，企微文本路径 `_format_app_text`
   再补一次标题 ⇒ 标题出现两次、级别行夹在中间。

本文件锁定：级别矩阵（info/warning/error）、pending 明细行、聚合摘要正文不含
标题/级别前缀、企微文本路径**精确文本**（标题一次、级别行至多一次、链接一次）、
webhook markdown 路径标题一次、其他文本消息（scan_empty/announcement）不受影响。

**0.240.0 合并口径（fix/query-input-classification rebase 后）**：级别判定叠加查询结果
四分类——站点失败（`failed`/`failed_items`）⇒ error、未收录/未识别 ⇒ warning、
`pending` 仍只进明细不升级（0.237 口径保留）；正文多一行四分类计数与未收录/未识别明细。
"""

from __future__ import annotations

import pytest

from pilotstd.core.notification._builders_batch import (
    _build_announcement_fetch_complete_message,
    _build_batch_query_summary_message,
)
from pilotstd.core.notification._builders_task_results import _build_scan_empty_message
from pilotstd.core.notification.aggregate_buffer import NotificationAggregator
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.notification.channels.wechat import WechatChannel
from pilotstd.core.notification.renderer_base import ensure_body, level_prefix
from pilotstd.core.notification.specs import ActionSpec
from pilotstd.i18n import t

BASE = "http://192.168.1.18:9028"
LOGS_URL = f"{BASE}/notification-logs"

_TITLE = "notification.query.batch_query_summary.title"
_TITLE_COUNT = "notification.query.batch_query_summary.title.with_count"
_TITLE_FAILURE = "notification.query.batch_query_summary.title.with_failure"
_TOTAL = "notification.query.batch_query_summary.body.total"
_PENDING = "notification.query.batch_query_summary.body.pending"


def _expected_title(total: int, failed: int = 0) -> str:
    """N-04（2026-12-01）：标题带结果条数（有失败再带失败数）。"""
    if failed > 0:
        return t(_TITLE_FAILURE).format(n=total, failed=failed)
    return t(_TITLE_COUNT).format(n=total)


def _build(**payload: object) -> NotificationMessage:
    """按生产构建出口口径构造消息：builder → ensure_body（与 manager 一致）。"""
    return ensure_body(_build_batch_query_summary_message(payload))


def _aggregate(msg: NotificationMessage) -> NotificationMessage:
    """走真实聚合路径（生产企微消息正是在聚合后才投递）。"""
    merged: list[NotificationMessage] = []
    agg = NotificationAggregator(lambda m, _ch: merged.append(m), window_seconds=999.0)
    agg.enqueue(msg, ["wechat"], target_id=msg.event_type)
    agg.flush_all()
    assert merged, "聚合后必须产出可投递消息"
    return merged[0]


def _with_logs_link(msg: NotificationMessage) -> NotificationMessage:
    """模拟分发层挂站内入口（真机截图末尾的「点击查看」来源）。"""
    msg.actions = [
        ActionSpec(
            action="view_detail",
            label_key="notification.action.view_detail",
            args={"url": LOGS_URL},
        )
    ]
    return msg


def _channel() -> WechatChannel:
    """仅配 webhook 的企微渠道（纯文本格式化函数与形态无关）。"""
    return WechatChannel(webhook_url="http://example.invalid/hook")


def _expected_text(
    total: int,
    found: int,
    pending: int = 0,
    level: str = "info",
    not_found: int = 0,
    unrecognized: int = 0,
    not_found_items: tuple[str, ...] = (),
    unrecognized_items: tuple[str, ...] = (),
    failed: int = 0,
) -> str:
    """按 i18n 拼出期望文本（语言可切换，断言不写死中文）。

    0.238 四分类后正文多一行计数（成功/未收录/未识别/站点失败）+ 未收录/未识别明细；
    `pending` 行、明细行按有无追加。N-04 后标题带结果条数（失败>0 再带失败数）。
    """
    parts = [
        _expected_title(total, failed),
        level_prefix(level),
        t(_TOTAL).format(n=total),
        t("notification.query.batch_query_summary.body.stats").format(
            found=found, not_found=not_found, unrecognized=unrecognized, failed=0
        ),
        t(_PENDING).format(n=pending) if pending > 0 else "",
        *(
            t("notification.query.batch_query_summary.body.not_found_item").format(number=num)
            for num in not_found_items
        ),
        *(
            t("notification.query.batch_query_summary.body.unrecognized_item").format(text=raw)
            for raw in unrecognized_items
        ),
        f"点击查看：{LOGS_URL}",
    ]
    return "\n".join(p for p in parts if p)


# ── 1. 级别矩阵（builder 语义） ──────────────────────────────────────────────


@pytest.mark.parametrize(
    ("payload", "expected_level"),
    [
        # 正常完成，即使 pending>0 也不是失败
        ({"total": 58, "found": 58, "pending": 3}, "info"),
        ({"total": 58, "found": 58, "pending": 0}, "info"),
        # 站点失败 ⇒ error（0.238 四分类：failed 只表示站点/网络/鉴权/配额异常）
        (
            {
                "total": 8,
                "found": 6,
                "pending": 0,
                "failed_items": [
                    {"standard_number": "GB/T 1-2020", "error_type": "network", "error_message": "timeout"}
                ],
            },
            "error",
        ),
        # 失败数 > 0（旧载荷键 `failed`）⇒ error
        ({"total": 8, "found": 6, "failed": 2}, "error"),
        # 失败 + pending 并存：失败语义优先（error）
        (
            {
                "total": 8,
                "found": 6,
                "pending": 3,
                "failed_items": [{"standard_number": "GB/T 1-2020"}],
            },
            "error",
        ),
        # 0.238 四分类：未收录/未识别是说明性缺口 ⇒ warning（不是故障）
        ({"total": 8, "found": 3, "not_found": 5}, "warning"),
        ({"total": 8, "found": 6, "unrecognized": 2}, "warning"),
        # 全部未查到（旧载荷无四分类计数）⇒ error
        ({"total": 8, "found": 0}, "error"),
        (
            {
                "total": 2,
                "found": 0,
                "failed_items": [
                    {"standard_number": "GB/T 1-2020"},
                    {"standard_number": "GB/T 2-2020"},
                ],
            },
            "error",
        ),
        # 旧载荷没有 found（早期字段是 success）：`failed`>0 且无分类计数 ⇒ error
        ({"total": 100, "success": 95, "failed": 5}, "error"),
    ],
)
def test_level_matrix(payload: dict, expected_level: str) -> None:
    """级别按**失败语义 + 0.238 四分类**判定：

    - pending 不升级（0.237 真机缺陷口径）；
    - 站点失败（failed/failed_items）⇒ error；未收录/未识别 ⇒ warning；
    - 旧载荷全未找到且无分类计数 ⇒ error（0.237 口径）。
    """
    msg = _build_batch_query_summary_message(payload)
    assert msg.level == expected_level, f"payload={payload!r} 期望 {expected_level}，实测 {msg.level}"


def test_pending_detail_line_in_body() -> None:
    """pending>0 不改变级别，但正文必须有「其中 N 条需人工确认」（≤6 行）。"""
    msg = _build(total=58, found=58, pending=3)
    assert msg.level == "info"
    assert t(_PENDING).format(n=3) in msg.body, msg.body
    assert len(msg.body.splitlines()) <= 6, f"body 超 6 行: {msg.body!r}"


def test_pending_detail_line_absent_when_zero() -> None:
    """pending=0 时不得出现「需人工确认」行（避免噪声）。"""
    msg = _build(total=5, found=5, pending=0)
    assert t(_PENDING).format(n=0) not in msg.body
    assert "0" not in [line for line in msg.body.splitlines() if "确认" in line]


# ── 2. 聚合摘要正文：不得再含标题/级别前缀（根因②） ────────────────────────


def test_single_entry_aggregated_body_has_no_title_or_level_prefix() -> None:
    """单条聚合摘要 = 构建器正文，不再用含 `⚠️ 警告` + 标题的 `render()` 全文。"""
    msg = _build(total=58, found=58, pending=3)
    merged = _aggregate(msg)
    assert merged.body == msg.body, f"聚合改写了正文: {merged.body!r}"
    assert t(_TITLE) not in merged.body
    assert "⚠️" not in merged.body


# ── 3. 企微文本路径：精确文本（根因①+②的真机输出） ─────────────────────────


def test_wechat_text_path_exact_text_info() -> None:
    """info：标题一次、正文（总数 + 四分类计数）、pending 明细、链接一次，**无 ⚠️ 行**。"""
    merged = _with_logs_link(_aggregate(_build(total=58, found=58, pending=3)))
    text = _channel()._format_app_text(merged)
    assert text == _expected_text(total=58, found=58, pending=3), f"实测文本:\n{text}"
    assert text.count(t(_TITLE)) == 1
    assert "⚠️" not in text
    assert text.count(LOGS_URL) == 1


def test_wechat_text_path_warning_level_line_appears_once() -> None:
    """warning（未收录）：级别行只出现一次、排在标题后；标题不重复、链接只出现一次。"""
    merged = _with_logs_link(
        _aggregate(
            _build(
                total=8,
                found=6,
                not_found=2,
                not_found_items=["GB/T 99999-2020", "GB/T 99998-2020"],
            )
        )
    )
    text = _channel()._format_app_text(merged)
    prefix = level_prefix("warning")
    expected_title = _expected_title(8)
    assert text == _expected_text(
        total=8,
        found=6,
        level="warning",
        not_found=2,
        not_found_items=("GB/T 99999-2020", "GB/T 99998-2020"),
    ), f"实测文本:\n{text}"
    assert prefix and text.count(prefix) == 1
    assert text.splitlines()[0] == expected_title
    assert text.splitlines()[1] == prefix
    assert text.count(expected_title) == 1
    assert text.count(LOGS_URL) == 1


def test_wechat_text_path_defends_contaminated_body() -> None:
    """防御：即便 body 是旧聚合摘要（标题 heading + 级别前缀），文本路径也只输出一次。"""
    msg = NotificationMessage(
        title=t(_TITLE),
        body=f"{level_prefix('warning')}\n## {t(_TITLE)}\n\n{t(_TOTAL).format(n=8)}",
        level="warning",
    )
    msg.actions = [
        ActionSpec(
            action="view_detail",
            label_key="notification.action.view_detail",
            args={"url": LOGS_URL},
        )
    ]
    text = _channel()._format_app_text(msg)
    assert text == "\n".join(
        [
            t(_TITLE),
            level_prefix("warning"),
            t(_TOTAL).format(n=8),
            f"点击查看：{LOGS_URL}",
        ]
    ), f"实测文本:\n{text}"


# ── 4. webhook markdown 路径回归：标题一次、级别行一次 ──────────────────────


def test_wechat_webhook_markdown_title_once_info() -> None:
    """webhook（markdown）路径：info 标题只出现一次、无级别行。"""
    merged = _aggregate(_build(total=58, found=58, pending=3))
    rendered = _channel()._renderer.render(merged)
    assert rendered.count(t(_TITLE)) == 1, rendered
    assert "⚠️" not in rendered, rendered
    assert t(_PENDING).format(n=3) in rendered


def test_wechat_webhook_markdown_level_line_once_error() -> None:
    """webhook（markdown）路径：站点失败 ⇒ error 级别行只出现一次且标题不重复。

    N-04 后标题为 `with_failure`（带结果数与失败数），故断言具体标题串一次。
    """
    merged = _aggregate(
        _build(
            total=8,
            found=6,
            pending=0,
            failed_items=[{"standard_number": "GB/T 1-2020", "error_type": "network"}],
        )
    )
    rendered = _channel()._renderer.render(merged)
    prefix = level_prefix("error")
    expected_title = _expected_title(8, 1)
    assert rendered.count(prefix) == 1, rendered
    assert rendered.count(expected_title) == 1, rendered
    assert rendered.count(t(_TITLE)) == 1, rendered


# ── 5. app 文本路径既有去重回归（不得改坏） ─────────────────────────────────


def test_app_text_regression_title_and_link_dedupe() -> None:
    """app（自建应用）文本：标题首行重复仍剥掉、正文已含链接不重复追加。"""
    msg = NotificationMessage(title="收藏成功", body="收藏成功\n详情：https://std.example.com/x")
    msg.link = "https://std.example.com/x"
    text = _channel()._format_app_text(msg)
    assert text == "收藏成功\n详情：https://std.example.com/x", text
    assert text.count("收藏成功") == 1
    assert text.count("https://std.example.com/x") == 1


# ── 6. 其他事件类型走同一文本路径不被破坏 ──────────────────────────────────


@pytest.mark.parametrize(
    ("builder", "payload"),
    [
        (_build_scan_empty_message, {"path": "D:/Standards"}),
        (
            _build_announcement_fetch_complete_message,
            {
                "source": "ahbz",
                "count": 2,
                "gb_count": 1,
                "hb_count": 1,
                "db_count": 0,
                "announcements": [{"title": "公告 A"}, {"title": "公告 B"}],
            },
        ),
    ],
)
def test_other_text_events_not_broken(builder, payload: dict) -> None:
    """scan_empty / announcement_fetch_complete：标题一次、级别行不误插、正文保留。"""
    msg = ensure_body(builder(payload))
    merged = _aggregate(msg)
    text = _channel()._format_app_text(merged)
    assert text.count(merged.title) == 1, f"标题重复:\n{text}"
    assert "⚠️" not in text, f"info 消息不应出现级别行:\n{text}"
    first_body_line = merged.body.splitlines()[0]
    assert first_body_line in text, f"正文首行丢失:\n{text}"
