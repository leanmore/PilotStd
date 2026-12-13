"""0.274.17 PR5：公告记录删除前的导出 + 审计契约（红绿证据）。

覆盖两处删除点：
- `docker.api._announce_detail_parse._parse_attachment_bg`（附件后台解析整体替换）；
- `pilotstd.announce.crawler_service.AnnounceCrawler.reparse_from_source`（重解析清理旧行）。

口径：导出文件与审计行必须在 `DELETE` 之前产生；导出/审计任一失败 → 删除不执行、旧行保留。
"""

import json
import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from pilotstd.announce.crawler_service import AnnounceCrawler
from pilotstd.announcement.matcher import AnnouncementMatcher
from pilotstd.core.audit import read_audit
from pilotstd.core.db import Database

REPLACE_ACTION = "ANNOUNCEMENT_REPLACE_EXPORT"
REPARSE_ACTION = "ANNOUNCEMENT_REPARSE_EXPORT"


@pytest.fixture(autouse=True)
def export_dir(tmp_path, monkeypatch):
    """把导出目录指向临时目录，避免污染仓库 data/backfills。"""
    root = tmp_path / "data"
    root.mkdir()
    monkeypatch.setattr("pilotstd.core.config.paths.get_data_dir", lambda: str(root))
    return root


def _export_files(root: Path) -> list[Path]:
    """返回临时导出目录下的全部快照文件。"""
    return sorted((root / "backfills").glob("*.json"))


def _crawler(db, adapter, matcher) -> AnnounceCrawler:
    """构造绕过抓取依赖的爬取服务实例（沿用既有 reparse 测试写法）。"""
    crawler = AnnounceCrawler.__new__(AnnounceCrawler)
    crawler._file_index = SimpleNamespace(_db=db)
    crawler._persistence = MagicMock()
    crawler._ocr_config = {}
    crawler._ocr_provider = None
    crawler._engine = SimpleNamespace(adapters=[adapter], matcher=matcher)
    return crawler


def _reparse_adapter() -> MagicMock:
    """重解析适配器：只解析出一条新标准，旧残留行将被清理。"""
    adapter = MagicMock()
    adapter.source_site = "announcement_gb"
    adapter.standard_category = "NationalStd"
    adapter._process_one_detail.return_value = [
        {"std_code": "GB/T 1-2020", "std_name": "标准", "announce_no": "2026年第8号", "_pid": "p1"}
    ]
    return adapter


def _seed_reparse_db(path: Path) -> tuple[Database, int]:
    """建一条公告 + 一条会被 stale 清理的旧行，返回库与旧行 id。"""
    db = Database(str(path))
    db.execute(
        "INSERT INTO announcements (source_site, pid, announce_no, title, publish_date)"
        " VALUES ('announcement_gb','p1','2026年第8号','测试公告','2026-01-01')"
    )
    db.execute(
        "INSERT INTO announcement_record"
        " (source_site, pid, announce_no, standard_number, std_name, fetched_at, language)"
        " VALUES ('announcement_gb','p1','2026年第8号','GB/T 9999-2020','旧残留','2020-01-01','')"
    )
    stale_id = db.fetchone("SELECT id FROM announcement_record")["id"]
    return db, stale_id


def _seed_attachment_db(path: Path, announce_no: str) -> Database:
    """建两条同公告号的旧记录（附件解析会整体替换它们）。"""
    db = Database(str(path))
    # 测试夹具：既有的附件解析 INSERT（非本 PR 改动）不写 source_site/pid，
    # 真实 schema 的 NOT NULL 会让替换收尾失败，掩盖"删除前留痕"断言。
    # 故用建表后复制的方式重建为可空列，只在本测试库生效，不改迁移与生产 schema。
    db.execute("ALTER TABLE announcement_record RENAME TO announcement_record_pr5")
    db.execute("CREATE TABLE announcement_record AS SELECT * FROM announcement_record_pr5")
    db.execute("DROP TABLE announcement_record_pr5")
    for code in ("GB 1-2020", "GB 2-2020"):
        db.execute(
            "INSERT INTO announcement_record"
            " (source_site, pid, announce_no, standard_number, std_name, fetched_at)"
            " VALUES ('announcement_gb','p1',?,?,'旧名称','2020-01-01')",
            (announce_no, code),
        )
    return db


