# tests/test_q5_write_consistency.py
"""0.274.15 写侧一致性：站点审计/通知清理/缺件清理/公告事务/dedup 隔离。"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from pilotstd.core.db import Database
from pilotstd.manager.organize.persist_ops import dedup_standard
from pilotstd.monitor.data_reconcile_ops import cleanup_missing_registrations


def test_site_config_save_passes_audit() -> None:
    """V2-15：站点配置保存必须 cfg.save(audit=True)。"""
    src = Path("docker/api/settings.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    found = False
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "put_site":
            segment = ast.get_source_segment(src, node) or ""
            found = "cfg.save(audit=True)" in segment
    assert found


def test_notification_cleanup_writes_audit() -> None:
    """V2-18：通知日志清理写审计（deleted/days）。"""
    from pilotstd.core.notification.manager import NotificationManager
    from tests.fixtures.engine_mock_tree import ConfigStub

    cfg = ConfigStub({"notification.enabled": False, "notification.aggregate_enabled": False})
    db = MagicMock()
    # 0.274.17：清理改为「审计先行」，删前预览从 fetchone 取 count/range
    db.fetchone.return_value = {"c": 2, "min_ts": "2020-01-01T00:00:00", "max_ts": "2020-01-02T00:00:00"}
    db.execute.return_value.rowcount = 2
    mgr = NotificationManager(cfg, db, 1)
    with patch("pilotstd.core.notification._manager_ops.write_audit") as audit:
        assert mgr.ops.cleanup_logs(30) == 2
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "NOTIFICATION_LOG_CLEANUP"
    assert audit.call_args.kwargs["detail"]["deleted"] == 2


def test_missing_cleanup_writes_audit(tmp_path) -> None:
    """V2-14：30 天缺件清理写审计，记录两类删除行数。"""
    db = Database(str(tmp_path / "m.db"))
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status, missing_at)"
        " VALUES ('/x/a.pdf','GB',1,2020,-1,'x','h','现行','2026','1','missing','2020-01-01')"
    )
    with patch("pilotstd.monitor.data_reconcile_ops.write_audit") as audit:
        stats = cleanup_missing_registrations(db)
    assert stats["file_index_cleared"] == 1
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "MISSING_REGISTRATION_CLEANUP"
    assert audit.call_args.kwargs["detail"]["file_index_cleared"] == 1
    db.close_all()


def test_persist_batch_rolls_back_on_cache_failure(tmp_path) -> None:
    """V2-01：cache 写失败时 announcement_record 插入必须回滚。"""
    from pilotstd.announcement.matcher import AnnouncementMatcher

    db = Database(str(tmp_path / "a.db"))
    obj = object.__new__(AnnouncementMatcher)
    obj._db = db
    obj._bulk_insert_records = lambda rows, update_existing=False, conn=None: (
        (conn or db).execute(
            "INSERT INTO announcement_record (source_site,pid,standard_number,fetched_at)"
            " VALUES ('s','p','n','2026-12-12')"
        ),
        (1, 0),
    )[1]
    obj._bulk_upsert_cache = lambda rows, conn=None: (_ for _ in ()).throw(RuntimeError("cache down"))

    try:
        obj._persist_batch([("s", "p", "a", "n")], [("s",)], "2026-12-12", False)
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected RuntimeError")
    assert db.fetchone("SELECT COUNT(*) AS c FROM announcement_record")["c"] == 0
    db.close_all()


def test_dedup_standard_quarantine_and_audit(tmp_path, monkeypatch) -> None:
    """V2-11：dedup 不删文件，移入 _quarantine/dedup/<日期>/并写 DEDUP_QUARANTINE。"""
    root = tmp_path / "standards"
    root.mkdir()
    monkeypatch.setenv("STANDARD_ROOT", str(root))
    old = root / "GB 国家标准" / "GBT 1-2020 旧.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old")
    removed: list[str] = []
    fake_index = SimpleNamespace(
        find_by_standard=lambda *a, **k: [{"file_path": str(old)}],
        remove=lambda p: removed.append(p),
    )
    org = SimpleNamespace(_cfg={"storage.root_dir": str(root)}, _file_index=fake_index)
    parsed = SimpleNamespace(logical_code="GB/T", number=1, year=2020, part=None)

    with patch("pilotstd.manager.organize.persist_ops.write_audit") as audit:
        dedup_standard(org, parsed, str(root / "GB 国家标准" / "GBT 1-2020 新.pdf"))

    assert not old.exists()
    quarantined = list((root / "_quarantine" / "dedup").rglob("*.pdf"))
    assert len(quarantined) == 1 and quarantined[0].read_bytes() == b"old"
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "DEDUP_QUARANTINE"
    assert audit.call_args.kwargs["detail"]["dup_of"].endswith("GBT 1-2020 新.pdf")
    assert removed == [str(old)]

def test_scan_and_index_skips_quarantine(tmp_path, monkeypatch) -> None:
    """scheduled_service 用 path_rules：_quarantine 内文件不扫描、不改 local_path。"""
    from unittest.mock import MagicMock

    from pilotstd.core.db import Database
    from pilotstd.manager.scheduled_service import ScheduledService
    from tests.fixtures.engine_mock_tree import ConfigStub

    root = tmp_path / "standards"
    monkeypatch.setenv("STANDARD_ROOT", str(root))
    qdir = root / "_quarantine" / "dedup" / "20261212"
    qdir.mkdir(parents=True)
    qfile = qdir / "GBT 1-2020 测试.pdf"
    qfile.write_bytes(b"q")
    db = Database(str(tmp_path / "scan.db"))
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('h', 'GB/T', 'x', 1, 'indexed', ?)",
        (str(qfile),),
    )
    svc = object.__new__(ScheduledService)
    svc._cfg = ConfigStub({"storage.root_dir": str(root)})
    svc._parser = MagicMock()
    svc._file_index = SimpleNamespace(db=db)

    result = svc.scan_and_index()

    svc._parser.parse.assert_not_called()
    assert result["indexed"] == 0 and result["skipped"] == 0
    assert db.fetchone("SELECT local_path FROM standards")["local_path"] == str(qfile)
    db.close_all()

def test_announcement_reparse_and_stale_audit_strings() -> None:
    """V2-03/V2-04：重解析与 stale 清理审计动作存在。"""
    src = Path("pilotstd/announce/crawler_service.py").read_text(encoding="utf-8")
    assert "ANNOUNCEMENT_REPARSE" in src
    assert "ANNOUNCEMENT_STALE_CLEANUP" in src


def test_task_enqueue_audits(tmp_path) -> None:
    """V2-13：任务创建写 TASK_ENQUEUE。"""
    from pilotstd.task.models import TaskType
    from pilotstd.task.queue import TaskQueue

    db = Database(str(tmp_path / "q.db"))
    q = TaskQueue(db)
    with patch("pilotstd.task.queue.write_audit") as audit:
        task = q.enqueue(TaskType.SCAN, 2)
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "TASK_ENQUEUE"
    assert audit.call_args.kwargs["detail"]["task_id"] == task.task_id
    db.close_all()


def test_config_migration_audits(tmp_path) -> None:
    """V2-16：配置版本迁移在 save(audit=True) 时写 CONFIG_MIGRATE。"""
    from pilotstd.core.config.manager import ConfigManager

    obj = ConfigManager(str(tmp_path / "config.json"))
    obj._data["meta"] = {}
    obj._migration_from = None
    obj._ensure_config_version()
    with patch("pilotstd.core.audit.write_audit") as audit:
        obj.save(audit=True)
    actions = [c.kwargs["action"] for c in audit.call_args_list]
    assert "CONFIG_MIGRATE" in actions


def test_session_cleanup_audits() -> None:
    """V2-17：过期会话清理写 SESSION_CLEANUP。"""
    from docker.session_store import SessionStore

    store = SessionStore()
    store._store.clear()
    store._store["expired"] = {"expires_at": 0, "user_id": 1}
    with patch("docker.session_store.write_audit") as audit:
        assert store.cleanup_expired() == 1
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "SESSION_CLEANUP"
