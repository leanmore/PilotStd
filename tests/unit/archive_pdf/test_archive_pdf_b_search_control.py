"""P2-08：本地检索协作式取消与 SQLite 进度超时（b_search 控制路径）。"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_search import (
    SearchCancelledError,
    SearchTimeoutError,
    search_local_pdf_text,
)
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def _indexed_db(tmp_path) -> Database:
    """真实 DB + 1 份已索引 PDF，供取消/超时查询使用。"""
    db = Database(str(tmp_path / "search-control.db"))
    source = tmp_path / "sample.pdf"
    source.write_bytes(TEXT_FIXTURE.read_bytes())
    db.execute(
        "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (str(source), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-29T00:00:00+08:00"),
    )
    index_pdf(db, source, config_from_settings(None))
    return db


def test_cancel_event_raises_search_cancelled(tmp_path) -> None:
    """取消事件已置位：查询立即以 SearchCancelledError 中止，不返回部分结果。"""
    db = _indexed_db(tmp_path)
    try:
        event = threading.Event()
        event.set()
        with pytest.raises(SearchCancelledError):
            search_local_pdf_text(db, "Article 1", cancel_event=event)
    finally:
        db.close()


def test_timeout_raises_search_timeout(tmp_path) -> None:
    """超时：SQLite 进度回调中止查询并转 SearchTimeoutError（不是普通 DB 失败）。"""
    db = _indexed_db(tmp_path)
    try:
        with pytest.raises(SearchTimeoutError):
            search_local_pdf_text(db, "Article 1", timeout_seconds=-1.0)
    finally:
        db.close()
