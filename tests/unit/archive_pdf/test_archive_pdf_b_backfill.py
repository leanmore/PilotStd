"""B 通道历史文件回填测试：候选口径、dry-run、幂等、成功/PARTIAL/跳过、失败、限速与中断续跑。"""

from __future__ import annotations

import hashlib
import json
import shutil
import threading
from pathlib import Path
from typing import Any

import pytest
from pypdf import PdfWriter

from pilotstd.archive_pdf import b_backfill
from pilotstd.archive_pdf.b_backfill import BackfillError, ReadOnlyDatabase, run_backfill, select_candidates
from pilotstd.archive_pdf.b_channel import BReadError
from pilotstd.archive_pdf.b_extract import OcrLine
from pilotstd.core.db import Database

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
SCAN_FIXTURE = Path("tests/fixtures/compliance/policies/scan_policy_sample.pdf")
FORBIDDEN_KEYS = {"text", "snippet", "content", "ocr_text", "raw_text", "pdf_bytes"}


@pytest.fixture
def db(tmp_path):
    database = Database(str(tmp_path / "backfill.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture
def library(tmp_path):
    path = tmp_path / "library"
    path.mkdir()
    return path


def _seed(db: Any, path: Path, *, file_status: str = "active") -> int:
    """写入一条历史 file_index 行（只提供回填所需字段，模拟历史库）。"""
    db.execute(
        "INSERT INTO file_index (file_path, file_hash, status, scanned_at, file_status) VALUES (?,?,?,?,?)",
        (str(path), "legacy-hash", "现行", "2026-12-29T00:00:00+08:00", file_status),
    )
    row = db.fetchone("SELECT id FROM file_index WHERE file_path=?", (str(path),))
    assert row is not None
    return int(row["id"])


def _copy(library: Path, name: str = "text.pdf", source: Path = TEXT_FIXTURE) -> Path:
    target = library / name
    shutil.copy2(source, target)
    return target


def _combined(library: Path, name: str = "combined.pdf") -> Path:
    """3 页：第 1 页文字层 + 第 2/3 页扫描；用于 PARTIAL 场景。"""
    target = library / name
    writer = PdfWriter()
    writer.append(str(TEXT_FIXTURE))
    writer.append(str(SCAN_FIXTURE))
    writer.write(str(target))
    return target


def _blank(library: Path, name: str = "blank.pdf") -> Path:
    """空白 PDF：B 通道判为 SKIPPED/blank_document。"""
    target = library / name
    writer = PdfWriter()
    writer.add_blank_page(200, 200)
    writer.write(str(target))
    return target


def _corrupt(library: Path, name: str = "corrupt.pdf") -> Path:
    """非 PDF 字节的 .pdf 文件：B 通道记 FAILED/pdf_parse_error/PERMANENT。"""
    target = library / name
    target.write_bytes(b"not a pdf at all")
    return target


def _ocr_ok(_raw: bytes, page_no: int) -> list[OcrLine]:
    return [OcrLine(f"第{page_no}页识别内容", 0.99)]


def _ocr_p2_only(_raw: bytes, page_no: int) -> list[OcrLine]:
    """仅第 2 页 OCR 成功；第 3 页空结果 → 文档 PARTIAL。"""
    return [OcrLine("第二页OCR成功", 0.99)] if page_no == 2 else []


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _all_dicts(node: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(node, dict):
        rows.append(node)
        for value in node.values():
            rows.extend(_all_dicts(value))
    elif isinstance(node, list):
        for item in node:
            rows.extend(_all_dicts(item))
    return rows


def _run(db: Any, cfg: Any, library: Path, state: Path | None, **kwargs: Any) -> dict[str, Any]:
    kwargs.setdefault("ocr", _ocr_ok)
    kwargs.setdefault("min_interval_seconds", 0.0)
    return run_backfill(db, cfg, library_root=library, state_path=state, **kwargs)


def test_dry_run_candidate_contract_is_read_only(db, tmp_path, b_config) -> None:
    """dry-run 只读：候选=active+.pdf+库内存在+无可用索引；排除原因各归一类，不写 state/作业。"""
    library = tmp_path / "library"
    library.mkdir()
    text_a = _copy(library, "text-a.pdf")
    text_b = _copy(library, "text-b.PDF")
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    outside_pdf = _copy(outside_dir, "outside.pdf")
    missing = library / "missing.pdf"
    notes = library / "notes.txt"
    notes.write_text("not a pdf", encoding="utf-8")
    inactive = _copy(library, "inactive.pdf")
    assert _seed(db, text_a) == 1
    assert _seed(db, text_b, file_status="ACTIVE") == 2
    assert _seed(db, notes) == 3
    assert _seed(db, missing) == 4
    assert _seed(db, outside_pdf) == 5
    assert _seed(db, inactive, file_status="missing") == 6
    state = tmp_path / "state.json"
    database = tmp_path / "backfill.db"

    ro = ReadOnlyDatabase(str(database))
    before = ro.path
    try:
        report = run_backfill(ro, b_config, library_root=library, state_path=state, dry_run=True)
    finally:
        ro.close()
    assert before == str(database.resolve())
    selection = report["selection"]
    assert report["dry_run"] is True
    assert report["run_id"] is None and report["overall"] is None and report["items"] == []
    assert report["run"]["processed"] == 0 and report["run"]["interrupted"] is False
    assert selection["file_index_rows"] == 6
    assert selection["active_pdf_rows"] == 4
    assert selection["candidates"] == 2 and selection["selected"] == 2
    assert selection["candidate_ids"] == [1, 2] and selection["selected_ids"] == [1, 2]
    assert selection["excluded"] == {
        "inactive": 1, "not_pdf": 1, "outside_root": 1, "missing_file": 1,
        "identity_conflict": 0, "lineage_inactive": 0, "already_indexed": 0,
        "terminal_skipped": 0, "terminal_failed": 0, "in_progress": 0,
    }
    # dry-run 不写 state、不建血缘/作业/尝试/文本索引，候选 PDF 字节不变。
    assert not state.exists()
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_lineage")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 0
    assert db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] == 0


def test_run_completes_partial_and_skipped_with_counts_and_redacted_report(db, tmp_path, b_config) -> None:
    """三文件全量：COMPLETED/PARTIAL/SKIPPED 计数、失败页、文本/页统计、报告脱敏与 SHA 不变。"""
    library = tmp_path / "library"
    library.mkdir()
    text = _copy(library, "text.pdf")
    combined = _combined(library)
    blank = _blank(library)
    ids = [_seed(db, text), _seed(db, combined), _seed(db, blank)]
    shas_before = {path: _sha(path) for path in (text, combined, blank)}
    state = tmp_path / "state.json"
    report = _run(db, b_config, library, state, ocr=_ocr_p2_only)

    assert report["dry_run"] is False
    run = report["run"]
    assert (run["processed"], run["completed"], run["partial"], run["skipped"], run["failed"]) == (3, 1, 1, 1, 0)
    assert run["interrupted"] is False and run["processed_ids"] == ids
    overall = report["overall"]
    assert overall["known_candidates"] == 3 and overall["attempted"] == 3
    assert overall["candidate_coverage"]["label"] == "3/3"
    assert overall["indexed_coverage"]["label"] == "2/3"
    assert (overall["completed"], overall["partial"], overall["skipped"], overall["failed"]) == (1, 1, 1, 0)
    assert overall["pages_total"] == 5 and overall["pages_indexed"] == 3 and overall["pages_failed"] == 1
    assert overall["pages_ocr"] == 2 and overall["pages_exempt"] == 1
    assert len(overall["failed_pages"]) == 1
    failed = overall["failed_pages"][0]
    assert (failed["file_index_id"], failed["page_no"], failed["error_code"]) == (ids[1], 3, "OCR_EMPTY_UNEXPECTED")
    assert failed["ocr_status"] == "FAILED" and failed["indexed"] is False
    items = report["items"]
    assert [item["file_index_id"] for item in items] == ids
    assert [item["status"] for item in items] == ["COMPLETED", "PARTIAL", "SKIPPED"]
    assert [item["result_type"] for item in items] == ["B", "B", "NA"]
    assert [item["index_state"] for item in items] == ["INDEXED", "PARTIALLY_INDEXED", "NOT_NEEDED"]
    assert items[2]["skip_reason"] == "blank_document" and items[2]["text_rows"] == 0
    assert items[1]["failed_pages"] == [
        {"page_no": 3, "page_kind": "SCAN", "decision": "OCR_REQUIRED", "ocr_status": "FAILED",
         "error_code": "OCR_EMPTY_UNEXPECTED", "indexed": False}
    ]
    assert all(item["attempt_count"] == 1 and item["reused"] is False for item in items)
    assert overall["text_rows"] == sum(item["text_rows"] for item in items) == 3
    assert overall["index_chars"] == sum(item["index_chars"] for item in items) > 0
    assert report["db_counts"] == {
        "file_index": 3, "archive_pdf_lineage": 3, "archive_pdf_job": 3,
        "archive_pdf_attempt": 3, "archive_pdf_page_result": 5, "archive_pdf_text_index": 3,
    }
    # 报告/状态不含正文、片段、PDF 字节；条目不含路径键。
    serialized = json.dumps(report, ensure_ascii=False)
    assert "第二页OCR成功" not in serialized and "第2页识别内容" not in serialized
    found = {key for row in _all_dicts(report) for key in row if key in FORBIDDEN_KEYS}
    assert not found
    assert all("file_path" not in item for item in items)
    state_data = json.loads(state.read_text(encoding="utf-8"))
    assert state_data["run_id"] == report["run_id"]
    assert state_data["known_candidate_ids"] == ids and state_data["next_batch_no"] == 1
    assert set(state_data["items"]) == {str(item_id) for item_id in ids}
    # PDF/SHA 前后不变。
    assert {path: _sha(path) for path in (text, combined, blank)} == shas_before


def test_second_run_is_idempotent_and_new_file_is_picked_up(db, library, b_config) -> None:
    """已索引候选幂等跳过（不新增 job/attempt/文本行）；新增历史文件下一轮补入且覆盖率累计。"""
    text_a = _copy(library, "text-a.pdf")
    text_b = _copy(library, "text-b.pdf")
    ids = [_seed(db, text_a), _seed(db, text_b)]
    state = library.parent / "state.json"
    first = _run(db, b_config, library, state)
    assert first["run"]["completed"] == 2
    counts_before = dict(first["db_counts"])
    second = _run(db, b_config, library, state)
    assert second["run_id"] == first["run_id"]
    assert second["selection"]["candidates"] == 0
    assert second["selection"]["excluded"]["already_indexed"] == 2
    assert second["run"]["processed"] == 0
    assert second["db_counts"] == counts_before
    assert second["overall"]["candidate_coverage"]["label"] == "2/2"
    assert second["overall"]["indexed_coverage"]["label"] == "2/2"
    assert second["overall"]["attempted"] == 2
    # 同一状态文件再跑（无新候选）仍为幂等。
    extra = _copy(library, "extra.pdf")
    extra_id = _seed(db, extra)
    third = _run(db, b_config, library, state)
    assert third["selection"]["candidates"] == 1 and third["selection"]["selected_ids"] == [extra_id]
    assert third["run"]["completed"] == 1
    assert third["db_counts"]["archive_pdf_job"] == 3
    assert third["db_counts"]["archive_pdf_attempt"] == 3
    assert third["db_counts"]["archive_pdf_text_index"] == 3
    assert third["overall"]["known_candidates"] == 3 and third["overall"]["attempted"] == 3
    assert third["overall"]["candidate_coverage"]["label"] == "3/3"
    assert third["overall"]["indexed_coverage"]["label"] == "3/3"
    assert [item["file_index_id"] for item in third["items"]] == [*ids, extra_id]


def test_usable_text_index_any_index_version_skips_candidate(db, library, b_config, b_config_factory) -> None:
    """同一当前身份已有任一 index_version 的可用文本索引即视为已索引，不因配置不同重复 OCR。"""
    text = _copy(library, "text.pdf")
    _seed(db, text)
    state = library.parent / "state.json"
    first = _run(db, b_config, library, state)
    assert first["run"]["completed"] == 1
    other_config = b_config_factory(ocr_dpi=144)
    assert other_config.index_version() != b_config.index_version()
    candidates, selection = select_candidates(db, library_root=library, config=other_config)
    assert candidates == []
    assert selection["excluded"]["already_indexed"] == 1
    # 用另一配置同一状态文件运行：状态不匹配显式失败，要求 --fresh，避免静默混用覆盖。
    with pytest.raises(BackfillError, match="config_snapshot_hash"):
        _run(db, other_config, library, state)


def test_candidate_exclusions_cover_conflict_inactive_skipped_failed_and_in_progress(db, library, b_config) -> None:
    """身份冲突/血缘非 ACTIVE/终态跳过/终态失败/进行中各归一类且不改写原有血缘或作业。"""
    text = _copy(library, "text.pdf")
    blank = _blank(library)
    corrupt = _corrupt(library)
    other = _copy(library, "other.pdf")
    progress = _copy(library, "progress.pdf")
    ids = [_seed(db, path) for path in (text, blank, corrupt, other, progress)]
    state = library.parent / "state.json"
    first = _run(db, b_config, library, state, ocr=_ocr_ok)
    assert first["run"]["processed"] == 5
    assert first["run"]["completed"] == 3 and first["run"]["skipped"] == 1 and first["run"]["failed"] == 1
    # 作业级失败来自损坏 PDF（无正文），跳过来自空白页；均已有终态记录。
    statuses = {item["file_index_id"]: item for item in first["items"]}
    assert statuses[ids[2]]["status"] == "FAILED" and statuses[ids[2]]["failure_code"] == "pdf_parse_error"
    assert statuses[ids[1]]["status"] == "SKIPPED" and statuses[ids[1]]["skip_reason"] == "blank_document"
    # 1) text：文件内容变化但未对账 → identity_conflict。
    original_sha = _sha(text)
    text.write_bytes(text.read_bytes() + b"\n% changed after ingest\n")
    assert _sha(text) != original_sha
    # 2) other：血缘非 ACTIVE + 清空文本索引 → lineage_inactive。
    other_row = db.fetchone("SELECT lineage_id FROM archive_pdf_lineage WHERE current_path=?", (str(other),))
    assert other_row is not None
    db.execute("UPDATE archive_pdf_lineage SET file_status='MISSING' WHERE lineage_id=?", (other_row["lineage_id"],))
    db.execute("DELETE FROM archive_pdf_text_index WHERE lineage_id=?", (other_row["lineage_id"],))
    # 3) progress：删文本索引并把当前配置 job 置回 PROCESSING → in_progress。
    prog_row = db.fetchone("SELECT lineage_id FROM archive_pdf_lineage WHERE current_path=?", (str(progress),))
    assert prog_row is not None
    db.execute("DELETE FROM archive_pdf_text_index WHERE lineage_id=?", (prog_row["lineage_id"],))
    db.execute(
        "UPDATE archive_pdf_job SET status='PROCESSING', result_type=NULL, index_state='NOT_INDEXED', "
        "skip_reason=NULL, failure_code=NULL, failure_kind=NULL, target_sha256=NULL, target_size=NULL, "
        "finished_at=NULL WHERE lineage_id=?", (prog_row["lineage_id"],),
    )
    counts_before = {
        table: db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"]
        for table in ("archive_pdf_lineage", "archive_pdf_job", "archive_pdf_attempt", "archive_pdf_page_result")
    }
    candidates, selection = select_candidates(db, library_root=library, config=b_config)
    assert candidates == []
    assert selection["candidates"] == 0
    assert selection["excluded"] == {
        "inactive": 0, "not_pdf": 0, "outside_root": 0, "missing_file": 0,
        "identity_conflict": 1, "lineage_inactive": 1, "already_indexed": 0,
        "terminal_skipped": 1, "terminal_failed": 1, "in_progress": 1,
    }
    # 候选筛选只读：不改血缘身份、不新增作业/尝试/页结果。
    db_row = db.fetchone("SELECT current_sha256 FROM archive_pdf_lineage WHERE current_path=?", (str(text),))
    assert db_row is not None and db_row["current_sha256"] == original_sha
    counts_after = {
        table: db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"]
        for table in ("archive_pdf_lineage", "archive_pdf_job", "archive_pdf_attempt", "archive_pdf_page_result")
    }
    assert counts_after == counts_before
    # 用 --fresh 执行也应为无候选、零处理、零新增。
    report = _run(db, b_config, library, state, fresh=True)
    assert report["selection"]["candidates"] == 0 and report["run"]["processed"] == 0
    assert report["overall"]["candidate_coverage"]["label"] == "0/0"
    assert report["db_counts"]["archive_pdf_job"] == counts_before["archive_pdf_job"]


def test_interrupt_then_resume_covers_all_candidates(db, library, b_config) -> None:
    """停止事件在文件边界生效：首轮仅处理 1/3 并保留断点；续跑补齐 3/3、批次号递增。"""
    files = [_combined(library, f"combined-{index}.pdf") for index in range(3)]
    ids = [_seed(db, path) for path in files]
    state = library.parent / "state.json"
    stop_event = threading.Event()

    def _ocr_then_stop(_raw: bytes, page_no: int) -> list[OcrLine]:
        stop_event.set()
        return [OcrLine(f"第{page_no}页识别内容", 0.99)]

    first = _run(db, b_config, library, state, ocr=_ocr_then_stop, stop_event=stop_event, batch_size=2)
    assert first["run"]["interrupted"] is True
    assert first["run"]["processed"] == 1 and first["run"]["completed"] == 1
    assert first["selection"]["selected"] == 3
    assert first["overall"]["known_candidates"] == 3 and first["overall"]["attempted"] == 1
    assert first["overall"]["candidate_coverage"]["label"] == "1/3"
    assert first["items"][0]["file_index_id"] == ids[0]
    assert first["items"][0]["batch_id"].endswith("-b000")
    state_data = json.loads(state.read_text(encoding="utf-8"))
    assert state_data["known_candidate_ids"] == ids
    assert state_data["next_batch_no"] == 1 and list(state_data["items"]) == [str(ids[0])]
    # 续跑：已完成项作为 already_indexed 跳过，剩余 2 项在新批次 b001 完成；覆盖累计 3/3。
    second = _run(db, b_config, library, state, batch_size=2)
    assert second["run"]["interrupted"] is False
    assert second["selection"]["candidates"] == 2 and second["selection"]["excluded"]["already_indexed"] == 1
    assert second["selection"]["selected_ids"] == ids[1:]
    assert second["run"]["processed"] == 2 and second["run"]["completed"] == 2
    assert second["overall"]["known_candidates"] == 3 and second["overall"]["attempted"] == 3
    assert second["overall"]["candidate_coverage"]["label"] == "3/3"
    assert second["overall"]["indexed_coverage"]["label"] == "3/3"
    assert [item["file_index_id"] for item in second["items"]] == ids
    assert {item["batch_id"].rsplit("-b", 1)[1] for item in second["items"]} == {"000", "001"}
    assert second["db_counts"]["archive_pdf_job"] == 3
    assert second["db_counts"]["archive_pdf_attempt"] == 3


def test_rate_limit_sleeps_between_files_and_batch_ids_are_stable(db, library, b_config) -> None:
    """限速：相邻文件间隔至少 min_interval；批次号 b000/b001 按 batch_size 分组且续跑不串批。"""
    files = [_copy(library, f"text-{index}.pdf") for index in range(3)]
    _seed(db, files[0])
    _seed(db, files[1])
    _seed(db, files[2])
    sleeps: list[float] = []
    state = library.parent / "state.json"
    report = run_backfill(
        db, b_config, library_root=library, state_path=state, batch_size=2,
        min_interval_seconds=2.0, ocr=_ocr_ok, sleep=sleeps.append,
    )
    assert report["run"]["completed"] == 3
    assert len(sleeps) == 2
    assert all(1.9 < value <= 2.0 for value in sleeps)
    batch_ids = [item["batch_id"] for item in report["items"]]
    assert batch_ids[0] == batch_ids[1] and batch_ids[2] != batch_ids[0]
    assert batch_ids[0].endswith("-b000") and batch_ids[2].endswith("-b001")
    state_data = json.loads(state.read_text(encoding="utf-8"))
    assert state_data["next_batch_no"] == 2
    # 间隔为 0 时不调用 sleep。
    sleeps.clear()
    other_state = library.parent / "state-zero.json"
    run_backfill(
        db, b_config, library_root=library, state_path=other_state, batch_size=10,
        min_interval_seconds=0.0, ocr=_ocr_ok, sleep=sleeps.append,
    )
    assert sleeps == []


def test_option_and_state_validation_errors(db, tmp_path, b_config) -> None:
    """非法选项、缺失库根、损坏/异库状态、只读库缺失均显式失败，不静默继续。"""
    library = tmp_path / "library"
    library.mkdir()
    text = _copy(library, "text.pdf")
    _seed(db, text)
    state = tmp_path / "state.json"
    with pytest.raises(BackfillError):
        run_backfill(db, b_config, library_root=library, state_path=state, batch_size=0)
    with pytest.raises(BackfillError):
        run_backfill(db, b_config, library_root=library, state_path=state, limit=0)
    with pytest.raises(BackfillError):
        run_backfill(db, b_config, library_root=library, state_path=state, min_interval_seconds=-1)
    with pytest.raises(BackfillError):
        run_backfill(db, b_config, library_root=tmp_path / "missing-library", state_path=state)
    with pytest.raises(BackfillError):
        ReadOnlyDatabase(str(tmp_path / "missing.db"))
    assert not state.exists()
    # 正常跑一次生成状态；损坏状态或换库复用同一状态文件必须显式失败。
    first = _run(db, b_config, library, state)
    assert first["run"]["completed"] == 1
    other_db = Database(str(tmp_path / "other.db"))
    try:
        with pytest.raises(BackfillError, match="db_path"):
            _run(other_db, b_config, library, state)
        assert other_db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] == 0
    finally:
        other_db.close_all()
    state.write_text("{broken", encoding="utf-8")
    with pytest.raises(BackfillError, match="无法读取"):
        _run(db, b_config, library, state)
    # --fresh 忽略损坏旧状态并开始新运行（已索引候选仍由数据库判定跳过）。
    fresh = _run(db, b_config, library, state, fresh=True)
    assert fresh["run"]["processed"] == 0 and fresh["selection"]["candidates"] == 0
    assert fresh["overall"]["attempted"] == 0
    state_data = json.loads(state.read_text(encoding="utf-8"))
    assert state_data["run_id"] == fresh["run_id"]


def test_index_exception_is_counted_and_retried_on_resume(db, library, b_config, monkeypatch) -> None:
    """单文件调用异常不中断批次：记 FAILED/read_error，其余继续；续跑重试失败项并累计覆盖。"""
    flaky = _copy(library, "flaky.pdf")
    healthy = _copy(library, "healthy.pdf")
    ids = [_seed(db, flaky), _seed(db, healthy)]
    state = library.parent / "state.json"
    real_index_pdf = b_backfill.index_pdf

    def _raise_for_flaky(db_arg: Any, path: str, config: Any, **kwargs: Any) -> Any:
        if path == str(flaky):
            raise BReadError("simulated read failure")
        return real_index_pdf(db_arg, path, config, **kwargs)

    monkeypatch.setattr(b_backfill, "index_pdf", _raise_for_flaky)
    first = _run(db, b_config, library, state)
    assert (first["run"]["processed"], first["run"]["completed"], first["run"]["failed"]) == (2, 1, 1)
    assert first["overall"]["candidate_coverage"]["label"] == "2/2"
    assert first["overall"]["indexed_coverage"]["label"] == "1/2"
    items = {item["file_index_id"]: item for item in first["items"]}
    assert items[ids[0]]["status"] == "FAILED"
    assert items[ids[0]]["failure_code"] == "read_error" and items[ids[0]]["error_type"] == "BReadError"
    assert items[ids[1]]["status"] == "COMPLETED"
    assert first["db_counts"]["archive_pdf_job"] == 1
    # 续跑：失败项仍无血缘/文本索引，重新成为候选并被重试；本次 resumed 计数为 1。
    monkeypatch.setattr(b_backfill, "index_pdf", real_index_pdf)
    second = _run(db, b_config, library, state)
    assert second["selection"]["candidates"] == 1 and second["selection"]["selected_ids"] == [ids[0]]
    assert second["selection"]["resumed"] == 1
    assert second["run"]["completed"] == 1 and second["run"]["failed"] == 0
    assert second["overall"]["attempted"] == 2 and second["overall"]["completed"] == 2
    assert second["overall"]["candidate_coverage"]["label"] == "2/2"
    assert second["overall"]["indexed_coverage"]["label"] == "2/2"
    assert second["db_counts"]["archive_pdf_job"] == 2


def test_limit_processes_subset_but_keeps_full_coverage_denominator(db, library, b_config) -> None:
    """--limit 只处理部分候选：known 仍为全部候选，覆盖显示 1/2；下轮续跑补齐 2/2。"""
    first_file = _copy(library, "first.pdf")
    second_file = _copy(library, "second.pdf")
    ids = [_seed(db, first_file), _seed(db, second_file)]
    state = library.parent / "state.json"
    first = _run(db, b_config, library, state, limit=1)
    assert first["selection"]["candidates"] == 2 and first["selection"]["selected"] == 1
    assert first["selection"]["selected_ids"] == [ids[0]]
    assert first["run"]["processed"] == 1 and first["run"]["completed"] == 1
    assert first["overall"]["known_candidates"] == 2 and first["overall"]["attempted"] == 1
    assert first["overall"]["candidate_coverage"]["label"] == "1/2"
    assert first["overall"]["candidate_coverage"]["ratio"] == 0.5
    second = _run(db, b_config, library, state)
    assert second["selection"]["candidates"] == 1 and second["selection"]["excluded"]["already_indexed"] == 1
    assert second["selection"]["selected_ids"] == [ids[1]]
    assert second["overall"]["attempted"] == 2
    assert second["overall"]["candidate_coverage"]["label"] == "2/2"
    assert second["overall"]["indexed_coverage"]["label"] == "2/2"
    assert second["db_counts"]["archive_pdf_job"] == 2
