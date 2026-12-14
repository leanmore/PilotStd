"""0.274.21 P2-17：库根 900 文件确定性归位规则与双账同步（副本库）。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.monitor import data_repair
from pilotstd.monitor.root_file_rules import classify_root_file, is_reference_file
from pilotstd.monitor.root_relocation import (
    apply_plan_from_db,
    build_plan,
    canonical_plan_hash,
    public_plan_view,
    rollback_plan_from_db,
)


@pytest.mark.parametrize(
    ("name", "size", "expected"),
    [
        ("3503-G801起重机轨道与车档安装检查记录.doc", 10, ("工程资料", "move")),
        ("SHT 3503—J101A封面.doc", 10, ("工程资料", "move")),
        ("表SHT 3903-A.1  总监理工程师任命书.doc", 10, ("工程资料", "move")),
        ("附录A  通用用表  目录.doc", 10, ("工程资料", "move")),
        ("45000CV-DP01-0002-(1).pdf", 10, ("工程资料/图纸", "move")),
        ("45000CV-DW01-0001-(1)-S-170421~构筑物基础构造详图.dwg", 10, ("工程资料/图纸", "move")),
        ("15J401钢梯.pdf", 10, ("标准图集", "move")),
        ("09x700 智能建筑弱电工程设计与施工(上册) (2).pdf", 10, ("标准图集", "move")),
        ("GB 6441 生产安全事故分类与编码 征求意见稿.pdf", 10, ("征求意见稿", "move")),
        ("TSG 21 固定式压力容器安全技术规程（修订稿） 报送稿.doc", 10, ("征求意见稿", "move")),
        ("徐工100T吊车性能表.pdf", 10, ("吊车性能", "move")),
        ("NB 47065.1-2018 容器支座 第1部分", 0, ("_quarantine/retention", "retire")),
        ("危险化学品分类信息表（2022修订版）.pdf", 10, ("", "")),
        ("readme.md", 10, ("", "")),
    ],
)
def test_classify_root_file_rules(name, size, expected) -> None:
    assert classify_root_file(name, size) == expected


def test_reference_file_extension() -> None:
    assert is_reference_file("危险化学品分类信息表（2022修订版）.pdf") is True
    assert is_reference_file("ASTM 材料对照表.pdf") is True
    assert is_reference_file("readme.md") is False


def _plan(db: Database, root: Path) -> dict:
    conn = data_repair.open_connection(db.path, write=False)
    try:
        return build_plan(conn, root=str(root))
    finally:
        conn.close()


def _insert_doc(db: Database, path: Path, size: int) -> None:
    db.execute(
        "INSERT INTO doc_index (path, sha256, size, source, reason, status, created_at, updated_at)"
        " VALUES (?, 'h', ?, 'legacy', 'skip_rule', 'active', '2026-12-10', '2026-12-10')",
        (str(path), size),
    )


def test_plan_apply_rollback_updates_doc_index(tmp_path) -> None:
    root = tmp_path / "standards"
    for folder in ("工程资料", "工程资料/图纸", "标准图集", "征求意见稿", "吊车性能", "参考资料"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    names = [
        "3503-G801起重机轨道与车档安装检查记录.doc",
        "45000CV-DW01-0001-(1)-S-170421~构筑物基础构造详图.dwg",
        "15J401钢梯.pdf",
        "GB 6441 生产安全事故分类与编码 征求意见稿.pdf",
        "徐工100T吊车性能表.pdf",
        "危险化学品分类信息表（2022修订版）.pdf",
        "NB 47065.1-2018 容器支座 第1部分",
    ]
    db = Database(str(tmp_path / "root_classify.db"))
    try:
        for name in names:
            path = root / name
            size = 0 if name.startswith("NB 47065") else 10
            path.write_bytes(b"" if size == 0 else b"x" * size)
            _insert_doc(db, path, size)

        plan = _plan(db, root)
        assert plan["counts"]["relocatable"] == 7
        assert plan["counts"]["skipped_by_rule"] == 0
        assert plan["counts"]["undecidable"] == 0
        assert plan["parse_misclass"] == 0
        assert public_plan_view(plan)["retire_count"] == 1
        by_name = {Path(item["source"]).name: item for item in plan["items"]}
        assert by_name[names[0]]["folder"] == "工程资料"
        assert by_name[names[1]]["folder"] == "工程资料/图纸"
        assert by_name[names[2]]["folder"] == "标准图集"
        assert by_name[names[3]]["folder"] == "征求意见稿"
        assert by_name[names[4]]["folder"] == "吊车性能"
        assert by_name[names[5]]["folder"] == "参考资料"
        assert by_name[names[6]]["action"] == "retire"
        assert by_name[names[6]]["folder"].startswith("_quarantine/retention/")

        apply_plan_from_db(db.path, plan)
        assert [path for path in root.iterdir() if path.is_file()] == []
        assert all(Path(item["target"]).is_file() for item in plan["items"])
        rows = {row["path"]: row for row in db.fetchall("SELECT id, path, status, missing_at FROM doc_index")}
        for name in names[:-1]:
            assert any(
                row["status"] == "active" and Path(row["path"]).name == name for row in rows.values()
            )
        zero = [row for row in rows.values() if "NB 47065" in row["path"]][0]
        assert zero["status"] == "missing" and zero["missing_at"]

        rolled = rollback_plan_from_db(db.path, canonical_plan_hash(plan))
        assert rolled == 7
        assert sorted(path.name for path in root.iterdir() if path.is_file()) == sorted(names)
        assert db.fetchone("SELECT COUNT(*) AS c FROM doc_index WHERE status='active'")["c"] == 7
    finally:
        db.close_all()
