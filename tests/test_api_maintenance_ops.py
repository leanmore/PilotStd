"""受控维护操作 API `docker/api/maintenance.py` 的契约测试（G-051：写端点必须 admin）。

覆盖：列表/干跑/apply 的 admin + CSRF + 审计；错误码语义（401/403/404/409/422）；
dry-run 不写库；apply 需有效令牌；自动备份生成；单飞令牌一次性；任务执行历史留痕。
"""

from __future__ import annotations

import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import docker.api.maintenance as maintenance_api  # noqa: E402
from docker.api.maintenance import router as maintenance_router  # noqa: E402
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware  # noqa: E402
from docker.manager import get_manager_dep  # noqa: E402
from docker.session_store import get_session_store  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.monitor import maintenance_ops  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_maintenance_api(_isolate_env_standard_test_creds):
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


@pytest.fixture()
def app_db(tmp_path: Path):
    """真实迁移库作为 manager.db（修复与域审计的真实载体）。"""
    database = Database(str(tmp_path / "app.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture()
def client(tmp_path: Path, app_db: Database, monkeypatch):
    """最小应用：maintenance 路由 + 认证中间件；manager 用真实 DB 替身。"""
    maintenance_ops.reset_tokens()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    mgr = MagicMock()
    mgr.db = app_db
    mgr.notification_mgr = MagicMock()
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    captured: list[dict] = []
    monkeypatch.setattr(maintenance_api.maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    test_client = TestClient(app)
    test_client.captured_audits = captured  # type: ignore[attr-defined]
    yield test_client
    maintenance_ops.reset_tokens()


# ── 样本（小样本走 HTTP 流程；93 项同类样本见 tests/test_maintenance_ops.py）──
def _insert_user(db: Database) -> int:
    db.execute("INSERT INTO users (username, password_hash, salt) VALUES ('m', 'h', 's')")
    return int(db.fetchone("SELECT id FROM users ORDER BY id DESC LIMIT 1")["id"])


def _insert_record(db: Database, standard_number: str) -> int:
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, publish_date)"
        " VALUES ('s', ?, ?, datetime('now'), '')",
        (f"p-{standard_number}", standard_number),
    )
    return int(db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")["id"])


def _build_sample(db: Database, tmp_path: Path) -> dict:
    """2 条 done 路径漂移 + 1 条孤儿双表改指（共 3 项 / 4 行 UPDATE）。"""
    user_id = _insert_user(db)
    dangling = []
    for i, number in enumerate((2001, 2002)):
        name = f"接口样本{i}"
        target = tmp_path / "standards" / f"GB  {number}-2020 {name}.pdf"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"%PDF")
        db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
            " VALUES (?, 'GB', ?, 2020, -1, ?, '现行')",
            (str(target), number, name),
        )
        record_id = _insert_record(db, f"GB/T {number}-2020")
        db.execute(
            "INSERT INTO user_favorites (user_id, record_id, status, standard_number) VALUES (?, ?, 'pending', ?)",
            (user_id, record_id, f"GB/T {number}-2020"),
        )
        fav_id = int(db.fetchone("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1")["id"])
        db.execute(
            "INSERT INTO favorite_downloads"
            " (favorite_id, record_id, user_id, status, local_path, standard_no, standard_name)"
            " VALUES (?, ?, ?, 'done', ?, ?, ?)",
            (
                fav_id,
                record_id,
                user_id,
                str(tmp_path / "standards" / f"GB  {number}-2020  {name}.pdf"),
                f"GB/T {number}-2020",
                name,
            ),
        )
        dangling.append(
            {
                "fd_id": int(db.fetchone("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1")["id"]),
                "target": str(target),
            }
        )
    survivor = _insert_record(db, "GB/T 6000-2020")
    raw = sqlite3.connect(db.path)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        raw.execute(
            "INSERT INTO user_favorites (user_id, record_id, status, standard_number, publish_date)"
            " VALUES (?, 2074014, 'pending', 'GB/T 6000-2020', '')",
            (user_id,),
        )
        fav_id = raw.execute("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.execute(
            "INSERT INTO favorite_downloads (favorite_id, record_id, user_id, status, standard_no)"
            " VALUES (?, 2074014, ?, 'pending', 'GB/T 6000-2020')",
            (fav_id, user_id),
        )
        fd_id = raw.execute("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.commit()
    finally:
        raw.close()
    return {"dangling": dangling, "survivor": survivor, "orphan_fav": fav_id, "orphan_fd": fd_id}


def _audit_actions(db: Database) -> list[str]:
    return [row["action"] for row in db.fetchall("SELECT action FROM audit_logs ORDER BY id")]


# ── GET /api/maintenance/ops ────────────────────────────────
class TestListOps:
    def test_admin_lists_contracts(self, client: TestClient):
        _login(client)
        r = client.get("/api/maintenance/ops")
        assert r.status_code == 200
        ops = {item["op_id"]: item for item in r.json()["ops"]}
        assert "data_repair" in ops
        op = ops["data_repair"]
        assert op["mutates_db"] is True
        assert op["backup_required"] is True
        assert op["dry_run_supported"] is True
        assert op["risk_level"] in maintenance_ops.RISK_LEVELS

    def test_admin_lists_pending_resolve_local(self, client: TestClient):
        """0.259.0 新 op 走同一通用列表端点自动暴露（无需改路由）。"""
        _login(client)
        ops = {item["op_id"]: item for item in client.get("/api/maintenance/ops").json()["ops"]}
        assert "pending_resolve_local" in ops
        assert ops["pending_resolve_local"]["mutates_db"] is True
        assert ops["pending_resolve_local"]["backup_required"] is True

    def test_non_admin_403(self, client: TestClient):
        _login(client, "user")
        assert client.get("/api/maintenance/ops").status_code == 403

    def test_no_token_401(self, client: TestClient):
        assert client.get("/api/maintenance/ops").status_code == 401


# ── POST dry-run ────────────────────────────────────────────
class TestDryRun:
    def test_admin_gets_token_and_no_write(self, client: TestClient, app_db: Database, tmp_path: Path):
        _build_sample(app_db, tmp_path)
        _login(client)
        _csrf(client)
        r = client.post("/api/maintenance/ops/data_repair/dry-run")
        assert r.status_code == 200
        body = r.json()
        assert body["plan_token"] and body["plan_hash"] and len(body["plan_hash"]) == 64
        assert body["expires_in_seconds"] == maintenance_ops.PLAN_TOKEN_TTL_SECONDS
        assert body["counts"]["planned_items"] == 3
        assert body["counts"]["planned_updates"] == 4
        assert _audit_actions(app_db) == [], "dry-run 不得写库/写审计"
        assert app_db.fetchone("SELECT local_path FROM favorite_downloads WHERE status='done'")["local_path"].endswith(
            ".pdf"
        )

    def test_unknown_op_404(self, client: TestClient):
        _login(client)
        _csrf(client)
        r = client.post("/api/maintenance/ops/nope/dry-run")
        assert r.status_code == 404
        assert r.json()["detail"]["code"] == "op_not_found"

    def test_pending_resolve_local_dry_run_returns_token(self, client: TestClient):
        """新 op 无需改路由：通用 dry-run 端点直接签发 plan_token（空库计划为 0）。"""
        _login(client)
        _csrf(client)
        r = client.post("/api/maintenance/ops/pending_resolve_local/dry-run")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["op_id"] == "pending_resolve_local"
        assert body["dry_run"] is True
        assert body["plan_token"] and len(body["plan_hash"]) == 64
        assert body["counts"]["planned_items"] == 0

    def test_non_admin_403(self, client: TestClient):
        _login(client, "user")
        _csrf(client)
        assert client.post("/api/maintenance/ops/data_repair/dry-run").status_code == 403

    def test_missing_csrf_403(self, client: TestClient):
        _login(client)
        assert client.post("/api/maintenance/ops/data_repair/dry-run").status_code == 403

    def test_no_token_401(self, client: TestClient):
        assert client.post("/api/maintenance/ops/data_repair/dry-run").status_code == 401


# ── POST apply ──────────────────────────────────────────────
class TestApply:
    def test_confirm_required_422(self, client: TestClient, app_db: Database, tmp_path: Path):
        _build_sample(app_db, tmp_path)
        _login(client)
        _csrf(client)
        token = client.post("/api/maintenance/ops/data_repair/dry-run").json()["plan_token"]
        r = client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": token, "confirm": False})
        assert r.status_code == 422
        assert r.json()["detail"]["code"] == "confirmation_required"

    def test_missing_plan_token_422(self, client: TestClient):
        _login(client)
        _csrf(client)
        assert client.post("/api/maintenance/ops/data_repair/apply", json={"confirm": True}).status_code == 422

    def test_forged_token_409(self, client: TestClient):
        _login(client)
        _csrf(client)
        r = client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": "forged", "confirm": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "plan_token_invalid"

    def test_unknown_op_404(self, client: TestClient):
        _login(client)
        _csrf(client)
        r = client.post("/api/maintenance/ops/nope/apply", json={"plan_token": "x", "confirm": True})
        assert r.status_code == 404

    def test_apply_success_backup_and_audits(self, client: TestClient, app_db: Database, tmp_path: Path):
        sample = _build_sample(app_db, tmp_path)
        _login(client)
        _csrf(client)
        dry = client.post("/api/maintenance/ops/data_repair/dry-run").json()
        r = client.post(
            "/api/maintenance/ops/data_repair/apply",
            json={"plan_token": dry["plan_token"], "confirm": True},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["op_id"] == "data_repair"
        assert body["applied_rows"] == 4
        assert body["already_clean"] is False
        assert body["before"]["planned_updates"] == 4
        assert body["after"]["planned_updates"] == 0
        # 自动备份真实落盘
        backup = Path(body["backup_file"])
        assert backup.exists() and backup.parent.name == "backups"
        # 域审计（与 UPDATE 同事务）
        assert _audit_actions(app_db) == ["DATA_RECONCILE_REPAIR"]
        # 包络审计（框架写）：action + 关键计数，且不含业务明细
        audits = client.captured_audits  # type: ignore[attr-defined]
        assert audits[-1]["action"] == "MAINTENANCE_OP_APPLY"
        assert audits[-1]["detail"]["applied_rows"] == 4
        assert audits[-1]["detail"]["from_ip"]
        assert "plans" not in audits[-1]["detail"]
        # 数据真的修好了
        fixed = app_db.fetchone(
            "SELECT local_path FROM favorite_downloads WHERE id=?", (sample["dangling"][0]["fd_id"],)
        )
        assert fixed["local_path"] == sample["dangling"][0]["target"]
        orphan_fd = app_db.fetchone("SELECT record_id FROM favorite_downloads WHERE id=?", (sample["orphan_fd"],))
        orphan_fav = app_db.fetchone("SELECT record_id FROM user_favorites WHERE id=?", (sample["orphan_fav"],))
        assert orphan_fd["record_id"] == sample["survivor"] == orphan_fav["record_id"]

    def test_apply_token_is_single_use(self, client: TestClient, app_db: Database, tmp_path: Path):
        _build_sample(app_db, tmp_path)
        _login(client)
        _csrf(client)
        token = client.post("/api/maintenance/ops/data_repair/dry-run").json()["plan_token"]
        assert (
            client.post(
                "/api/maintenance/ops/data_repair/apply", json={"plan_token": token, "confirm": True}
            ).status_code
            == 200
        )
        r = client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": token, "confirm": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "plan_token_invalid"

    def test_apply_rejects_stale_plan(self, client: TestClient, app_db: Database, tmp_path: Path):
        sample = _build_sample(app_db, tmp_path)
        _login(client)
        _csrf(client)
        token = client.post("/api/maintenance/ops/data_repair/dry-run").json()["plan_token"]
        app_db.execute(
            "UPDATE favorite_downloads SET local_path='someone-else.pdf' WHERE id=?",
            (sample["dangling"][0]["fd_id"],),
        )
        r = client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": token, "confirm": True})
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "plan_stale"
        assert _audit_actions(app_db) == [], "拒绝执行不得留下域审计"

    def test_non_admin_403(self, client: TestClient):
        _login(client, "user")
        _csrf(client)
        r = client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": "x", "confirm": True})
        assert r.status_code == 403

    def test_missing_csrf_403(self, client: TestClient):
        _login(client)
        assert (
            client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": "x", "confirm": True}).status_code
            == 403
        )

    def test_no_token_401(self, client: TestClient):
        assert (
            client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": "x", "confirm": True}).status_code
            == 401
        )


# ── /monitor/tasks 可见性（task_execution_history）───────────
def test_dry_run_and_apply_land_in_task_history(client: TestClient, app_db: Database, tmp_path: Path):
    from pilotstd.core import task_history

    _build_sample(app_db, tmp_path)
    _login(client)
    _csrf(client)
    token = client.post("/api/maintenance/ops/data_repair/dry-run").json()["plan_token"]
    client.post("/api/maintenance/ops/data_repair/apply", json={"plan_token": token, "confirm": True})
    dry_runs = task_history.get_task_runs("maintenance_op_dry_run")["items"]
    apply_runs = task_history.get_task_runs("maintenance_op_apply")["items"]
    assert dry_runs and dry_runs[0]["status"] == "success" and dry_runs[0]["trigger"] == "manual"
    assert apply_runs and apply_runs[0]["status"] == "success" and apply_runs[0]["trigger"] == "manual"

def test_q5_copy_db_http_apply20_rollback20_replace_rename(
    client: TestClient, app_db: Database, tmp_path: Path, monkeypatch
) -> None:
    """副本库 HTTP 端到端：apply20 → rollback20 → replace1 → rename1（0.274.13）。"""
    from pilotstd.monitor import root_consistency, root_relocation

    root = tmp_path / "standards"
    target_dir = root / "GB 国家标准"
    target_dir.mkdir(parents=True)
    for i in range(20):
        src = root / f"GBT {i + 1}-2020 测试.pdf"
        src.write_bytes(f"c{i}".encode())
        app_db.execute(
            "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
            " file_hash, status, scanned_at, raw_number, file_status)"
            " VALUES (?, 'GB/T', ?, 2020, -1, 'x', ?, '现行', '2026-12-11', ?, 'active')",
            (str(src), i + 1, f"h{i}", str(i + 1)),
        )
    old = target_dir / "GB 50517-2010 石油化工金属管道工程施工质量验收规范.pdf"
    old.write_bytes(b"old")
    (root / old.name).write_bytes(b"new")
    app_db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 50517, 2010, -1, 'x', 'h', '现行', '2026-12-11', '50517', 'active')",
        (str(old),),
    )
    app_db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'GB/T', 50517, 2010, -1, 'x', 'hnew', '现行', '2026-12-11', '50517', 'active')",
        (str(root / old.name),),
    )
    tdir = root / "T 未知行业(T)"
    tdir.mkdir()
    (tdir / "TCCSAS 042-2023.pdf").write_bytes(b"t")
    app_db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name,"
        " file_hash, status, scanned_at, raw_number, file_status)"
        " VALUES (?, 'T', 1, 2023, -1, 'x', 't', '现行', '2026-12-11', '1', 'active')",
        (str(tdir / "TCCSAS 042-2023.pdf"),),
    )
    monkeypatch.setattr(root_relocation, "_library_root", lambda: str(root))
    monkeypatch.setattr(root_consistency, "_root", lambda: root)
    _login(client)
    _csrf(client)

    dry = client.post("/api/maintenance/ops/root_relocation/dry-run", json={})
    assert dry.status_code == 200, dry.text
    plan = dry.json()
    assert plan["counts"]["relocatable"] == 20
    applied = client.post(
        "/api/maintenance/ops/root_relocation/apply",
        json={"plan_token": plan["plan_token"], "confirm": True},
    )
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied_rows"] == 20

    rb_dry = client.post(
        "/api/maintenance/root-relocation/rollback/dry-run",
        json={"plan_hash": plan["plan_hash"]},
    )
    assert rb_dry.status_code == 200, rb_dry.text
    rb = client.post(
        "/api/maintenance/root-relocation/rollback/apply",
        json={"plan_token": rb_dry.json()["plan_token"], "confirm": True},
    )
    assert rb.status_code == 200, rb.text
    assert rb.json()["applied"] == 20

    c_dry = client.post("/api/maintenance/ops/root_consistency/dry-run", json={})
    assert c_dry.status_code == 200, c_dry.text
    assert c_dry.json()["counts"] == {"replace": 1, "rename": 1, "planned_updates": 2}
    c_plan = c_dry.json()
    c_apply = client.post(
        "/api/maintenance/ops/root_consistency/apply",
        json={"plan_token": c_plan["plan_token"], "confirm": True},
    )
    assert c_apply.status_code == 200, c_apply.text
    assert c_apply.json()["applied_rows"] == 2
    assert (root / "T 团体标准" / "TCCSAS 042-2023.pdf").exists()
    assert (root / "GB 国家标准" / old.name).read_bytes() == b"new"
    assert app_db.fetchone(
        "SELECT COUNT(*) AS c FROM file_index WHERE file_path=?", (str(root / old.name),)
    )["c"] == 0
