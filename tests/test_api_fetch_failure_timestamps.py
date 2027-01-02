"""DEP-02 专用 admin API 契约测试：显式偏移、令牌、备份/manifest、审计、回滚与安全边界。"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import docker.api._maintenance_fetch_failure as api_mod  # noqa: E402
from docker.api.maintenance import router as maintenance_router  # noqa: E402
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware  # noqa: E402
from docker.manager import get_manager_dep  # noqa: E402
from docker.session_store import get_session_store  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.monitor import maintenance_ops  # noqa: E402

BASE = "/api/maintenance/fetch-failure-timestamps"


@pytest.fixture(scope="module", autouse=True)
def _isolate_env(_isolate_env_standard_test_creds):
    """启用标准测试凭证 env 隔离（与既有 API 测试同口径）。"""
    pass


@pytest.fixture(autouse=True)
def _reset_tokens():
    maintenance_ops.reset_tokens()
    yield
    maintenance_ops.reset_tokens()


def _make_token(role: str = "admin") -> str:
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
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture()
def app_db(tmp_path: Path):
    database = Database(str(tmp_path / "app.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture()
def client(tmp_path: Path, app_db: Database, monkeypatch):
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    mgr = MagicMock()
    mgr.db = app_db
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    captured: list[dict] = []
    monkeypatch.setattr(api_mod, "write_audit", lambda **kw: captured.append(kw))
    test_client = TestClient(app)
    test_client.captured_audits = captured  # type: ignore[attr-defined]
    yield test_client


def _seed(db: Database) -> list[int]:
    """七种时间形态（1 naive / 2 +08 v73 / 3 +09 / 4 explicit / 5 Z / 6 unparseable / 7 empty）。"""
    values = [
        "2026-12-01 10:00:00",
        "2026-12-02T10:00:00+08:00",
        "2026-12-03T10:00:00+09:00",
        "2026-12-04T10:00:00+00:00",
        "2026-12-05T10:00:00Z",
        "not-a-time",
        "",
    ]
    ids: list[int] = []
    for value in values:
        db.execute(
            "INSERT INTO fetch_failures (task_type, source_site, since_date, error_message, created_at)"
            " VALUES ('scheduled', 's', '', '', ?)",
            (value,),
        )
        ids.append(int(db.fetchone("SELECT id FROM fetch_failures ORDER BY id DESC LIMIT 1")["id"]))
    return ids


def _snapshot(db: Database) -> list[tuple[int, str | None]]:
    rows = db.fetchall("SELECT id, created_at FROM fetch_failures ORDER BY id")
    return [(int(r["id"]), r["created_at"]) for r in rows]


def _dry(client: TestClient, offset: str | None = None) -> dict:
    body = {} if offset is None else {"v73_offset": offset}
    resp = client.post(f"{BASE}/dry-run", json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _apply(client: TestClient, token: str, confirm: bool = True):
    return client.post(f"{BASE}/apply", json={"plan_token": token, "confirm": confirm})


# ── dry-run ──────────────────────────────────────────────────
def test_dry_run_without_offset_never_guesses(client: TestClient, app_db: Database):
    _seed(app_db)
    _login(client)
    before = _snapshot(app_db)
    data = _dry(client)
    assert data["mode"] == "repair"
    assert data["v73_offset"] is None
    assert data["counts"]["naive_utc"] == 1
    assert data["counts"]["offset_needs_review"] == 2
    assert data["counts"]["explicit_utc"] == 2
    assert data["counts"]["unparseable"] == 1
    assert data["counts"]["empty"] == 1
    assert data["counts"]["planned_updates"] == 1
    assert data["offset_histogram"] == {"+08:00": 1, "+09:00": 1}
    assert {item["kind"] for item in data["needs_review"]} == {"offset_needs_review", "unparseable"}
    assert data["plan_token"]
    assert _snapshot(app_db) == before
    assert not list((Path(app_db.path).parent).glob("app.db.repair-*.json"))
    assert not list((Path(app_db.path).parent / "backups").glob("*.bak"))


def test_dry_run_with_offset_plans_naive_and_matching_offset_only(client: TestClient, app_db: Database):
    _seed(app_db)
    _login(client)
    data = _dry(client, "+08:00")
    assert data["v73_offset"] == "+08:00"
    assert data["counts"]["planned_updates"] == 2
    planned = {item["id"]: item for item in data["items"]}
    assert len(planned) == 2
    assert all(item["new"].endswith("+00:00") for item in data["items"])
    # 没有 +09:00 被计划
    assert all("+09:00" not in str(item["old"]) for item in data["items"])


def test_invalid_offset_is_422(client: TestClient, app_db: Database):
    _seed(app_db)
    _login(client)
    resp = client.post(f"{BASE}/dry-run", json={"v73_offset": "+8:00"})
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "invalid_v73_offset"


def test_dry_run_requires_admin(client: TestClient):
    _login(client, role="user")
    resp = client.post(f"{BASE}/dry-run", json={})
    assert resp.status_code == 403


# ── apply ────────────────────────────────────────────────────
def test_apply_updates_backup_manifest_audit_and_is_idempotent(client: TestClient, app_db: Database):
    ids = _seed(app_db)
    original = _snapshot(app_db)
    _login(client)
    dry = _dry(client, "+08:00")
    assert _apply(client, dry["plan_token"], confirm=False).status_code == 422
    resp = _apply(client, dry["plan_token"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["applied_rows"] == 2
    assert body["already_clean"] is False
    assert body["backup_file"]
    assert body["manifest_file"].startswith("app.db.repair-")
    assert body["audit_log_id"] > 0
    assert body["after"]["planned_updates"] == 0
    after = dict(_snapshot(app_db))
    assert after[ids[0]] == "2026-12-01T10:00:00+00:00"
    assert after[ids[1]] == "2026-12-02T10:00:00+00:00"
    for idx in range(2, len(ids)):
        assert after[ids[idx]] == dict(original)[ids[idx]]
    assert Path(body["backup_file"]).is_file()
    manifest = Path(app_db.path).parent / body["manifest_file"]
    assert manifest.is_file()
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["table"] == "fetch_failures"
    assert payload["column"] == "created_at"
    assert payload["v73_offset"] == "+08:00"
    assert {r["id"] for r in payload["rows"]} == {ids[0], ids[1]}
    actions = [r["action"] for r in app_db.fetchall("SELECT action FROM audit_logs ORDER BY id")]
    assert "FETCH_FAILURE_TIMESTAMPS_REPAIR" in actions
    domain = app_db.fetchone(
        "SELECT * FROM audit_logs WHERE action='FETCH_FAILURE_TIMESTAMPS_REPAIR' ORDER BY id DESC LIMIT 1"
    )
    assert domain is not None
    detail = json.loads(domain["detail"])
    assert detail["plan_hash"] == dry["plan_hash"]
    assert detail["v73_offset"] == "+08:00"
    # 幂等：再次 dry-run 0；空计划 apply 不产生新备份/manifest
    backups_before = list((Path(app_db.path).parent / "backups").glob("*.bak"))
    manifests_before = list((Path(app_db.path).parent).glob("app.db.repair-*.json"))
    again = _dry(client, "+08:00")
    assert again["counts"]["planned_updates"] == 0
    second = _apply(client, again["plan_token"])
    assert second.status_code == 200, second.text
    assert second.json()["already_clean"] is True
    assert len(list((Path(app_db.path).parent / "backups").glob("*.bak"))) == len(backups_before)
    assert len(list((Path(app_db.path).parent).glob("app.db.repair-*.json"))) == len(manifests_before)


def test_apply_rejects_stale_plan_after_row_changed(client: TestClient, app_db: Database):
    ids = _seed(app_db)
    _login(client)
    dry = _dry(client, "+08:00")
    # 改变计划内行的旧值（不是无关列），使 token 绑定的计划哈希失效。
    app_db.execute(
        "UPDATE fetch_failures SET created_at='2026-12-01 11:00:00' WHERE id=?",
        (ids[0],),
    )
    before = _snapshot(app_db)
    resp = _apply(client, dry["plan_token"])
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "plan_stale"
    assert _snapshot(app_db) == before
    assert client.captured_audits, "failure audit must be written"


# ── rollback ─────────────────────────────────────────────────
def test_rollback_restores_exactly_and_refuses_when_data_changed(client: TestClient, app_db: Database):
    ids = _seed(app_db)
    original = _snapshot(app_db)
    _login(client)
    dry = _dry(client, "+08:00")
    applied = _apply(client, dry["plan_token"]).json()
    manifest = applied["manifest_file"]
    # 回滚 dry-run
    rb = client.post(f"{BASE}/rollback/dry-run", json={"manifest": manifest})
    assert rb.status_code == 200, rb.text
    rb_body = rb.json()
    assert rb_body["mode"] == "rollback"
    assert rb_body["counts"]["rows_to_restore"] == 2
    assert {r["id"] for r in rb_body["items"]} == {ids[0], ids[1]}
    # 回滚 apply
    resp = client.post(f"{BASE}/rollback/apply", json={"plan_token": rb_body["plan_token"], "confirm": True})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["restored_rows"] == 2
    assert body["backup_file"]
    assert body["audit_log_id"] > 0
    assert _snapshot(app_db) == original
    actions = [r["action"] for r in app_db.fetchall("SELECT action FROM audit_logs ORDER BY id")]
    assert "FETCH_FAILURE_TIMESTAMPS_ROLLBACK" in actions
    # 已经回滚后再次 dry-run：当前值 != manifest.new → 整体拒绝
    conflict = client.post(f"{BASE}/rollback/dry-run", json={"manifest": manifest})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "rollback_conflict"


def test_rollback_dry_run_conflict_when_row_changed(client: TestClient, app_db: Database):
    ids = _seed(app_db)
    _login(client)
    applied = _apply(client, _dry(client, "+08:00")["plan_token"]).json()
    manifest = applied["manifest_file"]
    app_db.execute("UPDATE fetch_failures SET created_at='2026-12-01T11:00:00+00:00' WHERE id=?", (ids[0],))
    before = _snapshot(app_db)
    resp = client.post(f"{BASE}/rollback/dry-run", json={"manifest": manifest})
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "rollback_conflict"
    assert _snapshot(app_db) == before


def test_manifest_path_traversal_and_missing_are_rejected(client: TestClient, app_db: Database):
    _seed(app_db)
    _login(client)
    bad = client.post(f"{BASE}/rollback/dry-run", json={"manifest": "../app.db.repair-20260102_000000.json"})
    assert bad.status_code == 422
    assert bad.json()["detail"]["code"] == "manifest_invalid"
    missing = client.post(f"{BASE}/rollback/dry-run", json={"manifest": "app.db.repair-20260102_000000.json"})
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "manifest_not_found"


def test_repair_token_cannot_be_used_for_rollback(client: TestClient, app_db: Database):
    _seed(app_db)
    _login(client)
    dry = _dry(client, "+08:00")
    resp = client.post(f"{BASE}/rollback/apply", json={"plan_token": dry["plan_token"], "confirm": True})
    assert resp.status_code == 409
    assert resp.json()["detail"]["code"] == "plan_token_mismatch"
