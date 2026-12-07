# 模块：容器/脚本
# 接口中间件定义—从脚本提取，降低主文件复杂度

import os
import re

from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

# 请求体大小上限10，防内存耗尽
MAX_REQUEST_BODY = 10 * 1024 * 1024

# 反代前缀白名单：#10 子路径部署时，前缀只允许是「/段(/段)*」形态的 URL 路径。
# 明确拒绝协议/查询串/片段/空段/上跳（`..`）——前缀来自请求头，属不可信输入，
# 绝不能原样写进 `scope["root_path"]`（否则可被用来伪造对外链接或路径）。
_PREFIX_SAFE_RE = re.compile(r"^/(?:[A-Za-z0-9._~-]+/)*[A-Za-z0-9._~-]+$")

# 容器内文件系统根目录（`storage.inbox_dir` 默认值）：#10 的反代前缀**永远**不能拼到
# 这类绝对路径前面。保留常量供读取侧断言，避免将来又有人把 `request.scope["root_path"]`
# 当文件路径用。
CONTAINER_INBOX_DIR = "/inbox"


def normalize_prefix(raw: str) -> str:
    """把反代前缀归一成安全形式；非法/空返回空串。

    接受 `X-Forwarded-Prefix` 的常见形态：`/pilotstd`、`/pilotstd/`、`/a/b/`，
    多级代理时取第一个（逗号分隔）。拒绝：不带前导 `/`、含协议/查询串/片段、
    空段（`//`）、上跳段（`..`）、非白名单字符。
    """
    first = (raw or "").split(",")[0].strip()
    if not first or not first.startswith("/"):
        return ""
    if first == "/":
        return ""
    # 去掉尾部斜杠；再次规范化后必须仍以 / 开头（避免 "///" 之类）
    first = first.rstrip("/")
    if not first or ".." in first or "//" in first or "?" in first or "#" in first:
        return ""
    if "://" in first or not _PREFIX_SAFE_RE.match(first):
        return ""
    return first


def root_path_from_env() -> str:
    """读取部署级根路径（`PILOTSTD_ROOT_PATH`），非法值按空串处理。

    用途：反代无法注入 `X-Forwarded-Prefix` 时，由容器环境变量声明子路径；
    正常根路径部署不设置该变量，行为与改造前完全一致。
    """
    return normalize_prefix(os.environ.get("PILOTSTD_ROOT_PATH", ""))


class ForwardedPrefixMiddleware(BaseHTTPMiddleware):
    """把反代子路径写入 `scope["root_path"]`，只影响 URL 生成，不重写请求路径。

    背景（#10）：应用挂在 `/pilotstd/` 子路径时，反代会剥掉前缀再转发（`/api/auto`），
    同时注入 `X-Forwarded-Prefix: /pilotstd`。若不读取该头，FastAPI 生成的
    OpenAPI `servers` / `url_for` / 重定向都是根路径形态，浏览器会跳到 `/api/...`（404）。

    **不做的事**：不改 `scope["path"]`（路由表仍是 `/api/*`）、不碰文件系统路径
    （`storage.inbox_dir` 仍是 `/inbox`）。"浏览器前缀" 与 "容器目录" 是两套坐标系，
    混用会扫到不存在的 `/pilotstd/inbox`（见 `docker/api/auto.py` 的注释与测试）。
    """

    async def dispatch(self, request, call_next):
        """按请求头/环境变量设置 URL 根路径后放行（不重写路由路径与文件系统路径）。"""
        prefix = normalize_prefix(request.headers.get("X-Forwarded-Prefix", "")) or root_path_from_env()
        if prefix:
            request.scope["root_path"] = prefix
        return await call_next(request)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """为所有响应添加安全头，包括 CSP。

    ── 为什么现在可以去掉 `'unsafe-eval'`（NEW-42）──
    原注释说「PrimeVue + Vue 运行时需要 eval」——那是 **Vue 2 / 运行时编译器** 的说法。
    本项目是 Vue 3 + Vite，模板在**构建期预编译**成 render 函数，生产包里不需要
    `new Function` / `eval`。

    实测（2026-11-23，`pnpm run build` 后的 `web/dist/assets/*.js` 共 38 个文件）：
        grep -c "new Function(" → **0**
    故移除 `'unsafe-eval'` 不会破坏运行时，同时消除「同源 SVG 上传 + unsafe-eval」
    组合下的存储型 XSS 放大面（见 NEW-06）。

    `'unsafe-inline'` 保留在 style-src：Vue 的 scoped style 与 PrimeVue 的
    动态样式仍会注入内联 `<style>`；收紧它需要 nonce 方案，属独立改造。
    """

    async def dispatch(self, request, call_next):
        """拦截每个响应，注入安全头（CSP、HSTS、X-Frame-Options 等）。"""
        response = await call_next(request)
        headers = response.headers
        headers.setdefault("X-Content-Type-Options", "nosniff")
        headers.setdefault("X-Frame-Options", "DENY")
        headers.setdefault("X-XSS-Protection", "1; mode=block")
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        headers.setdefault("Referrer-Policy", "no-referrer")
        headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: https:; "
            "connect-src 'self'",
        )
        return response


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """限制请求体大小，超限返回 413。"""

    async def dispatch(self, request, call_next):
        """检查请求体 Content-Length，超限（>10MB）直接返回 413，否则放行。"""
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > MAX_REQUEST_BODY:
            return JSONResponse({"error": "请求体过大"}, status_code=413)
        return await call_next(request)