def _patch_attachment_parsing(monkeypatch, db) -> None:
    """桩掉附件下载/解析与数据库管理器，返回固定解析结果。"""
    items = [{"std_code": "GB 9-2026", "std_name": "新标准", "confidence": 0.9}]
    meta = {"source": "attachment", "title": "标题", "publish_date": "2026-01-01"}
    monkeypatch.setattr("pilotstd.announcement.parser.download_attachment", lambda url: b"data")
    monkeypatch.setattr(
        "pilotstd.announcement.parser.parse_announcement_detail",
        lambda **kwargs: (list(items), dict(meta)),
    )
    monkeypatch.setattr(
        "docker.api._announce_detail_parse._get_mgr",
        lambda: SimpleNamespace(db=db),
    )


# ── 重解析：删除前导出 + 审计 ────────────────────────────────


def test_reparse_exports_and_audits_before_delete(tmp_path, export_dir, monkeypatch) -> None:
    """DELETE 执行那一刻，导出文件与审计行必须已经存在。"""
    db, stale_id = _seed_reparse_db(tmp_path / "reparse.db")
    crawler = _crawler(db, _reparse_adapter(), AnnouncementMatcher(db))

    original_executemany = db.executemany
    probed: dict[str, object] = {}

    def _spy(sql, seq):
        if "DELETE FROM announcement_record" in sql:
            probed["files"] = _export_files(export_dir)
            probed["audit"] = read_audit(action=REPARSE_ACTION, limit=5)
        return original_executemany(sql, seq)

    monkeypatch.setattr(db, "executemany", _spy)
    result = crawler.reparse_from_source("2026年第8号")

    assert result["records"] == 1
    files = probed["files"]
    assert files, "DELETE 执行前必须先落盘导出文件"
    payload = json.loads(Path(files[0]).read_text(encoding="utf-8"))
    assert payload["count"] == 1
    assert [row["id"] for row in payload["rows"]] == [stale_id]
    assert payload["reason"] == "reparse_stale_cleanup"

    audit_rows = probed["audit"]
    assert audit_rows, "DELETE 执行前必须已写入审计行"
    detail = audit_rows[0]["detail"]
    assert detail["count"] == 1
    assert detail["range"] == {"min": stale_id, "max": stale_id}
    assert detail["reason"] == "reparse_stale_cleanup"
    assert Path(detail["export_path"]).exists()

    # 导出/审计成功后删除仍然照常发生
    assert db.fetchone("SELECT id FROM announcement_record WHERE id = ?", (stale_id,)) is None


def test_reparse_export_failure_keeps_old_rows(tmp_path, monkeypatch) -> None:
    """导出写盘失败时不得删除：旧行原样保留，异常上抛。"""
    db, stale_id = _seed_reparse_db(tmp_path / "reparse_blocked.db")
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setattr("pilotstd.core.config.paths.get_data_dir", lambda: str(blocked))

    crawler = _crawler(db, _reparse_adapter(), AnnouncementMatcher(db))
    with pytest.raises(RuntimeError, match="export write failed"):
        crawler.reparse_from_source("2026年第8号")

    assert db.fetchone("SELECT id FROM announcement_record WHERE id = ?", (stale_id,)) is not None


def test_reparse_audit_write_failure_keeps_old_rows(tmp_path, monkeypatch) -> None:
    """审计写失败时不删除：旧行保留，异常上抛。"""
    db, stale_id = _seed_reparse_db(tmp_path / "reparse_audit_fail.db")

    def _boom(**kwargs):
        raise RuntimeError("audit db down")

    monkeypatch.setattr("pilotstd.core.audit.write_audit", _boom)
    crawler = _crawler(db, _reparse_adapter(), AnnouncementMatcher(db))
    with pytest.raises(RuntimeError, match="audit write failed"):
        crawler.reparse_from_source("2026年第8号")

    assert db.fetchone("SELECT id FROM announcement_record WHERE id = ?", (stale_id,)) is not None


