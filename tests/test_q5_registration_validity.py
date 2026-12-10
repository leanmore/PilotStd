# tests/test_q5_registration_validity.py
"""Q5 判活三分 + 死账不挡活文件（0.274.9 / B1）。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.core.file_index import FileIndexRepository
from pilotstd.core.registration_validity import (
    classify_registration,
    find_live_by_hash,
    find_live_duplicate,
)


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "q5.db"))


def _add_file_index(db: Database, path: str, file_hash: str, status: str = "active") -> int:
    cur = db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, 'x', ?, '现行', '2026-12-10', '1', ?)",
        (path, file_hash, status),
    )
    return int(cur.lastrowid)


def _add_doc_index(db: Database, path: str, sha256: str, status: str = "active") -> int:
    cur = db.execute(
        "INSERT INTO doc_index (path, sha256, size, status, source, reason, created_at)"
        " VALUES (?, ?, 1, ?, 'legacy', 'test', '2026-12-10')",
        (path, sha256, status),
    )
    return int(cur.lastrowid)


def test_three_way_classification(tmp_path) -> None:
    """active+存在=重复；missing+存在=复活仍重复；不存在=死账。"""
    db = _db(tmp_path)
    exists = tmp_path / "exists.pdf"
    exists.write_bytes(b"same")
    missing_path = tmp_path / "missing-but-exists.pdf"
    missing_path.write_bytes(b"same")
    active_id = _add_file_index(db, str(exists), "h-active")
    missing_id = _add_file_index(db, str(missing_path), "h-missing", status="missing")
    dead_id = _add_file_index(db, str(tmp_path / "gone.pdf"), "h-dead")

    active = db.fetchone("SELECT * FROM file_index WHERE id=?", (active_id,))
    missing = db.fetchone("SELECT * FROM file_index WHERE id=?", (missing_id,))
    dead = db.fetchone("SELECT * FROM file_index WHERE id=?", (dead_id,))

    assert classify_registration(db, "file_index", dict(active)).state == "duplicate"
    revived = classify_registration(db, "file_index", dict(missing))
    assert revived.state == "revived" and revived.blocks
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (missing_id,))["file_status"] == "active"
    dead_decision = classify_registration(db, "file_index", dict(dead))
    assert dead_decision.state == "dead" and not dead_decision.blocks
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (dead_id,))["file_status"] == "missing"
    db.close_all()


def test_dead_hash_does_not_block_ingest(tmp_path) -> None:
    """死账 hash 不算重复；新文件正常入库，旧行 missing，新行指向新路径。"""
    db = _db(tmp_path)
    old_path = tmp_path / "old.pdf"
    new_path = tmp_path / "new.pdf"
    new_path.write_bytes(b"same-content")
    old_id = _add_file_index(db, str(old_path), "same-hash")

    assert find_live_by_hash(db, "same-hash") is None
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (old_id,))["file_status"] == "missing"

    FileIndexRepository(db).upsert(
        str(new_path), "GB/T", 1, 2020, file_hash="same-hash", std_name="x"
    )

    old = db.fetchone("SELECT file_path, file_status FROM file_index WHERE id=?", (old_id,))
    new = db.fetchone("SELECT file_path, file_status FROM file_index WHERE file_path=?", (str(new_path),))
    assert old["file_status"] == "missing"
    assert new is not None and new["file_status"] == "active"
    db.close_all()


def test_missing_registration_with_file_is_revived_not_duplicated(tmp_path) -> None:
    """路径存在但账挂 missing：复活为 active，仍算重复，不得再插一份。"""
    db = _db(tmp_path)
    path = tmp_path / "revive.pdf"
    path.write_bytes(b"same")
    row_id = _add_file_index(db, str(path), "revive-hash", status="missing")

    found = find_live_by_hash(db, "revive-hash")

    assert found is not None and found["id"] == row_id
    assert db.fetchone("SELECT file_status FROM file_index WHERE id=?", (row_id,))["file_status"] == "active"
    assert db.fetchone("SELECT COUNT(*) c FROM file_index WHERE file_hash='revive-hash'")["c"] == 1
    db.close_all()


def test_cross_index_dead_standard_falls_through_to_live_doc(tmp_path) -> None:
    """标准侧死账标 missing 后，资料侧有效登记仍应被判为重复。"""
    db = _db(tmp_path)
    doc_path = tmp_path / "doc.pdf"
    doc_path.write_bytes(b"same")
    _add_file_index(db, str(tmp_path / "gone.pdf"), "cross-hash")
    _add_doc_index(db, str(doc_path), "cross-hash")

    found = find_live_duplicate(db, "cross-hash")

    assert found is not None and found["path"] == str(doc_path)
    db.close_all()
