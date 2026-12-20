"""WG-10 下载队列只读：download过滤/坏负载保留/状态与可重试摘要/筛选不改全量/DB不写。"""

from __future__ import annotations

import json

from pilotstd.core.db import Database
from pilotstd.download.local_queue_view import download_queue_summary, list_download_queue


def _row(db, task_id, status, payload, *, error="", task_type="download", retries=0, attempts=0):
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    db.execute(
        "INSERT INTO task_queue(task_id,task_type,status,total_items,completed_items,failed_items,"
        "created_at,updated_at,"
        "result_json,error_log) VALUES(?,?,?,1,?,?,?,?,?,?)",
        (
            task_id,
            task_type,
            status,
            1 if status in ("success", "skipped") else 0,
            1 if status == "failed" else 0,
            "2026-12-20T08:00:00",
            "2026-12-20T09:00:00",
            raw,
            error,
        ),
    )


def test_queue_projection_summary_filters_preserve_bad_payload_and_readonly(tmp_path):
    db = Database(str(tmp_path / "queue.db"))
    try:
        _row(
            db,
            "download:1",
            "success",
            {
                "standard_number": "GB 1-2020",
                "standard_name": "标准一",
                "source_site": "std_gov",
                "retry_count": 0,
                "max_retries": 3,
                "saved_path": "C:/x.pdf",
            },
        )
        _row(
            db,
            "download:2",
            "failed",
            {
                "standard_number": "HB 2-2020",
                "standard_name": "行标二",
                "source_site": "hbba",
                "retry_count": 1,
                "max_retries": 3,
                "reason_code": "network",
                "error_message": "timeout",
                "queue_attempts": 1,
                "next_retry_at": "2026-12-20T10:00:00",
            },
        )
        _row(
            db,
            "download:3",
            "failed",
            {
                "standard_number": "GB 3-2020",
                "standard_name": "国标三",
                "reason_code": "not_found",
                "error_message": "404 not found",
                "retry_count": 3,
                "max_retries": 3,
            },
        )
        _row(
            db,
            "download:4",
            "skipped",
            {"standard_number": "DB 4-2020", "standard_name": "地标四", "reason_code": "adopted"},
        )
        _row(db, "download:5", "running", "{broken json", error="raw broken payload")
        _row(db, "scan:6", "failed", {"standard_number": "GB 6-2020"}, task_type="scan")
        before = [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM task_queue ORDER BY task_id")]
        summary = download_queue_summary(db)
        assert summary["total"] == 5, "非download行不得混入摘要"
        assert summary["by_status"]["success"] == 1 and summary["by_status"]["skipped"] == 1
        assert summary["by_status"]["failed"] == 2 and summary["by_status"]["running"] == 1
        assert summary["failed_retryable"] == 1
        assert summary["bad_payload"] == 1
        failed = list_download_queue(db, status="failed")
        assert [x["task_id"] for x in failed["items"]] == ["download:3", "download:2"] or {
            x["task_id"] for x in failed["items"]
        } == {"download:2", "download:3"}
        assert {x["reason_code"] for x in failed["items"]} == {"network", "not_found"}
        hb = list_download_queue(db, keyword="HB")
        assert hb["total"] == 1 and hb["items"][0]["standard_number"] == "HB 2-2020"
        assert hb["items"][0]["retryable"] is True and hb["items"][0]["queue_attempts"] == 1
        bad = list_download_queue(db, keyword="download:5")
        assert bad["total"] == 1 and bad["items"][0]["payload_valid"] is False
        assert bad["items"][0]["status"] == "running" and bad["items"][0]["error_log"] == "raw broken payload"
        assert download_queue_summary(db) == summary, "筛选绝不改变全量摘要"
        after = [tuple(dict(r).items()) for r in db.fetchall("SELECT * FROM task_queue ORDER BY task_id")]
        assert after == before, "队列只读展示不得改状态/重试预算/负载"
    finally:
        db.close_all()


def test_non_dict_payload_is_bad_not_dropped(tmp_path):
    db = Database(str(tmp_path / "queue.db"))
    try:
        _row(db, "download:arr", "success", "[]")
        listed = list_download_queue(db)
        assert listed["total"] == 1 and listed["items"][0]["payload_valid"] is False
        assert download_queue_summary(db)["bad_payload"] == 1
    finally:
        db.close_all()
