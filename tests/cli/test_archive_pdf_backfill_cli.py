"""archive-pdf-backfill CLI 测试：注册、退出码、dry-run 只读、报告/状态与幂等。"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

from pilotstd.cli.commands import build_parser

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


@pytest.fixture
def temp_host_paths(tmp_path):
    """把配置/数据/日志/备份/模型目录全部指向临时目录，避免 CLI 读写真实数据或日志。"""
    from pilotstd.core.config.host_paths import PathSet, configure_static, reset

    root = tmp_path / "host"
    for name in ("config", "data", "logs", "backups", "models"):
        (root / name).mkdir(parents=True, exist_ok=True)
    configure_static(
        PathSet(
            config_dir=str(root / "config"), data_dir=str(root / "data"), log_dir=str(root / "logs"),
            backup_dir=str(root / "backups"), model_dir=str(root / "models"), source="temp",
        )
    )
    try:
        yield root
    finally:
        reset()


def _seed_library(tmp_path, *, count: int = 1) -> tuple[Path, list[Path]]:
    """在临时库中建立历史库：复制文本 PDF 到 library 并写 file_index 行；返回 (库根, PDF 列表)。"""
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    library = tmp_path / "library"
    library.mkdir()
    files = []
    for index in range(count):
        target = library / f"text-{index}.pdf"
        shutil.copy2(TEXT_FIXTURE, target)
        files.append(target)
    database = Database(get_db_path())
    try:
        for path in files:
            database.execute(
                "INSERT INTO file_index (file_path, file_hash, status, scanned_at, file_status) VALUES (?,?,?,?,?)",
                (str(path), "legacy-hash", "现行", "2026-12-29T00:00:00+08:00", "active"),
            )
    finally:
        database.close_all()
    return library, files


def _db_counts() -> dict[str, int]:
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    database = Database(get_db_path())
    try:
        return {
            table: int(database.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"])
            for table in ("archive_pdf_lineage", "archive_pdf_job", "archive_pdf_attempt", "archive_pdf_text_index")
        }
    finally:
        database.close_all()


def test_parser_registers_archive_pdf_backfill_with_defaults() -> None:
    """子命令注册与默认参数：dry-run 关闭、batch_size=10、间隔 0.5 秒、text 输出。"""
    args = build_parser().parse_args(["archive-pdf-backfill"])
    assert args.command == "archive-pdf-backfill"
    assert args.dry_run is False and args.fresh is False
    assert args.batch_size == 10 and args.min_interval_seconds == 0.5
    assert args.format == "text" and args.db is None and args.library_root is None
    assert callable(args.func)


@pytest.mark.usefixtures("temp_host_paths")
def test_parse_error_for_backfill_returns_1_not_2(monkeypatch, capsys) -> None:
    """参数解析错误对回填命令返回 1，避免与“被中断可续跑”的退出码 2 混淆。"""
    from pilotstd.cli.commands import main

    monkeypatch.setattr(sys, "argv", ["pilotstd", "archive-pdf-backfill", "--bogus"])
    assert main() == 1
    assert "--bogus" in capsys.readouterr().err


@pytest.mark.usefixtures("temp_host_paths")
def test_cli_dry_run_is_read_only_and_prints_json(tmp_path, capsys) -> None:
    """CLI dry-run：只读预览候选、输出 JSON，不建作业/文本索引，不写 state/报告。"""
    from pilotstd.core.config import get_db_path

    library, files = _seed_library(tmp_path)
    report_path = tmp_path / "report.json"
    args = build_parser().parse_args(
        [
            "archive-pdf-backfill", "--library-root", str(library), "--dry-run", "--format", "json",
            "--report", str(report_path),
        ]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert payload["selection"]["candidates"] == 1
    assert payload["selection"]["candidate_ids"] == [1]
    assert payload["selection"]["selected_ids"] == [1]
    assert payload["items"] == [] and payload["overall"] is None
    assert _db_counts() == {
        "archive_pdf_lineage": 0, "archive_pdf_job": 0, "archive_pdf_attempt": 0, "archive_pdf_text_index": 0,
    }
    assert not Path(get_db_path() + ".backfill-state.json").exists()
    # 显式 --report 时 dry-run 仍写脱敏报告（默认不写）。
    written = json.loads(report_path.read_text(encoding="utf-8"))
    assert written["dry_run"] is True and written["selection"]["selected_ids"] == [1]
    assert all("file_path" not in item for item in written["items"])
    # 再跑一次不带 --report 的 dry-run：不产生报告/状态。
    report_path.unlink()
    args2 = build_parser().parse_args(
        ["archive-pdf-backfill", "--library-root", str(library), "--dry-run", "--format", "json"]
    )
    assert args2.func(args2) == 0
    capsys.readouterr()
    assert not report_path.exists()
    assert not Path(get_db_path() + ".backfill-state.json").exists()
    assert files[0].is_file()


@pytest.mark.usefixtures("temp_host_paths")
def test_cli_real_run_writes_report_state_and_second_run_is_idempotent(tmp_path, capsys) -> None:
    """真实运行（文本 PDF 无需 OCR）：写报告/状态、计数正确；第二轮候选为 0 且不新增作业。"""
    from pilotstd.core.config import get_db_path

    library, _files = _seed_library(tmp_path)
    report_path = tmp_path / "out" / "backfill-report.json"
    state_path = Path(get_db_path() + ".backfill-state.json")
    argv = [
        "archive-pdf-backfill", "--library-root", str(library), "--report", str(report_path),
        "--min-interval-seconds", "0", "--format", "json",
    ]
    args = build_parser().parse_args(argv)
    assert args.func(args) == 0
    first = json.loads(capsys.readouterr().out)
    assert first["dry_run"] is False
    assert first["run"]["processed"] == 1 and first["run"]["completed"] == 1
    assert first["overall"]["candidate_coverage"]["label"] == "1/1"
    assert first["db_counts"]["archive_pdf_job"] == 1 and first["db_counts"]["archive_pdf_attempt"] == 1
    assert first["db_counts"]["archive_pdf_text_index"] == 1
    assert report_path.is_file() and json.loads(report_path.read_text(encoding="utf-8")) == first
    assert state_path.is_file()
    counts_after_first = _db_counts()
    # 第二轮：全部已索引 → 无候选、零处理、零新增；累计覆盖仍 1/1。
    args2 = build_parser().parse_args(argv)
    assert args2.func(args2) == 0
    second = json.loads(capsys.readouterr().out)
    assert second["run_id"] == first["run_id"]
    assert second["selection"]["candidates"] == 0 and second["selection"]["excluded"]["already_indexed"] == 1
    assert second["run"]["processed"] == 0
    assert second["overall"]["candidate_coverage"]["label"] == "1/1"
    assert _db_counts() == counts_after_first
    assert json.loads(report_path.read_text(encoding="utf-8")) == second


@pytest.mark.usefixtures("temp_host_paths")
def test_cli_text_output_contains_counts_without_paths(tmp_path, capsys) -> None:
    """text 输出包含候选/运行/覆盖计数与条目状态；不输出库绝对路径或正文。"""
    library, _files = _seed_library(tmp_path)
    args = build_parser().parse_args(
        ["archive-pdf-backfill", "--library-root", str(library), "--min-interval-seconds", "0", "--format", "text"]
    )
    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "archive-pdf-backfill dry_run=False" in out
    assert "candidates: file_index=1 active_pdf=1 candidates=1 selected=1" in out
    assert "run: processed=1 completed=1 partial=0 skipped=0 failed=0 interrupted=False" in out
    assert "overall: candidate_coverage=1/1 indexed_coverage=1/1" in out
    assert "item: file_index_id=1 status=COMPLETED" in out
    assert str(library) not in out and str(tmp_path) not in out


@pytest.mark.usefixtures("temp_host_paths")
def test_cli_missing_db_returns_1_without_creating_it(tmp_path, capsys) -> None:
    """目标库不存在（非 dry-run）→ 退出 1、stderr 有错误、不创建空库/状态文件。"""
    library, _files = _seed_library(tmp_path)
    missing_db = tmp_path / "missing.db"
    args = build_parser().parse_args(["archive-pdf-backfill", "--db", str(missing_db), "--library-root", str(library)])
    assert args.func(args) == 1
    captured = capsys.readouterr()
    assert "archive-pdf-backfill failed" in captured.err
    assert captured.out == ""
    assert not missing_db.exists()
    assert not Path(str(missing_db) + ".backfill-state.json").exists()


def test_exit_code_mapping_covers_dry_run_failed_and_interrupted() -> None:
    """退出码映射：dry-run 0、失败 1、中断 2（优先于失败）、允许 PARTIAL 的完成 0。"""
    from pilotstd.cli.commands.archive_pdf import _exit_code

    assert _exit_code({"dry_run": True, "run": {"failed": 0, "interrupted": False}}) == 0
    assert _exit_code({"dry_run": False, "run": {"failed": 0, "partial": 1, "interrupted": False}}) == 0
    assert _exit_code({"dry_run": False, "run": {"failed": 1, "interrupted": False}}) == 1
    assert _exit_code({"dry_run": False, "run": {"failed": 0, "interrupted": True}}) == 2
    assert _exit_code({"dry_run": False, "run": {"failed": 2, "interrupted": True}}) == 2
