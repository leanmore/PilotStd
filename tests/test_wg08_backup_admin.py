"""WG-08 受管备份：统一backups目录、退出/手动命名、旧根只读不可恢复、真实恢复与安全备份。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.manager import backup_admin as ba


def _seed(tmp_path):
    db_path = str(tmp_path / "pilotstd.db")
    db = Database(db_path)
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES(1,'announcement_gb','p','A-1','原始公告','2020-01-01','completed',"
        "'2020-01-01','2020-01-01')"
    )
    return db_path, db


def test_manual_and_exit_backups_go_to_managed_dir_without_touching_legacy(tmp_path):
    db_path, db = _seed(tmp_path)
    try:
        legacy = db_path + ".bak"
        Path(legacy).write_bytes(b"legacy-root-do-not-modify")
        manual = ba.create_managed_backup(db)
        exit_path = ba.create_exit_backup(db)
        assert os.path.dirname(manual) == ba.managed_backup_dir(db_path) == os.path.dirname(exit_path)
        assert os.path.basename(manual).startswith("pilotstd_manual_") and os.path.basename(exit_path).startswith(
            "pilotstd_exit_"
        )
        assert os.path.isfile(manual) and os.path.isfile(exit_path)
        assert Path(legacy).read_bytes() == b"legacy-root-do-not-modify"
        items = ba.list_managed_backups(db_path)
        managed = [x for x in items if x["restorable"]]
        legacy_items = [x for x in items if not x["restorable"]]
        assert len(managed) == 2 and len(legacy_items) == 1
        assert legacy_items[0]["kind"] == "legacy_root" and legacy_items[0]["name"] == "pilotstd.db.bak"
        assert ba.create_exit_backup(db) != exit_path, "重复退出不覆盖旧受管快照"
    finally:
        db.close_all()


def test_restore_managed_snapshot_restores_data_and_legacy_is_rejected(tmp_path):
    db_path, db = _seed(tmp_path)
    backup = ba.create_managed_backup(db)
    name = os.path.basename(backup)
    db.execute("UPDATE announcements SET title='被修改' WHERE id=1")
    db.execute(
        "INSERT INTO announcements(id,source_site,pid,announce_no,title,publish_date,parse_status,"
        "updated_at,created_at) VALUES(2,'announcement_hb','q','B-2','后来新增','2021-01-01','pending',"
        "'2021-01-01','2021-01-01')"
    )
    db.close_all()
    before = set(os.listdir(ba.managed_backup_dir(db_path)))
    report = ba.preflight(db_path, name)
    assert report["ok"] is True, report.get("reason")
    result = ba.restore_managed_backup(db_path, name)
    assert result.get("ok") is True, result
    after = set(os.listdir(ba.managed_backup_dir(db_path)))
    assert name in after
    assert any(x.startswith("pilotstd_prerestore_") for x in after - before)
    db2 = Database(db_path)
    try:
        rows = db2.fetchall("SELECT id,title FROM announcements ORDER BY id")
        assert [(r["id"], r["title"]) for r in rows] == [(1, "原始公告")]
    finally:
        db2.close_all()
    legacy = db_path + ".bak"
    Path(legacy).write_bytes(b"legacy")
    with pytest.raises(ba.BackupAdminError):
        ba.restore_managed_backup(db_path, "pilotstd.db.bak")
    with pytest.raises(ba.BackupAdminError):
        ba.restore_managed_backup(db_path, "../pilotstd.db.bak")
    assert Path(legacy).read_bytes() == b"legacy"
