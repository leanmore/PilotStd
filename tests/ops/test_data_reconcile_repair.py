"""离线运维脚本 `scripts/ops/data_reconcile_repair.py` 的受控测试（临时 SQLite，零生产依赖）。

覆盖：默认干跑零写库、`--apply` 需 `--yes`（否则拒绝且不改数据）、两类修复正确性、
审计落库、幂等、未决项不外改、单事务失败回滚。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts" / "ops"))

import data_reconcile_repair as cli  # noqa: E402

from pilotstd.core.db import Database  # noqa: E402


def _make_db(tmp_path: Path) -> Database:
    """建真实迁移库（空库自带全部表）。"""
    return Database(str(tmp_path / "pilotstd.db"))


def _insert_user(db: Database) -> int:
    seq = _count(db, "users") + 1
    db.execute(
        "INSERT INTO users (username, password_hash, salt) VALUES (?, 'h', 's')",
        (f"t{seq}",),
    )
    return int(db.fetchone("SELECT id FROM users ORDER BY id DESC LIMIT 1")["id"])


def _insert_index(db: Database, path: Path, *, code="GB/T", number=1234, year=2020, name="测试标准") -> str:
    """插入一条 file_index 行；真实文件一并创建（Q5 判活要求路径存在）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_bytes(b"x")
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
        " VALUES (?, ?, ?, ?, -1, ?, '现行')",
        (str(path), code, number, year, name),
    )
    return str(path)


def _insert_record(db: Database, standard_number: str, *, publish_date: str = "", pid: str = "") -> int:
    """插入一条 announcement_record；`pid` 缺省按行数生成（满足唯一键）。"""
    seq = _count(db, "announcement_record") + 1
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, publish_date)"
        " VALUES ('s', ?, ?, datetime('now'), ?)",
        (pid or f"p{seq}", standard_number, publish_date),
    )
    return int(db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")["id"])


def _insert_pair(
    db: Database,
    record_id: int,
    *,
    status: str = "done",
    local_path: str = "",
    standard_no: str = "GB/T 1234-2020",
    standard_name: str = "测试标准",
) -> tuple[int, int]:
    """插入 user_favorites + favorite_downloads 一对行，返回 (favorite_id, fd_id)。"""
    user_id = _insert_user(db)
    db.execute(
        "INSERT INTO user_favorites (user_id, record_id, status, standard_number)"
        " VALUES (?, ?, 'pending', ?)",
        (user_id, record_id, standard_no),
    )
    fav_id = int(db.fetchone("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1")["id"])
    db.execute(
        "INSERT INTO favorite_downloads"
        " (favorite_id, record_id, user_id, status, local_path, standard_no, standard_name)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (fav_id, record_id, user_id, status, local_path, standard_no, standard_name),
    )
    fd_id = int(db.fetchone("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1")["id"])
    return fav_id, fd_id


def _insert_orphan_pair(
    db: Database, missing_record_id: int, standard_no: str, *, publish_date: str = ""
) -> tuple[int, int]:
    """构造孤儿引用：直接关闭外键插入（模拟生产去重删行后留下的悬空 record_id）。"""
    raw = sqlite3.connect(db.path)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        row = raw.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()
        if row is None:
            raw.execute("INSERT INTO users (username, password_hash, salt) VALUES ('t', 'h', 's')")
            user_id = raw.execute("SELECT id FROM users ORDER BY id DESC LIMIT 1").fetchone()[0]
        else:
            user_id = row[0]
        raw.execute(
            "INSERT INTO user_favorites (user_id, record_id, status, standard_number, publish_date)"
            " VALUES (?, ?, 'pending', ?, ?)",
            (user_id, missing_record_id, standard_no, publish_date),
        )
        fav_id = raw.execute("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.execute(
            "INSERT INTO favorite_downloads (favorite_id, record_id, user_id, status, standard_no)"
            " VALUES (?, ?, ?, 'pending', ?)",
            (fav_id, missing_record_id, user_id, standard_no),
        )
        fd_id = raw.execute("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.commit()
    finally:
        raw.close()
    return fav_id, fd_id


def _count(db: Database, table: str) -> int:
    return int(db.fetchone(f"SELECT COUNT(*) AS c FROM {table}")["c"])


def _plan_json(tmp_path: Path) -> str:
    return str(tmp_path / "plan.json")


def _plan_update(row_id: int, column: str, old: Any, new: Any) -> dict[str, Any]:
    """构造一条计划更新项（用于单事务回滚用例）。"""
    return {"table": "favorite_downloads", "row_id": row_id, "column": column, "old": old, "new": new}


def test_dry_run_is_zero_write(tmp_path: Path, capsys) -> None:
    db = _make_db(tmp_path)
    try:
        index_path = _insert_index(db, tmp_path / "standards" / "GBT 1234-2020 测试标准.pdf")
        record_id = _insert_record(db, "GB/T 1234-2020")
        _, fd_id = _insert_pair(
            db, record_id, status="done",
            local_path=str(tmp_path / "standards" / "GBT 1234-2020  测试标准.pdf"),
            standard_no="GB/T 1234-2020", standard_name="测试标准",
        )
        before = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (fd_id,))["local_path"]
        rc = cli.main(["--db-path", db.path])
        after = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (fd_id,))["local_path"]
        audit = _count(db, "audit_logs")
    finally:
        db.close()
    output = capsys.readouterr().out
    assert rc == 0
    assert "DRY-RUN" in output and "->" in output
    assert before == after, "dry-run 不得改任何业务数据"
    assert audit == 0, "dry-run 不得写审计"
    assert index_path  # 索引行存在但不被修改


