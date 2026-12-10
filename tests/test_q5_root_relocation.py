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


def test_drawing_number_is_parse_misclass(tmp_path) -> None:
    """工程图号（45000CV-DP01-0002）不得被当标准号归位。"""
    root = tmp_path / "standards"
    root.mkdir()
    (root / "45000CV-DP01-0002-(1).pdf").write_bytes(b"x")
    db = _make_db(tmp_path)

    plan = _plan(db, root)

    assert plan["counts"]["undecidable"] == 1
    assert plan["counts"]["relocatable"] == 0
    assert plan["parse_misclass"] == 1
    assert plan["items"][0]["reason"] == "parse_misclass"
    db.close_all()


def test_exclude_pattern_is_skipped_before_parse(tmp_path) -> None:
    """“征求意见稿”按排除词跳过，不进入标准/资料目录。"""
    root = tmp_path / "standards"
    root.mkdir()
    (root / "GB 6441 生产安全事故分类与编码 征求意见稿.pdf").write_bytes(b"x")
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
