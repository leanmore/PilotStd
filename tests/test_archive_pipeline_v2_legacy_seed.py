# tests/test_archive_pipeline_v2_legacy_seed.py
"""891 存量资料按 source=legacy 补登记（不移动、不追溯新规则）。"""

from __future__ import annotations

import csv

from pilotstd.core.db import Database
from pilotstd.monitor.legacy_doc_seed import seed_legacy_from_csv


def _csv(path, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["path", "sha256", "size"])
        w.writeheader()
        w.writerows(rows)


def test_seed_legacy_dry_run_then_apply(tmp_path) -> None:
    db = Database(str(tmp_path / "legacy.db"))
    src = tmp_path / "legacy.csv"
    _csv(
        src,
        [
            {"path": "/lib/residue1.pdf", "sha256": "a" * 64, "size": "10"},
            {"path": "/lib/residue2.doc", "sha256": "b" * 64, "size": "20"},
        ],
    )
    try:
        dry = seed_legacy_from_csv(db, src, apply=False)
        assert dry["would_insert"] == 2 and dry["inserted"] == 0
        assert db.fetchone("SELECT COUNT(*) AS c FROM doc_index")["c"] == 0
        out = seed_legacy_from_csv(db, src, apply=True)
        assert out["inserted"] == 2
        row = db.fetchone("SELECT source, reason, status FROM doc_index WHERE path='/lib/residue1.pdf'")
        assert row == {"source": "legacy", "reason": "parse_failed_existing", "status": "active"}
        again = seed_legacy_from_csv(db, src, apply=True)
        assert again["skipped_existing"] == 2
    finally:
        db.close()
