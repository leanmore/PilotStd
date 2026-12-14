"""0.274.21 P2-29 数据动作：attachment_url 回填维护 op（dry-run/apply）。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.monitor import attachment_backfill_op as op
from pilotstd.monitor import maintenance_ops


def _seed(db: Database) -> None:
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url) "
        "VALUES ('gb', 'p1', 'ANNO1', 't1', '')"
    )
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url) "
        "VALUES ('gb', 'p2', 'AMB', 't2', '')"
    )
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url) "
        "VALUES ('hb', 'p3', 'AMB', 't3', '')"
    )


def test_dry_run_then_apply_backfills_attachment_url(tmp_path, monkeypatch) -> None:
    raw = tmp_path / "announcements"
    (raw / "gb").mkdir(parents=True)
    (raw / "gb" / "ANNO1.pdf").write_bytes(b"x")
    (raw / "gb" / "ANNO2.pdf").write_bytes(b"x")
    (raw / "gb" / "AMB.pdf").write_bytes(b"x")
    monkeypatch.setattr(op, "_root", lambda: str(raw))

    db = Database(str(tmp_path / "pilotstd.db"))
    try:
        _seed(db)
        plan = maintenance_ops.dry_run(op.OP_ID, db.path)
        assert plan["counts"]["matched"] == 1
        assert plan["counts"]["unmatched"] == 1
        assert plan["counts"]["ambiguous"] == 1
        assert plan["items"][0]["new"] == "gb/ANNO1.pdf"
        assert plan["unmatched"] == ["gb/ANNO2.pdf"]
        assert plan["ambiguous"] == ["gb/AMB.pdf"]

        backup = tmp_path / "pre_apply.bak"
        assert db.backup(str(backup))
        applied = maintenance_ops.apply(
            op.OP_ID,
            plan["plan_token"],
            db.path,
            backup_fn=lambda: str(backup),
            user_id=1,
        )
        assert applied["applied_rows"] == 1
        row = db.fetchone("SELECT attachment_url FROM announcements WHERE announce_no='ANNO1'")
        assert row["attachment_url"] == "gb/ANNO1.pdf"
        amb = db.fetchone(
            "SELECT COUNT(*) AS c FROM announcements WHERE announce_no='AMB' AND attachment_url=''"
        )
        assert amb["c"] == 2
        audit = db.fetchone("SELECT action FROM audit_logs WHERE action=?", (op.AUDIT_ACTION,))
        assert audit is not None
        again = maintenance_ops.dry_run(op.OP_ID, db.path)
        assert again["counts"]["matched"] == 0
    finally:
        db.close_all()
