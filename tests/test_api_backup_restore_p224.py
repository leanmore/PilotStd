"""P2-24：备份恢复 API（admin + dry-run 令牌 + apply）真实路由测试。"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from docker.api.backup import router as backup_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.manager import get_manager_dep
from docker.session_store import get_session_store
from pilotstd.core.db import Database
from pilotstd.manager.backup_paths import get_backup_dir


@pytest.fixture(scope="module", autouse=True)
def _isolate_env(_isolate_env_standard_test_creds):
    """本模块启用标准测试凭证 env 隔离。"""


def _make_token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _setup(tmp_path: Path):
    db_path = str(tmp_path / "data" / "pilotstd.db")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    db = Database(db_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-A", "GB/T 1-2024", "恢复点-A", 1),
    )
    backup_dir = get_backup_dir(db_path)
    os.makedirs(backup_dir, exist_ok=True)
    backup_path = os.path.join(backup_dir, "pilotstd_20260101_050000.bak")
    assert db.backup(backup_path)
    db.execute(
        "INSERT INTO standards (sha256, code, name, size) VALUES (?, ?, ?, ?)",
        ("hash-B", "GB/T 2-2024", "恢复后应消失", 1),
    )
    mgr = SimpleNamespace(db=db)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(backup_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    return app, db, db_path, os.path.basename(backup_path)


def _client(app, role: str = "admin") -> TestClient:
    client = TestClient(app)
    token = _make_token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"
    return client


def _names(db_path: str) -> list[str]:
    import sqlite3

    conn = sqlite3.connect(db_path)
    try:
        return [row[0] for row in conn.execute("SELECT name FROM standards ORDER BY id").fetchall()]
    finally:
        conn.close()


def test_dry_run_then_apply_restores(tmp_path: Path) -> None:
    app, db, db_path, backup_name = _setup(tmp_path)
    client = _client(app)
    try:
        dry = client.post("/api/backup/restore/dry-run", json={"name": backup_name})
        assert dry.status_code == 200, dry.text
        body = dry.json()
        assert body["ok"] is True, body
        assert body["plan_token"]
        assert body["backup_name"] == backup_name

        rejected = client.post(
            "/api/backup/restore/apply",
            json={"name": backup_name, "plan_token": body["plan_token"], "confirm": False},
        )
        assert rejected.status_code == 422

        applied = client.post(
            "/api/backup/restore/apply",
            json={"name": backup_name, "plan_token": body["plan_token"], "confirm": True},
        )
        assert applied.status_code == 200, applied.text
        result = applied.json()
        assert result["ok"] is True
        assert result["backup_name"] == backup_name
        assert result["safety_backup"].endswith(".bak")
        assert result["audit_id"] > 0
        assert _names(db_path) == ["恢复点-A"]
    finally:
        db.close_all()


def test_non_admin_is_forbidden(tmp_path: Path) -> None:
    app, db, db_path, backup_name = _setup(tmp_path)
    try:
        user = _client(app, role="user")
        resp = user.post("/api/backup/restore/dry-run", json={"name": backup_name})
        assert resp.status_code == 403
    finally:
        db.close_all()
