# tests/test_archive_baseline_backfill.py
"""archive_baseline_backfill 维护 op：三类计数、幂等 apply、不移动文件。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pilotstd.core.db import Database
from pilotstd.monitor import archive_baseline_backfill as op


@pytest.fixture
def env(tmp_path, monkeypatch):
    library = tmp_path / "library"
    library.mkdir()
    (library / "GB 1-2020 测试标准.pdf").write_bytes(b"standard")
    skip = library / "过期作废"
    skip.mkdir()
    (skip / "旧资料.pdf").write_bytes(b"skip")
    (library / "无法解析.pdf").write_bytes(b"legacy")
    meta = library / "@eaDir"
    meta.mkdir()
    (meta / "thumb_SYNO.jpg").write_bytes(b"metadata")
    db = Database(str(tmp_path / "backfill.db"))
    db.execute(
        "INSERT INTO file_index(file_path, file_hash, file_status) VALUES (?, '', 'active')",
        (str(library / "GB 1-2020 测试标准.pdf"),),
    )
    monkeypatch.setenv("STANDARD_ROOT", str(library))
    yield library, db
    db.close()


def test_dry_run_counts_three_classes(env):
    library, db = env
    plan = op.build_plan_from_db(db.path)
    counts = plan["counts"]
    assert counts["disk_files"] == 3
    assert counts["metadata_skipped"] == 1, "Synology @eaDir 元数据不得计入 disk_files"
    assert counts["already_registered"] == 1
    assert counts["standard"] == 0
    assert counts["doc"] == 2
    assert counts["manual"] == 0
    assert plan["observed"]["baseline_files"] == 2522
    assert plan["observed"]["extra_files"] == 2
    assert len(plan["observed"]["extra_paths"]) == 2
    assert all("mtime" in item for item in plan["observed"]["extra_paths"])
    assert all(Path(item["path"]).exists() for item in plan["items"])


def test_apply_is_idempotent_and_does_not_move_files(env):
    library, db = env
    plan = op.build_plan_from_db(db.path)
    result = op.apply_plan_from_db(db.path, plan)
    assert result["applied_rows"] == 2
    assert (library / "无法解析.pdf").exists()
    assert (library / "过期作废" / "旧资料.pdf").exists()
    again = op.build_plan_from_db(db.path)
    assert again["counts"]["planned_inserts"] == 0
    assert again["counts"]["already_registered"] == 3


def test_reconcile_action_routes_are_registered() -> None:
    """三个 admin 单次触发入口必须存在（路径/方法契约）。"""
    from docker.api.reconcile_actions import router

    found = {(route.path, tuple(sorted(route.methods or []))) for route in router.routes}
    assert ("/api/monitor/reconcile/daily/run", ("POST",)) in found
    assert ("/api/monitor/reconcile/external/run", ("POST",)) in found
    assert ("/api/monitor/reconcile/missing/run", ("POST",)) in found
    assert all(route.response_model is not None for route in router.routes)
