"""V4-01/03：启动归档对账必须为“盘上有、索引无”的文件留下可查记录。"""

from __future__ import annotations

import json

from pilotstd.core.archive_reconcile import reconcile_archive
from pilotstd.core.db import Database


def _index(db: Database, path) -> None:
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, '测试标准', '现行')",
        (str(path),),
    )


def test_unindexed_archive_file_writes_audit_record(tmp_path) -> None:
    db = Database(str(tmp_path / "db.sqlite"))
    root = tmp_path / "standards"
    (root / "GB 国家标准").mkdir(parents=True)
    for i in range(3):
        path = root / "GB 国家标准" / f"GBT {i + 1}-2020.pdf"
        path.write_bytes(b"%PDF-1.4")
        _index(db, path)

    orphan = root / "GB 国家标准" / "GBT 4-2020.pdf"
    orphan.write_bytes(b"%PDF-1.4")

    reconcile_archive(db, str(root))

    row = db.fetchone(
        "SELECT action, detail FROM audit_logs WHERE action='ARCHIVE_ORPHAN' ORDER BY id DESC LIMIT 1"
    )
    assert row is not None, "盘上有、索引无的文件没有留下可查记录"
    detail = json.loads(row["detail"])
    assert detail["path"] == str(orphan)
    assert detail["reason"] == "unindexed_file"
    assert orphan.exists(), "本批只记录，不得自动移动/删除/登记"
    assert db.fetchone("SELECT COUNT(*) AS c FROM file_index")["c"] == 3
    db.close()
