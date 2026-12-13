"""0.274.16：隔离区文件不得登记为库内 file_index 行（上游 + 历史数据清理）。"""

from __future__ import annotations

import json

from pilotstd.core.archive_reconcile import QUARANTINE_AUDIT_ACTION, reconcile_archive
from pilotstd.core.db import Database
from pilotstd.monitor import root_consistency


def test_startup_reconcile_removes_quarantine_rows_with_audit(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    normal = root / "GB 国家标准" / "ok.pdf"
    normal.parent.mkdir(parents=True)
    normal.write_bytes(b"%PDF-1.7")
    quarantine_dir = root / "_quarantine" / "root_consistency"
    quarantine_dir.mkdir(parents=True)
    quarantines = [quarantine_dir / f"old{i}.pdf" for i in (1, 2, 3)]
    for path in quarantines:
        path.write_bytes(b"%PDF-1.7")
    user_quarantine = root / "foo_quarantine" / "keep.pdf"
    user_quarantine.parent.mkdir(parents=True)
    user_quarantine.write_bytes(b"%PDF-1.7")

    for path in (normal, user_quarantine, *quarantines):
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
            " VALUES (?, 'GB/T', 1, 2020, -1, 'x', '现行')",
            (str(path),),
        )

    reconcile_archive(db, str(root))
    rows = db.fetchall("SELECT file_path FROM file_index ORDER BY file_path")
    assert [r["file_path"] for r in rows] == sorted([str(normal), str(user_quarantine)])
    audit_rows = db.fetchall(
        "SELECT detail FROM audit_logs WHERE action=? ORDER BY id", (QUARANTINE_AUDIT_ACTION,)
    )
    assert len(audit_rows) == 3
    assert {json.loads(r["detail"])["path"] for r in audit_rows} == {str(p) for p in quarantines}

    # 幂等：第二次启动不再产生审计、也不再删正常行
    reconcile_archive(db, str(root))
    count = db.fetchone(
        "SELECT COUNT(*) AS c FROM audit_logs WHERE action=?", (QUARANTINE_AUDIT_ACTION,)
    )["c"]
    assert count == 3
    db.close()


def test_replace_drops_existing_quarantine_index_row(tmp_path) -> None:
    root = tmp_path / "standards"
    source = root / "root.pdf"
    target = root / "GB 国家标准" / "target.pdf"
    quarantine = root / "_quarantine" / "root_consistency" / "target.pdf"
    target.parent.mkdir(parents=True)
    source.write_bytes(b"new")
    target.write_bytes(b"old")
    quarantine.parent.mkdir(parents=True)

    db = Database(str(tmp_path / "db.sqlite"))
    conn = db.connect()
    conn.execute("INSERT INTO file_index(file_path) VALUES (?)", (str(source),))
    conn.execute("INSERT INTO file_index(file_path) VALUES (?)", (str(target),))
    conn.execute("INSERT INTO file_index(file_path) VALUES (?)", (str(quarantine),))
    conn.commit()

    root_consistency._replace(
        conn,
        {"source": str(source), "target": str(target), "quarantine": str(quarantine)},
    )

    assert conn.execute(
        "SELECT 1 FROM file_index WHERE file_path=?", (str(quarantine),)
    ).fetchone() is None
    assert conn.execute(
        "SELECT 1 FROM file_index WHERE file_path=?", (str(source),)
    ).fetchone() is None
    assert conn.execute(
        "SELECT 1 FROM file_index WHERE file_path=?", (str(target),)
    ).fetchone() is not None
    assert target.read_bytes() == b"new"
    conn.close()
    db.close()
