"""P2-30：后台附件解析 INSERT 补齐 NOT NULL 列 + 失败可见性（真实 schema 证据）。

覆盖两条用户裁定：

1. `_parse_attachment_bg` 的 `INSERT INTO announcement_record` 必须写 `source_site` / `pid`
   （以及同为 NOT NULL 的 `fetched_at`），在真实迁移链 schema 上可成功写入；
2. 下载失败 / 解析无标准 / 解析异常 / 导出失败必须留下证据：
   `fetch_failures`（稳定 `reason_code`）+ `announcements.parse_status='failed'`，
   不得静默，也不得让 `/parse-status` 轮询把失败永远报成 pending；成功路径保持 completed。

另加两条边界：
- 附件链失败码不被“站点抓取成功”核销（默认 `unresolved_only=True` 读侧仍可见）；
- 失败后重试成功不产生重复公告行，`announcements.id` 不被 REPLACE 换掉。
"""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from pilotstd.announce.persistence import AnnouncePersistence
from pilotstd.core.db import Database

ANNOUNCE_NO = "2026年第9号"
SOURCE_SITE = "announcement_gb"
PID = "p1"
ATTACHMENT_URL = "http://example.com/attachments/a.wps"


@pytest.fixture
def parse_env(tmp_path, monkeypatch):
    """真实迁移链临时库 + 一条 pending 公告；不触网、不写仓库 data/。"""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr("pilotstd.core.config.paths.get_data_dir", lambda: str(data_dir))

    db = Database(str(tmp_path / "p230.db"))
    db.execute(
        "INSERT INTO announcements"
        " (source_site, pid, announce_no, title, publish_date, attachment_url, parse_status)"
        " VALUES (?, ?, ?, ?, ?, ?, 'pending')",
        (SOURCE_SITE, PID, ANNOUNCE_NO, "测试公告", "2026-01-01", ATTACHMENT_URL),
    )
    announcement_id = db.fetchone(
        "SELECT id FROM announcements WHERE announce_no = ?", (ANNOUNCE_NO,)
    )["id"]
    monkeypatch.setattr(
        "docker.api._announce_detail_parse._get_mgr", lambda: SimpleNamespace(db=db)
    )
    yield SimpleNamespace(db=db, announcement_id=announcement_id, data_dir=data_dir)
    db.close_all()


def _patch_download(monkeypatch, data: bytes | None = b"attachment-bytes") -> None:
    monkeypatch.setattr(
        "pilotstd.announcement.parser.download_attachment", lambda url: data
    )


def _patch_parser(monkeypatch, items: list[dict], meta: dict | None = None) -> None:
    monkeypatch.setattr(
        "pilotstd.announcement.parser.parse_announcement_detail",
        lambda **kwargs: (list(items), dict(meta or {})),
    )


def _run(parse_env, **overrides) -> None:
    from docker.api._announce_detail_parse import _parse_attachment_bg

    kwargs = {
        "source_site": SOURCE_SITE,
        "pid": PID,
        "ann_title": "公告标题",
        "publish_date": "2026-01-05",
        "source_url": "http://example.com/detail",
    }
    kwargs.update(overrides)
    _parse_attachment_bg(parse_env.announcement_id, ANNOUNCE_NO, ATTACHMENT_URL, **kwargs)


def _announcement(db) -> dict:
    return db.fetchone(
        "SELECT id, parse_status, title, publish_date FROM announcements"
        " WHERE announce_no = ?",
        (ANNOUNCE_NO,),
    )


def _failures(db) -> list[dict]:
    return db.fetchall(
        "SELECT task_type, source_site, error_message, reason_code, resolved"
        " FROM fetch_failures ORDER BY id"
    )


def _parse_status(db) -> dict:
    from docker.api.announce_detail import get_parse_status

    return get_parse_status(ANNOUNCE_NO, mgr=SimpleNamespace(db=db))


# ── 1. 成功路径：真实 schema 可写 + completed 可持续 ──────────────────────────


