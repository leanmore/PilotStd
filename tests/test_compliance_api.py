"""P4 真实 HTTP 路由 e2e：AuthMiddleware/CSRF/上传/审查/报告/人工复核/审计。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from docker.api.compliance import router as compliance_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.manager import get_manager_dep
from docker.session_store import get_session_store
from tests.unit.compliance import helpers as h


def _app(tmp_path, monkeypatch):
    db = h.fresh_db(tmp_path)
    h.seed_legal_basis(db)
    svc = h.make_service(db, tmp_path)
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(compliance_router)
    app.state.compliance_service = svc
    app.state.db = db
    mgr = MagicMock()
    mgr.cfg = h.llm_config()
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    audits: list[dict] = []
    monkeypatch.setattr(
        "docker.api.compliance.write_audit", lambda action, **kw: audits.append({"action": action, **kw})
    )
    client = TestClient(app)

    def login(role: str) -> None:
        token = jwt.encode(
            {
                "sub": "1",
                "role": role,
                "iat": datetime.now(timezone.utc),
                "exp": datetime.now(timezone.utc) + timedelta(hours=2),
            },
            SECRET,
            algorithm="HS256",
        )
        client.cookies.set(COOKIE_NAME, token)
        client.cookies.set("csrf_token", "csrf-test")
        client.headers["X-CSRF-Token"] = "csrf-test"
        get_session_store().add(token, 1, role, ttl_seconds=3600)

    return client, login, audits, db


def test_http_full_chain_upload_review_report_finding_review_audit(tmp_path, monkeypatch) -> None:
    client, login, audits, db = _app(tmp_path, monkeypatch)
    try:
        login("admin")
        # 真实上传 DOCX → 审查 → 报告。
        uploaded = client.post(
            "/api/compliance/policies",
            files={
                "file": (
                    "制度.docx",
                    h.make_docx([h.POLICY_TEXT, h.POLICY_TEXT_2]),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
            data={"title": "HTTP 测试制度"},
        )
        assert uploaded.status_code == 200, uploaded.text
        up = uploaded.json()
        assert up["parse_status"] == "parsed" and up["clause_count"] == 2
        assert "stored_path" not in uploaded.text
        created = client.post(
            "/api/compliance/reviews",
            json={"policy_document_id": up["policy_document_id"], "scope": {"industry": ["manufacturing"]}},
        )
        assert created.status_code == 200, created.text
        rep = created.json()
        assert rep["review"]["status"] == "completed"
        assert len(rep["items"]) == 2 and len(rep["findings"]) == 2
        assert all(f["review_status"] == "pending" for f in rep["findings"])
        assert rep["quality"]["recall"] == "unverified"
        rid = rep["review"]["id"]
        fetched = client.get(f"/api/compliance/reviews/{rid}")
        assert fetched.status_code == 200 and fetched.json()["review"]["id"] == rid
        # 人工复核 HTTP 路径 + 审计只记 ID/动作。
        fid = rep["findings"][0]["finding_id"]
        reviewed = client.patch(
            f"/api/compliance/findings/{fid}/review", json={"action": "confirmed", "note": "人工确认"}
        )
        assert reviewed.status_code == 200, reviewed.text
        assert reviewed.json()["findings"][0]["review_status"] == "confirmed"
        assert reviewed.json()["items"][0]["state"] == "finding"
        # 非 admin 403；未登录 401（真实鉴权链）。
        login("user")
        assert client.get(f"/api/compliance/reviews/{rid}").status_code == 403
        assert client.post("/api/compliance/admin/reconcile-basis").status_code == 403
        client.cookies.clear()
        assert client.get(f"/api/compliance/reviews/{rid}").status_code == 401
        actions = [a.get("action") for a in audits]
        assert "COMPLIANCE_POLICY_UPLOAD" in actions
        assert "COMPLIANCE_REVIEW_START" in actions
        assert "COMPLIANCE_FINDING_REVIEW" in actions
        # 审计不写制度原文/密钥。
        audit_text = str(audits)
        assert h.POLICY_TEXT not in audit_text and "fake-secret" not in audit_text
    finally:
        db.close()


def test_http_uploads_pdf_and_txt_and_invalid_upload_error(tmp_path, monkeypatch) -> None:
    client, login, audits, db = _app(tmp_path, monkeypatch)
    try:
        login("admin")
        pdf_body = h.make_pdf(
            ["Article 1 Company shall obtain permit before production.", "Article 2 Company shall inspect safety."]
        )
        # 为 PDF ASCII 策略另 seed 同词法条，验证 PDF 也能走完整审查（不是只上传）。
        h.seed_legal_basis(
            db,
            doc_key="ascii-doc",
            source_doc_id="ascii-doc",
            clause_text="Article 3 No entity may produce without a permit; Article 4 inspection is required.",
            tags=["manufacturing"],
        )
        r_pdf = client.post("/api/compliance/policies", files={"file": ("policy.pdf", pdf_body, "application/pdf")})
        assert r_pdf.status_code == 200 and r_pdf.json()["parse_status"] == "parsed"
        rep_pdf = client.post(
            "/api/compliance/reviews",
            json={"policy_document_id": r_pdf.json()["policy_document_id"], "scope": {"industry": ["manufacturing"]}},
        )
        assert rep_pdf.status_code == 200 and rep_pdf.json()["review"]["status"] == "completed"
        assert rep_pdf.json()["findings"]
        r_txt = client.post(
            "/api/compliance/policies", files={"file": ("policy.txt", h.make_txt([h.POLICY_TEXT]), "text/plain")}
        )
        assert r_txt.status_code == 200 and r_txt.json()["clause_count"] == 1
        # 不支持格式/伪造魔数：明确 4xx 短码，不落文档、不造条款。
        bad = client.post("/api/compliance/policies", files={"file": ("evil.exe", b"MZ", "application/octet-stream")})
        assert bad.status_code == 422 and bad.json()["detail"]["code"] == "unsupported_policy_type"
        bad_pdf = client.post("/api/compliance/policies", files={"file": ("fake.pdf", b"not-pdf", "application/pdf")})
        assert bad_pdf.status_code == 422 and bad_pdf.json()["detail"]["code"] == "policy_magic_mismatch"
        # 管理员触发事件/年度入口可达（不注册调度）。
        assert client.post("/api/compliance/admin/reconcile-basis").status_code == 200
        annual = client.post("/api/compliance/admin/annual-review", json={"run": False})
        assert annual.status_code == 200 and "due_count" in annual.json()
    finally:
        db.close()


def test_http_p5_read_adapters_list_due_status_and_admin_only(tmp_path, monkeypatch) -> None:
    client, login, audits, db = _app(tmp_path, monkeypatch)
    try:
        login("admin")
        up = client.post(
            "/api/compliance/policies",
            files={"file": ("p5.txt", h.make_txt([h.POLICY_TEXT]), "text/plain")},
        ).json()
        rep = client.post(
            "/api/compliance/reviews",
            json={"policy_document_id": up["policy_document_id"], "scope": {"industry": ["manufacturing"]}},
        ).json()
        rid = rep["review"]["id"]
        # 列表：安全摘要，不含原文/密钥/路径。
        listed = client.get("/api/compliance/reviews")
        assert listed.status_code == 200
        rows = listed.json()["reviews"]
        assert rows and rows[0]["id"] == rid and rows[0]["total_items"] == 1
        assert "policy_text" not in listed.text and "stored_path" not in listed.text
        assert "llm.api_key" not in listed.text and str(tmp_path) not in listed.text
        # 状态：只读就绪，无密钥/base_url/路径；无调度/义务标灰/金集 missing。
        status = client.get("/api/compliance/admin/status")
        assert status.status_code == 200
        body = status.json()
        assert body["schema_version"] >= 100 and body["llm_enabled"] is True
        assert body["llm_provider"] == "mock" and body["obligations_enabled"] is False
        assert body["scheduler_registered"] is False and body["gold_set_status"] == "missing"
        assert "api_key" not in status.text and "base_url" not in status.text and str(tmp_path) not in status.text
        # 年度：刚完成不到 365 天 → 空；改旧后返回并带最近 scope 建议。
        assert client.get("/api/compliance/admin/annual-due").json()["due"] == []
        db.execute("UPDATE compliance_review SET completed_at='2025-01-01T00:00:00+08:00' WHERE id=?", (rid,))
        due = client.get("/api/compliance/admin/annual-due").json()["due"]
        assert len(due) == 1 and due[0]["has_scope"] is True
        assert due[0]["suggested_scope"]["industry"] == ["manufacturing"]
        annual = client.post(
            "/api/compliance/reviews",
            json={
                "policy_document_id": up["policy_document_id"],
                "scope": due[0]["suggested_scope"],
                "trigger_type": "annual",
            },
        )
        assert annual.status_code == 200 and annual.json()["review"]["trigger_type"] == "annual"
        # 非 admin 全部 403（真实鉴权）。
        login("user")
        for path in ("/api/compliance/reviews", "/api/compliance/admin/annual-due", "/api/compliance/admin/status"):
            assert client.get(path).status_code == 403
    finally:
        db.close()


def test_http_p5_annual_due_without_history_has_no_scope(tmp_path, monkeypatch) -> None:
    client, login, _audits, db = _app(tmp_path, monkeypatch)
    try:
        login("admin")
        up = client.post(
            "/api/compliance/policies",
            files={"file": ("never.txt", h.make_txt([h.POLICY_TEXT]), "text/plain")},
        ).json()
        due = client.get("/api/compliance/admin/annual-due").json()["due"]
        assert len(due) == 1 and due[0]["policy_document_id"] == up["policy_document_id"]
        assert due[0]["has_scope"] is False and due[0]["suggested_scope"] == {}
        assert due[0]["reason"] == "never_completed"
    finally:
        db.close()


def test_all_compliance_routes_declare_response_model() -> None:
    """P4/P5 合规路由（含只读 GET）必须声明 response_model，合同覆盖门禁不回退。"""
    from docker.api.compliance import router

    routes = [r for r in router.routes if hasattr(r, "response_model")]
    assert len(routes) == 10
    assert all(r.response_model is not None for r in routes)
