# tests/test_q5_root_relocation.py
"""D：库根归位 dry-run 五类 + apply 双账同步 + 回滚（0.274.9）。"""

from __future__ import annotations

from pathlib import Path

from pilotstd.core.db import Database
from pilotstd.monitor import data_repair
from pilotstd.monitor.root_relocation import (
    _recover,
    apply_plan_from_db,
    build_plan,
    canonical_plan_hash,
    rollback_plan_from_db,
)
from pilotstd.organizer.industry_lookup import get_folder_name


def _make_db(tmp_path) -> Database:
    return Database(str(tmp_path / "root_reloc.db"))


def _add_standard(db: Database, source: Path, name: str = "GBT 1-2020 测试.pdf") -> None:
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('sha', 'GB/T', '测试', ?, 'indexed', ?)",
        (source.stat().st_size, str(source)),
    )
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, '测试', 'sha', '现行', '2026-12-10', '1', 'active')",
        (str(source),),
    )


def _plan(db: Database, root: Path) -> dict:
    conn = data_repair.open_connection(db.path, write=False)
    try:
        return build_plan(conn, root=str(root))
    finally:
        conn.close()


def test_dry_run_counts_and_apply_moves_both_ledgers(tmp_path) -> None:
    from pilotstd.monitor.maintenance_ops import get_op

    assert get_op("root_relocation").risk_level == "high"
    root = tmp_path / "standards"
    root.mkdir()
    source = root / "GBT 1-2020 测试.pdf"
    source.write_bytes(b"content")
    db = _make_db(tmp_path)
    _add_standard(db, source)
    folder = get_folder_name("GB/T")
    (root / folder).mkdir()

    plan = _plan(db, root)

    assert plan["counts"] == {
        "relocatable": 1,
        "skipped_by_rule": 0,
        "undecidable": 0,
        "conflict": 0,
        "dup_at_target": 0,
    }
    target = Path(plan["items"][0]["target"])
    apply_plan_from_db(db.path, plan)

    assert target.exists() and not source.exists()
    row = db.fetchone("SELECT file_path, file_status FROM file_index")
    assert row["file_path"] == str(target) and row["file_status"] == "active"
    std = db.fetchone("SELECT local_path FROM standards")
    assert std["local_path"] == str(target)

    rolled = rollback_plan_from_db(db.path, canonical_plan_hash(plan))
    assert rolled == 1
    assert source.exists() and not target.exists()
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(source)
    assert db.fetchone("SELECT local_path FROM standards")["local_path"] == str(source)
    db.close_all()


def test_recover_moved_intent_returns_file_and_resets_ledger(tmp_path) -> None:
    """崩在 moved：recover 把文件移回源路径，不猜“已完成”。"""
    db = _make_db(tmp_path)
    source = tmp_path / "src.pdf"
    target = tmp_path / "dst" / "src.pdf"
    target.parent.mkdir()
    source.write_bytes(b"x")
    target.write_bytes(b"x")
    source.unlink()
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('sha', 'GB/T', 'x', 1, 'indexed', ?)",
        (str(target),),
    )
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, 'x', 'sha', '现行', '2026-12-10', '1', 'active')",
        (str(target),),
    )
    db.execute(
        "INSERT INTO root_relocation_intents"
        " (plan_hash, source_path, target_path, ledger_kind, row_id, standard_id, sha256, size, state)"
        " VALUES ('p', ?, ?, 'file_index', 1, 1, 'sha', 1, 'moved')",
        (str(source), str(target)),
    )
    conn = data_repair.open_connection(db.path, write=True)
    try:
        assert _recover(conn) == 1
    finally:
        conn.close()
    assert source.exists() and not target.exists()
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(source)
    db.close_all()


def test_drawing_number_routes_to_drawing_dir(tmp_path) -> None:
    """工程图号（45000CV-DP01-0002）按 0.274.21 映射进 工程资料/图纸。"""
    root = tmp_path / "standards"
    root.mkdir()
    (root / "工程资料" / "图纸").mkdir(parents=True)
    source = root / "45000CV-DP01-0002-(1).pdf"
    source.write_bytes(b"x")
    db = _make_db(tmp_path)
    db.execute(
        "INSERT INTO doc_index (path, sha256, size, source, reason, status, created_at, updated_at)"
        " VALUES (?, 'h', 1, 'legacy', 'skip_rule', 'active', '2026-12-10', '2026-12-10')",
        (str(source),),
    )

    plan = _plan(db, root)

    assert plan["counts"]["relocatable"] == 1
    assert plan["parse_misclass"] == 0
    assert plan["items"][0]["folder"] == "工程资料/图纸"
    assert plan["items"][0]["target"].endswith("45000CV-DP01-0002-(1).pdf")
    db.close_all()


def test_draft_goes_to_draft_dir_when_target_exists(tmp_path) -> None:
    """“征求意见稿”有确定性归位规则时优先于排除词，进入 征求意见稿/。"""
    root = tmp_path / "standards"
    root.mkdir()
    (root / "征求意见稿").mkdir()
    source = root / "GB 6441 生产安全事故分类与编码 征求意见稿.pdf"
    source.write_bytes(b"x")
    db = _make_db(tmp_path)
    db.execute(
        "INSERT INTO doc_index (path, sha256, size, source, reason, status, created_at, updated_at)"
        " VALUES (?, 'h', 1, 'legacy', 'skip_rule', 'active', '2026-12-10', '2026-12-10')",
        (str(source),),
    )

    plan = _plan(db, root)

    assert plan["counts"]["relocatable"] == 1
    assert plan["items"][0]["folder"] == "征求意见稿"
    assert plan["items"][0]["action"] == "move"
    db.close_all()


