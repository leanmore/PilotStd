"""P2-29：附件相对路径落库 + 历史回填匹配/未匹配清单。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.announcement import _raw_archive
from pilotstd.announcement._raw_store import set_attachment_url
from pilotstd.announcement.attachment_backfill import apply_plan, build_plan
from pilotstd.core.db import Database


def _db(tmp_path) -> Database:
    return Database(str(tmp_path / "ann.db"))


def test_archive_returns_relative_url_and_writes_db(tmp_path, monkeypatch) -> None:
    root = tmp_path / "announcements"
    root.mkdir()
    monkeypatch.setattr(_raw_archive, "_settings", lambda: (True, str(root)))
    db = _db(tmp_path)
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url)"
        " VALUES ('std_gov', 'p', '2026年第30号', 't', '')"
    )
    try:
        archive = _raw_archive.archive_attachment("gb", "2026年第30号", "https://x/a.pdf", b"%PDF")
        rel = _raw_archive.attachment_relative_path("gb", "2026年第30号", "https://x/a.pdf")
        assert archive is not None and Path(archive).exists()
        assert rel == "gb/2026年第30号.pdf"
        set_attachment_url("2026年第30号", "std_gov", rel, db=db)
        row = db.fetchone("SELECT attachment_url FROM announcements WHERE announce_no='2026年第30号'")
        assert row["attachment_url"] == rel
    finally:
        db.close()


def test_backfill_matches_and_lists_unmatched_without_deleting(tmp_path) -> None:
    root = tmp_path / "announcements"
    (root / "gb").mkdir(parents=True)
    (root / "gb" / "2026年第30号.pdf").write_bytes(b"a")
    (root / "gb" / "C001.pdf").write_bytes(b"b")
    db = _db(tmp_path)
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, attachment_url)"
        " VALUES ('std_gov', 'p', '2026年第30号', 't', '')"
    )
    try:
        plan = build_plan(db, str(root))
        assert plan["counts"] == {
            "total": 2,
            "matched": 1,
            "unmatched": 1,
            "ambiguous": 0,
            "planned_updates": 1,
        }
        assert plan["unmatched"] == ["gb/C001.pdf"]
        export = tmp_path / "backfill.json"
        result = apply_plan(db, plan, export_path=str(export))
        assert result["updated"] == 1
        assert export.exists()
        exported = export.read_text(encoding="utf-8")
        assert "2026年第30号" in exported and "announce_no+filename" in exported
        assert result["export_file"] == str(export)
        assert db.fetchone("SELECT attachment_url FROM announcements WHERE announce_no='2026年第30号'")[
            "attachment_url"
        ] == "gb/2026年第30号.pdf"
        assert (root / "gb" / "C001.pdf").exists()  # 未匹配不删除
    finally:
        db.close()
