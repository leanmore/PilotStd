"""archive-pdf-search-metrics CLI：注册、只读规模查询、JSON/文本输出与失败退出码。"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import timedelta
from pathlib import Path

from pilotstd.archive_pdf import b_search_metrics as metrics
from pilotstd.archive_pdf.b_channel import index_pdf
from pilotstd.archive_pdf.b_settings import config_from_settings
from pilotstd.cli.commands import build_parser
from pilotstd.core.db import Database
from pilotstd.core.time_utils import now as current_time

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")


def _iso(delta: timedelta) -> str:
    """相对当前时间的带时区秒级时间戳。"""
    return (current_time() + delta).isoformat(timespec="seconds")


def _indexed_db(tmp_path, *, bulk_rows: int = 0) -> tuple[Path, int]:
    """真实库 + 文本 PDF 索引；可追加 bulk_rows 条同 lineage 文本行并返回总行数。"""
    db_path = tmp_path / "library.db"
    db = Database(str(db_path))
    try:
        source = tmp_path / "sample.pdf"
        source.write_bytes(TEXT_FIXTURE.read_bytes())
        db.execute(
            "INSERT INTO file_index (file_path,logical_code,number,year,part,std_name,file_hash,status,scanned_at) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (str(source), "GB/T", 1, 2020, -1, "测试标准", "legacy", "现行", "2026-12-30T00:00:00+08:00"),
        )
        index_pdf(db, source, config_from_settings(None))
        before = int(db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"])
        if bulk_rows:
            lineage = db.fetchone("SELECT lineage_id, current_sha256 FROM archive_pdf_lineage LIMIT 1")
            db.executemany(
                "INSERT INTO archive_pdf_text_index (lineage_id,current_sha256,page_no,text,index_version,"
                "config_snapshot_hash,indexed_at) VALUES (?,?,?,?,?,?,?)",
                [
                    (
                        lineage["lineage_id"], lineage["current_sha256"], page_no, "x", "b-text-v1:bulk",
                        "c" * 64, "2026-12-30T00:00:00+08:00",
                    )
                    for page_no in range(2, bulk_rows + 2)
                ],
            )
        total = int(db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"])
        assert total == before + bulk_rows
        return db_path, total
    finally:
        db.close()


def _append(
    path: Path,
    *,
    ts: str,
    duration_ms: float,
    source: str = "win",
    terms: tuple[str, ...] = ("管",),
    matched_pages: int = 100,
    returned_hits: int = 10,
    outcome: str = "ok",
) -> None:
    """通过真实写入函数追加一条合法指标记录。"""
    assert metrics.record_search_metric(
        path=path, source=source, ts=ts, query_chars=sum(len(term) for term in terms),
        term_lengths=[len(term) for term in terms],
        duration_ms=duration_ms, matched_pages=matched_pages if outcome == "ok" else None,
        returned_hits=returned_hits if outcome == "ok" else 0, limit=20, outcome=outcome,
    )


def _write_consecutive_latency(path: Path) -> None:
    """当前/上一窗口各 20 条单字查询，p95=1200ms（无 >1500ms），用于连续窗口触发。"""
    now = current_time()
    for offset_days, hours in ((8, 0), (0, 1)):
        stamp = (now - timedelta(days=offset_days, hours=hours)).isoformat(timespec="seconds")
        for index in range(20):
            _append(
                path, ts=stamp, duration_ms=1200.0 if index >= 18 else 100.0,
                source="win" if index % 2 == 0 else "web",
            )


def test_parser_registers_search_metrics_with_defaults() -> None:
    """子命令注册：默认窗口 7 天、text 输出、未指定指标文件/库/格式。"""
    args = build_parser().parse_args(["archive-pdf-search-metrics"])
    assert args.command == "archive-pdf-search-metrics"
    assert args.window_days == 7 and args.format == "text"
    assert args.metrics_file is None and args.db is None
    assert callable(args.func)


def test_cli_json_report_uses_metrics_and_read_only_scale(tmp_path, capsys) -> None:
    """JSON 报告：窗口汇总/来源分项/阈值判定齐全；库只读未变；无查询原文/路径泄漏。"""
    db_path, total_rows = _indexed_db(tmp_path, bulk_rows=2)
    metric_path = tmp_path / "metric.jsonl"
    _write_consecutive_latency(metric_path)
    before = hashlib.sha256(db_path.read_bytes()).hexdigest()
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--metrics-file", str(metric_path), "--db", str(db_path), "--format", "json"]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    after = hashlib.sha256(db_path.read_bytes()).hexdigest()
    assert before == after, "只读规模查询不得修改数据库文件"
    assert payload["schema_version"] == 1 and payload["kind"] == "archive-pdf-search-metrics"
    assert payload["window_days"] == 7 and payload["generated_at"]
    assert payload["metrics"] == {"file_present": True, "records_valid": 40, "records_invalid": 0}
    summary = payload["summary"]
    assert summary["record_counts"] == {"total_in_file": 40, "current": 20, "previous": 20, "older": 0}
    assert summary["by_source"]["win"]["current"]["total"] == 10
    assert summary["by_source"]["web"]["current"]["total"] == 10
    assert summary["windows"]["current"]["stats"]["single_char"]["duration_ms"]["p95"] == 1200.0
    scale = payload["assessment"]["scale"]
    assert scale["available"] is True and scale["text_rows"] == total_rows and scale["indexed_chars"] > 0
    assert scale["triggered"] is False
    assessment = payload["assessment"]
    assert assessment["triggered"] is True and assessment["recommendation"] == "start_fts_evaluation"
    assert assessment["reasons"] == ["single_char_p95_gt_1000ms_two_consecutive_windows"]
    assert assessment["single_char_any_gt_1_5s"]["triggered"] is False
    out = json.dumps(payload, ensure_ascii=False)
    assert "管" not in out and str(tmp_path) not in out
    assert not (tmp_path / "unexpected.txt").exists()


def test_cli_text_report_uses_default_env_metrics_path(tmp_path, capsys) -> None:
    """text 输出：未传 --metrics-file 时读取宿主 data_dir/metrics（经测试环境变量隔离）。"""
    db_path, total_rows = _indexed_db(tmp_path)
    default_path = metrics.metrics_path()
    assert str(tmp_path) in str(default_path)
    _append(default_path, ts=_iso(timedelta(hours=-1)), duration_ms=1600.0, matched_pages=10)
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--db", str(db_path), "--format", "text"]
    )
    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "archive-pdf-search-metrics window_days=7 records_valid=1 records_invalid=0 file_present=True" in out
    assert "single_char=1 share=1.0 single_char_p95_ms=1600.0" in out
    assert "by_source: win:total=1 single_char=1 p95_ms=1600.0" in out
    assert f"index_scale: available=True text_rows={total_rows}" in out
    assert "assessment: triggered=True recommendation=start_fts_evaluation" in out
    assert "reasons=single_char_duration_gt_1500ms" in out
    assert "file_present=True" in out and str(tmp_path) not in out and "管" not in out


def test_cli_scale_only_triggers_evaluation_without_metrics(tmp_path, capsys) -> None:
    """仅规模达阈值（25,001 行）即可触发评估；指标文件不存在不写文件、不阻断报告。"""
    db_path, total_rows = _indexed_db(tmp_path, bulk_rows=25_000)
    metric_path = tmp_path / "not-yet.jsonl"
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--metrics-file", str(metric_path), "--db", str(db_path), "--format", "json"]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["metrics"] == {"file_present": False, "records_valid": 0, "records_invalid": 0}
    assert payload["assessment"]["scale"]["text_rows"] == total_rows == 25_001
    assert payload["assessment"]["scale"]["triggered"] is True
    assert payload["assessment"]["triggered"] is True
    assert "scale_text_rows_at_least_25000" in payload["assessment"]["reasons"]
    assert payload["assessment"]["recommendation"] == "start_fts_evaluation"
    assert "no_metrics_records_in_current_window" in payload["assessment"]["notes"]
    assert not metric_path.exists()


def test_cli_missing_db_and_unreadable_scale_are_reported_not_fatal(tmp_path, capsys) -> None:
    """DB 缺失/缺表：规模标注不可用原因，仍产出频率/时延判定；退出 0 且不建库。"""
    metric_path = tmp_path / "metric.jsonl"
    _append(metric_path, ts=_iso(timedelta(hours=-1)), duration_ms=100.0, matched_pages=10)
    with metric_path.open("ab") as handle:
        handle.write(b"not-json-RAWSECRETQUERY\n")
    missing_db = tmp_path / "missing.db"
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--metrics-file", str(metric_path), "--db", str(missing_db), "--format", "json"]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["metrics"]["records_valid"] == 1 and payload["metrics"]["records_invalid"] == 1
    assert payload["assessment"]["scale"]["available"] is False
    assert payload["assessment"]["scale"]["unavailable_reason"] == "db_not_found"
    assert "db_not_found" in payload["assessment"]["notes"]
    assert payload["assessment"]["triggered"] is False
    assert not missing_db.exists()

    other_db = tmp_path / "other.db"
    conn = sqlite3.connect(other_db)
    try:
        conn.execute("CREATE TABLE unrelated (id INTEGER)")
        conn.commit()
    finally:
        conn.close()
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--metrics-file", str(metric_path), "--db", str(other_db), "--format", "json"]
    )
    assert args.func(args) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["assessment"]["scale"]["available"] is False
    assert payload["assessment"]["scale"]["unavailable_reason"] == "db_unavailable"
    assert payload["metrics"]["file_present"] is True
    conn = sqlite3.connect(other_db)
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    assert tables == {"unrelated"}, "只读规模查询不得创建归档表"


def test_cli_invalid_window_days_and_unreadable_metrics_fail_with_1(tmp_path, capsys) -> None:
    """参数非法/指标文件不可解码：退出 1、stderr 报错、stdout 无半截报告。"""
    args = build_parser().parse_args(["archive-pdf-search-metrics", "--window-days", "0"])
    assert args.func(args) == 1
    captured = capsys.readouterr()
    assert "window-days must be >= 1" in captured.err and captured.out == ""

    bad = tmp_path / "bad.jsonl"
    bad.write_bytes(b"\xff\xfe\x00bad")
    args = build_parser().parse_args(
        ["archive-pdf-search-metrics", "--metrics-file", str(bad), "--format", "json"]
    )
    assert args.func(args) == 1
    captured = capsys.readouterr()
    assert "archive-pdf-search-metrics failed" in captured.err and captured.out == ""
