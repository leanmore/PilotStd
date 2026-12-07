# tests/test_api_maintenance_upload.py
"""能力书实测 JSON 上传接口 `POST /api/maintenance/uploads/{run_id}`（0.272.0）。

覆盖：admin（G-051）+ CSRF、run_id 白名单/路径穿越、body 结构校验（复用 measurement 契约）、
同名同 hash 幂等（不重写）/同名不同 hash 409（不覆盖）、原子写入数据卷、审计
`CAPABILITY_MEASUREMENT_UPLOAD`（真实 audit_logs 行）。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from jose import jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import docker.api.maintenance_upload as upload_api  # noqa: E402
from docker.api.maintenance_upload import router as upload_router  # noqa: E402
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware  # noqa: E402
from docker.session_store import get_session_store  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.monitor import capability_measurement as measurement  # noqa: E402

URL = "/api/maintenance/uploads/{run_id}"


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_upload_creds(_isolate_env_standard_test_creds):
    """本模块启用标准测试凭证 env 隔离。"""
    pass


def _make_token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _login(client: TestClient, role: str = "admin") -> None:
    token = _make_token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


def _payload(run_id: str = "r1b-20261207-121024", exact: int = 3) -> dict:
    """单轮最小合法 payload（1 站足够；结构校验不要求 24 站）。"""
    return {
        "run_id": run_id,
        "finished_at": "2026-12-07T12:12:18+08:00",
        "sites": {"hbba": {"exact": exact, "semi": 0, "miss": 0, "name_hit": 1, "name_miss": 0}},
    }


@pytest.fixture()
def env(tmp_path: Path, monkeypatch):
    """隔离数据卷 / 镜像目录 / 审计库。"""
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(measurement, "get_data_dir", lambda: str(data))
    monkeypatch.setattr(measurement, "image_measurements_dir", lambda: tmp_path / "image")
    db_path = tmp_path / "audit.db"
    Database(str(db_path)).close()
    monkeypatch.setattr(upload_api, "get_db_path", lambda: str(db_path))
    return data, db_path


@pytest.fixture()
def client(env) -> TestClient:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(upload_router)
    return TestClient(app)


def _audits(db_path: Path, action: str = upload_api.AUDIT_ACTION) -> list[dict]:
    database = Database(str(db_path))
    try:
        return database.fetchall("SELECT action, detail FROM audit_logs WHERE action=? ORDER BY id", (action,))
    finally:
        database.close()


class TestAuthAndCsrf:
    def test_requires_login(self, client: TestClient) -> None:
        assert client.post(URL.format(run_id="r1"), json=_payload("r1")).status_code == 401

    def test_requires_admin(self, client: TestClient) -> None:
        _login(client, "user")
        _csrf(client)
        assert client.post(URL.format(run_id="r1"), json=_payload("r1")).status_code == 403

    def test_requires_csrf(self, client: TestClient) -> None:
        _login(client)
        assert client.post(URL.format(run_id="r1"), json=_payload("r1")).status_code == 403

    def test_success_writes_file_and_audit(self, client: TestClient, env) -> None:
        data, db_path = env
        _login(client)
        _csrf(client)
        response = client.post(URL.format(run_id="r1"), json=_payload("r1"))
        assert response.status_code == 200
        body = response.json()
        assert body["written"] is True and body["duplicate"] is False
        target = data / "capability_measurements" / "r1.json"
        assert target.is_file()
        assert body["path"] == str(target.resolve())
        assert len(body["sha256"]) == 64
        audits = _audits(db_path)
        assert len(audits) == 1
        detail = json.loads(audits[0]["detail"])
        assert detail["run_id"] == "r1" and detail["duplicate"] is False
        assert detail["sha256"] == body["sha256"]


class TestRunIdWhitelist:
    @pytest.mark.parametrize("bad", ["../x", "a/b", "a\\b", "..", "a..b", "", "a b", "a" * 201, "中文"])
    def test_invalid_run_id_rejected(self, bad: str) -> None:
        with pytest.raises(HTTPException) as exc:
            upload_api.validate_run_id(bad)
        assert exc.value.status_code == 422

    @pytest.mark.parametrize("good", ["r1", "r1b-20261207-121024", "report-2026-12-05-1554", "a.b_c-1"])
    def test_valid_run_id_accepted(self, good: str) -> None:
        assert upload_api.validate_run_id(good) == good

    def test_path_traversal_over_http_does_not_write(self, client: TestClient, tmp_path: Path) -> None:
        _login(client)
        _csrf(client)
        response = client.post("/api/maintenance/uploads/..%2Fescape", json=_payload("escape"))
        assert response.status_code in {404, 422}
        assert not (tmp_path / "escape.json").exists()


class TestValidationAndIdempotency:
    def test_invalid_payload_422(self, client: TestClient, env) -> None:
        _login(client)
        _csrf(client)
        response = client.post(URL.format(run_id="r1"), json={"finished_at": "bad", "sites": {}})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] in {"measurement_invalid", "rounds_invalid"}

    def test_body_run_id_mismatch_422(self, client: TestClient) -> None:
        _login(client)
        _csrf(client)
        response = client.post(URL.format(run_id="r1"), json=_payload("other"))
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "run_id_mismatch"

    def test_duplicate_same_hash_is_idempotent(self, client: TestClient, env) -> None:
        data, db_path = env
        _login(client)
        _csrf(client)
        first = client.post(URL.format(run_id="r1"), json=_payload("r1"))
        assert first.status_code == 200
        target = data / "capability_measurements" / "r1.json"
        before = target.read_bytes()
        second = client.post(URL.format(run_id="r1"), json=_payload("r1"))
        assert second.status_code == 200
        assert second.json()["written"] is False and second.json()["duplicate"] is True
        assert target.read_bytes() == before
        assert len(_audits(db_path)) == 2

    def test_same_run_id_different_content_409(self, client: TestClient, env) -> None:
        data, _ = env
        _login(client)
        _csrf(client)
        assert client.post(URL.format(run_id="r1"), json=_payload("r1")).status_code == 200
        target = data / "capability_measurements" / "r1.json"
        before = target.read_bytes()
        response = client.post(URL.format(run_id="r1"), json=_payload("r1", exact=0))
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "measurement_exists"
        assert target.read_bytes() == before

    def test_payload_too_large_413(self, client: TestClient, monkeypatch) -> None:
        _login(client)
        _csrf(client)
        monkeypatch.setattr(upload_api, "MAX_BODY_BYTES", 10)
        response = client.post(URL.format(run_id="r1"), json=_payload("r1"))
        assert response.status_code == 413
        assert response.json()["detail"]["code"] == "payload_too_large"