def test_exclude_pattern_still_skips_unclassified(tmp_path) -> None:
    """没有确定性归位规则的排除词资料仍按 skipped_by_rule 处理。"""
    root = tmp_path / "standards"
    root.mkdir()
    (root / "培训课件示例.pdf").write_bytes(b"x")
    db = _make_db(tmp_path)

    plan = _plan(db, root)

    assert plan["counts"]["skipped_by_rule"] == 1
    assert plan["counts"]["relocatable"] == 0
    db.close_all()


def test_dry_run_conflict_dup_skipped_undecidable(tmp_path) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    db = _make_db(tmp_path)
    folder = get_folder_name("GB/T")
    (root / folder).mkdir()

    # conflict：目标同名不同内容
    conflict_src = root / "GBT 2-2020 冲突.pdf"
    conflict_src.write_bytes(b"aaa")
    (root / folder / conflict_src.name).write_bytes(b"bbb")
    # dup：目标同内容
    dup_src = root / "GBT 3-2020 重复.pdf"
    dup_src.write_bytes(b"same")
    (root / folder / dup_src.name).write_bytes(b"same")
    # undecidable：无法解析
    (root / "readme.md").write_bytes(b"x")
    # skipped：隐藏/临时文件
    (root / "x.tmp").write_bytes(b"x")

    plan = _plan(db, root)

    counts = plan["counts"]
    assert counts["conflict"] == 1
    assert counts["dup_at_target"] == 1
    assert counts["undecidable"] == 1
    assert counts["skipped_by_rule"] == 1
    assert counts["relocatable"] == 0
    assert sum(counts.values()) == 4
    db.close_all()


def _seed_recovery_case(tmp_path, state: str, *, source_exists: bool, target_exists: bool):
    """Seed an intent and the two ledgers for crash-recovery tests."""
    db = _make_db(tmp_path)
    source = tmp_path / "src" / "moved.pdf"
    target = tmp_path / "dst" / "moved.pdf"
    source.parent.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    if source_exists:
        source.write_bytes(b"x")
    if target_exists:
        target.write_bytes(b"x")
    db.execute(
        "INSERT INTO standards (sha256, code, name, size, scan_status, local_path)"
        " VALUES ('sha', 'GB/T', 'x', 1, 'indexed', ?)",
        (str(source),),
    )
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, 'x', 'sha', '现行', '2026-12-10', '1', 'active')",
        (str(source),),
    )
    db.execute(
        "INSERT INTO root_relocation_intents"
        " (plan_hash, source_path, target_path, ledger_kind, row_id, standard_id, sha256, size, state)"
        " VALUES ('p', ?, ?, 'file_index', 1, 1, 'sha', 1, ?)",
        (str(source), str(target), state),
    )
    return db, source, target


def test_recover_pending_source_only_marks_rolled_back(tmp_path) -> None:
    db, source, target = _seed_recovery_case(tmp_path, "pending", source_exists=True, target_exists=False)
    conn = data_repair.open_connection(db.path, write=True)
    try:
        assert _recover(conn) == 1
    finally:
        conn.close()
    assert db.fetchone("SELECT state FROM root_relocation_intents")["state"] == "rolled_back"
    assert source.exists() and not target.exists()
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(source)
    db.close_all()


def test_recover_pending_target_only_moves_back_and_resets_ledger(tmp_path) -> None:
    db, source, target = _seed_recovery_case(tmp_path, "pending", source_exists=False, target_exists=True)
    conn = data_repair.open_connection(db.path, write=True)
    try:
        assert _recover(conn) == 1
    finally:
        conn.close()
    assert db.fetchone("SELECT state FROM root_relocation_intents")["state"] == "rolled_back"
    assert source.exists() and not target.exists()
    assert db.fetchone("SELECT file_path FROM file_index")["file_path"] == str(source)
    db.close_all()


def test_recover_pending_both_exist_marks_failed(tmp_path) -> None:
    db, source, target = _seed_recovery_case(tmp_path, "pending", source_exists=True, target_exists=True)
    conn = data_repair.open_connection(db.path, write=True)
    try:
        assert _recover(conn) == 1
    finally:
        conn.close()
    row = db.fetchone("SELECT state, error FROM root_relocation_intents")
    assert row["state"] == "failed" and row["error"] == "ambiguous_file_state"
    assert source.exists() and target.exists()
    db.close_all()


def test_recover_pending_both_missing_marks_failed(tmp_path) -> None:
    db, source, target = _seed_recovery_case(tmp_path, "pending", source_exists=False, target_exists=False)
    conn = data_repair.open_connection(db.path, write=True)
    try:
        assert _recover(conn) == 1
    finally:
        conn.close()
    assert db.fetchone("SELECT state FROM root_relocation_intents")["state"] == "failed"
    assert not source.exists() and not target.exists()
    db.close_all()


def test_startup_recover_pending_from_db(tmp_path) -> None:
    from pilotstd.monitor.root_relocation_recovery import recover_pending_from_db

    db, source, _target = _seed_recovery_case(tmp_path, "pending", source_exists=True, target_exists=False)
    assert recover_pending_from_db(db.path) == 1
    assert db.fetchone("SELECT state FROM root_relocation_intents")["state"] == "rolled_back"
    assert source.exists()
    db.close_all()
