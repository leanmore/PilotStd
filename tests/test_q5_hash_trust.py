# tests/test_q5_hash_trust.py
"""P3：hash 抽检报告 3 条不一致，重算后归 0（0.274.15）。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.monitor import hash_trust
from pilotstd.monitor.data_repair import open_connection


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "hash.db"))


def test_hash_sampling_reports_three_then_recompute_zero(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    for i in range(3):
        p = root / f"GBT {i + 1}-2020 测试.pdf"
        p.write_bytes(f"content-{i}".encode())
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
            " file_hash, status, scanned_at, raw_number, file_status)"
            " VALUES (?, 'GB/T', ?, 2020, -1, 'x', 'wrong', '现行', '2026-12-12', ?, 'active')",
            (str(p), i + 1, str(i + 1)),
        )
    conn = open_connection(db.path, write=False)
    try:
        plan = hash_trust.scan_mismatches(conn, root=str(root))
    finally:
        conn.close()
    assert plan["counts"]["mismatches"] == 3
    assert len(plan["items"]) == 3

    hash_trust.apply_plan_from_db(db.path, plan)
    conn = open_connection(db.path, write=False)
    try:
        after = hash_trust.scan_mismatches(conn, root=str(root))
    finally:
        conn.close()
    assert after["counts"]["mismatches"] == 0
    assert after["counts"]["planned_updates"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='HASH_TRUST_RECOMPUTE'")["c"] == 1
    db.close_all()


def test_missing_file_is_not_a_hash_mismatch(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _db(tmp_path)
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, 'x', 'h', '现行', '2026-12-12', '1', 'active')",
        (str(root / "missing.pdf"),),
    )
    conn = open_connection(db.path, write=False)
    try:
        plan = hash_trust.scan_mismatches(conn, root=str(root))
    finally:
        conn.close()
    assert plan["counts"]["mismatches"] == 0
    assert plan["counts"]["missing"] == 1
    db.close_all()
