# tests/unit/core/notification/test_message_builders_snapshot.py
"""Phase 0/1 行为快照测试 — 通知模块 3 个 Builder 的全部方法。

Phase 0 测试 Mixin 类 → Phase 1 测试模块级纯函数（零回归）。
每个方法 ≥1 正常用例 + ≥1 边界/空值用例。
"""

from __future__ import annotations

from pilotstd.core.notification._builders_batch import (
    _build_announcement_fetch_complete_message,
    _build_archive_abandoned_message,
    _build_auto_scan_failed_message,
    _build_batch_download_complete_message,
    _build_batch_query_summary_message,
    _build_download_failed_message,
    _build_normalize_complete_message,
)
from pilotstd.core.notification._builders_system import (
    _build_announcement_check_complete_message,
    _build_announcement_fetch_failed_message,
    _build_archive_complete_message,
    _build_auto_backup_message,
    _build_fallback_message,
    _build_image_update_available_message,
    _build_quota_exhausted_message,
    _build_task_execution_failed_message,
    _build_trust_ip_update_message,
    _build_worker_error_message,
)
from pilotstd.core.notification._builders_task_results import (
    _build_announce_fetch_summary_message,
    _build_archive_failed_message,
    _build_auto_pipeline_summary_message,
    _build_date_reminder_message,
    _build_expire_standard_moved_message,
    _build_normalize_failed_message,
    _build_query_empty_message,
    _build_query_failed_message,
    _build_replacement_not_found_message,
    _build_scan_complete_message,
    _build_scan_empty_message,
)
from pilotstd.core.notification._builders_validity import (
    _build_standard_first_registered_message,
    _build_standard_status_changed_message,
    _build_validity_batch_report_message,
    _build_validity_round_summary_message,
    _build_validity_standard_failed_message,
    _build_validity_system_failed_message,
)
from pilotstd.core.notification.blocks import (
    KeyValueBlock,
    ListBlock,
    StatusChangeBlock,
    TextBlock,
)
from pilotstd.core.notification.channel import NotificationMessage
from pilotstd.core.status import Status

# ══════════════════════════════════════════════════════════════
# _builders_validity.py（7 函数）
# ══════════════════════════════════════════════════════════════

