# tests/test_half_mechanism_b1_announce.py
"""B1 反例测试：公告链失败登记/原因码/任务超时终态（修复前必须红）。

背景：`docs/technical-debt.md`「半套机制盘点」公告链 3 格（Web/Win/core）。
本文件只锁定 4 条行为，修复前逐条失败，修复后逐条通过；不 mock 数据库。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from pilotstd.announce.crawler_service import AnnounceCrawler
from pilotstd.announce.persistence import AnnouncePersistence
from pilotstd.core.db import Database


class _Adapter:
    standard_type = "gb"
    site_name = "GB"
    source_site = "announcement_gb"
    standard_category = "NationalStd"


class _Engine:
    adapters = [_Adapter()]

    def __init__(self, result):
        self._result = result

    def check_one(self, *args, **kwargs):
        return dict(self._result)


def _crawler(db: Database, result: dict) -> AnnounceCrawler:
    crawler = AnnounceCrawler(SimpleNamespace(_db=db), AnnouncePersistence(db), ocr_config=None)
    crawler._engine = _Engine(result)
    return crawler


@pytest.fixture()
def db(tmp_path):
    database = Database(str(tmp_path / "b1_announce.db"))
    yield database
    database.close_all()


def test_manual_filtered_failure_is_persisted_with_reason_code(db: Database) -> None:
    """手动抓取（check_filtered）失败必须入 fetch_failures，并带稳定 reason_code。"""
    _crawler(db, {"error": "connection refused"}).check_filtered(types=["gb"])

    row = db.fetchone(
        "SELECT source_site, error_message, reason_code FROM fetch_failures ORDER BY id DESC LIMIT 1"
    )
    assert row is not None, "手动抓取失败没有写入 fetch_failures（只写了 JSON 文件）"
    assert row["source_site"] == "announcement_gb"
    assert row["reason_code"] == "network"


def test_scheduled_failure_is_persisted_with_reason_code(db: Database) -> None:
    """定时抓取（check_all）失败同样带 reason_code，两条路径同一口径。"""
    _crawler(db, {"error": "connection refused"}).check_all()

    row = db.fetchone("SELECT reason_code FROM fetch_failures ORDER BY id DESC LIMIT 1")
    assert row is not None
    assert row["reason_code"] == "network"


def test_manual_success_resolves_site_failures(db: Database) -> None:
    """手动抓取成功后，该站点历史失败必须被标记 resolved（离开有去处）。"""
    AnnouncePersistence(db).record_failure("announcement_gb", "connection refused")

    _crawler(db, {"matched": 1, "updated": 0, "last_notice_date": "2026-12-09"}).check_filtered(
        types=["gb"]
    )

    row = db.fetchone(
        "SELECT resolved FROM fetch_failures WHERE source_site='announcement_gb' ORDER BY id DESC LIMIT 1"
    )
    assert row is not None and int(row["resolved"]) == 1


def test_stale_running_fetch_task_is_terminal_with_timeout_reason(db: Database) -> None:
    """运行中的抓取任务超时后必须落 failed + reason_code=timeout（Q4 终态）。"""
    from pilotstd.manager.announce_service import AnnounceService

    manager = SimpleNamespace(db=db, cfg=SimpleNamespace(get=lambda k, d=None: d), notification_mgr=None)
    service = AnnounceService(SimpleNamespace(_db=db), manager=manager)
    db.execute(
        "INSERT INTO fetch_task (id, task_type, status, progress, created_at, updated_at)"
        " VALUES ('stale-1','announcement','running',10,'2000-01-01T00:00:00+00:00','2000-01-01T00:00:00+00:00')"
    )

    status = service.get_task_status("stale-1")

    assert status["status"] == "failed"
    assert status["reason_code"] == "timeout"


def test_win_announce_stream_records_failure(tmp_path) -> None:
    """Win「立即抓取」必须能跑通，且失败登记到 fetch_failures（修复前 AttributeError）。"""
    from pilotstd.core.config.manager import ConfigManager
    from pilotstd.manager.facade import StandardManager

    cfg = ConfigManager(str(tmp_path / "config.json"))
    database = Database(str(tmp_path / "win.db"))
    mgr = StandardManager(config=cfg, db=database, query_adapters=[], download_adapters=[])
    mgr._announce_svc.crawler._engine = _Engine({"error": "connection refused"})

    result = mgr.announce_stream(since_date="2026-12-09")

    assert result["results"]["gb"]["error"] == "connection refused"
    row = mgr._announce_svc.persistence._db.fetchone(
        "SELECT source_site, reason_code FROM fetch_failures ORDER BY id DESC LIMIT 1"
    )
    assert row is not None
    assert row["source_site"] == "announcement_gb"
    assert row["reason_code"] == "network"
    database.close_all()


def test_win_announce_stream_since_is_max_of_config_and_checkpoint_with_explicit_backfill(tmp_path) -> None:
    """WIN-ANN: 普通增量取起始日/检查点较晚者；仅改早回填允许按更早日期越过检查点一次。"""
    from pilotstd.core.config.manager import ConfigManager
    from pilotstd.manager.facade import StandardManager

    class _RecordingEngine(_Engine):
        def __init__(self):
            super().__init__({"matched": 0, "last_notice_date": ""})
            self.since_seen = []
            self.adapters = [_Adapter()]
        def check_one(self, *args, **kwargs):
            self.since_seen.append(kwargs.get("since_date"))
            return dict(self._result)

    cfg = ConfigManager(str(tmp_path / "config.json"))
    database = Database(str(tmp_path / "win_since.db"))
    mgr = StandardManager(config=cfg, db=database, query_adapters=[], download_adapters=[])
    rec = _RecordingEngine()
    mgr._announce_svc.crawler._engine = rec
    mgr.db.execute(
        "INSERT OR REPLACE INTO fetch_checkpoint (source_site,last_notice_date) VALUES (?,?)",
        ("announcement_gb", "2026-12-10"),
    )
    mgr.announce_stream(since_date="2026-12-01")
    mgr.announce_stream(since_date="", backfill=False)
    mgr.announce_stream(since_date="2026-12-01", backfill=True)
    mgr.announce_stream(backfill=True)
    assert rec.since_seen == ["2026-12-10", "2026-12-10", "2026-12-01", ""]
    database.close_all()
