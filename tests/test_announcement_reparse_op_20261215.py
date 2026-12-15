"""D：announcement_reparse 维护 op —— dry-run 影响面与 apply 走 reparse。"""

from __future__ import annotations

from types import SimpleNamespace

from pilotstd.core.db import Database
from pilotstd.monitor import announcement_reparse_op as op


def _seed(tmp_path):
    db = Database(str(tmp_path / "pilotstd.db"))
    rows = [
        ("announcement_gb", "p1", "2026年第49号", "关于废止 8 项标准的公告", "2026-11-30",
         "GB/T 17096-1997", "室内空气中氮氧化物卫生标准 废止 2026-11-30 2", ""),
        ("announcement_gb", "p2", "2026年第10号", "发布日期公告", "2026-01-01",
         "GB/T 1-2020", "测试标准 2026-01-01 4", ""),
        ("announcement_gb", "p3", "2026年第11号", "干净公告", "2026-01-01",
         "GB/T 2-2020", "干净标准", ""),
        ("announcement_gb", "p4", "2026年第12号", "已带废止日期公告", "2026-01-01",
         "GB/T 3-2020", "已带日期标准 废止 2026-01-01 5", "2026-01-01"),
    ]
    for idx, (site, pid, no, title, pub, code, name, expiry) in enumerate(rows, start=1):
        db.execute(
            "INSERT INTO announcements (source_site, pid, announce_no, title, publish_date) "
            "VALUES (?, ?, ?, ?, ?)",
            (site, pid, no, title, pub),
        )
        db.execute(
            "INSERT INTO announcement_record "
            "(source_site, pid, announce_no, standard_number, std_name, expiry_date, fetched_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (site, pid, no, code, name, expiry, f"2026-01-0{idx}T00:00:00+00:00"),
        )
    return db


def test_plan_selects_only_dirty_announcements(tmp_path) -> None:
    db = _seed(tmp_path)
    try:
        plan = op._db_plan(db.path, 60)
        view = op.public_plan_view(plan)
        assert view["counts"]["announcements"] == 3
        assert view["counts"]["rows"] == 3
        assert {item["announce_no"] for item in view["items"]} == {
            "2026年第49号", "2026年第10号", "2026年第12号",
        }
        assert view["plan_hash"] == op.canonical_plan_hash(plan)
    finally:
        db.close_all()


def test_apply_exports_before_each_reparse(tmp_path, monkeypatch) -> None:
    db = _seed(tmp_path)
    try:
        plan = op._db_plan(db.path, 60)
    finally:
        db.close_all()

    calls = []

    class _Crawler:
        def reparse_from_source(self, announce_no, source_site):
            calls.append(("reparse", announce_no, source_site))
            return {"status": "reparsed", "records": 2}

    class _Manager:
        db = SimpleNamespace(close_all=lambda: None)
        _announce_svc = SimpleNamespace(crawler=_Crawler())

    monkeypatch.setattr(op, "_build_manager", lambda _path: _Manager())
    monkeypatch.setattr(
        op,
        "export_records_before_delete",
        lambda db, **kwargs: calls.append(("export", kwargs["announce_no"], kwargs["source_site"])),
    )

    result = op._apply(db_path="unused", plan=plan, user_id=7)
    assert result["applied_rows"] == 6
    assert result["applied_announcements"] == 3
    # 每条公告都先 export 再 reparse
    assert calls[0] == ("export", "2026年第49号", "announcement_gb")
    assert calls[1] == ("reparse", "2026年第49号", "announcement_gb")
    assert sum(1 for c in calls if c[0] == "export") == 3
    assert sum(1 for c in calls if c[0] == "reparse") == 3


def test_registered_in_maintenance_ops() -> None:
    from pilotstd.monitor import maintenance_ops

    assert op.OP_ID in {item.op_id for item in maintenance_ops.list_ops()}
