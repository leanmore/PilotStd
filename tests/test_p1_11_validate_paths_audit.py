"""P1-11：validate_paths 删除 file_index 行前必须逐行写审计；审计失败不删。"""

from __future__ import annotations

import json
import threading

from pilotstd.core import file_index as fi
from pilotstd.core.db import Database
from pilotstd.core.file_index import FileIndexRepository


def _make_repo(tmp_path):
    db = Database(str(tmp_path / "fi.db"))
    repo = object.__new__(FileIndexRepository)
    repo._db = db
    repo._stop_event = threading.Event()
    repo._validation_complete = threading.Event()
    return repo, db


def _insert(db: Database, paths: list[str]) -> None:
    for i, path in enumerate(paths):
        db.execute("INSERT INTO file_index (id, file_path) VALUES (?, ?)", (i + 1, path))


def _audit_rows(db: Database) -> list[dict]:
    return db.fetchall(
        "SELECT action, detail, resource FROM audit_logs "
        "WHERE action='FILE_INDEX_INVALIDATE' ORDER BY id"
    )


def test_validate_paths_audits_each_deleted_row(tmp_path) -> None:
    repo, db = _make_repo(tmp_path)
    real = tmp_path / "real.pdf"
    real.write_text("x", encoding="utf-8")
    missing = [str(tmp_path / f"missing-{i}.pdf") for i in range(3)]
    _insert(db, [str(real)] + missing)

    assert repo.validate_paths() == 3
    rows = _audit_rows(db)
    assert len(rows) == 3
    details = [json.loads(row["detail"]) for row in rows]
    assert {d["id"] for d in details} == {2, 3, 4}
    assert all(d["reason"] == "path_missing" for d in details)
    assert {d["file_path"] for d in details} == set(missing)
    assert all(d["missing_count"] == 3 and d["total_count"] == 4 for d in details)
    assert [r["file_path"] for r in db.fetchall("SELECT file_path FROM file_index")] == [str(real)]
    db.close()


def test_validate_paths_audit_failure_keeps_all_rows(tmp_path, monkeypatch) -> None:
    repo, db = _make_repo(tmp_path)
    missing = [str(tmp_path / f"missing-{i}.pdf") for i in range(2)]
    _insert(db, missing)

    def boom(**_kwargs):
        raise RuntimeError("audit down")

    monkeypatch.setattr(fi, "write_audit", boom)
    assert repo.validate_paths() == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 2
    assert _audit_rows(db) == []
    db.close()


def test_validate_paths_audit_failure_skips_only_that_row(tmp_path, monkeypatch) -> None:
    repo, db = _make_repo(tmp_path)
    missing = [str(tmp_path / f"missing-{i}.pdf") for i in range(2)]
    _insert(db, missing)
    calls = {"n": 0}
    real_write = fi.write_audit

    def flaky(**_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("audit down once")
        return real_write(**_kwargs)

    monkeypatch.setattr(fi, "write_audit", flaky)
    assert repo.validate_paths() == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 1
    assert len(_audit_rows(db)) == 1
    db.close()


def test_validate_paths_mass_guard_writes_no_audit(tmp_path) -> None:
    repo, db = _make_repo(tmp_path)
    _insert(db, [str(tmp_path / f"missing-{i}.pdf") for i in range(60)])
    assert repo.validate_paths() == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 60
    assert _audit_rows(db) == []
    db.close()
