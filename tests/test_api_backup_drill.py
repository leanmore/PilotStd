# tests/test_api_backup_drill.py
"""`docker/api/maintenance.py` 的接口与授权测试（G-051：写端点必须 admin）。

覆盖：GET 报告（有/无报告）、POST 手动触发（成功/异常）、admin/普通用户/无 token/缺 CSRF、
审计留痕（成功与失败两个出口）。
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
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
from pilotstd.manager.backup_drill import default_report_path  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_backup_drill_api(_isolate_env_standard_test_creds):
    """本模块启用标准测试凭证 env 隔离。"""
    pass


def _make_token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _report(**overrides) -> dict:
    """一条结构完整的演练报告（字段与响应模型一一对应）。"""
    base = {
        "schema_version": 1,
        "ok": True,
        "reason": "ok",
        "reason_detail": "",
        "trigger": "manual",
        "started_at": "2026-11-29T05:00:00",
        "finished_at": "2026-11-29T05:00:02",
        "elapsed_ms": 2000,
        "backup_file": "/app/data/backups/pilotstd_20260101_050000.bak",
        "backup_size_bytes": 1024,
        "backup_created_at": "2026-11-29T03:00:00",
        "integrity_check": "ok",
        "table_count": 43,
        "key_row_counts": {"file_index": 3},
        "samples": [{"table": "file_index", "sampled": 3, "invalid": 0}],
        "checks": [{"name": "integrity_check", "ok": True, "detail": ""}],
    }
    base.update(overrides)
    return base


@pytest.fixture()
def client(tmp_path: Path):
    """最小应用：只挂 maintenance 路由 + 认证中间件；manager 依赖用替身。"""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    mgr = MagicMock()
    mgr.db.path = str(tmp_path / "pilotstd.db")
    mgr.notification_mgr = MagicMock()
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    return TestClient(app)


def _login(client: TestClient, role: str) -> None:
    """设置合法 session token Cookie。"""
    token = _make_token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    """设置写方法所需 CSRF Cookie + Header。"""
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


class TestResolveNotificationMgr:
    """手动端点取通知管理器的唯一入口：公开属性优先、`_core` 兜底、都无则 None。

    生产门面 `StandardManager` 经 `_CORE_PROXY_WHITELIST` 代理 `notification_mgr`；
    这条测试把"代理形态"与"仅 `_core` 形态"都钉住，防止将来门面重构后
    `getattr(mgr, "notification_mgr", None)` 静默拿到 None（手动演练不落通知行）。
    """

    def test_prefers_public_attribute(self):
        public = MagicMock()
        mgr = SimpleNamespace(notification_mgr=public, _core=SimpleNamespace(notification_mgr=MagicMock()))
        assert maintenance_api.resolve_notification_mgr(mgr) is public

    def test_falls_back_to_core_attribute(self):
        core_nmgr = MagicMock()
        mgr = SimpleNamespace(notification_mgr=None, _core=SimpleNamespace(notification_mgr=core_nmgr))
        assert maintenance_api.resolve_notification_mgr(mgr) is core_nmgr

    def test_standard_manager_proxy_shape_resolves(self):
        """生产形态：属性只存在于 `_core`，门面经 `__getattr__` 代理返回。"""
        from pilotstd.manager.facade import StandardManager

        facade = StandardManager.__new__(StandardManager)
        core_nmgr = MagicMock()
        facade._core = SimpleNamespace(notification_mgr=core_nmgr)
        assert facade.notification_mgr is core_nmgr
        assert maintenance_api.resolve_notification_mgr(facade) is core_nmgr

    def test_none_when_absent(self):
        assert maintenance_api.resolve_notification_mgr(None) is None
        assert maintenance_api.resolve_notification_mgr(SimpleNamespace()) is None
        assert maintenance_api.resolve_notification_mgr(SimpleNamespace(_core=SimpleNamespace())) is None


class TestGetReport:
    """GET /api/maintenance/backup-drill/report：只读、admin only。"""

    def test_found_report(self, client, tmp_path):
        report_path = Path(default_report_path(str(tmp_path / "pilotstd.db")))
        report_path.write_text(json.dumps(_report()), encoding="utf-8")
        _login(client, "admin")
        r = client.get("/api/maintenance/backup-drill/report")
        assert r.status_code == 200
        body = r.json()
        assert body["found"] is True
        assert body["report"]["ok"] is True
        assert body["report"]["integrity_check"] == "ok"
        assert body["report_path"] == str(report_path)

    def test_no_report_yet(self, client):
        _login(client, "admin")
        r = client.get("/api/maintenance/backup-drill/report")
        assert r.status_code == 200
        assert r.json()["found"] is False
        assert r.json()["report"] is None

    def test_non_admin_403(self, client):
        """判别力：移除 `@require_role("admin")` 后普通用户会拿到 200。"""
        _login(client, "user")
        assert client.get("/api/maintenance/backup-drill/report").status_code == 403

    def test_no_token_401(self, client):
        assert client.get("/api/maintenance/backup-drill/report").status_code == 401


class TestRunDrill:
    """POST /api/maintenance/backup-drill/run：写端点 → admin + CSRF + 审计。"""

    def test_admin_runs_and_audits(self, client, monkeypatch):
        mgr = client.app.dependency_overrides[get_manager_dep]()
        audits: list[dict] = []
        monkeypatch.setattr(maintenance_api, "write_audit", lambda **kw: audits.append(kw))
        captured: dict = {}

        def fake_run(db_path, **kwargs):
            captured.update({"db_path": db_path, **kwargs})
            return _report(trigger=kwargs.get("trigger", ""))

        monkeypatch.setattr(maintenance_api, "run_backup_drill", fake_run)
        _login(client, "admin")
        _csrf(client)
        r = client.post("/api/maintenance/backup-drill/run")
        assert r.status_code == 200
        assert r.json()["ok"] is True
        assert captured["db_path"] == mgr.db.path
        assert captured["trigger"] == "manual"
        assert captured["notification_mgr"] is mgr.notification_mgr
        assert audits and audits[0]["action"] == "BACKUP_DRILL_RUN"
        assert audits[0]["detail"]["ok"] is True

    def test_manual_drill_notifies_via_core_fallback(self, client, monkeypatch):
        """门面只暴露 `_core.notification_mgr` 时，手动演练仍必须走通知链（0.247.0）。

        失败场景（`ok=false, reason=sample_invalid`）是生产验收对象：必须产出
        `send_event("auto_backup", {mode: "drill", success: False})`，构建器随后给 `error`。
        """
        mgr = client.app.dependency_overrides[get_manager_dep]()
        recorder = MagicMock()
        mgr.notification_mgr = None
        mgr._core = SimpleNamespace(notification_mgr=recorder)
        monkeypatch.setattr(maintenance_api, "write_audit", lambda **kw: None)
        captured: dict = {}

        def fake_run(db_path, notification_mgr=None, **kwargs):
            captured["notification_mgr"] = notification_mgr
            # 与 `run_backup_drill._send_notification` 同形：拿到真管理器才会发事件
            notification_mgr.send_event(
                "auto_backup",
                {"mode": "drill", "success": False, "backup_path": "", "size_mb": 0.0, "error": "sample_invalid"},
            )
            return _report(ok=False, reason="sample_invalid")

        monkeypatch.setattr(maintenance_api, "run_backup_drill", fake_run)
        _login(client, "admin")
        _csrf(client)
        r = client.post("/api/maintenance/backup-drill/run")
        assert r.status_code == 200
        assert r.json()["ok"] is False
        assert captured["notification_mgr"] is recorder
        recorder.send_event.assert_called_once()
        event_type, payload = recorder.send_event.call_args[0]
        assert event_type == "auto_backup"
        assert payload["mode"] == "drill"
        assert payload["success"] is False
        assert payload["error"] == "sample_invalid"

    def test_failure_returns_500_and_audits_failure(self, client, monkeypatch):
        audits: list[dict] = []
        monkeypatch.setattr(maintenance_api, "write_audit", lambda **kw: audits.append(kw))

        def boom(db_path, **kwargs):
            raise RuntimeError("disk read error")

        monkeypatch.setattr(maintenance_api, "run_backup_drill", boom)
        _login(client, "admin")
        _csrf(client)
        r = client.post("/api/maintenance/backup-drill/run")
        assert r.status_code == 500
        assert audits and audits[0]["action"] == "BACKUP_DRILL_RUN_FAILED"

    def test_non_admin_403(self, client, monkeypatch):
        monkeypatch.setattr(maintenance_api, "run_backup_drill", lambda db_path, **kw: _report())
        _login(client, "user")
        _csrf(client)
        assert client.post("/api/maintenance/backup-drill/run").status_code == 403

    def test_missing_csrf_403(self, client, monkeypatch):
        monkeypatch.setattr(maintenance_api, "run_backup_drill", lambda db_path, **kw: _report())
        _login(client, "admin")
        assert client.post("/api/maintenance/backup-drill/run").status_code == 403

    def test_no_token_401(self, client):
        assert client.post("/api/maintenance/backup-drill/run").status_code == 401
