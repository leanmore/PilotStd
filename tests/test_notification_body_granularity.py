"""通知正文颗粒度契约（2026-11-29，v0.232.0）。

## 背景

生产 v0.227 只读实测（`notification_log` 近 7 天按事件统计 `body=''`）：
`announce_fetch_summary` 16/16、`announcement_fetch_complete` 16/16、`scan_empty` 14/14、
`scan_complete` 2/2、`auto_backup` 2/2、`notification_delivery_failed` 3/3、
`batch_download_complete` 2/4 —— 构建器把细节放在 `blocks`，`NotificationMessage.body` 为空，
导致「通知日志 / 导出」列没有正文、仅正文的渠道只剩标题。

## 本文件锁定的口径（用户裁定）

- **颗粒度＝正文信息量**：每条高价值通知的 body 必须带「对象 + 计数 + 结果/失败原因 +
  时间窗口」等可操作信息；长列表由 blocks/渠道分段兜底，body 只给摘要 + 前几条明细，≤6 行。
- **防打扰＝同质重复条数**：`notification.suppress_nochange` 只决定「是否发」，不改变「发了什么」；
  聚合后的那一条仍必须保留 counts/明细（否则就是拿颗粒度换条数，本末倒置）。

## 覆盖

1. 表驱动：14 个高价值事件（含 `auto_health_check` 的 `task_execution_failed` 别名形态）
   经**生产构建出口** `NotificationManager._build_message` 产出 body：非空、≥20 字符、≤6 行、
   含关键数字/失败样本。
2. 防打扰不损害颗粒度：开 `suppress_nochange` 后 `scan_empty` 不发、同批 `archive_complete`
   照发且 body 仍含 counts/失败样本；聚合后的 merged body 仍含 counts。
3. 落库回退：`NotificationOps.log` 在 `msg.body` 为空时写入渲染正文（≤6 行 / ≤2000 字符）。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.core.notification._dispatcher import send_event
from pilotstd.core.notification.aggregate_buffer import NotificationAggregator
from pilotstd.core.notification.blocks import TextBlock
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.notification.manager import NotificationManager
from pilotstd.core.notification.renderer_base import (
    MAX_BODY_CHARS,
    MAX_BODY_LINES,
    ensure_body,
    text_body,
    truncate_body,
)

# ════════════════════════════════════════════════════════════════════
# 夹具：不经 DB / 渠道的"生产构建出口"（manager._build_message 只依赖
# `_EVENT_BUILDERS` 与 `_cfg`，故用 __new__ 构造壳即可，不启动渠道）
# ════════════════════════════════════════════════════════════════════


def _build(event_type: str, data: dict) -> NotificationMessage:
    mgr = NotificationManager.__new__(NotificationManager)
    mgr._cfg = {}
    mgr._init_event_builders()
    return mgr._build_message(event_type, data)


# 归档样例（含失败明细，用于多处断言）
ARCHIVE_PAYLOAD = {
    "count": 2,
    "total": 4,
    "success": 2,
    "failed": 2,
    "skipped_exists": 0,
    "elapsed_ms": 3000,
    "failed_items": [
        {
            "standard_number": "GB/T 9-2020",
            "standard_name": "丙",
            "error_type": "network",
            "error_message": "timeout",
        },
        {
            "standard_number": "GB/T 8-2020",
            "standard_name": "丁",
            "error_type": "parse",
            "error_message": "bad",
        },
    ],
    "category_stats": {"国标": 4},
    "directories": ["/lib/GB"],
}

# (用例名, 事件类型, 载荷, body 必须出现的 token)
# token 选择：关键数字 / 失败样本 / 对象名——都是"可操作信息"的最小代表，
# 不用整句中文断言，避免文案微调就红。
_BODY_CASES = [
    (
        "scan_complete",
        "scan_complete",
        {
            "total": 12,
            "success": 10,
            "failed": 2,
            "failed_files": [
                {"path": "/scan/A.pdf", "reason": "无法识别标准号"},
                {"path": "/scan/B.pdf", "reason": "文件损坏"},
            ],
        },
        ["12", "10", "2", "/scan/A.pdf"],
    ),
    (
        "scan_empty",
        "scan_empty",
        {"path": "/data/inbox"},
        ["/data/inbox"],
    ),
    (
        "announcement_fetch_complete",
        "announcement_fetch_complete",
        {
            "count": 2,
            "gb_count": 2,
            "source": "定时",
            "announcements": [
                {"title": "关于批准 GB/T 1-2026 的公告"},
                {"title": "关于废止 GB 2-2019 的公告"},
            ],
        },
        ["2", "定时", "GB/T 1-2026"],
    ),
    (
        "announce_fetch_summary",
        "announce_fetch_summary",
        {
            "total_count": 8,
            "has_error": True,
            "adapters": [
                {"name": "samr_gb", "status": "success", "count": 5},
                {"name": "samr_hb", "status": "success", "count": 3},
                {"name": "samr_db", "status": "error", "error_msg": "timeout"},
            ],
        },
        ["8", "5", "3", "timeout"],
    ),
    # v0.233.0：检查汇总正文改为按口径分行（首行「公告抓取：新增 N 条」+ 分类行），
    # 聚合摘要据此折叠语义段，不再让"总计 0"与"聚合 2 条"混排。
    (
        "announcement_check_complete",
        "announcement_check_complete",
        {
            "source": "手动",
            "total_announcements": 50,
            "gb_count": 30,
            "hb_count": 15,
            "db_count": 5,
            "total_standards": 120,
            "failures": 0,
        },
        ["公告抓取", "新增 50 条", "120"],
    ),
    (
        "standard_first_registered",
        "standard_first_registered",
        {
            "standards": [
                {"number": "GB/T 100-2026", "name": "甲"},
                {"number": "GB/T 200-2026", "name": "乙"},
            ],
            "count": 2,
            "elapsed_ms": 1200,
        },
        ["2", "GB/T 100-2026", "1200"],
    ),
    (
        "archive_complete",
        "archive_complete",
        ARCHIVE_PAYLOAD,
        ["4", "2", "GB/T 9-2020", "3.0"],
    ),
    (
        "batch_download_complete",
        "batch_download_complete",
        {
            "total": 6,
            "success": 3,
            "failed": 2,
            "skipped": 1,
            "elapsed_ms": 6500,
            "details": ["GB/T 1-2020：超时", "GB/T 2-2020：429"],
        },
        ["6", "3", "2", "超时"],
    ),
    (
        "auto_backup",
        "auto_backup",
        {"success": True, "backup_path": "/backup/pilotstd_20261129.db", "size_mb": 12.5},
        ["/backup/pilotstd_20261129.db", "12.5"],
    ),
    # `auto_health_check` 在代码中不是 EventSpec 事件：它是定时任务，
    # 失败时由调度器发 `task_execution_failed`（`_TASK_NAME_KEY_MAP` 含该任务名）。
    # 这里测生产实际事件形态，见 docs/reference/notification-user-guide.md。
    (
        "auto_health_check(alias task_execution_failed)",
        "task_execution_failed",
        {"task_name": "auto_health_check", "error": "连接超时"},
        ["健康检查", "重试"],
    ),
    (
        "notification_delivery_failed",
        "notification_delivery_failed",
        {
            "channel": "telegram",
            "reason": "consecutive",
            "consecutive": 3,
            "samples": 3,
            "failures": 3,
            "error_type": "network",
        },
        ["3", "网络", "Telegram"],
    ),
    (
        "notification_delivery_recovered",
        "notification_delivery_recovered",
        {"channel": "telegram", "failures": 7, "downtime_seconds": 1800},
        ["7", "30", "Telegram"],
    ),
    (
        "defense_probe_alert",
        "defense_probe_alert",
        {
            "alert_count": 2,
            "total": 8,
            "checked_at": "2026-11-29 10:00",
            "sites": [
                {"site": "samr_gb", "error_class": "blocked", "detail": "HTTP 403"},
                {"site": "samr_hb", "error_class": "timeout", "detail": "10s"},
            ],
            "summary": "反爬 1 / 超时 1",
        },
        ["8", "2", "samr_gb", "403"],
    ),
    (
        "data_reconcile_alert",
        "data_reconcile_alert",
        {
            "drift_total": 5,
            "groups": [
                {"key": "file_index_missing_on_disk", "drift": 3},
                {"key": "pending_not_closed", "drift": 2},
            ],
            "db_size_mb": 120.5,
        },
        ["5", "3", "120.5"],
    ),
    (
        "quota_exhausted",
        "quota_exhausted",
        {"site_name": "site_a", "quota_limit": 100, "reset_time": "明天 00:00"},
        ["100", "site_a", "明天"],
    ),
]


@pytest.mark.parametrize(
    ("event_type", "payload", "tokens"),
    [case[1:] for case in _BODY_CASES],
    ids=[case[0] for case in _BODY_CASES],
)
def test_high_value_event_body_has_details(event_type: str, payload: dict, tokens: list[str]) -> None:
    """14 类高价值事件：body 非空、≥20 字符、≤6 行，且含关键数字/失败样本。"""
    msg = _build(event_type, payload)

    assert msg.body.strip(), f"{event_type} body 为空（通知日志/导出将只剩标题）"
    assert len(msg.body) >= 20, f"{event_type} body 信息量不足: {msg.body!r}"
    assert len(msg.body.splitlines()) <= MAX_BODY_LINES, f"{event_type} body 超 6 行:\n{msg.body}"
    missing = [token for token in tokens if token not in msg.body]
    assert not missing, f"{event_type} body 缺关键信息 {missing}:\n{msg.body}"


def test_builder_blocks_and_body_are_consistent() -> None:
    """body 与 blocks 同源（同一构建器产物），不是另写一套文案。"""
    msg = _build("scan_complete", {"total": 3, "success": 3, "failed": 0})
    blocks_text = "\n".join(getattr(b, "text", "") for b in msg.blocks)
    assert msg.body.splitlines()[0] in blocks_text


# ════════════════════════════════════════════════════════════════════
# 2. 防打扰 ≠ 吞细节：suppress_nochange 只影响"是否发"
# ════════════════════════════════════════════════════════════════════


class _Cfg(dict):
    """最小配置替身（`_suppress_nochange` 只读 `.get`）。"""

    def get(self, key, default=None):  # type: ignore[override]
        return dict.get(self, key, default)


def _dispatch_host(cfg: dict):
    """伪宿主：真实 `_build_message` + 捕获 `_do_send`，不实际投递。"""
    shell = NotificationManager.__new__(NotificationManager)
    shell._cfg = cfg
    shell._init_event_builders()
    sent: list[NotificationMessage] = []
    host = SimpleNamespace(
        _local_sink=None,
        _enabled=True,
        _user_id=1,
        _policy=SimpleNamespace(get_channels_for_event=lambda *_a: ["wechat"]),
        _cfg=cfg,
        _build_message=shell._build_message,
        _log=lambda *_a, **_k: 1,
        _do_send=lambda msg, _channels, bypass_aggregation=False: sent.append(msg),
        ops=SimpleNamespace(apply_mapping=lambda *_a, **_k: None),
        _validate_message=lambda *_a, **_k: None,
    )
    return host, sent


def test_suppress_nochange_only_affects_whether_not_content() -> None:
    """静默开启：`scan_empty` 不发；同批 `archive_complete` 照发且 body 细节完整。"""
    host, sent = _dispatch_host({"notification.suppress_nochange": True})

    send_event(host, "scan_empty", {"path": "/data/inbox"})
    assert sent == [], "无变化事件被抑制时不应投递（防打扰只管是否发）"

    send_event(host, "archive_complete", ARCHIVE_PAYLOAD)
    assert len(sent) == 1
    body = sent[0].body
    assert "本批 4 个标准" in body, "被发送的批量消息正文必须仍含 counts"
    assert "GB/T 9-2020" in body, "被发送的批量消息正文必须仍含失败样本"


def test_aggregated_message_body_keeps_counts_and_samples() -> None:
    """聚合（防打扰）后的那一条 body 仍含 counts/失败明细，不被合并吞掉。"""
    received: list[NotificationMessage] = []
    agg = NotificationAggregator(
        lambda msg, _channels: received.append(msg), window_seconds=60.0, batch_size=10
    )
    second = dict(ARCHIVE_PAYLOAD, total=6, success=4, failed=2)

    agg.enqueue(_build("archive_complete", ARCHIVE_PAYLOAD), ["wechat"])
    agg.enqueue(_build("archive_complete", second), ["wechat"])
    agg.flush("archive_complete")

    assert len(received) == 1, "同事件同对象应合并为 1 条"
    merged = received[0]
    assert merged.aggregated_count == 2
    # body 保留每批 counts（这是"聚合不吞摘要"的底线）
    assert "本批 4 个标准" in merged.body, f"聚合后 body 丢了 counts:\n{merged.body}"
    assert "本批 6 个标准" in merged.body, f"聚合后 body 丢了 counts:\n{merged.body}"
    # 失败样本不因聚合丢失：完整明细在合并后的 blocks 里（渠道渲染仍可见），
    # body 只承载摘要 —— 两者合计必须仍有"哪个标准失败"这一可操作信息。
    merged_blocks_text = "\n".join(getattr(b, "text", "") for b in merged.blocks)
    assert "GB/T 9-2020" in merged_blocks_text, "聚合后失败样本不应丢失"


def test_announcement_daily_aggregate_splits_semantic_segments() -> None:
    """公告检查 + 逐站汇总经**日常桶**聚合：按口径分行，不再出现歧义「总计: 0」单行。

    生产实证（2026-11-30，企微）旧文案：
        公告检查完成 / 日常汇总：2 条通知 / 成功 2 · 警告 0 · 失败 0 / • 来源：手动 / • 总计: 0
    —— "2 条通知"（聚合条数）与"总计 0"（公告新增数）混排，被读成"总量 0"。
    本节锁定修复后的端到端输出：标题带来源；正文两段（投递 / 公告抓取）各自带口径；
    公告逐站明细不丢（仍在合并后的 blocks 里）。
    """
    from pilotstd.core.notification._format_utils import format_daily_aggregated

    received: list[NotificationMessage] = []
    agg = NotificationAggregator(
        lambda msg, _channels: received.append(msg), window_seconds=60.0, batch_size=10
    )
    # 日常桶的 formatter 由生产 manager 注册（`register_formatter("daily", ...)`），
    # 这里用同一个函数，避免测试自造第二套摘要逻辑。
    agg.register_formatter("daily", format_daily_aggregated)

    check = _build(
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
    )
    summary = _build(
        "announce_fetch_summary",
        {
            "adapters": [
                {"name": "samr_gb", "status": "success", "count": 0},
                {"name": "samr_hb", "status": "success", "count": 0},
            ],
            "total_count": 0,
            "has_error": False,
        },
    )
    for msg in (check, summary):
        # 生产由 `NotificationOps.apply_mapping()` 回填 notify_event；分组键（日常桶）依赖它。
        msg.notify_event = "user_activity"
        agg.enqueue(msg, ["wechat"])
    agg.flush("daily")

    assert len(received) == 1, "公告检查 + 逐站汇总应合并为日常桶 1 条"
    merged = received[0]
    assert merged.aggregated_count == 2
    assert merged.title == "公告检查完成（来源：手动）", "来源应并入标题，不再单独占正文行"
    body = merged.body
    assert "通知投递：成功 2 · 警告 0 · 失败 0" in body, body
    assert "公告抓取：新增 0 条" in body, body
    assert "总计" not in body, f"不得再出现歧义「总计」行:\n{body}"
    assert len(body.splitlines()) <= MAX_BODY_LINES, body
    # 逐站明细不因摘要折叠而丢失：合并消息仍保留全部条目的 blocks。
    merged_blocks_text = "\n".join(
        getattr(b, "text", "") or f"{getattr(b, 'key', '')}{getattr(b, 'value', '')}"
        for b in merged.blocks
    )
    assert "国标" in merged_blocks_text, merged_blocks_text


# ════════════════════════════════════════════════════════════════════
# 3. 落库回退：msg.body 为空时 notification_log.body 写渲染正文
# ════════════════════════════════════════════════════════════════════

def _ops(tmp_path):
    from pilotstd.core.db import Database
    from pilotstd.core.notification._manager_ops import NotificationOps

    db = Database(str(tmp_path / "notif_body.db"))
    return db, NotificationOps(SimpleNamespace(_db=db))


def test_log_body_falls_back_to_rendered_text(tmp_path) -> None:
    """构建器只填 blocks（body=''）时，落库仍要有正文（否则日志页/导出空白）。"""
    db, ops = _ops(tmp_path)
    try:
        msg = NotificationMessage(
            title="扫描完成",
            blocks=[TextBlock(text="共扫描 3 个文件：识别成功 2 个，无法识别 1 个")],
            event_type="scan_complete",
        )
        assert msg.body == "", "前置条件：模拟历史缺陷形态（只填 blocks）"

        log_id = ops.log("scan_complete", "wechat", msg, "success", "", "2026-11-29T10:00:00")
        assert log_id
        row = db.fetchone("SELECT body FROM notification_log WHERE id = ?", (log_id,))
        assert row and row["body"] == "共扫描 3 个文件：识别成功 2 个，无法识别 1 个"
    finally:
        db.close()


def test_log_body_fallback_is_bounded(tmp_path) -> None:
    """回退正文有上限：≤6 行 / ≤2000 字符（超长明细不得把日志列撑爆）。"""
    db, ops = _ops(tmp_path)
    try:
        msg = NotificationMessage(
            title="超长明细",
            blocks=[TextBlock(text=f"第 {i} 行 " + "x" * 200) for i in range(30)],
            event_type="archive_failed",
        )
        log_id = ops.log("archive_failed", "wechat", msg, "failed", "boom", "2026-11-29T10:00:00")
        row = db.fetchone("SELECT body FROM notification_log WHERE id = ?", (log_id,))
        assert row is not None
        lines = row["body"].splitlines()
        assert len(lines) <= MAX_BODY_LINES
        assert len(row["body"]) <= MAX_BODY_CHARS
        assert "另有" in row["body"], "截断必须显式告知还有多少行，不能静默丢"
    finally:
        db.close()


# ════════════════════════════════════════════════════════════════════
# 4. helper 自身边界（空 blocks / 显式 body / 截断）
# ════════════════════════════════════════════════════════════════════


def test_text_body_falls_back_to_title_when_no_blocks() -> None:
    msg = NotificationMessage(title="仅有标题的事件")
    assert text_body(msg) == "仅有标题的事件"


def test_ensure_body_preserves_existing_business_body() -> None:
    """构建器已显式给的 body 不被 blocks 覆盖（保留业务口径）。"""
    msg = NotificationMessage(
        title="T", body="业务正文", blocks=[TextBlock(text="块内容")]
    )
    ensure_body(msg)
    assert msg.body == "业务正文"


def test_truncate_body_collapses_blank_lines() -> None:
    """块间空行不进 6 行预算：否则真正的明细行会被挤掉。"""
    assert truncate_body("a\n\nb\n\nc") == "a\nb\nc"