def test_success_insert_fills_not_null_columns_on_real_schema(parse_env, monkeypatch) -> None:
    """成功后 source_site/pid/fetched_at 有值，announcements.id 不变、状态 completed。"""
    items = [
        {"std_code": "GB/T 1-2026", "std_name": "标准一", "publish_date": "2026-02-01"},
        {"std_code": "GB/T 2-2026", "std_name": "标准二"},
    ]
    _patch_download(monkeypatch)
    _patch_parser(monkeypatch, items, {"source": "attachment", "title": "解析标题"})

    _run(parse_env)

    rows = parse_env.db.fetchall(
        "SELECT * FROM announcement_record ORDER BY row_index"
    )
    assert [r["standard_number"] for r in rows] == ["GB/T 1-2026", "GB/T 2-2026"]
    for row in rows:
        assert row["source_site"] == SOURCE_SITE
        assert row["pid"] == PID
        assert row["announcement_id"] == parse_env.announcement_id
        assert row["fetched_at"], "fetched_at 也是 NOT NULL 列，必须显式写入"
        assert row["updated_at"] == row["fetched_at"]
        assert row["source_type"] == "附件解析"
        assert row["row_index"] in (1, 2)

    ann = _announcement(parse_env.db)
    assert ann["id"] == parse_env.announcement_id, "REPLACE 换 id 会让 /parse-status 恒 pending"
    assert ann["parse_status"] == "completed"
    assert ann["title"] == "公告标题"  # 显式表头优先于 parser meta
    assert _failures(parse_env.db) == []


def test_success_status_endpoint_reports_completed(parse_env, monkeypatch) -> None:
    """轮询端必须看到 completed（record_count 按公告 id 统计，id 不能被换）。"""
    _patch_download(monkeypatch)
    _patch_parser(monkeypatch, [{"std_code": "GB/T 1-2026", "std_name": "标准一"}])

    _run(parse_env)

    assert _parse_status(parse_env.db) == {"status": "completed", "record_count": 1}


# ── 2. 下载失败：fetch_failures + failed，不静默 ─────────────────────────────


@pytest.mark.parametrize("empty_data", [None, b""])
def test_download_failure_is_recorded(parse_env, monkeypatch, caplog, empty_data) -> None:
    _patch_download(monkeypatch, empty_data)
    _patch_parser(monkeypatch, [{"std_code": "GB/T 1-2026", "std_name": "x"}])

    with caplog.at_level(logging.ERROR, logger="docker.api._announce_detail_parse"):
        _run(parse_env)

    failures = _failures(parse_env.db)
    assert len(failures) == 1, "下载失败必须写 fetch_failures，而不是只打日志"
    record = failures[0]
    assert record["task_type"] == "attachment_parse"
    assert record["source_site"] == SOURCE_SITE
    assert record["reason_code"] == "attachment_download_failed"
    assert ANNOUNCE_NO in record["error_message"]
    assert int(record["resolved"] or 0) == 0

    assert _announcement(parse_env.db)["parse_status"] == "failed"
    assert _parse_status(parse_env.db)["status"] == "failed", "失败不得一直报 pending"
    assert parse_env.db.fetchone("SELECT COUNT(*) AS c FROM announcement_record")["c"] == 0
    assert any(r.levelno >= logging.ERROR and ANNOUNCE_NO in r.getMessage() for r in caplog.records)


# ── 3. 解析无标准：fetch_failures + failed ───────────────────────────────────


def test_parse_empty_is_recorded(parse_env, monkeypatch) -> None:
    _patch_download(monkeypatch)
    _patch_parser(monkeypatch, [])

    _run(parse_env)

    failures = _failures(parse_env.db)
    assert len(failures) == 1
    assert failures[0]["reason_code"] == "attachment_parse_empty"
    assert ANNOUNCE_NO in failures[0]["error_message"]
    assert _announcement(parse_env.db)["parse_status"] == "failed"
    assert _parse_status(parse_env.db)["status"] == "failed"


# ── 4. 异常路径：解析器抛错 / 下载抛错都要落库且不 pending ────────────────────


