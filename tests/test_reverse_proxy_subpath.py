# tests/test_reverse_proxy_subpath.py
"""#10：反代子路径部署（`X-Forwarded-Prefix` / `PILOTSTD_ROOT_PATH`）路径正确性。

背景（2026-12-07 未结事项 #10）：
- 浏览器侧：应用可能挂在 `https://host/pilotstd/`，反代剥掉 `/pilotstd` 后转发 `/api/auto`；
- 应用侧此前没有读取反代前缀 ⇒ `url_for`/OpenAPI/重定向都生成根路径形态；
- 文件系统侧：`auto_run` 的源目录是**容器绝对路径**（`storage.inbox_dir`，默认 `/inbox`），
  **不能**把 URL 前缀拼进去，否则会去扫 `/pilotstd/inbox` 这类不存在的目录。

本文件锁定三件事：
1. 前缀只接受安全形态（拒绝协议/查询串/上跳/空段，多级代理取第一个）；
2. 中间件只写 `scope["root_path"]`（影响 URL 生成），不改 `scope["path"]`（路由仍 `/api/*`）；
3. `/api/auto` 收到的源目录仍是 `/inbox`（与反代前缀无关）。
"""

from __future__ import annotations

from unittest.mock import ANY, MagicMock

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from docker.api.auto import _resolve_source_root
from docker.api.auto import router as auto_router
from docker.manager import get_manager_dep
from docker.middleware import ForwardedPrefixMiddleware, normalize_prefix, root_path_from_env
from tests._auth_helpers import admin_cookies

# ── 前缀归一化（不可信输入）───────────────────────────────────────────


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("/pilotstd", "/pilotstd"),
        ("/pilotstd/", "/pilotstd"),
        ("/a/b/", "/a/b"),
        ("  /pilotstd  ", "/pilotstd"),
        ("/pilotstd, /other", "/pilotstd"),  # 多级代理：取第一个
        ("/标准", ""),  # 非 ASCII 段不在白名单（URL 前缀应为可安全拼接的 ASCII）
        ("", ""),
        ("/", ""),
        ("pilotstd", ""),  # 缺前导斜杠
        ("http://evil.example/pilotstd", ""),  # 协议
        ("/pilotstd?x=1", ""),  # 查询串
        ("/pilotstd#frag", ""),  # 片段
        ("/a//b", ""),  # 空段
        ("/a/../b", ""),  # 上跳
        ("//evil.example", ""),
    ],
)
def test_normalize_prefix(raw: str, expected: str) -> None:
    assert normalize_prefix(raw) == expected


def test_root_path_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """部署级根路径由环境变量声明；非法值与未设置都等价于根路径部署。"""
    monkeypatch.setenv("PILOTSTD_ROOT_PATH", "/pilotstd/")
    assert root_path_from_env() == "/pilotstd"
    monkeypatch.setenv("PILOTSTD_ROOT_PATH", "not-a-path")
    assert root_path_from_env() == ""
    monkeypatch.delenv("PILOTSTD_ROOT_PATH", raising=False)
    assert root_path_from_env() == ""


# ── 中间件：只影响 URL 生成，不改路由路径 ─────────────────────────────


def _probe_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(ForwardedPrefixMiddleware)

    @app.get("/api/probe", name="probe")
    def probe(request: Request):
        return {
            "root_path": request.scope.get("root_path", ""),
            "path": request.scope.get("path", ""),
            "url_for": str(request.url_for("probe")),
        }

    return app


def test_prefix_middleware_sets_root_path_only() -> None:
    client = TestClient(_probe_app())
    body = client.get("/api/probe", headers={"X-Forwarded-Prefix": "/pilotstd"}).json()
    assert body["root_path"] == "/pilotstd"
    # 路由仍按剥前缀后的路径匹配；中间件不得重写 path
    assert body["path"] == "/api/probe"
    assert body["url_for"] == "http://testserver/pilotstd/api/probe"


def test_prefix_middleware_ignores_invalid_header() -> None:
    client = TestClient(_probe_app())
    body = client.get("/api/probe", headers={"X-Forwarded-Prefix": "http://evil.example/x"}).json()
    assert body["root_path"] == ""
    assert body["url_for"] == "http://testserver/api/probe"


def test_openapi_servers_include_prefix() -> None:
    """反代前缀必须体现在 OpenAPI `servers`（Swagger/客户端基址），否则文档里的地址是 404。"""
    client = TestClient(_probe_app())
    spec = client.get("/openapi.json", headers={"X-Forwarded-Prefix": "/pilotstd"}).json()
    assert spec["servers"] == [{"url": "/pilotstd"}]


# ── `/api/auto`：源目录是容器路径，不吃 URL 前缀 ─────────────────────


def _auto_client(mgr: MagicMock) -> TestClient:
    app = FastAPI()
    app.add_middleware(ForwardedPrefixMiddleware)
    app.include_router(auto_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    return TestClient(app, cookies=admin_cookies())


def test_auto_uses_container_inbox_under_subpath() -> None:
    """子路径部署下 `auto_run` 仍收到 `/inbox`；反代前缀绝不能拼进文件系统路径。"""
    mgr = MagicMock()
    mgr.cfg.get.return_value = "/inbox"
    mgr.auto_run.return_value = {"scan": 0}
    client = _auto_client(mgr)

    r = client.post("/api/auto", headers={"X-Forwarded-Prefix": "/pilotstd"})

    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "results": {"scan": 0}, "message": "一键处理完成"}
    mgr.auto_run.assert_called_once_with("/inbox", context=ANY)


def test_auto_configured_inbox_is_passed_verbatim() -> None:
    """配置了非默认 inbox 时原样传递（不做前缀拼接、不做路径归一化）。"""
    mgr = MagicMock()
    mgr.cfg.get.return_value = "/data/inbox"
    mgr.auto_run.return_value = {}
    client = _auto_client(mgr)

    r = client.post("/api/auto", headers={"X-Forwarded-Prefix": "/pilotstd"})

    assert r.status_code == 200
    mgr.auto_run.assert_called_once_with("/data/inbox", context=ANY)


def test_resolve_source_root_never_reads_request_prefix() -> None:
    """`_resolve_source_root` 只读配置，不接触 request/前缀（防两套坐标系混用）。"""
    mgr = MagicMock()
    mgr.cfg.get.return_value = "/inbox"
    assert _resolve_source_root(mgr) == "/inbox"
    mgr.cfg.get.assert_called_once_with("storage.inbox_dir", "/inbox")


def test_resolve_source_root_falls_back_to_default() -> None:
    mgr = MagicMock()
    mgr.cfg.get.return_value = ""  # 配置为空/None 时回落默认
    assert _resolve_source_root(mgr) == "/inbox"


# ── 真实 app：默认根路径部署行为不变 ────────────────────────────────


def test_real_app_root_path_wired_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """真实 app 的 root_path 与环境变量声明一致（未设置时为空 = 改造前行为不变）。"""
    monkeypatch.delenv("PILOTSTD_ROOT_PATH", raising=False)
    from docker.app import app

    assert app.root_path == root_path_from_env()
    assert app.root_path in ("", None)
