"""归档 PDF 回填 Web 控制核心测试：临时 DB + 假 runner；只读 dry-run、单飞/停止/失败/摘要脱敏。"""

from __future__ import annotations

import json
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from pilotstd.archive_pdf import b_web_backfill
from pilotstd.archive_pdf.b_web_backfill import (
    BackfillControlError,
    BackfillController,
    BackfillRunRequest,
    paths_for,
)
from pilotstd.core.db import Database
from pilotstd.core.time_utils import iso_now

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SECRET_PATH = "/secret/server/path/leak.pdf"


@pytest.fixture(autouse=True)
def _clear_standard_root_for_backfill(monkeypatch):
    """CI 全局 STANDARD_ROOT 会覆盖注入的临时库根；清掉以确保测试使用临时库根。"""
    monkeypatch.delenv("STANDARD_ROOT", raising=False)


class _Cfg:
    """最小配置桩：只提供库根，其余 archive_pdf.b.* 走 FACTORY_DEFAULTS。"""

    def __init__(self, library: Path) -> None:
        self.library = str(library)

    def get(self, key: str, default: Any = None) -> Any:
        if key == "storage.root_dir":
            return self.library
        return default


class _BadCfg:
    """配置读取即失败的桩，验证 config_invalid 前置错误。"""

    def get(self, key: str, default: Any = None) -> Any:
        raise RuntimeError("cfg broken")


def _seed_db(db_path: Path, files: list[Path]) -> None:
    """建立临时真实库并写入历史 file_index 行（与 CLI 测试同口径）。"""
    database = Database(str(db_path))
    try:
        for path in files:
            database.execute(
                "INSERT INTO file_index (file_path, file_hash, status, scanned_at, file_status) VALUES (?,?,?,?,?)",
                (str(path), "legacy-hash", "现行", "2027-01-01T00:00:00+08:00", "active"),
            )
    finally:
        database.close_all()


