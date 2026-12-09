# tests/test_half_mechanism_b5_release.py
"""B5 反例测试：发布动作/更新失败必须有审计（发布链 Web/Win Q3/Q4）。"""

from __future__ import annotations

from pilotstd.core.db import Database


def test_release_update_writes_audit(tmp_path, monkeypatch) -> None:
    """镜像发布动作（成功/失败/无更新）必须写 RELEASE_UPDATE。"""
    path = str(tmp_path / "b5_release.db")
    db = Database(path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    from docker.api.system import _audit_release

    _audit_release("applied", "old", "new", restarted=True)

    row = db.fetchone("SELECT action, detail FROM audit_logs WHERE action='RELEASE_UPDATE'")
    assert row is not None
    assert '"result": "applied"' in row["detail"]
    assert '"restarted": true' in row["detail"]
    db.close_all()


def test_win_update_failure_writes_audit(tmp_path, monkeypatch) -> None:
    """Win 自更新失败必须写 UPDATE_FAILED，而不是只弹错误。"""
    path = str(tmp_path / "b5_win_update.db")
    db = Database(path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: path)
    from pilotstd.platform.desktop_audit import audit_update_failed

    audit_update_failed(version="0.274.7", filename="PilotStd.exe", error="replace failed")

    row = db.fetchone("SELECT action, detail FROM audit_logs WHERE action='UPDATE_FAILED'")
    assert row is not None
    assert "replace failed" in row["detail"]
    db.close_all()
