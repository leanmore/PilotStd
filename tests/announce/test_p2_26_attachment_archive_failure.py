"""P2-26：附件落盘失败必须进 fetch_failures，且不影响解析。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from pilotstd.announce.persistence import AnnouncePersistence
from pilotstd.announcement._raw_archive import archive_attachment
from pilotstd.core.db import Database


def _prepare(tmp_path, monkeypatch) -> tuple[str, Path]:
    db_path = str(tmp_path / "p2_26.db")
    Database(db_path).close_all()
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: db_path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: db_path)
    raw = tmp_path / "announcements"
    raw.mkdir()
    monkeypatch.setattr(
        "pilotstd.announcement._raw_archive._settings",
        lambda: (True, str(raw)),
    )
    return db_path, raw


def test_attachment_write_failure_is_recorded(tmp_path, monkeypatch) -> None:
    db_path, _raw = _prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: (_ for _ in ()).throw(OSError("disk full")))

    result = archive_attachment("gb", "2026年第30号", "https://x/a.pdf?token=1", b"%PDF-1.4")

    assert result is None
    db = Database(db_path)
    row = db.fetchone(
        "SELECT source_site, error_message, reason_code, resolved FROM fetch_failures "
        "WHERE reason_code = 'attachment_archive_failed'"
    )
    assert row is not None, "附件落盘失败没有写 fetch_failures"
    assert row["source_site"] == "announcement_gb"
    assert "2026年第30号" in row["error_message"]
    assert "path=gb" in row["error_message"]
    assert ".pdf" in row["error_message"]
    assert "disk full" in row["error_message"]
    db.close()


def test_attachment_failure_survives_site_resolve(tmp_path, monkeypatch) -> None:
    db_path, _raw = _prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: (_ for _ in ()).throw(OSError("disk full")))

    archive_attachment("gb", "2026年第30号", "https://x/a.pdf", b"%PDF-1.4")

    db = Database(db_path)
    AnnouncePersistence(db).resolve_site_failures("announcement_gb")
    row = db.fetchone(
        "SELECT resolved FROM fetch_failures WHERE reason_code = 'attachment_archive_failed'"
    )
    assert row is not None
    assert int(row["resolved"] or 0) == 0, "抓取成功不得把附件归档失败一起核销"
    db.close()


def test_attachment_failure_does_not_break_parse(tmp_path, monkeypatch) -> None:
    _prepare(tmp_path, monkeypatch)
    monkeypatch.setattr(Path, "write_bytes", lambda self, data: (_ for _ in ()).throw(OSError("disk full")))

    from pilotstd.announcement.adapters.samr_db import SamrDbCrawler

    crawler = SamrDbCrawler()
    crawler._download_attachment = lambda url: b"doc-bytes"  # type: ignore[method-assign]

    with patch(
        "pilotstd.announcement.parser.find_attachment_url", return_value="https://x/a.pdf"
    ), patch(
        "pilotstd.announcement.parser.parse_announcement_detail",
        return_value=([{"std_code": "DB11/T 1-2014", "std_name": "x"}], {}),
    ):
        items = crawler._parse_items("<html></html>", announce_no="2026年第30号")

    assert len(items) == 1
