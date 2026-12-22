"""P1-B legal CLI parser / 退出码 / runs 查询测试。"""

from __future__ import annotations

import json
import sys

import pytest


def test_parser_registers_legal_sync_and_runs():
    from pilotstd.cli.commands import build_parser

    args = build_parser().parse_args(["legal", "sync", "--source", "flk", "--mode", "full"])
    assert args.command == "legal"
    assert args.legal_command == "sync"
    assert args.mode == "full"
    assert callable(args.func)
    args2 = build_parser().parse_args(["legal", "runs", "--format", "json", "--limit", "5"])
    assert args2.legal_command == "runs" and args2.limit == 5


def test_legal_parse_error_returns_exit_1_not_2(monkeypatch, capsys):
    from pilotstd.cli.commands import main

    monkeypatch.setattr(sys, "argv", ["pilotstd", "legal", "sync", "--mode", "bogus"])
    rc = main()
    assert rc == 1
    err = capsys.readouterr().err
    assert "invalid choice" in err or "bogus" in err


def test_other_command_parse_error_keeps_argparse_exit_2(monkeypatch):
    from pilotstd.cli.commands import main

    monkeypatch.setattr(sys, "argv", ["pilotstd", "scan"])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2


def test_legal_runs_json_uses_temp_db_and_exits_0(monkeypatch, capsys, tmp_path):
    from pilotstd.cli.commands import legal as legal_mod
    from pilotstd.core.db import Database

    db = Database(str(tmp_path / "cli.db"))
    try:
        db.execute(
            "INSERT INTO legal_sync_run (source_site, mode, status, started_at, updated_at, window_start, window_end, "
            "page_size, next_page, list_complete, notes_json) VALUES ('flk','incremental','completed',"
            "'2026-12-21T02:00:00+08:00','2026-12-21T02:00:00+08:00','2026-11-21','2026-12-21',50,1,1,'{}')"
        )
        monkeypatch.setattr(legal_mod, "_get_db", lambda: db)
        args = type("Args", (), {"legal_command": "runs", "source": "flk", "limit": 5, "format": "json"})()
        rc = legal_mod.cmd_legal(args)
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload[0]["status"] == "completed"
        assert payload[0]["window_end"] == "2026-12-21"
    finally:
        db.close()


def test_parser_accepts_samr_source_and_sources_command(capsys) -> None:
    from pilotstd.cli.commands import build_parser
    from pilotstd.cli.commands import legal as legal_mod

    args = build_parser().parse_args(["legal", "sync", "--source", "samr_normative", "--mode", "full"])
    assert args.source == "samr_normative" and args.mode == "full"
    src = build_parser().parse_args(["legal", "sources", "--format", "json"])
    assert src.legal_command == "sources"
    rc = legal_mod.cmd_legal(src)
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    ids = {item["source_site"] for item in payload}
    assert {"flk", "samr_gz_zjh", "samr_gz_zjq", "samr_gz_lhzd", "samr_normative"} <= ids


def test_ministry_scheduler_disabled_and_no_full_skip(tmp_path) -> None:
    from pilotstd.core.db import Database
    from pilotstd.legal.source_jobs import run_scheduled_ministry_incremental_job

    db = Database(str(tmp_path / "m.db"))
    try:
        assert run_scheduled_ministry_incremental_job(db=db, config={"legal.ministry.enabled": False}) is None
        cfg = {
            "legal.ministry.enabled": True,
            "legal.ministry.incremental.enabled": True,
            "legal.ministry.enabled_sources": ["samr_gz_zjh"],
        }
        result = run_scheduled_ministry_incremental_job(db=db, config=cfg, today_provider=lambda: "2026-12-23")
        assert result["sources"]["samr_gz_zjh"]["status"] == "skipped_no_full_baseline"
        # 关闭的增量模式不运行。
        assert (
            run_scheduled_ministry_incremental_job(
                db=db,
                config={"legal.ministry.enabled": True, "legal.ministry.incremental.enabled": False},
            )
            is None
        )
    finally:
        db.close()