def test_reparse_silent_audit_loss_keeps_old_rows(tmp_path, monkeypatch) -> None:
    """`write_audit` 静默吞错（无审计行）也必须被回读发现，删除不执行。"""
    db, stale_id = _seed_reparse_db(tmp_path / "reparse_audit_silent.db")
    monkeypatch.setattr("pilotstd.core.audit.write_audit", lambda **kwargs: None)

    crawler = _crawler(db, _reparse_adapter(), AnnouncementMatcher(db))
    with pytest.raises(RuntimeError, match="audit row missing"):
        crawler.reparse_from_source("2026年第8号")

    assert db.fetchone("SELECT id FROM announcement_record WHERE id = ?", (stale_id,)) is not None


# ── 附件后台解析：删除前导出 + 审计 ────────────────────────────


def test_attachment_parse_exports_and_audits_before_delete(tmp_path, export_dir, monkeypatch) -> None:
    """附件替换路径的 DELETE 之前同样必须先有导出文件 + 审计行。"""
    announce_no = "2026年第7号"
    db = _seed_attachment_db(tmp_path / "attachment.db", announce_no)
    _patch_attachment_parsing(monkeypatch, db)

    from docker.api._announce_detail_parse import _parse_attachment_bg

    original_execute = db.execute
    probed: dict[str, object] = {}

    def _spy(sql, params=()):
        if "DELETE FROM announcement_record" in sql:
            probed["files"] = _export_files(export_dir)
            probed["audit"] = read_audit(action=REPLACE_ACTION, limit=5)
        return original_execute(sql, params)

    monkeypatch.setattr(db, "execute", _spy)
    _parse_attachment_bg(1, announce_no, "http://example.com/a.wps", source_site="announcement_gb", pid="p1")

    files = probed["files"]
    assert files, "DELETE 执行前必须先落盘导出文件"
    payload = json.loads(Path(files[0]).read_text(encoding="utf-8"))
    assert payload["count"] == 2
    assert {row["standard_number"] for row in payload["rows"]} == {"GB 1-2020", "GB 2-2020"}
    assert payload["reason"] == "attachment_reparse_replace_all"

    audit_rows = probed["audit"]
    assert audit_rows, "DELETE 执行前必须已写入审计行"
    detail = audit_rows[0]["detail"]
    assert detail["count"] == 2
    assert detail["reason"] == "attachment_reparse_replace_all"
    assert Path(detail["export_path"]).exists()

    # 导出/审计通过后替换照常完成：旧标准号已被新解析结果取代
    codes = {r["standard_number"] for r in db.fetchall("SELECT standard_number FROM announcement_record")}
    assert codes == {"GB 9-2026"}


def test_attachment_parse_export_failure_keeps_old_rows(tmp_path, monkeypatch, caplog) -> None:
    """附件解析导出失败：跳过替换、旧行保留，并留下可见错误日志。"""
    announce_no = "2026年第6号"
    db = _seed_attachment_db(tmp_path / "attachment_blocked.db", announce_no)
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setattr("pilotstd.core.config.paths.get_data_dir", lambda: str(blocked))
    _patch_attachment_parsing(monkeypatch, db)

    from docker.api._announce_detail_parse import _parse_attachment_bg

    with caplog.at_level(logging.ERROR):
        _parse_attachment_bg(
            1, announce_no, "http://example.com/a.wps", source_site="announcement_gb", pid="p1"
        )

    codes = {r["standard_number"] for r in db.fetchall("SELECT standard_number FROM announcement_record")}
    assert codes == {"GB 1-2020", "GB 2-2020"}, "导出失败时旧记录必须原样保留"
    assert any("导出/审计失败" in rec.getMessage() for rec in caplog.records), "失败必须可见"