def test_apply_without_yes_is_refused(tmp_path: Path, capsys) -> None:
    db = _make_db(tmp_path)
    try:
        _insert_index(db, tmp_path / "standards" / "a.pdf", number=1)
        record_id = _insert_record(db, "GB/T 1-2020")
        _, fd_id = _insert_pair(db, record_id, status="done", local_path="", standard_no="GB/T 1-2020")
        rc = cli.main(["--db-path", db.path, "--apply"])
        row = db.fetchone("SELECT local_path, status FROM favorite_downloads WHERE id=?", (fd_id,))
        audit = _count(db, "audit_logs")
    finally:
        db.close()
    assert rc == 2
    assert "--yes" in capsys.readouterr().err
    assert row["local_path"] is None or row["local_path"] == ""
    assert audit == 0


def test_apply_fixes_done_path_and_is_idempotent(tmp_path: Path, capsys) -> None:
    db = _make_db(tmp_path)
    plan_path = _plan_json(tmp_path)
    try:
        target = tmp_path / "standards" / "GB 9999-2020 测试标准.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"%PDF")
        _insert_index(db, target, code="GB", number=9999, year=2020, name="测试标准")
        record_id = _insert_record(db, "GB 9999-2020")
        _, fd_id = _insert_pair(
            db, record_id, status="done",
            local_path=str(tmp_path / "standards" / "GB 9999-2020  测试标准.pdf"),
            standard_no="GB 9999-2020", standard_name="测试标准",
        )
        rc = cli.main(["--db-path", db.path, "--apply", "--yes", "--json", plan_path])
        fixed = db.fetchone("SELECT local_path, status FROM favorite_downloads WHERE id=?", (fd_id,))
        audit = db.fetchone("SELECT action, detail FROM audit_logs ORDER BY id DESC LIMIT 1")
        plan = json.loads(Path(plan_path).read_text(encoding="utf-8"))
        # 幂等：第二次 apply 计划为空
        rc2 = cli.main(["--db-path", db.path, "--apply", "--yes"])
        rows_after = _count(db, "audit_logs")
    finally:
        db.close()
    assert rc == 0
    assert fixed["local_path"] == str(target), "应改指唯一索引路径"
    assert fixed["status"] == "done", "不得改 status"
    assert audit["action"] == cli.AUDIT_ACTION
    assert json.loads(audit["detail"])["plans"][0]["updates"][0]["new"] == str(target)
    assert plan["plans"][0]["updates"][0]["old"].endswith("GB 9999-2020  测试标准.pdf")
    assert rc2 == 0
    assert rows_after == 1, "幂等：无新变更不重复写审计"
    assert "已应用 0 行" in capsys.readouterr().out