def _archive_counts(db_path: Path) -> dict[str, int]:
    database = Database(str(db_path))
    try:
        return {
            table: int(database.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"])
            for table in (
                "archive_pdf_lineage", "archive_pdf_job", "archive_pdf_attempt",
                "archive_pdf_page_result", "archive_pdf_text_index",
            )
        }
    finally:
        database.close_all()


def _report(*, interrupted: bool = False, run_id: str = "run-1") -> dict[str, Any]:
    """构造带回路径/items/正文哨兵的完整报告，验证摘要只取白名单。"""
    return {
        "schema_version": 1,
        "kind": "archive-pdf-backfill",
        "generated_at": "2027-01-01T00:00:00+08:00",
        "dry_run": False,
        "run_id": run_id,
        "db_path": "/secret/wechat/credentials.json",
        "library_root": "/secret/library/root",
        "state_file": "/secret/state.json",
        "selection": {
            "file_index_rows": 4, "active_pdf_rows": 3, "candidates": 2, "selected": 2, "resumed": 0,
            "candidate_ids": [1, 2], "selected_ids": [1, 2],
            "excluded": {"inactive": 1, "already_indexed": 1},
        },
        "run": {
            "started_at": "2027-01-01T00:00:00+08:00", "finished_at": "2027-01-01T00:00:01+08:00",
            "elapsed_s": 1.2, "processed": 2, "completed": 1, "partial": 1, "skipped": 0, "failed": 0,
            "interrupted": interrupted, "processed_ids": [1, 2],
        },
        "overall": {
            "known_candidates": 2, "attempted": 2, "indexed_candidates": 1, "completed": 1, "partial": 1,
            "skipped": 0, "failed": 0, "in_progress": 0,
            "candidate_coverage": {"count": 2, "known": 2, "label": "2/2", "ratio": 1.0},
            "indexed_coverage": {"count": 1, "known": 2, "label": "1/2", "ratio": 0.5},
            "pages_total": 5, "pages_indexed": 4, "pages_ocr": 1, "pages_exempt": 0, "pages_failed": 1,
            "text_rows": 4, "index_chars": 99,
            "failed_pages": [{"file_index_id": 2, "page_no": 5, "error_code": "OCR_EMPTY_UNEXPECTED"}],
            "first_started_at": "2027-01-01T00:00:00+08:00", "last_finished_at": "2027-01-01T00:00:01+08:00",
        },
        "items": [{"file_index_id": 1, "file_name": "secret.pdf", "text": "secret-body-text"}],
        "db_counts": {"archive_pdf_job": 2, "archive_pdf_text_index": 4},
    }


def _wait_idle(controller: BackfillController, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not controller.is_running():
            return
        time.sleep(0.01)
    raise AssertionError("回填后台线程未在超时内结束")


def _library(tmp_path: Path) -> Path:
    library = tmp_path / "library"
    library.mkdir()
    return library


def test_paths_follow_cli_defaults_and_keep_state_compatible(tmp_path: Path) -> None:
    """state 与 CLI 默认同名；report/status 为 Web 服务器派生文件。"""
    db_path = str(tmp_path / "pilotstd.db")
    paths = paths_for(db_path)
    assert paths.state == Path(f"{db_path}.backfill-state.json")
    assert paths.report == Path(f"{db_path}.backfill-report.json")
    assert paths.status == Path(f"{db_path}.backfill-web-status.json")


def test_dry_run_reads_only_and_returns_redacted_counts(tmp_path: Path) -> None:
    """dry-run：ReadOnlyDatabase 只读；不写 DB/state/report/status，不返回路径/items/ids。"""
    library = _library(tmp_path)
    text = library / "text.pdf"
    shutil.copy2(TEXT_FIXTURE, text)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [text])
    before = _archive_counts(db_path)
    controller = BackfillController()

    result = controller.dry_run(str(db_path), _Cfg(library))

    assert result["dry_run"] is True
    assert result["selection"]["file_index_rows"] == 1
    assert result["selection"]["active_pdf_rows"] == 1
    assert result["selection"]["candidates"] == 1 and result["selection"]["selected"] == 1
    assert result["selection"]["excluded"]["inactive"] == 0
    assert result["coverage"]["total_active_pdfs"] == 1
    assert result["coverage"]["indexed_active_pdfs"] == 0
    assert _archive_counts(db_path) == before
    paths = paths_for(str(db_path))
    assert not paths.state.exists() and not paths.report.exists() and not paths.status.exists()
    text_result = json.dumps(result, ensure_ascii=False)
    for forbidden in ("candidate_ids", "selected_ids", "file_path", "library_root", "db_path", str(tmp_path)):
        assert forbidden not in text_result


def test_dry_run_preconditions_return_safe_codes(tmp_path: Path) -> None:
    """库/库根/配置缺失时显式安全失败，不创建空库/空目录。"""
    library = _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])
    controller = BackfillController()

    with pytest.raises(BackfillControlError) as missing_root:
        controller.dry_run(str(db_path), _Cfg(tmp_path / "missing-root"))
    assert missing_root.value.code == "library_root_missing"

    missing_db = tmp_path / "missing.db"
    with pytest.raises(BackfillControlError) as missing:
        controller.dry_run(str(missing_db), _Cfg(library))
    assert missing.value.code == "db_not_found" and not missing_db.exists()

    with pytest.raises(BackfillControlError) as bad_cfg:
        controller.dry_run(str(db_path), _BadCfg())
    assert bad_cfg.value.code == "config_invalid"


