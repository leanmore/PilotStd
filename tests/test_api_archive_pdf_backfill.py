"""`docker/api/archive_pdf_backfill.py` 契约测试：admin/CSRF/审计、dry-run 只读、单飞/start/stop、脱敏与状态读取。"""

from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import docker.api.archive_pdf_backfill as backfill_api  # noqa: E402
from docker.api.archive_pdf_backfill import router as backfill_router  # noqa: E402
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware  # noqa: E402
from docker.manager import get_manager_dep  # noqa: E402
from docker.session_store import get_session_store  # noqa: E402
from pilotstd.archive_pdf import (
    b_channel,  # noqa: E402
    b_web_backfill,  # noqa: E402
)
from pilotstd.archive_pdf.b_backfill import DEFAULT_BATCH_SIZE, DEFAULT_MIN_INTERVAL_SECONDS  # noqa: E402
from pilotstd.archive_pdf.b_extract import DECISION_HAS_TEXT, PageOutcome  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402

TEXT_FIXTURE = Path("tests/fixtures/compliance/policies/sample_policy.pdf")
BASE = "/api/maintenance/archive-pdf-backfill"
COVERAGE = {
    "total_active_pdfs": 3, "indexed_active_pdfs": 2, "unindexed_active_pdfs": 1,
    "indexed_pages": 8, "indexed_chars": 100, "jobs": {"completed": 2},
}
STATUS = {
    "running": False,
    "run": {
        "status": "completed", "running": False, "run_id": "run-1", "started_at": "2027-01-01T00:00:00+08:00",
        "finished_at": "2027-01-01T00:01:00+08:00", "updated_at": "2027-01-01T00:01:00+08:00",
        "stop_requested": False, "error_code": "",
    },
    "coverage": COVERAGE,
    "state": {
        "found": True, "run_id": "run-1", "started_at": "2027-01-01T00:00:00+08:00",
        "updated_at": "2027-01-01T00:01:00+08:00",
        "overall": {"known_candidates": 2, "attempted": 2, "indexed_candidates": 1},
    },
    "report": {
        "found": True, "generated_at": "2027-01-01T00:01:00+08:00", "dry_run": False, "run_id": "run-1",
        "selection": {"candidates": 2, "selected": 2},
        "run": {"processed": 2, "completed": 1, "partial": 1, "interrupted": False},
        "overall": {"known_candidates": 2, "attempted": 2, "failed_pages_count": 1},
        "db_counts": {"archive_pdf_job": 2},
    },
}
DRY_RUN = {
    "dry_run": True, "generated_at": "2027-01-01T00:00:00+08:00",
    "selection": {"file_index_rows": 3, "active_pdf_rows": 3, "candidates": 2, "selected": 2, "resumed": 0,
                  "excluded": {"already_indexed": 1}},
    "coverage": COVERAGE,
}


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_backfill_api(_isolate_env_standard_test_creds):
    """启用标准测试凭证 env 隔离（与其他 AuthMiddleware API 测试同口径）。"""
    pass


@pytest.fixture(autouse=True)
def _clear_standard_root_for_backfill(monkeypatch):
    """清掉 CI 全局 STANDARD_ROOT，让 Web 回填测试使用注入的临时库根，而不是 CI 的库根。"""
    monkeypatch.delenv("STANDARD_ROOT", raising=False)


class _Cfg:
    """服务端配置桩：库根走 storage.root_dir，其余走默认。"""

    def __init__(self, library: Path) -> None:
        self.library = str(library)

    def get(self, key: str, default: Any = None) -> Any:
        return self.library if key == "storage.root_dir" else default


def _token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET, algorithm="HS256",
    )


def _login(client: TestClient, role: str = "admin") -> None:
    token = _token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