def test_parser_exception_is_recorded(parse_env, monkeypatch) -> None:
    _patch_download(monkeypatch)

    def _boom(**kwargs):
        raise RuntimeError("parser exploded")

    monkeypatch.setattr("pilotstd.announcement.parser.parse_announcement_detail", _boom)

    _run(parse_env)

    failures = _failures(parse_env.db)
    assert len(failures) == 1
    assert failures[0]["reason_code"] == "attachment_parse_failed"
    assert "parser exploded" in failures[0]["error_message"]
    assert _announcement(parse_env.db)["parse_status"] == "failed"
    assert _parse_status(parse_env.db)["status"] == "failed"


def test_download_exception_is_recorded(parse_env, monkeypatch) -> None:
    def _boom(url):
        raise ConnectionError("network down")

    monkeypatch.setattr("pilotstd.announcement.parser.download_attachment", _boom)
    _patch_parser(monkeypatch, [{"std_code": "GB/T 1-2026", "std_name": "x"}])

    _run(parse_env)

    failures = _failures(parse_env.db)
    assert len(failures) == 1
    assert failures[0]["reason_code"] == "attachment_download_failed"
    assert "network down" in failures[0]["error_message"]
    assert _announcement(parse_env.db)["parse_status"] == "failed"
    assert _parse_status(parse_env.db)["status"] == "failed"


def test_export_failure_is_recorded(parse_env, monkeypatch, tmp_path) -> None:
    """删除前导出失败：旧记录保留，同时留下 attachment_export_failed 证据。"""
    _patch_download(monkeypatch)
    _patch_parser(monkeypatch, [{"std_code": "GB/T 9-2026", "std_name": "新标准"}])
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")
    monkeypatch.setattr("pilotstd.core.config.paths.get_data_dir", lambda: str(blocked))

    _run(parse_env)

    failures = _failures(parse_env.db)
    assert len(failures) == 1
    assert failures[0]["reason_code"] == "attachment_export_failed"
    assert _announcement(parse_env.db)["parse_status"] == "failed"
    # 导出失败时不得删除/写入 announcement_record
    assert parse_env.db.fetchone("SELECT COUNT(*) AS c FROM announcement_record")["c"] == 0


# ── 5. 失败可见性不被“站点抓取成功”核销 ─────────────────────────────────────


def test_attachment_failure_survives_site_resolve(parse_env, monkeypatch) -> None:
    _patch_download(monkeypatch, None)
    _run(parse_env)

    AnnouncePersistence(parse_env.db).resolve_site_failures(SOURCE_SITE)

    record = _failures(parse_env.db)[0]
    assert record["reason_code"] == "attachment_download_failed"
    assert int(record["resolved"] or 0) == 0, "站点抓取成功不能把附件解析失败核销掉"


# ── 6. 失败后重试成功：无重复行、无非法状态 ─────────────────────────────────


def test_retry_after_failure_has_no_duplicate_status(parse_env, monkeypatch) -> None:
    _patch_download(monkeypatch, None)
    _run(parse_env)
    assert _announcement(parse_env.db)["parse_status"] == "failed"

    _patch_download(monkeypatch)
    _patch_parser(
        monkeypatch,
        [
            {"std_code": "GB/T 1-2026", "std_name": "标准一"},
            {"std_code": "GB/T 2-2026", "std_name": "标准二"},
        ],
    )
    _run(parse_env)
    _run(parse_env)  # 再跑一次确认幂等：DELETE + 重新 INSERT

    rows = parse_env.db.fetchall("SELECT standard_number FROM announcement_record")
    assert sorted(r["standard_number"] for r in rows) == ["GB/T 1-2026", "GB/T 2-2026"]
    assert parse_env.db.fetchone("SELECT COUNT(*) AS c FROM announcements")["c"] == 1
    ann = _announcement(parse_env.db)
    assert ann["id"] == parse_env.announcement_id
    assert ann["parse_status"] in {"pending", "parsing", "completed", "failed"}
    assert ann["parse_status"] == "completed"
    # 失败历史保留（不是被成功静默覆盖掉），但状态已转为 completed
    assert len(_failures(parse_env.db)) == 1
