"""V4-17：真实 StandardManager 必须暴露 export_service，导出接口走真实数据。"""

from __future__ import annotations

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.export import router as export_router
from docker.manager import get_manager_dep
from pilotstd.core.config.manager import ConfigManager
from pilotstd.core.db import Database
from pilotstd.manager.facade import StandardManager


def _real_manager(tmp_path, monkeypatch) -> StandardManager:
    # ConfigManager 首次运行会 save()；给临时 config 目录一个可读的旧明文 Fernet key，
    # 避免 _get_fernet 因“Key 缺失 + 测试库有旧密文”触发防呆 RuntimeError。
    (tmp_path / ".fernet_key").write_bytes(Fernet.generate_key())
    db_path = str(tmp_path / "v4_export.db")
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: db_path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: db_path)
    monkeypatch.setattr("pilotstd.manager.facade._base.get_db_path", lambda: db_path)
    Database(db_path).close_all()

    cfg = ConfigManager(str(tmp_path / "config.json"))
    cfg.set("storage.root_dir", str(tmp_path / "library"))
    mgr = StandardManager(config=cfg, query_adapters=[], download_adapters=[])
    mgr.db.execute(
        "INSERT INTO standard_validity (standard_number, status, std_name) VALUES (?, ?, ?)",
        ("GB/T 1-2020", "现行", ""),
    )
    return mgr


def test_real_manager_exposes_export_service(tmp_path, monkeypatch) -> None:
    mgr = _real_manager(tmp_path, monkeypatch)
    data = mgr.export_service.get_standards_data()
    assert data["items"][0]["standard_number"] == "GB/T 1-2020"


def test_export_api_returns_items_with_real_manager(tmp_path, monkeypatch) -> None:
    mgr = _real_manager(tmp_path, monkeypatch)
    app = FastAPI()
    app.include_router(export_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    client = TestClient(app)

    r = client.get("/api/export/standards")

    assert r.status_code == 200
    body = r.json()
    assert body["items"] == [{"standard_number": "GB/T 1-2020", "status": "现行"}]
    assert "standards.json" in r.headers["content-disposition"]
