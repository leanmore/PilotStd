# tests/test_q5_root_consistency.py
"""P2-19 replace / P2-20 rename 的副本库 apply + rollback（0.274.13）。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.core.db import Database
from pilotstd.monitor.data_repair import open_connection
from pilotstd.monitor.root_consistency import (
    apply_plan_from_db,
    build_plan,
    canonical_plan_hash,
    rollback_plan_from_db,
)


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "consistency.db"))


def _seed(db: Database, root: Path) -> None:
    old = root / "GB 国家标准" / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old-64p")
    (root / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf").write_bytes(b"new-125p")
    tdir = root / "T 未知行业(T)"
    tdir.mkdir()
    (tdir / "TCCSAS 042-2023.pdf").write_bytes(b"t")
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 50517, 2010, -1, 'x', 'h', '现行', '2026-12-11', '50517', 'active')",
        (str(old),),
    )
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'T', 1, 2023, -1, 'x', 't', '现行', '2026-12-11', '1', 'active')",
        (str(tdir / "TCCSAS 042-2023.pdf"),),
    )


def test_replace_and_rename_apply_then_rollback(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    _seed(db, root)
    conn = open_connection(db.path, write=False)
    try:
        plan = build_plan(conn, root=str(root))
    finally:
        conn.close()
    assert plan["counts"]["replace"] == 1
    assert plan["counts"]["rename"] == 1

    apply_plan_from_db(db.path, plan)

    target = root / "GB 国家标准" / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"
    quarantine = root / "_quarantine" / "root_consistency" / target.name
    assert target.read_bytes() == b"new-125p"
    assert quarantine.read_bytes() == b"old-64p"
    assert (root / "T 团体标准" / "TCCSAS 042-2023.pdf").exists()
    assert not (root / "T 未知行业(T)").exists()
    row = db.fetchone("SELECT file_path FROM file_index WHERE logical_code='T'")
    assert row["file_path"] == str(root / "T 团体标准" / "TCCSAS 042-2023.pdf")

    rolled = rollback_plan_from_db(db.path, canonical_plan_hash(plan))
    assert rolled == 2
    assert (root / "T 未知行业(T)" / "TCCSAS 042-2023.pdf").exists()
    assert target.read_bytes() == b"old-64p"
    assert db.fetchone("SELECT file_path FROM file_index WHERE logical_code='T'")["file_path"] == str(
        root / "T 未知行业(T)" / "TCCSAS 042-2023.pdf"
    )
    db.close_all()
