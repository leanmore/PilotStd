# tests/test_q5_root_rollback.py
"""0.274.11：root_relocation_rollback 单条/整批/幂等（副本库）。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.core.db import Database
from pilotstd.monitor import root_relocation_rollback as rb
from pilotstd.monitor.data_repair import open_connection
from pilotstd.monitor.root_relocation import (
    apply_plan_from_db,
    build_plan,
    canonical_plan_hash,
)
from pilotstd.organizer.industry_lookup import get_folder_name


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "rollback.db"))


def _seed(db: Database, root: Path, count: int) -> list[Path]:
    folder = get_folder_name("GB/T")
    (root / folder).mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        src = root / f"GBT {i + 1}-2020 测试.pdf"
        src.write_bytes(f"content-{i}".encode())
        paths.append(src)
        db.execute(
            "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
            " VALUES (?, 'GB/T', '测试', ?, 'indexed', ?)",
            (f"sha-{i}", src.stat().st_size, str(src)),
        )
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
            " file_hash, status, scanned_at, raw_number, file_status)"
            " VALUES (?, 'GB/T', ?, 2020, -1, '测试', ?, '现行', '2026-12-11', ?, 'active')",
            (str(src), i + 1, f"sha-{i}", str(i + 1)),
        )
    return paths


def _apply(db: Database, root: Path) -> tuple[dict, int]:
    conn = open_connection(db.path, write=False)
    try:
        plan = build_plan(conn, root=str(root))
    finally:
        conn.close()
    apply_plan_from_db(db.path, plan)
    return plan, int(db.fetchone("SELECT MAX(id) AS id FROM root_relocation_intents")["id"])


def test_single_rollback_restores_file_and_both_ledgers(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    src = _seed(db, root, 1)[0]
    _, intent_id = _apply(db, root)
    assert not src.exists()

    plan = rb.build_plan_from_db(db.path, intent_id=intent_id)
    result = rb.apply_from_db(db.path, plan)

    assert result["applied"] == 1
    assert src.exists()
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(src)
    assert db.fetchone("SELECT local_path FROM standards")["local_path"] == str(src)
    assert db.fetchone("SELECT state FROM root_relocation_intents WHERE id=?", (intent_id,))["state"] == "rolled_back"
    audit = db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='ROOT_RELOCATION_ROLLBACK'")
    assert audit["c"] == 1
    db.close_all()


def test_rollback_same_intent_is_idempotent(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    _seed(db, root, 1)
    _, intent_id = _apply(db, root)
    rb.apply_from_db(db.path, rb.build_plan_from_db(db.path, intent_id=intent_id))

    second = rb.apply_from_db(db.path, rb.build_plan_from_db(db.path, intent_id=intent_id))

    assert second["applied"] == 0
    assert second["already_rolled_back"] == 1
    rollback_audits = db.fetchone(
        "SELECT COUNT(*) AS c FROM audit_logs WHERE action='ROOT_RELOCATION_ROLLBACK'"
    )
    assert rollback_audits["c"] == 2
    db.close_all()


def test_batch_rollback_20_restores_root_and_ledgers(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    _seed(db, root, 20)
    plan, _ = _apply(db, root)
    assert db.fetchone("SELECT COUNT(*) AS c FROM root_relocation_intents WHERE state='done'")["c"] == 20

    rollback_plan = rb.build_plan_from_db(db.path, plan_hash=canonical_plan_hash(plan))
    assert rollback_plan["counts"]["to_rollback"] == 20
    result = rb.apply_from_db(db.path, rollback_plan)

    assert result["applied"] == 20
    assert db.fetchone("SELECT COUNT(*) AS c FROM root_relocation_intents WHERE state='done'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM root_relocation_intents WHERE state='rolled_back'")["c"] == 20
    assert len(list(root.glob("*.pdf"))) == 20
    for row in db.fetchall("SELECT file_path FROM file_index"):
        assert Path(row["file_path"]).exists()
    for row in db.fetchall("SELECT local_path FROM standards"):
        assert Path(row["local_path"]).exists()
    db.close_all()
