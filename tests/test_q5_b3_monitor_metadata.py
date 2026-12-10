# tests/test_q5_b3_monitor_metadata.py
"""Q5 B3 + C：待确认/修复不吃死账，对账排除 NAS 元数据。"""

from __future__ import annotations

from pilotstd.core.db import Database
from pilotstd.manager.pending_service import enrich_pending_items
from pilotstd.monitor.data_repair_match import _load_file_index
from pilotstd.monitor.reconcile_checks import _index_year_parts, collect_orphans


def test_orphan_scan_excludes_nas_metadata(tmp_path) -> None:
    """@eaDir/.@__thumb/#recycle 不计入孤儿；普通散件仍计入。"""
    db = Database(str(tmp_path / "c_orphan.db"))
    root = tmp_path / "standards"
    normal = root / "orphan.pdf"
    normal.parent.mkdir()
    normal.write_bytes(b"x")
    for rel in ("@eaDir/thumb@SynoEAStream", ".@__thumb/t.jpg", "#recycle/old.pdf"):
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")

    checked, orphans = collect_orphans(db, {"library_root": str(root)})

    assert checked == 1
    assert [item["path"] for item in orphans] == [str(normal)]
    db.close_all()


def test_pending_in_local_index_ignores_dead_registration(tmp_path) -> None:
    """死账不能让待确认显示“本地已有”。"""
    db = Database(str(tmp_path / "b3.db"))
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 1, 2020, -1, 'x', 'h', '现行', '2026-12-10', '1', 'active')",
        (str(tmp_path / "gone.pdf"),),
    )
    rows = [{"standard_number": "GB/T 1-2020", "reason": "", "status": "pending"}]

    enriched = enrich_pending_items(rows, db)

    assert enriched[0]["in_local_index"] is False
    db.close_all()


def test_repair_candidates_exclude_dead_rows(tmp_path) -> None:
    """data_repair 的 file_index 候选只取有效路径。"""
    db = Database(str(tmp_path / "b3r.db"))
    live = tmp_path / "live.pdf"
    live.write_bytes(b"x")
    for path in (str(live), str(tmp_path / "gone.pdf")):
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
            " file_hash, status, scanned_at, raw_number, file_status)"
            " VALUES (?, 'GB/T', 1, 2020, -1, 'x', 'h', '现行', '2026-12-10', '1', 'active')",
            (path,),
        )
    conn = db._get_conn()  # noqa: SLF001 - 只读测试连接
    rows = _load_file_index(conn)
    assert [row["file_path"] for row in rows] == [str(live)]
    db.close_all()


def test_index_match_keys_exclude_dead_rows(tmp_path) -> None:
    db = Database(str(tmp_path / "b3k.db"))
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES ('/no/such.pdf', 'GB/T', 1, 2020, -1, 'x', 'h', '现行', '2026-12-10', '1', 'active')"
    )
    assert _index_year_parts(db) == {}
    db.close_all()


def test_reconcile_preview_route_is_read_only() -> None:
    from docker.api import monitor

    routes = {
        route.path: route.methods
        for route in monitor.router.routes
        if getattr(route, "path", "") == "/api/monitor/data-reconcile/preview"
    }
    assert routes["/api/monitor/data-reconcile/preview"] == {"GET"}