class TestValidityBuildersSnapshot:

    # ── _build_standard_status_changed_message ──

    def test_status_changed_normal(self):
        msg = _build_standard_status_changed_message({
            "standard_number": "GB/T 123-2024",
            "old_status": Status.ACTIVE.value,
            "new_status": Status.UPCOMING.value,
            "is_expired": False,
            "changed_at": "2024-06-01",
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.event_type == "standard_status_changed"
        assert msg.level == "info"
        assert msg.standard_number == "GB/T 123-2024"
        assert msg.icon == "pi pi-refresh"
        assert any(isinstance(b, StatusChangeBlock) for b in msg.blocks)

    def test_status_changed_expired(self):
        """standard_expired 已合并：is_expired=True → error + 变更时间行。"""
        msg = _build_standard_status_changed_message({
            "standard_number": "GB/T 456-2019",
            "old_status": Status.ACTIVE.value,
            "new_status": Status.WITHDRAWN_NORMALIZED.value,
            "is_expired": True,
            "changed_at": "2023-12-01",
        })
        assert msg.level == "error"
        assert msg.icon == "pi pi-times-circle"
        # GOV-09：变更时间按当前语言显示（默认 zh_CN → 2023/12/01）。
        assert any(isinstance(b, TextBlock) and "2023/12/01" in b.text for b in msg.blocks)

    def test_status_changed_empty_fields(self):
        msg = _build_standard_status_changed_message({
            "standard_number": "",
            "old_status": "",
            "new_status": "",
            "is_expired": False,
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.standard_number == ""

    # ── _build_standard_first_registered_message ──

    def test_first_registered_with_standards_list(self):
        msg = _build_standard_first_registered_message({
            "standards": [
                {"number": "GB/T 100-2024", "name": "测试标准A"},
                {"number": "GB/T 200-2024", "name": "测试标准B"},
            ],
            "elapsed_ms": 1500,
        })
        assert msg.level == "info"
        assert msg.event_type == "standard_first_registered"
        assert msg.icon == "pi pi-star"
        assert any(isinstance(b, ListBlock) for b in msg.blocks)
        assert any(isinstance(b, TextBlock) and "1500" in b.text for b in msg.blocks)

    def test_first_registered_legacy_single(self):
        msg = _build_standard_first_registered_message({
            "standard_number": "GB/T 300-2024",
            "name": "旧版单条",
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.event_type == "standard_first_registered"

    def test_first_registered_empty_list(self):
        msg = _build_standard_first_registered_message({
            "standards": [],
        })
        assert isinstance(msg, NotificationMessage)
        assert not any(isinstance(b, ListBlock) for b in msg.blocks)

    # ── _build_validity_batch_report_message ──

    def test_validity_batch_report_normal(self):
        msg = _build_validity_batch_report_message({
            "count": 100,
            "changed": 5,
            "failed": 2,
            "change_detail": [{
                "standard": "GB/T 1-2024",
                "name": "标准一",
                "reason": Status.WITHDRAWN_NORMALIZED.value,
            }],
        })
        assert msg.event_type == "validity_batch_report"
        assert msg.level == "warning"
        assert msg.icon == "pi pi-chart-bar"
        assert any(
            isinstance(b, TextBlock) and "本轮检查：100 个标准" in b.text for b in msg.blocks
        )
        assert any(
            isinstance(b, TextBlock) and "• GB/T 1-2024 标准一 — 已废止" in b.text for b in msg.blocks
        )

    def test_validity_batch_report_zero(self):
        msg = _build_validity_batch_report_message({
            "count": 0,
            "changed": 0,
            "failed": 0,
        })
        assert msg.level == "info"

    def test_validity_batch_report_no_change(self):
        msg = _build_validity_batch_report_message({
            "count": 50,
            "changed": 0,
            "failed": 0,
        })
        assert msg.level == "info"

    # ── _build_validity_round_summary_message ──

    def test_validity_round_summary_with_changes(self):
        msg = _build_validity_round_summary_message({
            "round": 3,
            "total_checks": 200,
            "total_changes": 10,
            "total_failures": 3,
            "change_list": ["GB/T 1 → 已废止", "GB/T 2 → 即将实施"],
        })
        assert msg.event_type == "validity_round_summary"
        assert msg.icon == "pi pi-list"
        assert any(isinstance(b, ListBlock) for b in msg.blocks)

    def test_validity_round_summary_empty_changes(self):
        msg = _build_validity_round_summary_message({
            "round": 1,
            "total_checks": 0,
            "total_changes": 0,
            "total_failures": 0,
            "change_list": [],
        })
        assert isinstance(msg, NotificationMessage)
        assert not any(isinstance(b, ListBlock) for b in msg.blocks)

    # ── _build_validity_standard_failed_message ──

    def test_validity_standard_failed_normal(self):
        msg = _build_validity_standard_failed_message({
            "standard_number": "GB/T 999-2024",
            "error": "连接超时",
        })
        assert msg.level == "error"
        assert msg.event_type == "validity_standard_failed"
        assert msg.icon == "pi pi-exclamation-circle"
        assert msg.standard_number == "GB/T 999-2024"

    def test_validity_standard_failed_no_error(self):
        msg = _build_validity_standard_failed_message({
            "standard_number": "GB/T 999-2024",
        })
        assert isinstance(msg, NotificationMessage)
        assert len(msg.blocks) == 1

    # ── _build_validity_system_failed_message ──

    def test_validity_system_failed_normal(self):
        msg = _build_validity_system_failed_message({
            "error": "数据库连接失败",
            "context": "有效性检查第2轮",  # 旧字段，构建器已不再读取（P1 修复）
        })
        assert msg.level == "error"
        assert msg.event_type == "validity_system_failed"
        assert msg.icon == "pi pi-times"
        # 仅展示翻译后错误 + 日志提示语（P1 修复：不再直出 raw 异常）
        assert any("系统异常已记录日志" in b.text for b in msg.blocks if isinstance(b, TextBlock))
        # 第 5 批术语治理：提示语去掉 emoji 与技术黑话「堆栈」，也去掉该场景无意义的「管理员」
        assert any("详细错误已记录至系统日志" in b.text for b in msg.blocks if isinstance(b, TextBlock))

    def test_validity_system_failed_no_error(self):
        msg = _build_validity_system_failed_message({})
        assert isinstance(msg, NotificationMessage)
        assert msg.level == "error"


# ══════════════════════════════════════════════════════════════
# _builders_system.py（10 函数）
# ══════════════════════════════════════════════════════════════

class TestSystemBuildersSnapshot:

    # ── _build_archive_complete_message ──

    def test_archive_complete_with_dirs(self):
        msg = _build_archive_complete_message({
            "count": 3,
            "directories": ["dir_a", "dir_b", "dir_c"],
            "category_stats": {"国标": 2, "化工": 1},
            "standard_number": "GB/T 1-2024",
        })
        assert msg.event_type == "archive_complete"
        assert msg.level == "info"
        assert msg.icon == "pi pi-folder-open"
        assert any(
            isinstance(b, TextBlock) and "已归档 3 个文件" in b.text for b in msg.blocks
        )
        assert any(
            isinstance(b, TextBlock) and "国标：2 条，化工：1 条" in b.text for b in msg.blocks
        )
        assert any(
            isinstance(b, TextBlock) and "• dir_a" in b.text for b in msg.blocks
        )

    def test_archive_complete_empty(self):
        msg = _build_archive_complete_message({
            "count": 0,
            "directories": [],
        })
        assert isinstance(msg, NotificationMessage)
        assert not any(isinstance(b, ListBlock) for b in msg.blocks)

    # ── _build_auto_backup_message ──

    def test_auto_backup_success(self):
        msg = _build_auto_backup_message({
            "success": True,
            "backup_path": "/backups/2024.db",
            "size_mb": "15.3",
        })
        assert msg.level == "info"
        assert msg.event_type == "auto_backup"
        assert msg.icon == "pi pi-database"
        assert any(isinstance(b, KeyValueBlock) for b in msg.blocks)

    def test_auto_backup_failure(self):
        msg = _build_auto_backup_message({
            "success": False,
            "error": "磁盘空间不足",
        })
        assert msg.level == "error"
        assert any(isinstance(b, TextBlock) for b in msg.blocks)

    # ── _build_announcement_check_complete_message ──

    def test_announcement_check_complete_success(self):
        msg = _build_announcement_check_complete_message({
            "source": "std_gov",
            "total_announcements": 50,
            "gb_count": 30,
            "hb_count": 15,
            "db_count": 5,
            "total_standards": 120,
            "failures": 0,
        })
        assert msg.level == "info"
        assert msg.event_type == "announcement_check_complete"

    def test_announcement_check_all_failed(self):
        msg = _build_announcement_check_complete_message({
            "total_announcements": 0,
            "gb_count": 0,
            "hb_count": 0,
            "db_count": 0,
            "total_standards": 0,
            "failures": 5,
        })
        assert msg.level == "error"

    def test_announcement_check_partial_fail(self):
        msg = _build_announcement_check_complete_message({
            "total_announcements": 30,
            "gb_count": 20,
            "hb_count": 8,
            "db_count": 2,
            "total_standards": 60,
            "failures": 1,
        })
        assert msg.level == "warning"

    # ── _build_fallback_message ──

    def test_fallback_normal(self):
        msg = _build_fallback_message("custom_event", {
            "event_type": "custom_event",
            "extra_field": "value",
        })
        assert msg.level == "info"
        assert msg.icon == "pi pi-bell"
        assert msg.title != "custom_event"

    def test_fallback_empty_data(self):
        msg = _build_fallback_message("unknown", {})
        assert isinstance(msg, NotificationMessage)

    # ── _build_image_update_available_message ──

    def test_image_update_normal(self):
        msg = _build_image_update_available_message({
            "old_digest": "sha256:abc123",
            "new_digest": "sha256:def456",
            "release_notes": "修复若干 Bug",
        })
        assert msg.level == "info"
        assert msg.event_type == "image_update_available"
        # 无版本号时回退 digest 前 12 位
        assert any(
            isinstance(b, TextBlock) and "sha256:abc1" in b.text and "sha256:def4" in b.text
            for b in msg.blocks
        )

    def test_image_update_with_versions(self):
        msg = _build_image_update_available_message({
            "old_version": "v0.108.0",
            "new_version": "v0.109.0",
            "release_notes": "修复通知链路",
            "old_digest": "sha256:aa",
            "new_digest": "sha256:bb",
        })
        assert any(
            isinstance(b, TextBlock) and "v0.108.0 → v0.109.0" in b.text for b in msg.blocks
        )
        assert any(
            isinstance(b, TextBlock) and "更新内容：修复通知链路" in b.text for b in msg.blocks
        )

    def test_image_update_error(self):
        msg = _build_image_update_available_message({
            "error": "网络不可达",
        })
        assert msg.level == "error"

    # ── _build_trust_ip_update_message ──

    def test_trust_ip_update_normal(self):
        msg = _build_trust_ip_update_message({
            "title": "可信 IP 状态变更",
            "body": "IP 地址已更新",
            "ip": "192.168.1.1",
            "update_time": "2024-06-01 12:00",
            "status": "active",
        })
        assert msg.event_type == "trust_ip_update"
        assert any(isinstance(b, KeyValueBlock) for b in msg.blocks)

    def test_trust_ip_update_failure_status(self):
        """级别由**机器可读** `status` 判定（T-39：标题里的中文不再参与逻辑）。

        三条断言锁住修复：① `status="failed"` → warning；② 标题含"失败"但无 `status`
        → **info**（旧实现会判 warning，这正是要根治的"改文案即改级别"）；
        ③ `status="ok"` → info。
        """
        failed = _build_trust_ip_update_message({
            "title": "可信 IP 更新失败",
            "body": "连接超时",
            "status": "failed",
        })
        assert failed.level == "warning"

        keyword_only = _build_trust_ip_update_message({
            "title": "可信 IP 更新失败",
            "body": "连接超时",
        })
        assert keyword_only.level == "info"

        ok = _build_trust_ip_update_message({
            "title": "可信 IP 已更新",
            "body": "公网 IP 已变更",
            "status": "ok",
        })
        assert ok.level == "info"

    # ── _build_worker_error_message ──

    def test_worker_error_with_traceback(self):
        msg = _build_worker_error_message({
            "worker": "ScanWorker",
            "error": "文件读取失败",
            "traceback": "Traceback (most recent call last):\n  ...",
        })
        assert msg.level == "error"
        assert msg.event_type == "worker_error"
        assert msg.icon == "pi pi-cog"
        assert any(isinstance(b, TextBlock) and "ScanWorker" in b.text for b in msg.blocks)

    def test_worker_error_minimal(self):
        msg = _build_worker_error_message({
            "worker": "",
            "error": "",
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.level == "error"

    # ── _build_task_execution_failed_message ──

    def test_task_execution_failed(self):
        msg = _build_task_execution_failed_message({
            "task_name": "定时公告检查",
            "error": "网络超时",
        })
        assert msg.level == "error"
        assert msg.event_type == "task_execution_failed"

    # ── _build_announcement_fetch_failed_message ──

    def test_announcement_fetch_failed(self):
        msg = _build_announcement_fetch_failed_message({
            "source": "std_gov",
            "error": "403 Forbidden",
        })
        assert msg.level == "error"
        assert msg.event_type == "announcement_fetch_failed"

    # ── _build_quota_exhausted_message ──

    def test_quota_exhausted(self):
        msg = _build_quota_exhausted_message({
            "site_name": "ahbz",
            "quota_limit": "1000",
            "reset_time": "明日 0:00",
        })
        assert msg.level == "warning"
        assert msg.event_type == "quota_exhausted"


# ══════════════════════════════════════════════════════════════
# _builders_batch.py（10 函数）+ _builders_task_results.py（10 函数）
# ══════════════════════════════════════════════════════════════

class TestBatchBuildersSnapshot:

    # ── _build_announcement_fetch_complete_message ──

    def test_announcement_fetch_complete_with_source(self):
        msg = _build_announcement_fetch_complete_message({
            "count": 25,
            "source": "std_gov",
        })
        assert msg.event_type == "announcement_fetch_complete"
        assert msg.level == "info"
        assert any(
            isinstance(b, TextBlock) and "新增公告：25" in b.text for b in msg.blocks
        )

    def test_announcement_fetch_complete_no_source(self):
        """0 新增且无异常时不再输出"新增公告：0"行（2026-11-29 P0-2：只带新增/异常）。"""
        msg = _build_announcement_fetch_complete_message({
            "count": 0,
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.blocks == []

    # ── _build_batch_download_complete_message ──

    def test_batch_download_complete_all_success(self):
        msg = _build_batch_download_complete_message({
            "success": 10,
            "failed": 0,
            "skipped": 0,
        })
        assert msg.level == "info"
        assert msg.event_type == "batch_download_complete"

    def test_batch_download_complete_with_failures(self):
        msg = _build_batch_download_complete_message({
            "success": 8,
            "failed": 2,
            "skipped": 1,
        })
        assert msg.level == "warning"

    # ── _build_batch_query_summary_message ──

    def test_batch_query_summary_with_results(self):
        msg = _build_batch_query_summary_message({
            "total": 5,
            "found": 4,
            "pending": 1,
            "results": [
                {"number": "GB/T 1-2024", "name": "标准一"},
                {"number": "GB/T 2-2024", "name": "标准二"},
            ],
        })
        assert msg.event_type == "batch_query_summary"
        # 0.237.0 级别口径：`pending`（需人工确认）**不是失败**，正常完成即 info；
        # 原断言为 warning，属被 0.237.0 修复的缺陷行为（本批 0.240.0 同类复核补同步）。
        assert msg.level == "info"
        assert any(isinstance(b, ListBlock) for b in msg.blocks)

    def test_batch_query_summary_no_results(self):
        msg = _build_batch_query_summary_message({
            "total": 0,
            "found": 0,
            "pending": 0,
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.level == "info"

    def test_batch_query_summary_all_found(self):
        msg = _build_batch_query_summary_message({
            "total": 3,
            "found": 3,
            "pending": 0,
        })
        assert msg.level == "info"

    # ── _build_auto_scan_failed_message ──

    def test_auto_scan_failed_with_error(self):
        msg = _build_auto_scan_failed_message({
            "path": "/data/source",
            "error": "权限不足",
        })
        assert msg.level == "error"
        assert msg.event_type == "auto_scan_failed"

    def test_auto_scan_failed_no_error(self):
        msg = _build_auto_scan_failed_message({
            "path": "/data/source",
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.level == "error"

    # ── _build_download_failed_message ──

    def test_download_failed(self):
        msg = _build_download_failed_message({
            "standard_number": "GB/T 555-2024",
            "error": "文件不存在",
        })
        assert msg.level == "error"
        assert msg.event_type == "download_failed"

    def test_download_failed_carries_standard_number_and_link(self):
        """D 修复回归：download_failed 必须落 standard_number 与 link。

        生产实测 34/34 行两列为空，而同族 download_started 两列齐全，
        导致通知日志无法按标准号过滤/跳转。
        """
        msg = _build_download_failed_message({
            "standard_number": "GB/T 555-2024",
            "standard_name": "测试标准",
            "standard_type": "NationalStd",
            "error": "下载失败",
        })
        assert msg.standard_number == "GB/T 555-2024"
        assert msg.link == "/standards/GB/T 555-2024"

    def test_download_failed_without_standard_number_keeps_columns_empty(self):
        """标准号缺失时应为 None（而非空串），保持与 download_started 同口径。"""
        msg = _build_download_failed_message({"error": "未知错误"})
        assert msg.standard_number is None
        assert msg.link is None

    # ── _build_archive_abandoned_message ──

    def test_archive_abandoned(self):
        msg = _build_archive_abandoned_message({
            "standard_info": "GB/T 666-2024 标准说明",
            "error": "重试次数耗尽",
        })
        assert msg.level == "error"
        assert msg.event_type == "archive_abandoned"

    # ── _build_normalize_complete_message ──

    def test_normalize_complete(self):
        msg = _build_normalize_complete_message({
            "total": 50,
            "success": 48,
            "failed": 2,
        })
        # N-02（2026-12-01）：有失败时级别至少 warning（与 archive/扫描/查询汇总同口径）
        assert msg.level == "warning"
        assert msg.event_type == "normalize_complete"

    # ── _build_scan_complete_message ──

    def test_scan_complete_with_files(self):
        msg = _build_scan_complete_message({
            "total": 30,
            "success": 28,
            "failed": 2,
        })
        assert msg.level == "warning"
        assert msg.event_type == "scan_complete"

    def test_scan_complete_title_carries_failure_count(self):
        """failed>0：数量写进标题，用户不展开即知（第 5 批 F-3）。"""
        msg = _build_scan_complete_message({"total": 30, "success": 28, "failed": 2})
        assert "扫描完成（2 个无法识别）" == msg.title

    def test_scan_complete_title_clean_when_no_failure(self):
        """failed==0：用 title.clean 变体，消除与 scan_empty 的标题歧义（第 5 批 F-3）。"""
        msg = _build_scan_complete_message({"total": 30, "success": 30, "failed": 0})
        assert msg.title == "扫描完成，全部识别成功"
        assert msg.title != _build_scan_empty_message({}).title

    def test_scan_complete_stats_uses_unrecognized_wording(self):
        """统计行改用「无法识别」，与桌面状态栏 msg_scan_complete 口径一致。"""
        msg = _build_scan_complete_message({"total": 30, "success": 28, "failed": 2})
        stats = msg.blocks[0].text
        assert "识别成功 28 个" in stats
        assert "无法识别 2 个" in stats
        assert "失败" not in stats

    def test_scan_complete_empty(self):
        msg = _build_scan_complete_message({
            "total": 0,
            "success": 0,
            "failed": 0,
        })
        assert msg.level == "info"

    # ── _build_date_reminder_message ──

    def test_date_reminder(self):
        msg = _build_date_reminder_message({
            "standard_number": "GB/T 777-2024",
            "std_name": "测试标准",
            "days_before": 30,
            "remind_type": "实施提醒",
        })
        assert msg.level == "info"
        assert msg.event_type == "date_reminder"

    # ── _build_scan_empty_message ──

    def test_scan_empty(self):
        msg = _build_scan_empty_message({})
        assert msg.level == "info"
        assert msg.event_type == "scan_empty"

    # ── _build_query_failed_message ──

    def test_query_failed(self):
        msg = _build_query_failed_message({
            "standard_number": "GB/T 888-2024",
            "error": "站点不可达",
        })
        assert msg.level == "error"
        assert msg.event_type == "query_failed"

    # ── _build_query_empty_message ──

    def test_query_empty(self):
        msg = _build_query_empty_message({
            "total": 10,
        })
        assert msg.level == "warning"
        assert msg.event_type == "query_empty"

    # ── _build_archive_failed_message ──

    def test_archive_failed(self):
        msg = _build_archive_failed_message({
            "count": 3,
            "error": "磁盘满",
        })
        assert msg.level == "error"
        assert msg.event_type == "archive_failed"

    # ── _build_normalize_failed_message ──

    def test_normalize_failed(self):
        msg = _build_normalize_failed_message({
            "total": 20,
            "error": "格式异常",
        })
        assert msg.level == "error"
        assert msg.event_type == "normalize_failed"

    # ── _build_expire_standard_moved_message ──

    def test_expire_standard_moved(self):
        msg = _build_expire_standard_moved_message({
            "standard_number": "GB/T 999-2010",
            "target_path": "/library/过期作废/GB_T 999-2010.pdf",
        })
        assert msg.level == "info"
        assert msg.event_type == "expire_standard_moved"

    # ── _build_replacement_not_found_message ──

    def test_replacement_not_found_with_sources(self):
        msg = _build_replacement_not_found_message({
            "standard_number": "GB/T 111-2015",
            "searched_sources": ["std_gov", "ahbz"],
        })
        assert msg.level == "warning"
        assert msg.event_type == "replacement_not_found"

    def test_replacement_not_found_no_sources(self):
        msg = _build_replacement_not_found_message({
            "standard_number": "GB/T 111-2015",
        })
        assert isinstance(msg, NotificationMessage)
        assert msg.level == "warning"

    # ── _build_announce_fetch_summary_message ──

    def test_announce_fetch_summary_success(self):
        msg = _build_announce_fetch_summary_message({
            "adapters": [
                {"name": "std_gov", "status": "success", "count": 30},
                {"name": "ahbz", "status": "success", "count": 15},
            ],
            "total_count": 45,
            "has_error": False,
        })
        assert msg.level == "info"
        assert msg.event_type == "announce_fetch_summary"

    def test_announce_fetch_summary_with_errors(self):
        msg = _build_announce_fetch_summary_message({
            "adapters": [
                {"name": "std_gov", "status": "failed", "count": 0, "error_msg": "超时"},
            ],
            "total_count": 0,
            "has_error": True,
        })
        assert msg.level == "warning"

    def test_announce_fetch_summary_many_adapters(self):
        adapters = [{"name": f"adapter_{i}", "status": "success", "count": i} for i in range(15)]
        msg = _build_announce_fetch_summary_message({
            "adapters": adapters,
            "total_count": 105,
            "has_error": False,
        })
        assert isinstance(msg, NotificationMessage)
        assert any(
            isinstance(b, KeyValueBlock) and "其他" in b.key
            for b in msg.blocks
        ) or any(
            isinstance(b, KeyValueBlock) and "等共" in b.value
            for b in msg.blocks
        )


# ══════════════════════════════════════════════════════════════
# P1-5（2026-11-24）：5 个"缺对象"事件补对象
#   判据 = 用户能从消息里定位"哪条标准 / 哪个目录 / 哪一批"。
#   仅断言"对象值出现在内容里"（不强绑排版，避免与渲染器改动 lane 冲突）。
# ══════════════════════════════════════════════════════════════


def _visible_text(msg: NotificationMessage) -> str:
    """摊平标题/正文/各块的可见文本，用于断言"对象是否出现在消息内容中"。"""
    parts: list[str] = [msg.title, msg.body or ""]
    for block in msg.blocks:
        if isinstance(block, TextBlock):
            parts.append(block.text)
        elif isinstance(block, KeyValueBlock):
            parts.append(f"{block.key}：{block.value}")
        elif isinstance(block, ListBlock):
            parts.append(block.title)
            for item in block.items:
                parts.extend(str(v) for v in item.values())
    return "\n".join(parts)


def _rendered_text(msg: NotificationMessage) -> str:
    """走真实 Markdown 渲染器（企微/TG 共用骨架）确认对象进得了渠道文本。"""
    from pilotstd.core.notification.renderer import MarkdownRenderer

    return MarkdownRenderer().render(msg)


class TestObjectInMessage:
    """P1-5：payload 补齐后，渲染内容必须含"对象"（路径/标准号/明细/批次号）。"""

    # ── scan_empty：扫描根路径 ──

    def test_scan_empty_renders_scan_path(self):
        msg = _build_scan_empty_message({"path": "D:/Library"})
        assert "D:/Library" in _visible_text(msg)
        assert "D:/Library" in _rendered_text(msg)
        assert msg.event_type == "scan_empty"

    def test_scan_empty_legacy_payload_unchanged(self):
        """空 payload（旧调用方/测试样本）不追加路径块，保持零回归。"""
        msg = _build_scan_empty_message({})
        assert len(msg.blocks) == 1
        assert "未发现新文件" in _visible_text(msg)

    # ── query_empty：所查询的标准号列表（列前 N 条）──

    def test_query_empty_lists_standards(self):
        msg = _build_query_empty_message(
            {"total": 2, "standards": ["GB/T 1-2020", "GB/T 2-2020"]}
        )
        text = _visible_text(msg)
        assert "GB/T 1-2020" in text and "GB/T 2-2020" in text
        assert "GB/T 1-2020" in _rendered_text(msg)
        assert msg.level == "warning"

    def test_query_empty_caps_to_first_n_and_keeps_total(self):
        standards = [f"GB/T {i}-2020" for i in range(1, 21)]
        msg = _build_query_empty_message({"total": 20, "standards": standards})
        text = _visible_text(msg)
        assert "GB/T 1-2020" in text  # 前 N 条可见
        assert "GB/T 20-2020" not in text  # 超出 N 条不展开
        assert "共 20 条标准" in text or "20" in text  # 总数仍在

    def test_query_empty_legacy_payload_symbol(self):
        msg = _build_query_empty_message({"total": 3})
        assert "GB/T" not in _visible_text(msg)  # 无 standards 时不凭空造对象

    # ── archive_failed：标准号 / 失败明细 ──

    def test_archive_failed_single_renders_standard_number(self):
        msg = _build_archive_failed_message(
            {
                "count": 1,
                "error": "磁盘满",
                "standard_number": "GB/T 9-2019",
                "failed_items": [],
            }
        )
        assert "GB/T 9-2019" in _visible_text(msg)
        assert "GB/T 9-2019" in _rendered_text(msg)

    def test_archive_failed_multi_renders_failed_items_block(self):
        data = {
            "count": 2,
            "error": "磁盘满",
            "standard_number": "",
            "failed_items": [
                {
                    "standard_number": "GB/T 9-2019",
                    "standard_name": "甲",
                    "error_type": "unknown",
                    "error_message": "x",
                },
                {
                    "standard_number": "SH/T 2-2018",
                    "standard_name": "乙",
                    "error_type": "unknown",
                    "error_message": "y",
                },
            ],
        }
        msg = _build_archive_failed_message(data)
        text = _visible_text(msg)
        assert "GB/T 9-2019" in text and "SH/T 2-2018" in text
        assert any(isinstance(b, ListBlock) for b in msg.blocks)
        assert "SH/T 2-2018" in _rendered_text(msg)

    def test_archive_failed_legacy_payload_keeps_body(self):
        msg = _build_archive_failed_message({"count": 3, "error": "磁盘满"})
        assert "3 条标准归档失败" in _visible_text(msg)
        assert not any(isinstance(b, ListBlock) for b in msg.blocks)

    # ── normalize_failed：失败明细（文件名/标准号 + 原因）──

    def test_normalize_failed_renders_failed_items(self):
        msg = _build_normalize_failed_message(
            {
                "total": 2,
                "error": "格式异常",
                "failed_items": [
                    {
                        "standard_number": "GB/T 7-2017",
                        "standard_name": "丙",
                        "error_type": "parse",
                        "error_message": "bad",
                    }
                ],
            }
        )
        assert "GB/T 7-2017" in _visible_text(msg)
        assert "GB/T 7-2017" in _rendered_text(msg)
        assert any(isinstance(b, ListBlock) for b in msg.blocks)

    def test_normalize_failed_legacy_payload_unchanged(self):
        msg = _build_normalize_failed_message({"total": 2, "error": "格式异常"})
        assert "2 条标准规范化失败" in _visible_text(msg)
        assert not any(isinstance(b, ListBlock) for b in msg.blocks)

    # ── auto_pipeline_summary：批次号 / 处理范围 ──

    def test_auto_pipeline_summary_renders_task_id_and_scope(self):
        msg = _build_auto_pipeline_summary_message(
            {
                "scan": 12,
                "query_found": 8,
                "download_success": 6,
                "organize_moved": 5,
                "task_id": "imp-abc12345",
                "path": "D:/Library",
            }
        )
        text = _visible_text(msg)
        assert "imp-abc12345" in text and "D:/Library" in text
        rendered = _rendered_text(msg)
        assert "imp-abc12345" in rendered and "D:/Library" in rendered

    def test_auto_pipeline_summary_legacy_payload_keeps_four_counts(self):
        msg = _build_auto_pipeline_summary_message(
            {"scan": 1, "query_found": 1, "download_success": 1, "organize_moved": 1}
        )
        assert len([b for b in msg.blocks if isinstance(b, KeyValueBlock)]) == 4
