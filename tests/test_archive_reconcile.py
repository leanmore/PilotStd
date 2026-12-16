"""C-2：启动期归档对账（悬空路径回填 + 过期目录孤儿清理）。"""


from pilotstd.core.archive_reconcile import REPAIR_AUDIT_ACTION, reconcile_archive
from pilotstd.core.db import Database
from pilotstd.core.file_utils import hash_file_content


def _insert(db, path: str) -> None:
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, '测试标准', '现行')",
        (path,),
    )


def test_reconcile_repairs_moved_file_and_cleans_orphan(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    expire = root / "过期作废"
    expire.mkdir(parents=True)

    moved = expire / "GBT 1-2020.pdf"
    moved.write_bytes(b"%PDF-1.7")
    old_path = str(root / "归档" / "GBT 1-2020.pdf")
    _insert(db, old_path)

    existing = root / "existing.pdf"
    existing.write_bytes(b"%PDF-1.7")
    _insert(db, str(existing))

    orphan = expire / "orphan.pdf"
    orphan.write_bytes(b"%PDF-1.7")

    stats = reconcile_archive(db, str(root))
    assert stats["checked"] == 2
    assert stats["repaired"] == 1
    assert stats["orphans"] == 1
    row = db.fetchone("SELECT file_path FROM file_index WHERE file_path LIKE '%GBT 1-2020.pdf'")
    assert row["file_path"] == str(moved)
    assert not orphan.exists()
    recycled = list((root / ".recycle" / "expired_orphans").rglob("orphan.pdf"))
    assert len(recycled) == 1
    db.close()


def test_reconcile_warns_when_file_really_lost(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    root.mkdir()
    _insert(db, str(root / "lost.pdf"))
    stats = reconcile_archive(db, str(root))
    assert stats["missing"] == 1
    assert stats["repaired"] == 0
    db.close()


def test_reconcile_missing_root_is_noop(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    stats = reconcile_archive(db, str(tmp_path / "nope"))
    assert stats == {"checked": 0, "repaired": 0, "missing": 0, "orphans": 0}
    db.close()


def test_reconcile_repairs_moved_file_in_normal_archive_folder(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    old = root / "归档" / "GBT 1-2020.pdf"
    moved = root / "GB 标准" / "GBT 1-2020.pdf"
    moved.parent.mkdir(parents=True)
    moved.write_bytes(b"%PDF-1.7")
    _insert(db, str(old))
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('sha', 'GB/T', 'x', 1, 'indexed', ?)",
        (str(old),),
    )

    stats = reconcile_archive(db, str(root))

    assert stats["repaired"] == 1
    assert stats["missing"] == 0
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(moved)
    assert db.fetchone("SELECT local_path FROM standards")["local_path"] == str(moved)
    audit = db.fetchone(
        "SELECT COUNT(*) AS c FROM audit_logs WHERE action=?", (REPAIR_AUDIT_ACTION,)
    )
    assert audit["c"] == 1
    db.close()


def test_reconcile_does_not_guess_between_same_name_files(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    old = root / "归档" / "GBT 1-2020.pdf"
    for folder in ("A", "B"):
        path = root / folder / "GBT 1-2020.pdf"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"%PDF-1.7")
    _insert(db, str(old))

    stats = reconcile_archive(db, str(root))

    assert stats["repaired"] == 0
    assert stats["missing"] == 1
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(old)
    db.close()


def test_reconcile_repairs_renamed_moved_file_by_hash(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    old = root / "归档" / "old-name.pdf"
    moved = root / "GB 标准" / "new-name.pdf"
    moved.parent.mkdir(parents=True)
    moved.write_bytes(b"%PDF-1.7")
    _insert(db, str(old))
    db.execute(
        "UPDATE file_index SET file_hash=? WHERE file_path=?",
        (hash_file_content(str(moved)), str(old)),
    )

    stats = reconcile_archive(db, str(root))

    assert stats["repaired"] == 1
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(moved)
    db.close()