def test_start_is_single_flight_stop_is_cooperative_and_persists_status(tmp_path: Path) -> None:
    """start 单飞拒绝重复；stop 置事件后 worker 收口为 stopped 并落状态/报告。"""
    library = _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])
    entered, release = threading.Event(), threading.Event()
    captured: list[BackfillRunRequest] = []

    def runner(request: BackfillRunRequest) -> dict[str, Any]:
        captured.append(request)
        entered.set()
        while not request.stop_event.is_set() and not release.is_set():
            time.sleep(0.01)
        return _report(interrupted=request.stop_event.is_set())

    controller = BackfillController(runner=runner)
    try:
        assert controller.start(str(db_path), _Cfg(library)) == {"started": True, "reason": ""}
        assert entered.wait(3)
        assert controller.is_running() is True
        with pytest.raises(BackfillControlError) as conflict:
            controller.start(str(db_path), _Cfg(library))
        assert conflict.value.code == "already_running"
        assert controller.stop() == {"stop_requested": True, "running": True}
        assert controller.stop() == {"stop_requested": True, "running": True}
        _wait_idle(controller)

        status = controller.status(str(db_path))
        assert status["running"] is False
        assert status["run"]["status"] == "stopped"
        assert status["run"]["run_id"] == "run-1"
        assert status["run"]["stop_requested"] is True
        assert status["report"]["found"] is True
        paths = paths_for(str(db_path))
        assert paths.status.is_file() and paths.report.is_file()
        # 默认续跑：传给 run_backfill 的 state 与 CLI 默认路径一致，stop_event 为同一事件。
        assert captured[0].state_path == paths.state and captured[0].stop_event is not None
    finally:
        release.set()
        controller.reset_for_tests()


def test_completed_run_summary_never_exposes_paths_items_or_body(tmp_path: Path) -> None:
    """完成状态：报告/状态落盘；摘要只含计数/状态/时间，不含路径/items/正文/ids。"""
    library = _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])
    controller = BackfillController(runner=lambda _req: _report())
    try:
        controller.start(str(db_path), _Cfg(library))
        _wait_idle(controller)
        status = controller.status(
            str(db_path),
            coverage={"total_active_pdfs": 2, "indexed_active_pdfs": 1, "unindexed_active_pdfs": 1,
                      "indexed_pages": 4, "indexed_chars": 99, "jobs": {"completed": 1}},
        )
    finally:
        controller.reset_for_tests()
    assert status["run"]["status"] == "completed"
    assert status["report"]["found"] is True
    assert status["report"]["selection"]["candidates"] == 2
    assert status["report"]["overall"]["candidate_coverage"]["label"] == "2/2"
    assert status["report"]["overall"]["failed_pages_count"] == 1
    assert status["coverage"]["total_active_pdfs"] == 2
    assert status["state"]["found"] is False
    text = json.dumps(status, ensure_ascii=False)
    for forbidden in (
        "candidate_ids", "selected_ids", "processed_ids", "secret.pdf", "secret-body-text",
        "credentials", "/secret", "items", "file_name", "raw_text", "snippet",
    ):
        assert forbidden not in text
    assert str(tmp_path) not in text


def test_background_failure_writes_failed_status_with_safe_code(tmp_path: Path) -> None:
    """后台异常：状态 failed + 安全 error_code；不把异常文本/路径透给监控，不伪造报告。"""
    library = _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])

    def broken(_req: BackfillRunRequest) -> dict[str, Any]:
        raise RuntimeError(f"cannot read {SECRET_PATH}")

    controller = BackfillController(runner=broken)
    try:
        controller.start(str(db_path), _Cfg(library))
        _wait_idle(controller)
        status = controller.status(str(db_path))
    finally:
        controller.reset_for_tests()
    assert status["run"]["status"] == "failed" and status["running"] is False
    assert status["run"]["error_code"] == "backfill_failed"
    assert status["report"]["found"] is False
    assert SECRET_PATH not in json.dumps(status, ensure_ascii=False)
    assert paths_for(str(db_path)).status.is_file()


