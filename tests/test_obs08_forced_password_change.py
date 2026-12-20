"""OBS-08 强制改密：后端权威拦截 + 自助改密闭环（先失败后实现）。

覆盖：DB 标记登录/me、受保护读写 403、必要自助端点放行、弱密码/旧密码仍 400、
改密后 flag=0/旧会话失效/新密码登录可访问、flag=0 普通用户不受影响、API Key 不受影响。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.users import router as users_router
from docker.auth import AuthMiddleware
from docker.auth import router as auth_router
from docker.manager import get_manager_dep
from pilotstd.i18n import t

API_KEY = "pst_obs08_test_key"
API_KEY_RAW = "obs08_test_key"


@pytest.fixture()
def obs08(monkeypatch):
    """users._get_db、/auth/me、审计与 API Key 校验共用同一隔离 DB。"""
    import docker.auth as auth_mod
    import docker.users as users_mod
    from docker.session_store import get_session_store
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    db = Database(get_db_path())
    users_mod._db_instance = db
    # init_users_table 会按 SUPERUSER_PASSWORD 创建无标记管理员；显式给值避免自动生成口令的 stdout 噪声。
    monkeypatch.setenv("SUPERUSER_PASSWORD", "InitAdminPass123")
    users_mod.SUPERUSER_USERNAME = "superadmin"
    auth_mod._init_done = False
    users_mod.init_users_table()
    users_mod.init_login_attempts_table()
    db.execute(
        """CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT, key_id TEXT NOT NULL UNIQUE,
            key_hash TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT '',
            scopes TEXT NOT NULL DEFAULT '[]', created_at TEXT,
            expires_at TEXT, last_used_at TEXT, is_active INTEGER NOT NULL DEFAULT 1,
            created_by TEXT NOT NULL DEFAULT '')"""
    )
    db.execute(
        "INSERT INTO api_keys (key_id, key_hash, is_active) VALUES (?, ?, 1)",
        ("obs08-key", hashlib.sha256(API_KEY_RAW.encode()).hexdigest()),
    )

    calls: list[str] = []
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.dependency_overrides[get_manager_dep] = lambda: SimpleNamespace(notification_mgr=None)

    @app.get("/api/obs08/read")
    def obs08_read():
        calls.append("read")
        return {"ok": True}

    @app.put("/api/obs08/write")
    def obs08_write():
        calls.append("write")
        return {"ok": True}

    store = get_session_store()
    with store._store_lock:
        store._store.clear()

    client = TestClient(app)
    yield SimpleNamespace(client=client, db=db, users=users_mod, calls=calls)
    with store._store_lock:
        store._store.clear()


def _create_user(env, username: str, password: str, *, flagged: bool, role: str = "user") -> int:
    assert env.users.add_user(username, password)
    env.db.execute(
        "UPDATE users SET role = ?, must_change_password = ? WHERE username = ?",
        (role, 1 if flagged else 0, username),
    )
    row = env.db.fetchone("SELECT id FROM users WHERE username = ?", (username,))
    assert row is not None
    return int(row["id"])


def _set_flag(env, username: str) -> None:
    env.db.execute("UPDATE users SET must_change_password = 1 WHERE username = ?", (username,))


def _login(client: TestClient, username: str, password: str):
    return client.post("/api/login", data={"username": username, "password": password})


def _csrf(client: TestClient) -> dict[str, str]:
    token = client.cookies.get("csrf_token")
    assert token
    return {"X-CSRF-Token": token}


def _assert_password_change_required(resp):
    assert resp.status_code == 403, resp.text
    body = resp.json()
    assert body == {
        "code": "password_change_required",
        "message_key": "auth.password_change_required",
        "detail": t("auth.password_change_required"),
    }
    assert body["detail"] and body["detail"] != "auth.password_change_required"


def test_flagged_weak_password_login_returns_true_and_me_reads_db(obs08):
    uid = _create_user(obs08, "weakadmin", "weakpass1", flagged=True, role="admin")
    resp = _login(obs08.client, "weakadmin", "weakpass1")
    assert resp.status_code == 200
    assert resp.json()["must_change_password"] is True

    me = obs08.client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json() == {"id": uid, "username": "weakadmin", "role": "admin", "must_change_password": True}


def test_flagged_session_blocks_protected_reads_and_writes_with_403_contract(obs08):
    _create_user(obs08, "weakadmin", "weakpass1", flagged=True, role="admin")
    assert _login(obs08.client, "weakadmin", "weakpass1").status_code == 200

    for resp in (
        obs08.client.get("/api/obs08/read"),
        obs08.client.put("/api/obs08/write", headers=_csrf(obs08.client)),
        obs08.client.get("/api/users"),
    ):
        _assert_password_change_required(resp)
    # 被拦截的请求不得进入路由函数
    assert obs08.calls == []


def test_me_reflects_flag_written_to_db_after_login(obs08):
    """服务端置 flag=1 后，下一次请求立即被拦截（不信任登录时的旧客户端值）。"""
    _create_user(obs08, "normaluser", "OldPass123", flagged=False)
    assert _login(obs08.client, "normaluser", "OldPass123").status_code == 200
    assert obs08.client.get("/api/auth/me").json()["must_change_password"] is False
    _set_flag(obs08, "normaluser")
    _assert_password_change_required(obs08.client.get("/api/obs08/read"))
    assert obs08.client.get("/api/auth/me").json()["must_change_password"] is True


def test_weak_new_password_and_wrong_old_password_stay_400(obs08):
    _create_user(obs08, "flaguser", "OldPass123", flagged=True)
    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 200
    csrf = _csrf(obs08.client)

    weak = obs08.client.put(
        "/api/users/password",
        json={"old_password": "OldPass123", "new_password": "short"},
        headers=csrf,
    )
    assert weak.status_code == 400
    assert "8" in weak.json()["detail"]

    no_digit = obs08.client.put(
        "/api/users/password",
        json={"old_password": "OldPass123", "new_password": "OnlyLetters"},
        headers=csrf,
    )
    assert no_digit.status_code == 400

    wrong_old = obs08.client.put(
        "/api/users/password",
        json={"old_password": "WrongPass123", "new_password": "NewStrongPass456"},
        headers=csrf,
    )
    assert wrong_old.status_code == 400

    row = obs08.db.fetchone("SELECT must_change_password FROM users WHERE username = ?", ("flaguser",))
    assert int(row["must_change_password"]) == 1
    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 200
    _assert_password_change_required(obs08.client.get("/api/obs08/read"))


def test_flagged_user_can_logout(obs08):
    _create_user(obs08, "flaguser", "OldPass123", flagged=True)
    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 200
    out = obs08.client.post("/api/logout", headers=_csrf(obs08.client))
    assert out.status_code == 200
    assert out.json() == {"ok": True}
    assert obs08.client.get("/api/auth/me").status_code == 401


def test_successful_change_clears_flag_revokes_old_session_and_new_login_accesses(obs08):
    uid = _create_user(obs08, "flaguser", "OldPass123", flagged=True)
    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 200
    old_token = obs08.client.cookies.get("pilotstd_token")
    assert old_token

    resp = obs08.client.put(
        "/api/users/password",
        json={"old_password": "OldPass123", "new_password": "NewStrongPass456"},
        headers=_csrf(obs08.client),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["ok"] is True
    assert resp.json()["sessions_revoked"] == 1

    row = obs08.db.fetchone("SELECT id, must_change_password FROM users WHERE username = ?", ("flaguser",))
    assert int(row["id"]) == uid
    assert int(row["must_change_password"]) == 0

    # 旧 Cookie 已被服务端移除会话，且 /auth/me 也不能再用旧会话
    old_me = obs08.client.get("/api/auth/me", cookies={"pilotstd_token": old_token})
    assert old_me.status_code == 401

    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 401
    relogin = _login(obs08.client, "flaguser", "NewStrongPass456")
    assert relogin.status_code == 200
    assert relogin.json()["must_change_password"] is False
    assert obs08.client.get("/api/auth/me").json()["must_change_password"] is False
    read = obs08.client.get("/api/obs08/read")
    assert read.status_code == 200
    assert read.json() == {"ok": True}
    assert obs08.calls == ["read"]


def test_unflagged_normal_user_behavior_unchanged(obs08):
    _create_user(obs08, "normaluser", "OldPass123", flagged=False)
    login = _login(obs08.client, "normaluser", "OldPass123")
    assert login.status_code == 200
    assert login.json()["must_change_password"] is False
    me = obs08.client.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["must_change_password"] is False
    assert obs08.client.get("/api/obs08/read").status_code == 200
    denied = obs08.client.put("/api/obs08/write", headers=_csrf(obs08.client))
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"
    assert obs08.calls == ["read"]


def test_api_key_auth_is_unaffected_even_with_flagged_cookie(obs08):
    _create_user(obs08, "flaguser", "OldPass123", flagged=True)
    assert _login(obs08.client, "flaguser", "OldPass123").status_code == 200
    _assert_password_change_required(obs08.client.get("/api/obs08/read"))

    with_key = obs08.client.get("/api/obs08/read", headers={"X-API-KEY": API_KEY})
    assert with_key.status_code == 200
    assert with_key.json() == {"ok": True}

    bearer = obs08.client.get("/api/obs08/read", headers={"Authorization": f"Bearer {API_KEY}"})
    assert bearer.status_code == 200


@pytest.mark.parametrize("locale_file", ["zh_CN.json", "zh_TW.json", "en.json"])
def test_backend_locale_defines_password_change_required(locale_file):
    path = Path(__file__).resolve().parents[1] / "pilotstd" / "i18n" / locale_file
    data = json.loads(path.read_text(encoding="utf-8"))
    value = data.get("auth.password_change_required")
    assert isinstance(value, str) and value.strip()