def test_apply_remaps_orphan_record(tmp_path: Path) -> None:
    db = _make_db(tmp_path)
    try:
        survivor = _insert_record(db, "GB 48569-2026", publish_date="2026-10-30")
        fav_id, fd_id = _insert_orphan_pair(db, 2074014, "GB 48569—2026", publish_date="2026-10-30")
        rc = cli.main(["--db-path", db.path, "--apply", "--yes"])
        uf = db.fetchone("SELECT record_id FROM user_favorites WHERE id=?", (fav_id,))
        fd = db.fetchone("SELECT record_id, status FROM favorite_downloads WHERE id=?", (fd_id,))
        rc2 = cli.main(["--db-path", db.path, "--apply", "--yes"])
    finally:
        db.close()
    assert rc == 0
    assert uf["record_id"] == survivor, "收藏表必须同事务改指"
    assert fd["record_id"] == survivor
    assert fd["status"] == "pending", "不得改 status"
    assert rc2 == 0


def test_unresolved_items_are_not_modified(tmp_path: Path, capsys) -> None:
    db = _make_db(tmp_path)
    try:
        # 3a：索引无候选（standard_no 在索引中不存在）
        record_a = _insert_record(db, "GB/T 5555-2020")
        _, fd_a = _insert_pair(db, record_a, status="done", local_path="", standard_no="GB/T 5555-2020")
        # 3a：同编号同年但名称前缀是"第3部分"（非松散编号）→ 不得当作同一标准改指
        _insert_index(db, tmp_path / "part.pdf", number=5556, year=2020, name="第3部分 目标标准")
        record_c = _insert_record(db, "GB/T 5556-2020")
        _, fd_c = _insert_pair(
            db, record_c, status="done", local_path="", standard_no="GB/T 5556-2020", standard_name="目标标准"
        )
        # 3b：孤儿但存活公告行不唯一（同标准两行、无 publish_date 可区分）
        _insert_record(db, "GB/T 6666-2020")
        _insert_record(db, "GB/T 6666-2020")
        fav_b, fd_b = _insert_orphan_pair(db, 999999, "GB/T 6666-2020")
        rc = cli.main(["--db-path", db.path, "--apply", "--yes"])
        a = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (fd_a,))
        c = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (fd_c,))
        b = db.fetchone("SELECT record_id FROM favorite_downloads WHERE id=?", (fd_b,))
        uf_b = db.fetchone("SELECT record_id FROM user_favorites WHERE id=?", (fav_b,))
    finally:
        db.close()
    output = capsys.readouterr().out
    assert rc == 0
    assert "未决" in output
    assert not a["local_path"]
    assert not c["local_path"], "名称前缀不宽松时不得改指"
    assert b["record_id"] == 999999 and uf_b["record_id"] == 999999


def test_apply_plan_rolls_back_on_conflict(tmp_path: Path) -> None:
    """单事务：第一条 UPDATE 成功、第二条 rowcount!=1 → 抛错并回滚第一条。"""
    db = _make_db(tmp_path)
    try:
        record_id = _insert_record(db, "GB/T 1-2020")
        _, fd_id = _insert_pair(db, record_id, status="done", local_path="old-a.pdf")
        plan = {
            "db_path": db.path,
            "checked": {},
            "plans": [
                {"updates": [_plan_update(fd_id, "local_path", "old-a.pdf", "new-a.pdf")]},
                {"updates": [_plan_update(fd_id, "local_path", "不存在的旧值", "new-b.pdf")]},
            ],
        }
        conn = cli._open_connection(db.path, write=True)
        try:
            with pytest.raises(RuntimeError):
                cli._apply_plan(conn, plan)
        finally:
            conn.close()
        row = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (fd_id,))
        audit = _count(db, "audit_logs")
    finally:
        db.close()
    assert row["local_path"] == "old-a.pdf", "第二条失败必须回滚第一条"
    assert audit == 0, "回滚后不得留下审计行"