def test_stale_running_status_is_reported_interrupted_and_state_is_summarized(tmp_path: Path) -> None:
    """进程重启后状态文件残留 running → 不误报运行中；state/report 原始明细被白名单过滤。"""
    _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])
    paths = paths_for(str(db_path))
    paths.status.write_text(json.dumps({
        "schema_version": 1, "kind": "archive-pdf-backfill-web-status", "status": "running",
        "run_id": "run-old", "started_at": "2027-01-01T00:00:00+08:00", "finished_at": "",
        "updated_at": "2027-01-01T00:01:00+08:00", "stop_requested": False, "error_code": "",
    }), encoding="utf-8")
    paths.state.write_text(json.dumps({
        "schema_version": 1, "run_id": "run-old", "db_path": "/secret/db", "library_root": "/secret/lib",
        "started_at": "2027-01-01T00:00:00+08:00", "updated_at": "2027-01-01T00:01:00+08:00",
        "known_candidate_ids": [1, 2], "next_batch_no": 1,
        "items": {
            "1": {"status": "COMPLETED", "pages_total": 2, "pages_indexed": 2, "text_rows": 2,
                  "index_chars": 10, "failed_pages": []},
            "2": {"status": "PARTIAL", "pages_total": 3, "pages_indexed": 2, "text_rows": 2,
                  "index_chars": 20, "failed_pages": [{"file_index_id": 2, "page_no": 3}]},
        },
    }), encoding="utf-8")
    paths.report.write_text(json.dumps(_report()), encoding="utf-8")

    controller = BackfillController()
    status = controller.status(str(db_path), coverage=None)
    assert status["running"] is False
    assert status["run"]["status"] == "interrupted" and status["run"]["run_id"] == "run-old"
    state = status["state"]
    assert state["found"] is True and state["overall"]["known_candidates"] == 2
    assert state["overall"]["attempted"] == 2 and state["overall"]["indexed_candidates"] == 2
    assert state["overall"]["candidate_coverage"]["label"] == "2/2"
    assert state["overall"]["pages_total"] == 5 and state["overall"]["failed_pages_count"] == 1
    text = json.dumps(status, ensure_ascii=False)
    for forbidden in ("/secret", "secret.pdf", "failed_pages\": [", "known_candidate_ids", "items"):
        assert forbidden not in text


def test_stop_without_running_is_idempotent_false(tmp_path: Path) -> None:
    """没有运行中的回填时 stop 返回 false，不伪造停止成功。"""
    controller = BackfillController()
    assert controller.stop() == {"stop_requested": False, "running": False}


def test_default_runner_uses_resume_state_and_stop_event(tmp_path: Path, monkeypatch) -> None:
    """默认后台执行走 Database(db_path) + run_backfill(dry_run=False, fresh=False, stop_event=...)。"""
    library = _library(tmp_path)
    db_path = tmp_path / "pilotstd.db"
    _seed_db(db_path, [])
    captured: dict[str, Any] = {}

    class _FakeDB:
        def __init__(self, path: str) -> None:
            self.path = path
            self.closed = False

        def close_all(self) -> None:
            self.closed = True

    def fake_run(database: Any, config: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update({"database": database, "config": config, **kwargs})
        return _report()

    monkeypatch.setattr(b_web_backfill, "Database", _FakeDB)
    monkeypatch.setattr(b_web_backfill, "run_backfill", fake_run)
    paths = paths_for(str(db_path))
    request = BackfillRunRequest(
        db_path=str(db_path), config=object(), library_root=str(library), state_path=paths.state,
        report_path=paths.report, status_path=paths.status, stop_event=threading.Event(), started_at=iso_now(),
    )
    report = BackfillController()._run_job(request)
    assert report["run_id"] == "run-1"
    assert captured["dry_run"] is False and captured["fresh"] is False
    assert captured["state_path"] == paths.state and captured["stop_event"] is request.stop_event
    assert captured["batch_size"] == b_web_backfill.DEFAULT_BATCH_SIZE
    assert captured["min_interval_seconds"] == b_web_backfill.DEFAULT_MIN_INTERVAL_SECONDS
    assert captured["database"].closed is True
