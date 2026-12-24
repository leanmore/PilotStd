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


def test_legal_sync_batch_manifest_local_path_cli(monkeypatch, capsys, tmp_path) -> None:
    from pilotstd.cli.commands import build_parser
    from pilotstd.cli.commands import legal as legal_mod
    from pilotstd.core.db import Database
    from tests.unit.legal.test_samr_p2_v64 import _detail_html, _doc

    doc = _doc("cli_local", "CLI 本地批次办法", "2026-12-22")
    html_path = tmp_path / "cli-local.html"
    html_path.write_text(_detail_html(doc, "normative"), encoding="utf-8")
    url = "https://www.samr.gov.cn/zw/zfxxgk/zc/xzgfxwj/art/2026/art_cli_local.html"
    manifest = {
        "operator": "cli-tester",
        "batch_id": "cli-local-01",
        "entries": [
            {
                "source_doc_id": "art_cli_local",
                "title": doc["title"],
                "source_url": url,
                "local_path": str(html_path),
                "publish_date": "2026-12-22",
                "doc_no": doc["gztz"],
            }
        ],
    }
    manifest_path = tmp_path / "batch.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    db = Database(str(tmp_path / "cli-batch.db"))
    try:
        monkeypatch.setattr(legal_mod, "_get_db", lambda: db)
        args = build_parser().parse_args(
            [
                "legal",
                "sync",
                "--source",
                "samr_normative",
                "--mode",
                "batch",
                "--manifest",
                str(manifest_path),
                "--format",
                "json",
            ]
        )
        rc = legal_mod.cmd_legal(args)
        assert rc == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload["mode"] == "batch" and payload["status"] == "completed"
        assert payload["notes"]["operator"] == "cli-tester"
        assert payload["notes"]["local_path_entries"] == 1
        row = db.fetchone("SELECT source_doc_id,source_url FROM legal_document")
        assert row["source_doc_id"] == "art_cli_local" and row["source_url"] == url
        assert db.fetchone("SELECT fetch_mode FROM legal_source_snapshot")["fetch_mode"] == "local_file"
    finally:
        db.close()


def test_legal_scheduler_registers_validity_refresh_only_when_enabled() -> None:
    from docker.legal_scheduler import register_legal_job_funcs, schedule_legal_jobs

    funcs = {}
    register_legal_job_funcs(lambda job_id, fn: funcs.__setitem__(job_id, fn))
    assert "legal_ministry_validity_refresh" in funcs
    regs = []
    schedule_legal_jobs(
        {
            "legal.ministry.enabled": True,
            "legal.ministry.validity_refresh.enabled": True,
            "legal.ministry.validity_refresh.cron": "0 5 * * 1",
        },
        lambda job_id, cron: regs.append((job_id, cron)),
    )
    assert ("legal_ministry_validity_refresh", "0 5 * * 1") in regs
    off = []
    schedule_legal_jobs({"legal.ministry.enabled": False}, lambda job_id, cron: off.append(job_id))
    assert "legal_ministry_validity_refresh" not in off