def _make_client(mgr: Any, monkeypatch, *, coverage: Any = COVERAGE) -> tuple[TestClient, list[dict[str, Any]]]:
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(backfill_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    audits: list[dict[str, Any]] = []
    monkeypatch.setattr(backfill_api, "write_audit", lambda **kw: audits.append(kw))
    monkeypatch.setattr(backfill_api, "_coverage_for", lambda _mgr: coverage)
    return TestClient(app), audits


@pytest.fixture
def stub_client(tmp_path: Path, monkeypatch):
    library = tmp_path / "library"
    library.mkdir()
    mgr = SimpleNamespace(db=SimpleNamespace(path=str(tmp_path / "app.db")), cfg=_Cfg(library))
    client, audits = _make_client(mgr, monkeypatch)
    return SimpleNamespace(client=client, audits=audits, mgr=mgr, tmp_path=tmp_path, library=library)


# ── 权限 / CSRF ────────────────────────────────────────────────────────────
_ENDPOINTS = [
    ("GET", f"{BASE}/status", None),
    ("POST", f"{BASE}/dry-run", None),
    ("POST", f"{BASE}/start", {"confirm": True}),
    ("POST", f"{BASE}/stop", None),
]


def test_no_token_401(stub_client) -> None:
    """四端点无会话 token → AuthMiddleware 401。"""
    for method, path, body in _ENDPOINTS:
        r = stub_client.client.request(method, path, **({"json": body} if body is not None else {}))
        assert r.status_code == 401, f"{method} {path} 应 401，实际 {r.status_code}"


def test_non_admin_403(stub_client) -> None:
    """四端点普通用户（有效 session + CSRF）→ require_role 403。"""
    _login(stub_client.client, "user")
    _csrf(stub_client.client)
    for method, path, body in _ENDPOINTS:
        r = stub_client.client.request(method, path, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, f"{method} {path} 应 403，实际 {r.status_code}"


def test_admin_status_without_csrf_is_ok(stub_client, monkeypatch) -> None:
    """GET status 只校验会话/admin，不需要 CSRF；只读不写审计。"""
    monkeypatch.setattr(b_web_backfill, "status", lambda db_path, coverage=None: STATUS)
    _login(stub_client.client)
    r = stub_client.client.get(f"{BASE}/status")
    assert r.status_code == 200 and r.json()["report"]["found"] is True
    assert stub_client.audits == []


def test_admin_post_requires_csrf(stub_client, monkeypatch) -> None:
    """admin 缺 CSRF 的 POST → 403，且业务函数不被执行（全局中间件阻断）。"""
    called: list[str] = []
    monkeypatch.setattr(b_web_backfill, "dry_run", lambda *_a, **_k: called.append("dry"))
    monkeypatch.setattr(b_web_backfill, "start", lambda *_a, **_k: {"started": True, "reason": ""})
    monkeypatch.setattr(b_web_backfill, "stop", lambda: {"stop_requested": True, "running": True})
    _login(stub_client.client)
    for path, body in ((f"{BASE}/dry-run", None), (f"{BASE}/start", {"confirm": True}), (f"{BASE}/stop", None)):
        r = stub_client.client.post(path, **({"json": body} if body is not None else {}))
        assert r.status_code == 403, path
    assert called == [] and stub_client.audits == []


# ── 只读端点在服务端来源上的契约 ───────────────────────────────────────────
def test_status_uses_server_db_path_and_ignores_client_path_params(stub_client, monkeypatch) -> None:
    """客户端 query 里塞 db_path/library_root 不会改变服务端来源。"""
    captured: dict[str, Any] = {}

    def fake_status(db_path: str, coverage: Any = None) -> dict[str, Any]:
        captured.update({"db_path": db_path, "coverage": coverage})
        return STATUS

    monkeypatch.setattr(b_web_backfill, "status", fake_status)
    _login(stub_client.client)
    r = stub_client.client.get(f"{BASE}/status?db_path=/etc/passwd&library_root=/tmp/evil")
    assert r.status_code == 200
    assert captured["db_path"] == stub_client.mgr.db.path
    assert captured["coverage"] == COVERAGE
    assert stub_client.audits == []


def test_dry_run_contract_uses_server_sources_and_no_audit(stub_client, monkeypatch) -> None:
    """dry-run 只调核心只读实现；返回脱敏摘要；不写审计。"""
    captured: dict[str, Any] = {}

    def fake_dry_run(db_path: str, cfg: Any) -> dict[str, Any]:
        captured.update({"db_path": db_path, "cfg": cfg})
        return DRY_RUN

    monkeypatch.setattr(b_web_backfill, "dry_run", fake_dry_run)
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/dry-run")
    assert r.status_code == 200 and r.json()["dry_run"] is True
    assert r.json()["selection"]["candidates"] == 2
    assert captured["db_path"] == stub_client.mgr.db.path and captured["cfg"] is stub_client.mgr.cfg
    assert stub_client.audits == []


# ── start / stop 与审计 ────────────────────────────────────────────────────
def test_start_requires_confirm(stub_client, monkeypatch) -> None:
    """start 未带 confirm=true → 422 confirmation_required，不启动、不写审计。"""
    called: list[str] = []
    monkeypatch.setattr(b_web_backfill, "start", lambda *_a, **_k: called.append("start"))
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/start", json={"confirm": False})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "confirmation_required"
    assert called == [] and stub_client.audits == []


def test_start_rejects_client_path_fields(stub_client, monkeypatch) -> None:
    """start 请求 model extra=forbid：客户端塞 db_path/library_root/script → 422，不启动。"""
    called: list[str] = []
    monkeypatch.setattr(b_web_backfill, "start", lambda *_a, **_k: called.append("start"))
    _login(stub_client.client)
    _csrf(stub_client.client)
    for extra in ({"db_path": "/etc/passwd"}, {"library_root": "/tmp"}, {"script": "evil.py"}):
        r = stub_client.client.post(f"{BASE}/start", json={"confirm": True, **extra})
        assert r.status_code == 422, extra
    assert called == [] and stub_client.audits == []


def test_start_accepted_writes_start_audit_and_response(stub_client, monkeypatch) -> None:
    """start 成功 → started=true，写 ARCHIVE_PDF_BACKFILL_START；审计不含路径。"""
    monkeypatch.setattr(b_web_backfill, "start", lambda db_path, cfg: {"started": True, "reason": ""})
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/start", json={"confirm": True})
    assert r.status_code == 200 and r.json() == {"started": True, "reason": ""}
    assert [a["action"] for a in stub_client.audits] == ["ARCHIVE_PDF_BACKFILL_START"]
    audit = stub_client.audits[0]
    assert audit["resource"] == f"POST {BASE}/start"
    assert audit["detail"]["started"] is True and audit["detail"]["resume"] is True
    assert str(stub_client.tmp_path) not in json.dumps(audit, ensure_ascii=False)


@pytest.mark.parametrize("code", ["already_running", "db_not_found", "library_root_missing", "config_invalid"])
def test_start_control_errors_map_to_409_and_rejection_audit(stub_client, monkeypatch, code: str) -> None:
    """单飞冲突/前置错误 → 409 安全码，并写 START_REJECTED 审计。"""
    def raise_code(*_a: Any, **_k: Any) -> None:
        raise b_web_backfill.BackfillControlError(code)

    monkeypatch.setattr(b_web_backfill, "start", raise_code)
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/start", json={"confirm": True})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == code
    assert [a["action"] for a in stub_client.audits] == ["ARCHIVE_PDF_BACKFILL_START_REJECTED"]
    assert stub_client.audits[0]["detail"]["reason"] == code


def test_start_unexpected_error_is_safe_and_audited(stub_client, monkeypatch) -> None:
    """未预期启动异常 → 500 start_failed；不泄露异常文本/路径；写拒绝审计。"""
    def broken(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("secret /etc/passwd")

    monkeypatch.setattr(b_web_backfill, "start", broken)
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/start", json={"confirm": True})
    assert r.status_code == 500 and r.json()["detail"]["code"] == "start_failed"
    assert "passwd" not in r.text
    assert [a["action"] for a in stub_client.audits] == ["ARCHIVE_PDF_BACKFILL_START_REJECTED"]
    assert stub_client.audits[0]["detail"]["reason"] == "start_failed"


def test_stop_writes_audit_and_returns_request_flag(stub_client, monkeypatch) -> None:
    """stop 请求 → 200；无论是否有运行都写 STOP 审计；不含路径。"""
    monkeypatch.setattr(b_web_backfill, "stop", lambda: {"stop_requested": True, "running": True})
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/stop")
    assert r.status_code == 200 and r.json() == {"stop_requested": True, "running": True}
    audit = stub_client.audits[0]
    assert audit["action"] == "ARCHIVE_PDF_BACKFILL_STOP" and audit["resource"] == f"POST {BASE}/stop"
    assert audit["detail"]["stop_requested"] is True and audit["detail"]["running"] is True

    monkeypatch.setattr(b_web_backfill, "stop", lambda: {"stop_requested": False, "running": False})
    r2 = stub_client.client.post(f"{BASE}/stop")
    assert r2.status_code == 200 and r2.json() == {"stop_requested": False, "running": False}
    assert stub_client.audits[-1]["action"] == "ARCHIVE_PDF_BACKFILL_STOP"
    assert stub_client.audits[-1]["detail"]["stop_requested"] is False


def test_stop_failure_maps_500_and_audits_failed(stub_client, monkeypatch) -> None:
    """stop 内部异常 → 500 stop_failed + STOP_FAILED 审计。"""
    def broken() -> dict[str, Any]:
        raise RuntimeError("stop broken")

    monkeypatch.setattr(b_web_backfill, "stop", broken)
    _login(stub_client.client)
    _csrf(stub_client.client)
    r = stub_client.client.post(f"{BASE}/stop")
    assert r.status_code == 500 and r.json()["detail"]["code"] == "stop_failed"
    assert stub_client.audits[-1]["action"] == "ARCHIVE_PDF_BACKFILL_STOP_FAILED"


# ── 错误映射 ───────────────────────────────────────────────────────────────
def test_dry_run_errors_map_to_safe_codes(stub_client, monkeypatch) -> None:
    """dry-run 业务错误 → 409/安全码；未预期异常 → 500 dry_run_failed；均不写审计。"""
    login, csrf = stub_client.client, stub_client.client
    _login(login)
    _csrf(csrf)

    def missing(*_a: Any, **_k: Any) -> None:
        raise b_web_backfill.BackfillControlError("db_not_found")

    monkeypatch.setattr(b_web_backfill, "dry_run", missing)
    r = stub_client.client.post(f"{BASE}/dry-run")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "db_not_found"

    def broken(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("secret /etc/passwd")

    monkeypatch.setattr(b_web_backfill, "dry_run", broken)
    r2 = stub_client.client.post(f"{BASE}/dry-run")
    assert r2.status_code == 500 and r2.json()["detail"]["code"] == "dry_run_failed"
    assert "passwd" not in r2.text and stub_client.audits == []


def test_status_internal_error_maps_to_status_failed(stub_client, monkeypatch) -> None:
    """status 内部异常 → 500 status_failed；不写审计、不泄露异常消息。"""
    def broken(*_a: Any, **_k: Any) -> None:
        raise RuntimeError("secret /etc/passwd")

    monkeypatch.setattr(b_web_backfill, "status", broken)
    _login(stub_client.client)
    r = stub_client.client.get(f"{BASE}/status")
    assert r.status_code == 500 and r.json()["detail"]["code"] == "status_failed"
    assert "passwd" not in r.text and stub_client.audits == []


# ── 真实临时 DB 的只读/后台执行集成 ────────────────────────────────────────
def _seed_real(tmp_path: Path):
    """建临时真实库 + 文本 PDF 历史行；返回 (client, db, library, audits, controller)。"""
    library = tmp_path / "library"
    library.mkdir()
    shutil.copy2(TEXT_FIXTURE, library / "text.pdf")
    db_path = tmp_path / "app.db"
    database = Database(str(db_path))
    database.execute(
        "INSERT INTO file_index (file_path, file_hash, status, scanned_at, file_status) VALUES (?,?,?,?,?)",
        (str(library / "text.pdf"), "legacy-hash", "现行", "2027-01-01T00:00:00+08:00", "active"),
    )
    return db_path, database, library


def _real_client(tmp_path: Path, monkeypatch, runner: Any = None):
    # CI 后端作业全局设 STANDARD_ROOT=/tmp/standards；Web 回填按 CLI 口径优先 env，
    # 必须清掉它，真实临时库测试才能用 _Cfg 的临时库根而不是 CI 的库根。
    monkeypatch.delenv("STANDARD_ROOT", raising=False)
    db_path, database, library = _seed_real(tmp_path)
    # 只替换原生抽取（pypdfium2）：本地/CI 未必装该原生依赖；guard、事务落库、state/report 全走真实实现。
    monkeypatch.setattr(
        b_channel,
        "extract_document",
        lambda *_a, **_k: [
            PageOutcome(
                1, "TEXT", DECISION_HAS_TEXT, indexed=True, index_text="Article 1 stub text",
                effective_chars=120, coverage_ratio=0.9,
            )
        ],
    )
    mgr = SimpleNamespace(db=database, cfg=_Cfg(library))
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(backfill_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    audits: list[dict[str, Any]] = []
    monkeypatch.setattr(backfill_api, "write_audit", lambda **kw: audits.append(kw))
    controller = b_web_backfill.BackfillController(runner=runner) if runner else b_web_backfill.BackfillController()
    monkeypatch.setattr(b_web_backfill, "_default_controller", controller)
    client = TestClient(app)
    _login(client)
    _csrf(client)
    return SimpleNamespace(client=client, db=database, library=library, audits=audits,
                           controller=controller, tmp_path=tmp_path)


def _wait_api_idle(client: TestClient, timeout: float = 20.0) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"{BASE}/status").json()
        if not data["running"]:
            return data
        time.sleep(0.02)
    raise AssertionError("后台回填未在超时内结束")


def test_real_dry_run_is_read_only_and_returns_counts(tmp_path: Path, monkeypatch) -> None:
    """真实临时库 dry-run：候选/覆盖来自真实 DB；不写摘要文件，不建作业/文本索引。"""
    ctx = _real_client(tmp_path, monkeypatch)
    try:
        r = ctx.client.post(f"{BASE}/dry-run")
        assert r.status_code == 200, r.text
        payload = r.json()
        assert payload["dry_run"] is True
        assert payload["selection"]["candidates"] == 1 and payload["selection"]["selected"] == 1
        assert payload["coverage"]["total_active_pdfs"] == 1
        for table in ("archive_pdf_job", "archive_pdf_text_index"):
            assert ctx.db.fetchone(f"SELECT COUNT(*) AS n FROM {table}")["n"] == 0
        paths = b_web_backfill.paths_for(str(tmp_path / "app.db"))
        assert not paths.state.exists() and not paths.report.exists() and not paths.status.exists()
        assert ctx.audits == []
    finally:
        ctx.controller.reset_for_tests()
        ctx.db.close_all()


def test_real_start_completes_and_status_summary_is_sanitized(tmp_path: Path, monkeypatch) -> None:
    """真实临时库 start（文本 PDF）：后台完成；status=completed；报告/状态落盘；响应不含路径/正文。"""
    ctx = _real_client(tmp_path, monkeypatch)
    try:
        r = ctx.client.post(f"{BASE}/start", json={"confirm": True})
        assert r.status_code == 200 and r.json()["started"] is True, r.text
        data = _wait_api_idle(ctx.client)
        assert data["run"]["status"] == "completed", data
        assert data["report"]["run"]["completed"] == 1 and data["report"]["run"]["failed"] == 0, data
        assert data["report"]["found"] is True
        assert data["state"]["found"] is True
        assert ctx.db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_job")["n"] >= 1
        assert ctx.db.fetchone("SELECT COUNT(*) AS n FROM archive_pdf_text_index")["n"] >= 1
        paths = b_web_backfill.paths_for(str(tmp_path / "app.db"))
        assert paths.state.is_file() and paths.report.is_file() and paths.status.is_file()
        text = json.dumps(data, ensure_ascii=False)
        assert str(ctx.tmp_path) not in text
        for forbidden in ("db_path", "library_root", "state_file", "file_path", "file_name", "items", "text\": "):
            assert forbidden not in text
        assert [a["action"] for a in ctx.audits] == ["ARCHIVE_PDF_BACKFILL_START"]
    finally:
        ctx.controller.reset_for_tests()
        ctx.db.close_all()


def test_api_start_stop_single_flight_with_real_controller(tmp_path: Path, monkeypatch) -> None:
    """真实 API+控制器+假 runner：第二次 start 409；stop 收口为 stopped；审计 start/stop。"""
    library = tmp_path / "library"
    library.mkdir()
    db_path = tmp_path / "app.db"
    db_path.write_bytes(b"")
    mgr = SimpleNamespace(db=SimpleNamespace(path=str(db_path)), cfg=_Cfg(library))
    entered = threading.Event()

    def runner(request: b_web_backfill.BackfillRunRequest) -> dict[str, Any]:
        entered.set()
        while not request.stop_event.is_set():
            time.sleep(0.01)
        return {
            "run_id": "run-api", "generated_at": "2027-01-01T00:00:00+08:00", "dry_run": False,
            "selection": {"candidates": 1, "selected": 1}, "run": {"processed": 0, "interrupted": True},
            "overall": None, "db_counts": {},
        }

    controller = b_web_backfill.BackfillController(runner=runner)
    monkeypatch.setattr(b_web_backfill, "_default_controller", controller)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(backfill_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    audits: list[dict[str, Any]] = []
    monkeypatch.setattr(backfill_api, "write_audit", lambda **kw: audits.append(kw))
    monkeypatch.setattr(backfill_api, "_coverage_for", lambda _mgr: None)
    client = TestClient(app)
    _login(client)
    _csrf(client)
    try:
        first = client.post(f"{BASE}/start", json={"confirm": True})
        assert first.status_code == 200 and entered.wait(3)
        second = client.post(f"{BASE}/start", json={"confirm": True})
        assert second.status_code == 409 and second.json()["detail"]["code"] == "already_running"
        stop_resp = client.post(f"{BASE}/stop")
        assert stop_resp.status_code == 200 and stop_resp.json() == {"stop_requested": True, "running": True}
        data = _wait_api_idle(client)
        assert data["run"]["status"] == "stopped" and data["running"] is False
        assert [a["action"] for a in audits] == [
            "ARCHIVE_PDF_BACKFILL_START", "ARCHIVE_PDF_BACKFILL_START_REJECTED", "ARCHIVE_PDF_BACKFILL_STOP",
        ]
    finally:
        controller.reset_for_tests()


def test_api_runtime_failure_is_monitorable(tmp_path: Path, monkeypatch) -> None:
    """后台异常：start 已接受；status 显示 failed + 安全 error_code，不泄露异常文本。"""
    library = tmp_path / "library"
    library.mkdir()
    db_path = tmp_path / "app.db"
    db_path.write_bytes(b"")
    mgr = SimpleNamespace(db=SimpleNamespace(path=str(db_path)), cfg=_Cfg(library))

    def runner(_request: b_web_backfill.BackfillRunRequest) -> dict[str, Any]:
        raise RuntimeError("secret /etc/passwd")

    controller = b_web_backfill.BackfillController(runner=runner)
    monkeypatch.setattr(b_web_backfill, "_default_controller", controller)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(backfill_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    monkeypatch.setattr(backfill_api, "_coverage_for", lambda _mgr: None)
    client = TestClient(app)
    _login(client)
    _csrf(client)
    try:
        assert client.post(f"{BASE}/start", json={"confirm": True}).status_code == 200
        data = _wait_api_idle(client)
        assert data["run"]["status"] == "failed" and data["run"]["error_code"] == "backfill_failed"
        assert "passwd" not in json.dumps(data, ensure_ascii=False)
    finally:
        controller.reset_for_tests()


def test_default_batch_and_interval_are_server_defaults(tmp_path: Path) -> None:
    """Web 不接受客户端 batch/limit 参数，核心默认与 CLI 默认一致（防前端误传参数影响限速）。"""
    assert DEFAULT_BATCH_SIZE == b_web_backfill.DEFAULT_BATCH_SIZE == 10
    assert DEFAULT_MIN_INTERVAL_SECONDS == b_web_backfill.DEFAULT_MIN_INTERVAL_SECONDS == 0.5
