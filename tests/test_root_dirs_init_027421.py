"""0.274.21 P2-17：建目录 op（root_dirs_init）幂等创建目标目录。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.monitor import root_dirs_init as rdi


def test_plan_apply_creates_missing_dirs_and_audits(tmp_path, monkeypatch) -> None:
    root = tmp_path / "standards"
    root.mkdir()
    monkeypatch.setattr(rdi, "_library_root", lambda: root)
    db = Database(str(tmp_path / "dirs.db"))
    try:
        plan = rdi.build_plan(db.path)
        assert plan["counts"]["planned_updates"] == 6
        assert len(plan["missing"]) == 6
        assert not (root / "工程资料").exists()

        result = rdi.apply_plan(db, plan, user_id=1)
        assert result["applied_rows"] == 6
        assert result["audit_log_id"] > 0
        for folder in rdi.REQUIRED_DIRS:
            assert (root / folder).is_dir()
        row = db.fetchone("SELECT action, detail FROM audit_logs WHERE action=?", (rdi.AUDIT_ACTION,))
        assert row and "工程资料" in row["detail"]
        assert rdi.build_plan(db.path)["counts"]["planned_updates"] == 0
        assert rdi.apply_plan(db, rdi.build_plan(db.path))["applied_rows"] == 0
    finally:
        db.close_all()


def test_plan_only_lists_missing(tmp_path, monkeypatch) -> None:
    root = tmp_path / "standards"
    (root / "工程资料").mkdir(parents=True)
    monkeypatch.setattr(rdi, "_library_root", lambda: root)
    db = Database(str(tmp_path / "dirs2.db"))
    try:
        plan = rdi.build_plan(db.path)
        assert plan["counts"]["planned_updates"] == 5
        assert str(root / "工程资料") not in plan["missing"]
    finally:
        db.close_all()
