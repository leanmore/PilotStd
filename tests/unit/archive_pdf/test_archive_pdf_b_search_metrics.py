"""本地 PDF 检索运行期指标：字段、隐私、来源、失败路径与读回容错。"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from pathlib import Path

import pytest

from pilotstd.archive_pdf import b_search_metrics as metrics
from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_search import (
    SearchCancelledError,
    SearchTimeoutError,
    search_local_pdf_text,
)
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.core.db import Database, DatabaseError

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def _indexed_db(tmp_path) -> Database:
    """真实 DB + 1 份已索引文本 PDF，供埋点集成路径使用。"""
    db = Database(str(tmp_path / "search-metrics.db"))
    source = tmp_path / "sample.pdf"
    source.write_bytes(TEXT_FIXTURE.read_bytes())
    db.execute(
        "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (str(source), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-30T00:00:00+08:00"),
    )
    index_pdf(db, source, config_from_settings(None))
    return db


def _record(**overrides):
    """构造一条直接写盘的合法记录，测试字段组合。"""
    values = {
        "source": "win",
        "query_chars": 1,
        "term_lengths": [1],
        "duration_ms": 12.5,
        "matched_pages": 0,
        "returned_hits": 0,
        "limit": 20,
        "outcome": "ok",
        "ts": "2026-12-30T20:00:00+08:00",
    }
    values.update(overrides)
    return values


def test_win_and_web_search_metrics_have_features_but_no_raw_query(tmp_path) -> None:
    """真实检索产生 Win/Web 两侧记录：词长特征/耗时/命中规模齐全，不落原文/片段/路径。"""
    db = _indexed_db(tmp_path)
    sentinel = "ZZSECRETQUERYTOKEN"
    try:
        hits = search_local_pdf_text(db, "Article 1", limit=1, source="web")
        assert len(hits) == 1 and "Article 1" in hits[0].snippet
        search_local_pdf_text(db, "龘", source="win")
        search_local_pdf_text(db, sentinel, source="win")
        search_local_pdf_text(db, "Article", source="win")
        search_local_pdf_text(db, "Article 1")  # 无来源（测试/基准）不记录
        search_local_pdf_text(db, "   ", source="win")
        search_local_pdf_text(None, "Article", source="web")
    finally:
        db.close()
    log = metrics.load_metrics()
    assert log.file_present is True and log.invalid_lines == 0
    assert len(log.records) == 4
    web, single, sentinel_record, long_word = log.records
    assert web["source"] == "web" and web["limit"] == 1 and web["matched_pages"] == 1
    assert web["returned_hits"] == 1 and web["outcome"] == "ok"
    assert web["query_chars"] == 9 and web["term_count"] == 2 and web["term_lengths"] == [7, 1]
    assert web["is_single_char"] is False and web["is_short_word"] is True
    assert single["source"] == "win" and single["is_single_char"] is True and single["is_short_word"] is True
    assert single["matched_pages"] == 0 and single["returned_hits"] == 0
    assert sentinel_record["query_chars"] == len(sentinel) and sentinel_record["matched_pages"] == 0
    assert long_word["is_single_char"] is False and long_word["is_short_word"] is False
    assert long_word["term_lengths"] == [7]
    assert set(web) == {
        "schema", "ts", "source", "query_chars", "term_count", "term_lengths", "is_single_char",
        "is_short_word", "duration_ms", "matched_pages", "returned_hits", "limit", "outcome",
    }
    for record in log.records:
        assert record["schema"] == 1 and record["duration_ms"] >= 0
        assert metrics.parse_metric_ts(record["ts"]) is not None
    raw = metrics.metrics_path().read_text(encoding="utf-8")
    assert str(tmp_path) in str(metrics.metrics_path()), "测试指标应被隔离在临时目录"
    for sensitive in ("Article", "龘", sentinel, "sample.pdf", str(tmp_path)):
        assert sensitive not in raw


def test_matched_pages_counts_all_valid_pages_not_only_returned_top_n(tmp_path) -> None:
    """命中页数统计全部有效命中页；结果规模只统计 Top-N 返回条数。"""
    db = _indexed_db(tmp_path)
    try:
        lineage = db.fetchone("SELECT lineage_id, current_sha256 FROM archive_pdf_lineage LIMIT 1")
        for page_no in (2, 3, 4):
            db.execute(
                "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
                "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
                (
                    lineage["lineage_id"], lineage["current_sha256"], page_no, "Article 1 extra page",
                    "b-text-v1:metrics-test", "c" * 64, "2026-12-30T00:00:00+08:00",
                ),
            )
        hits = search_local_pdf_text(db, "Article 1", limit=2, source="web")
        assert len(hits) == 2
    finally:
        db.close()
    log = metrics.load_metrics()
    assert len(log.records) == 1
    record = log.records[0]
    assert record["limit"] == 2 and record["returned_hits"] == 2 and record["matched_pages"] == 4


def test_timeout_cancel_and_error_outcomes_are_recorded(tmp_path) -> None:
    """超时/取消/错误保留真实 outcome；非 ok 记录不虚报命中页或结果数。"""
    db = _indexed_db(tmp_path)
    try:
        with pytest.raises(SearchTimeoutError):
            search_local_pdf_text(db, "Article 1", timeout_seconds=-1.0, source="win")
        event = threading.Event()
        event.set()
        with pytest.raises(SearchCancelledError):
            search_local_pdf_text(db, "Article 1", cancel_event=event, source="web")
    finally:
        db.close()

    class _BrokenDb:
        def fetchall(self, sql: str, params=()):
            raise sqlite3.OperationalError("simulated query failure")

    with pytest.raises(DatabaseError):
        search_local_pdf_text(_BrokenDb(), "Article", source="web")
    log = metrics.load_metrics()
    assert [record["outcome"] for record in log.records] == ["timeout", "cancelled", "error"]
    assert [record["source"] for record in log.records] == ["win", "web", "web"]
    assert [record["is_short_word"] for record in log.records] == [True, True, False]
    for record in log.records:
        assert record["matched_pages"] is None and record["returned_hits"] == 0
        assert record["is_single_char"] is False


def test_metric_write_failure_is_best_effort_and_does_not_break_search(tmp_path, monkeypatch, caplog) -> None:
    """写盘路径不可用只告警、不抛错；检索仍返回真实结果，日志不回显查询原文。"""
    db = _indexed_db(tmp_path)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory", encoding="utf-8")
    bad_path = blocker / "local_pdf_search_metrics.jsonl"
    monkeypatch.setenv(metrics.METRICS_ENV, str(bad_path))
    try:
        with caplog.at_level(logging.WARNING, logger="pilotstd.archive_pdf.b_search_metrics"):
            hits = search_local_pdf_text(db, "Article 1", source="win")
        assert len(hits) == 1
    finally:
        db.close()
    assert not bad_path.exists()
    messages = [record.getMessage() for record in caplog.records]
    assert any("local pdf search metric write failed" in message for message in messages)
    assert all("Article" not in message for message in messages)


def test_unknown_source_is_rejected_without_creating_record(tmp_path) -> None:
    """埋点只接受 win/web；CLI/测试误传来源不会落盘，也不抛异常。"""
    target = tmp_path / "metrics.jsonl"
    assert metrics.record_search_metric(**_record(source="cli"), path=target) is False
    assert not target.exists()
    assert metrics.record_search_metric(**_record(term_lengths=[]), path=target) is False
    assert not target.exists()


def test_load_metrics_tolerates_bad_lines_without_echoing_content(tmp_path, caplog) -> None:
    """坏 JSON/坏字段只计数并跳过；日志不回显可能含敏感内容的原始行。"""
    target = tmp_path / "custom" / "metrics.jsonl"
    assert metrics.record_search_metric(**_record(), path=target) is True
    with target.open("ab") as handle:
        handle.write(b"not-json-RAWSECRETQUERY\n")
        handle.write(json.dumps(
            {
                "schema": 1, "ts": "not-a-time", "source": "win", "query_chars": 1, "term_count": 1,
                "term_lengths": [1], "is_single_char": True, "is_short_word": True, "duration_ms": 1,
                "matched_pages": 0, "returned_hits": 0, "limit": 20, "outcome": "ok",
            }
        ).encode("utf-8") + b"\n")
        handle.write(b"\n")
    with caplog.at_level(logging.WARNING, logger="pilotstd.archive_pdf.b_search_metrics"):
        log = metrics.load_metrics(target)
    assert log.file_present is True and len(log.records) == 1 and log.invalid_lines == 3
    messages = "\n".join(record.getMessage() for record in caplog.records)
    assert "RAWSECRETQUERY" not in messages and "not-a-time" not in messages
    assert metrics.load_metrics(tmp_path / "missing.jsonl").file_present is False


def test_metrics_path_priority_and_default_data_metrics_dir(tmp_path, monkeypatch) -> None:
    """显式路径 > 环境变量 > 宿主 data_dir/metrics；与 logs/DB 分离。"""
    from pilotstd.core.config import host_paths

    explicit = metrics.metrics_path(tmp_path / "explicit.jsonl")
    assert explicit == tmp_path / "explicit.jsonl"
    monkeypatch.setenv(metrics.METRICS_ENV, str(tmp_path / "env.jsonl"))
    assert metrics.metrics_path() == tmp_path / "env.jsonl"
    monkeypatch.delenv(metrics.METRICS_ENV, raising=False)
    root = tmp_path / "host"
    for name in ("config", "data", "logs", "backups", "models"):
        (root / name).mkdir(parents=True)
    host_paths.configure_static(
        host_paths.PathSet(
            config_dir=str(root / "config"), data_dir=str(root / "data"), log_dir=str(root / "logs"),
            backup_dir=str(root / "backups"), model_dir=str(root / "models"), source="test",
        )
    )
    try:
        default = metrics.metrics_path()
        assert default == root / "data" / "metrics" / "local_pdf_search_metrics.jsonl"
        assert "logs" not in default.parts
    finally:
        host_paths.reset()


def test_concurrent_metric_writes_are_serialized_and_valid(tmp_path) -> None:
    """多线程搜索结果并发追加不会产生坏行（行级写入由进程内锁串行化）。"""
    target = tmp_path / "concurrent.jsonl"
    errors: list[BaseException] = []

    def _worker(index: int) -> None:
        try:
            for offset in range(5):
                assert metrics.record_search_metric(
                    **_record(ts=f"2026-12-30T20:00:{index * 5 + offset:02d}+08:00"), path=target
                )
        except BaseException as exc:  # noqa: BLE001 - 线程异常收集后由主线程断言
            errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(index,)) for index in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    log = metrics.load_metrics(target)
    assert log.file_present is True and log.invalid_lines == 0 and len(log.records) == 20
