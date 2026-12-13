r"""V4-06：Windows `\\?\` 长路径前缀经 /api/archive 时必须被同一路径归一接受。"""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.archive import router as archive_router
from docker.auth import get_current_user_id
from docker.manager import get_manager_dep
from tests._auth_helpers import admin_cookies


def test_archive_accepts_windows_long_path_prefix(tmp_path) -> None:
    app = FastAPI()
    app.include_router(archive_router)

    mgr = MagicMock()
    mgr.cfg.get.return_value = str(tmp_path)
    mgr.archive_standards.return_value = {"moved": 1}

    app.dependency_overrides[get_manager_dep] = lambda: mgr
    app.dependency_overrides[get_current_user_id] = lambda: 1
    client = TestClient(app, cookies=admin_cookies())

    src = tmp_path / "GB 1-2020.pdf"
    src.write_bytes(b"%PDF-1.4 probe")

    r = client.post(
        "/api/archive",
        json={
            "items": [
                {
                    "source_path": "\\\\?\\" + str(src),
                    "logical_code": "GB/T 1-2020",
                    "number": 1,
                    "year": 2020,
                    "std_name": "测试标准",
                }
            ],
            "word_source_root": "",
            "run_id": "v4-06",
        },
    )

    assert r.status_code == 200, r.text
    assert r.json()["moved"] == 1
    mgr.archive_standards.assert_called_once()
