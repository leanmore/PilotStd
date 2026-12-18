"""0.274.22 六项巡检守护检查的只读数值回归。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from pilotstd.core.db import Database
from pilotstd.monitor.data_reconcile import run_reconcile
from pilotstd.monitor.guard_checks import (
    check_attachment_consistency,
    check_backup_age,
    check_cache_expiry,
    check_directory_wow,
    check_external_terminal,
    check_quarantine_growth,
    collect_guard_checks,
)
from pilotstd.query.cache import CacheRepository

NOW = "2026-12-15T12:00:00+08:00"


class _Cfg:
    def __init__(self, data: dict):
        self._data = data

    def get(self, key, default=None):
        return self._data.get(key, default)


def _touch(path, mtime=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def test_quarantine_growth_counts_week_and_delta(tmp_path) -> None:
    base = tmp_path / "standards" / "_quarantine" / "retention"
    old = base / "old.bak"
    new = base / "new.bak"
    now = datetime.fromisoformat(NOW)
    _touch(old, (now - timedelta(days=10)).timestamp())
    _touch(new, now.timestamp())
    result = check_quarantine_growth(
        str(tmp_path / "standards"),
        now=NOW,
        previous_report={"guard_checks": [{"name": "quarantine_growth", "value": {"files": 1, "bytes": 0}}]},
    )
    assert result["status"] == "ok"
    assert result["value"]["files"] == 2
    assert result["value"]["new_files_7d"] == 1
    assert result["value"]["delta_files_vs_previous"] == 1


def test_attachment_consistency_counts_missing_and_orphan(tmp_path) -> None:
    raw = tmp_path / "announcements"
    _touch(raw / "gb" / "a.pdf")
    _touch(raw / "gb" / "b.bin")
    _touch(raw / "gb" / "x.html")
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        for no, url in (("A", "gb/a.pdf"), ("B", "gb/missing.pdf")):
            db.execute(
                "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url) "
                "VALUES ('s', ?, ?, 't', ?)",
                (no, no, url),
            )
        result = check_attachment_consistency(db, str(tmp_path), now=NOW)
        assert result["status"] == "warning"
        assert result["value"]["files"] == 3
        assert result["value"]["html_files"] == 1
        assert result["value"]["attachment_files"] == 2
        assert result["value"]["referenced_urls"] == 2
        assert result["value"]["missing_referenced"] == 1
        assert result["value"]["orphan_attachments"] == 1
    finally:
        db.close()


def test_attachment_consistency_honors_configured_raw_dir(tmp_path) -> None:
    raw = tmp_path / "custom_attachments"
    _touch(raw / "gb" / "only.pdf")
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        result = check_attachment_consistency(db, str(tmp_path), now=NOW, raw_dir=str(raw))
        assert result["value"]["attachment_files"] == 1
        assert result["value"]["missing_referenced"] == 0
    finally:
        db.close()


def test_directory_wow_counts_delta(tmp_path) -> None:
    root = tmp_path / "standards"
    _touch(root / "A" / "a.pdf")
    _touch(root / "B" / "b.pdf")
    _touch(root / "_quarantine" / "q.bak")
    result = check_directory_wow(
        str(root),
        now=NOW,
        previous_report={
            "guard_checks": [
                {"name": "directory_wow", "value": {"files": 1, "dirs": 1, "top_level_dirs": 1}}
            ]
        },
    )
    assert result["status"] == "ok"
    assert result["value"]["files"] == 2
    assert result["value"]["dirs"] == 2
    assert result["value"]["top_level_dirs"] == 2
    assert result["value"]["delta_files_vs_previous"] == 1
    assert result["value"]["delta_top_level_dirs_vs_previous"] == 1


def test_backup_age_and_warning(tmp_path) -> None:
    db_path = str(tmp_path / "pilotstd.db")
    backup = tmp_path / "backups" / "pilotstd_20261214_100000.bak"
    _touch(backup, (datetime.fromisoformat(NOW) - timedelta(hours=26)).timestamp())
    result = check_backup_age(db_path, now=NOW)
    assert result["value"]["latest"] == backup.name
    assert result["value"]["age_hours"] == 26.0
    assert result["value"]["threshold_hours"] == 192
    assert result["status"] == "ok"


def test_backup_age_warns_after_eight_days(tmp_path) -> None:
    db_path = str(tmp_path / "pilotstd.db")
    backup = tmp_path / "backups" / "pilotstd_20261204_100000.bak"
    _touch(backup, (datetime.fromisoformat(NOW) - timedelta(hours=193)).timestamp())
    result = check_backup_age(db_path, now=NOW)
    assert result["value"]["age_hours"] == 193.0
    assert result["value"]["threshold_hours"] == 192
    assert result["status"] == "warning"


def test_cache_expiry_counts_stale_and_ttl(tmp_path) -> None:
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        CacheRepository(db)
        db.execute(
            "INSERT INTO standard_info_cache (standard_number, source_site, result_json, cached_at, data_state) "
            "VALUES ('GB 1-2020', 'a', '{}', '2026-01-01T00:00:00+08:00', 'fresh')"
        )
        db.execute(
            "INSERT INTO standard_info_cache (standard_number, source_site, result_json, cached_at, data_state) "
            "VALUES ('GB 2-2020', 'a', '{}', '2026-12-10T00:00:00+08:00', 'fresh')"
        )
        db.execute(
            "INSERT INTO standard_info_cache (standard_number, source_site, result_json, cached_at, data_state) "
            "VALUES ('GB 3-2020', 'a', '{}', '2026-12-10T00:00:00+08:00', 'stale')"
        )
        result = check_cache_expiry(db, now=NOW)
        assert result["value"]["total"] == 3
        assert result["value"]["stale"] == 1
        assert result["value"]["expired"] == 2
        assert result["status"] == "warning"
    finally:
        db.close()


def test_external_terminal_reports_files_and_index_leak(tmp_path) -> None:
    inbox = tmp_path / "inbox"
    path = inbox / "_external" / "2026-12-14" / "x.pdf"
    _touch(path)
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status) "
            "VALUES (?, 'GB', 1, 2020, -1, 'x', '现行')",
            (str(path),),
        )
        result = check_external_terminal(db, str(inbox), now=NOW)
        assert result["value"]["files"] == 1
        assert result["value"]["registered"] == 1
        assert result["status"] == "warning"
    finally:
        db.close()


def test_external_terminal_does_not_use_like_wildcard(tmp_path) -> None:
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        # `xexternal` 不应被旧 SQL LIKE '%_external%' 的 `_` 通配符误判为终态路径
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status) "
            "VALUES (?, 'GB', 1, 2020, -1, 'x', '现行')",
            (r"C:\data\xexternal\x.pdf",),
        )
        result = check_external_terminal(db, str(inbox), now=NOW)
        assert result["value"]["registered"] == 0
    finally:
        db.close()


def test_collect_guard_checks_returns_all_six(tmp_path) -> None:
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        result = collect_guard_checks(
            db,
            library_root=str(tmp_path / "standards"),
            inbox_root=str(tmp_path / "inbox"),
            data_dir=str(tmp_path),
            db_path=db.path,
            now=NOW,
        )
        assert [item["name"] for item in result] == [
            "quarantine_growth",
            "attachment_consistency",
            "directory_wow",
            "backup_age",
            "cache_expiry",
            "external_terminal",
        ]
        assert all("value" in item for item in result)
    finally:
        db.close()


def test_run_reconcile_includes_guard_checks(tmp_path) -> None:
    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        cfg = _Cfg({"storage.root_dir": str(tmp_path / "standards"), "storage.inbox_dir": str(tmp_path / "inbox")})
        report = run_reconcile(db=db, cfg=cfg, now=NOW)
        assert report["schema"] == 2
        assert [item["name"] for item in report["guard_checks"]] == [
            "quarantine_growth",
            "attachment_consistency",
            "directory_wow",
            "backup_age",
            "cache_expiry",
            "external_terminal",
        ]
    finally:
        db.close()
