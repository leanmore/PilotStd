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


def test_replace_syncs_file_index_and_standards(tmp_path) -> None:
    """根行+目标行+新旧 standards 并存时，replace 后只留目标行/新 standards。"""
    root = tmp_path / "standards"
    root.mkdir()
    target = root / "GB 国家标准" / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"old")
    source = root / target.name
    source.write_bytes(b"new")
    db = _db(tmp_path)
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 50517, 2010, -1, 'x', 'oldhash', '现行', '2026-12-11', '50517', 'active')",
        (str(target),),
    )
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 50517, 2010, -1, 'x', 'newhash', '现行', '2026-12-11', '50517', 'active')",
        (str(source),),
    )
    new_hash = __import__("pilotstd.core.file_utils", fromlist=["hash_file_content"]).hash_file_content(str(source))
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES (?, 'GB/T', 'x', 3, 'indexed', NULL)",
        (new_hash,),
    )
    old_std = db.fetchone("SELECT id FROM standards WHERE sha256=?", (new_hash,))["id"]
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('oldhash', 'GB/T', 'x', 3, 'indexed', ?)",
        (str(target),),
    )
    conn = open_connection(db.path, write=False)
    try:
        plan = build_plan(conn, root=str(root))
    finally:
        conn.close()
    assert plan["counts"]["replace"] == 1
    apply_plan_from_db(db.path, plan)

    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE file_path=?", (str(source),))["c"] == 0
    row = db.fetchone("SELECT file_hash FROM file_index WHERE file_path=?", (str(target),))
    assert row["file_hash"] == new_hash
    new_std = db.fetchone("SELECT local_path, scan_status FROM standards WHERE id=?", (old_std,))
    assert new_std["local_path"] == str(target)
    old = db.fetchone("SELECT local_path, scan_status FROM standards WHERE sha256='oldhash'")
    assert old["local_path"] is None and old["scan_status"] == "pending"
    db.close_all()


def test_repair_plan_is_idempotent(tmp_path) -> None:
    """P2-22 repair：8 行动作（3 file_index + 5 standards）一次修完，重复为空。"""
    from pilotstd.monitor import root_consistency_repair as repair

    root = tmp_path / "standards"
    (root / "GB 国家标准").mkdir(parents=True)
    (root / "AQ 安全生产").mkdir()
    gb = root / "GB 国家标准" / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"
    gbt = root / "GB 国家标准" / "GBT 29463-2023 管壳式热交换器用垫片.pdf"
    aq = root / "AQ 安全生产" / "AQ 6111-2023 个体防护装备安全管理规范.pdf"
    for p in (gb, gbt, aq):
        p.write_bytes(p.name.encode())
    db = _db(tmp_path)
    for fid, p in ((4127, root / gb.name), (4189, root / gbt.name), (4093, root / aq.name)):
        db.execute(
            "INSERT INTO file_index (id, file_path, logical_code, number, year, part, std_name,"
            " file_hash, status, scanned_at, raw_number, file_status)"
            " VALUES (?, ?, 'GB', 1, 2020, -1, 'x', 'h', '现行', '2026-12-11', '1', 'active')",
            (fid, str(p)),
        )
    for sid in (227, 465):
        db.execute(
            "INSERT INTO standards (id, sha256, code, name, size, scan_status, local_path)"
            " VALUES (?, 'new', ?, 'x', 1, 'pending', NULL)",
            (sid, f"GB{sid}"),
        )
    for sid in (1100, 1034):
        db.execute(
            "INSERT INTO standards (id, sha256, code, name, size, scan_status, local_path)"
            " VALUES (?, 'old', ?, 'x', 1, 'indexed', ?)",
            (sid, f"GB{sid}", str(gb)),
        )
    db.execute(
        "INSERT INTO standards (id, sha256, code, name, size, scan_status, local_path)"
        " VALUES (840, 'old', 'AQ840', 'x', 1, 'indexed', ?)",
        (str(aq),),
    )

    conn = open_connection(db.path, write=False)
    try:
        plan = repair.build_plan(conn, root=str(root))
    finally:
        conn.close()
    assert plan["counts"] == {"file_index": 3, "standards": 5, "planned_updates": 8}
    repair.apply_plan_from_db(db.path, plan)
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index WHERE id IN (4127,4189,4093)")["c"] == 0
    assert db.fetchone("SELECT local_path FROM standards WHERE id=227")["local_path"] == str(gb)
    assert db.fetchone("SELECT local_path FROM standards WHERE id=465")["local_path"] == str(gbt)
    assert db.fetchone("SELECT local_path FROM standards WHERE id=1100")["local_path"] is None
    assert db.fetchone("SELECT local_path FROM standards WHERE id=1034")["local_path"] is None
    assert db.fetchone("SELECT local_path FROM standards WHERE id=840")["local_path"] == str(aq)
    conn = open_connection(db.path, write=False)
    try:
        again = repair.build_plan(conn, root=str(root))
    finally:
        conn.close()
    assert again["counts"]["planned_updates"] == 0
    db.close_all()
