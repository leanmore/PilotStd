# tests/test_half_mechanism_b2_archive.py
"""B2 反例测试：归档链逐条状态在服务重启后必须有终态（HM-01）。"""

from __future__ import annotations

from pilotstd.core.db import Database


def test_inflight_pipeline_items_are_terminal_after_restart(tmp_path, monkeypatch) -> None:
    """重启清理只收敛阶段内瞬态；阶段完成态/未开始项保留给续跑。"""
    path = str(tmp_path / "b2_archive.db")
    db = Database(path)
    db.execute(
        "INSERT INTO pipeline_runs (run_id, current_step, status, progress, step_results,"
        " error_message, created_at, updated_at) VALUES"
        " ('run-b2','archive','running',80,'{}','','2026-12-09 10:00:00','2026-12-09 10:00:00')"
    )
    for number, status in (
        ("GB/T 1-2026", "archiving"),
        ("GB/T 2-2026", "downloading"),
        ("GB/T 3-2026", "found"),
        ("GB/T 4-2026", "pending"),
    ):
        db.execute(
            "INSERT INTO pipeline_items (run_id, standard_number, status, stage, created_at, updated_at)"
            " VALUES ('run-b2', ?, ?, '', '2026-12-09 10:00:00', '2026-12-09 10:00:00')",
            (number, status),
        )
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    from docker.app import _clean_zombie_tasks

    _clean_zombie_tasks()

    rows = {
        row["standard_number"]: dict(row)
        for row in db.fetchall(
            "SELECT standard_number, status, reason_code FROM pipeline_items WHERE run_id='run-b2'"
        )
    }
    assert rows["GB/T 1-2026"]["status"] == "failed"
    assert rows["GB/T 1-2026"]["reason_code"] == "interrupted"
    assert rows["GB/T 2-2026"]["status"] == "failed"
    assert rows["GB/T 2-2026"]["reason_code"] == "interrupted"
    assert rows["GB/T 3-2026"]["status"] == "found"
    assert rows["GB/T 4-2026"]["status"] == "pending"
    db.close_all()


def test_core_archive_without_context_writes_audit(tmp_path, monkeypatch) -> None:
    """CLI/auto/收藏链直接调核心归档（无 context）必须有 ARCHIVE_MOVE 审计。"""
    from pilotstd.core.config.manager import ConfigManager
    from pilotstd.manager.facade import StandardManager
    from pilotstd.organizer.industry_lookup import build_code_mapping
    from pilotstd.scan.parser import StandardParser

    db_path = str(tmp_path / "b2_audit.db")
    cfg = ConfigManager(str(tmp_path / "config.json"))
    db = Database(db_path)
    cfg.set("storage.root_dir", str(tmp_path / "library"))
    cfg.save()
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: db_path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: db_path)

    src = tmp_path / "GB_T 7777-2026.pdf"
    src.write_bytes(b"%PDF-1.4 probe")
    parsed = StandardParser(build_code_mapping()).parse(src.name)
    parsed.source_path = str(src)
    mgr = StandardManager(config=cfg, db=db, query_adapters=[], download_adapters=[])
    mgr.archive_standards([parsed], notify=False)

    row = db.fetchone("SELECT COUNT(*) AS c FROM audit_logs WHERE action='ARCHIVE_MOVE'")
    assert row is not None and int(row["c"]) == 1
    db.close_all()
