# tests/gui/test_half_mechanism_b5_win.py
"""B5 反例测试：Win 自更新失败必须落 UPDATE_FAILED 审计（发布链 Win Q4）。"""

from __future__ import annotations

from pilotstd.core.db import Database


def test_update_failed_audit_writes_row(tmp_path, monkeypatch) -> None:
    """下载/目录不可写/替换失败都走同一审计出口，便于回答“为什么没更新”。"""
    path = str(tmp_path / "b5_win.db")
    db = Database(path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    from pilotstd.platform.desktop_audit import audit_update_failed

    audit_update_failed(version="0.274.7", filename="PilotStd.exe", error="replace failed")

    row = db.fetchone("SELECT action, resource, detail FROM audit_logs WHERE action='UPDATE_FAILED'")
    assert row is not None
    assert row["resource"] == "desktop://update"
    assert "replace failed" in row["detail"]
    db.close_all()
