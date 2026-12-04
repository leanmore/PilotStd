# tests/test_api_validity_name_backfill_run.py
"""`POST /api/validity/name-backfill/run` 契约（v0.262.0）。

覆盖：admin + CSRF 才可触发；普通用户 403；缺 token 401；缺 CSRF 403；
进行中返回 `started=false / reason=already_running`（不并发）；响应体为
`ValidityNameBackfillRunResponse`（started/reason 两字段）。
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

import docker.name_backfill_trigger as trigger_mod
from docker.api.validity import router as validity_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.session_store import get_session_store


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_maintenance_api(_isolate_env_standard_test_creds):
    """本模块启用标准测试凭证 env 隔离（与其它带 AuthMiddleware 的 API 测试同口径）。"""
    pass


def _token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _login(client: TestClient, role: str = "admin") -> None:
    token = _token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(validity_router)
    return TestClient(app)


def _wait_idle(timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not trigger_mod.is_running():
            return
        time.sleep(0.01)
    raise AssertionError("名称回填后台线程未在超时内结束")


@pytest.fixture(autouse=True)
def _ensure_idle() -> None:
    _wait_idle()
    yield
    _wait_idle()


# ── 权限 / CSRF ────────────────────────────────────────────
def test_admin_triggers_returns_started(client: TestClient) -> None:
    _login(client)
    _csrf(client)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(trigger_mod, "_run_once", lambda: None)
        r = client.post("/api/validity/name-backfill/run")

    assert r.status_code == 200, r.text
    assert r.json() == {"started": True, "reason": ""}


def test_non_admin_403(client: TestClient) -> None:
    _login(client, "user")
    _csrf(client)
    assert client.post("/api/validity/name-backfill/run").status_code == 403


def test_missing_csrf_403(client: TestClient) -> None:
    _login(client)
    assert client.post("/api/validity/name-backfill/run").status_code == 403


def test_no_token_401(client: TestClient) -> None:
    _csrf(client)
    assert client.post("/api/validity/name-backfill/run").status_code == 401


# ── 单飞（进行中不并发）────────────────────────────────────
def test_running_returns_started_false(client: TestClient) -> None:
    _login(client)
    _csrf(client)
    entered = threading.Event()
    release = threading.Event()

    def _blocking_run() -> None:
        entered.set()
        release.wait(5)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(trigger_mod, "_run_once", _blocking_run)
        first = client.post("/api/validity/name-backfill/run")
        assert first.status_code == 200, first.text
        assert first.json() == {"started": True, "reason": ""}
        assert entered.wait(5)

        second = client.post("/api/validity/name-backfill/run")
        assert second.status_code == 200, second.text
        assert second.json() == {"started": False, "reason": "already_running"}

        release.set()
        _wait_idle()
