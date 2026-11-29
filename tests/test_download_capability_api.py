# 模块：测试/下载能力 API 契约脚本
"""`GET /api/download/capabilities` 契约：批量标注、纯读、参数边界与错误码。

端点实现在 `docker/api/download.py`；数据来自能力表（v77 seed），表不可用时服务层兜底。
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api import download as download_api
from pilotstd.core.db import Database
from pilotstd.download import capability_service as svc


@pytest.fixture()
def client(tmp_path):
    """真实迁移库 + 覆盖 manager 依赖（端点只读 mgr.db，不需要完整 manager）。"""
    db = Database(str(tmp_path / "api.db"))
    svc.invalidate_cache()
    app = FastAPI()
    app.include_router(download_api.router)
    app.dependency_overrides[download_api.get_manager_dep] = lambda: SimpleNamespace(db=db)
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
        db.close_all()
        svc.invalidate_cache()


def test_capabilities_batch_contract(client: TestClient) -> None:
    """批量标注：GB 可下（openstd + 需 hcno），非国标无适配器；键原样回显。"""
    resp = client.get(
        "/api/download/capabilities",
        params={"numbers": "GB 2894-2025,GB/T 1.1-2020,AQ/T 9007-2019,ASME B16.5-2020"},
    )
    assert resp.status_code == 200
    caps = resp.json()["capabilities"]
    assert set(caps) == {"GB 2894-2025", "GB/T 1.1-2020", "AQ/T 9007-2019", "ASME B16.5-2020"}
    assert caps["GB 2894-2025"]["downloadable"] is True
    assert caps["GB 2894-2025"]["type"] == "full_text"
    assert caps["GB 2894-2025"]["adapter"] == "openstd_download"
    assert caps["GB 2894-2025"]["requires_hcno"] is True
    for number in ("AQ/T 9007-2019", "ASME B16.5-2020"):
        assert caps[number]["downloadable"] is False
        assert caps[number]["type"] == "unsupported"
        assert caps[number]["adapter"] == ""
        assert caps[number]["reason"] == "no_adapter_for_std_type"


def test_capabilities_source_sites_alignment(client: TestClient) -> None:
    """可选 source_sites 与 numbers 按下标对齐；单条 GB 仍按标准性质可下。"""
    resp = client.get(
        "/api/download/capabilities",
        params={"numbers": "GB 2894-2025,AQ/T 9007-2019", "source_sites": "std_gov,hbba"},
    )
    assert resp.status_code == 200
    caps = resp.json()["capabilities"]
    assert caps["GB 2894-2025"]["downloadable"] is True
    assert caps["AQ/T 9007-2019"]["downloadable"] is False


def test_capabilities_unknown_number_is_unsupported_not_error(client: TestClient) -> None:
    """未知/解析不出的标准号返回 unsupported，不 500（聚合页不能因一条标注失败而整页崩）。"""
    resp = client.get("/api/download/capabilities", params={"numbers": "NOT-A-STANDARD"})
    assert resp.status_code == 200
    cap = resp.json()["capabilities"]["NOT-A-STANDARD"]
    assert cap["downloadable"] is False
    assert cap["type"] == "unsupported"


def test_capabilities_missing_numbers_returns_422(client: TestClient) -> None:
    """缺 numbers → FastAPI 422（必填校验）。"""
    assert client.get("/api/download/capabilities").status_code == 422


def test_capabilities_blank_numbers_returns_422(client: TestClient) -> None:
    """只有逗号/空白 → 422（不是空 map 的 200）。"""
    assert client.get("/api/download/capabilities", params={"numbers": " , ,"}).status_code == 422


def test_capabilities_rejects_too_many_numbers(client: TestClient) -> None:
    """超过 200 条显式 400（不静默截断，便于前端发现误用）。"""
    numbers = ",".join(f"GB {index}-2020" for index in range(201))
    resp = client.get("/api/download/capabilities", params={"numbers": numbers})
    assert resp.status_code == 400


def test_capabilities_is_read_only_route(client: TestClient) -> None:
    """纯读语义：只注册 GET（没有写方法），且响应不含下载动作字段。"""
    methods = {
        route.path: route.methods
        for route in client.app.routes
        if getattr(route, "path", "") == "/api/download/capabilities"
    }
    assert methods["/api/download/capabilities"] == {"GET"}
    body = client.get("/api/download/capabilities", params={"numbers": "GB 1-2020"}).json()
    assert "saved_path" not in str(body)
