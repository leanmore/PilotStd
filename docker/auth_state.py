# 鉴权状态与常量（步：自 auth.py 拆出，G-010 余量恢复）
"""鉴权模块的**共享状态与常量**：JWT 密钥、Cookie/CSRF/接口密钥 Header 名、速率限制状态、
白名单、接口密钥校验。

**为何独立成模块**：中间件（`auth_middleware.py`）需要这些状态，而 `auth.py` 又要再导出
中间件——若状态留在 `auth.py` 会形成**循环导入**。状态独立后三方单向依赖：
`auth.py` → `auth_state`，`auth_middleware` → `auth_state`。
"""

import hashlib
import logging
import os
import secrets
import threading
from collections import defaultdict

from pilotstd.i18n import t

logger = logging.getLogger(__name__)


def _load_or_create_secret() -> str:
    """取 JWT 密钥：环境变量 > 本进程随机密钥。

    会话不跨重启是设计，不是 bug：不把会话密钥落盘，避免密钥文件扩大会话寿命；
    需要跨重启会话的部署显式设置 `JWT_SECRET`（可选的跨重启路径）。
    """
    env_secret = os.environ.get("JWT_SECRET")
    if env_secret:
        return env_secret

    generated = secrets.token_urlsafe(32)
    logger.info(t("auth.log.secret_ephemeral"))
    return generated


SECRET = _load_or_create_secret()

# 应用启动时确保用户表存在

# JWT 的 exp 与会话存储 TTL 都取自 TOKEN_EXPIRE_HOURS，必须共用同一个值，
# 否则会出现令牌未过期但会话已清或反之的登录态不一致。
# 当前注释所称的环境变量覆盖在代码中并不存在：改有效期只能改此常量，2 小时的取值依据待作者确认。
TOKEN_EXPIRE_HOURS = 2  # jwt 过期时间（小时），可通过 TOKEN_EXPIRE_HOURS 环境变量覆盖
COOKIE_NAME = "pilotstd_token"
CSRF_HEADER = "X-CSRF-Token"
API_TOKEN_HEADER = "X-API-KEY"  # 静态令牌 Header（参考 MoviePilot）





AUTH_WHITELIST: list[tuple[str, set[str]]] = [
    ("/api/login", set()),
    ("/api/logout", set()),
    # 自助注册：端点内部由 ENABLE_REGISTRATION 开关 + 每 IP 5 次/小时限流 + 审计控制
    # （docker/api/auth_register.py），因此必须免鉴权，否则开关打开也会被中间件 401。
    ("/api/auth/register", set()),
    ("/api/health", set()),
    ("/api/system/version", {"GET"}),
    # `/api/logs` 原为免鉴权放行（历史遗留）：它与其它端点一样只靠 require_role 取角色，
    # 放行等于跳过会话撤销/CSRF/速率限制三道闸门。2026-11-03 移出白名单。
    # 登录页背景图 URL（公开接口）：仅暴露 appearance.login_bg 单字段，替代
    # 仅管理员的 GET /api/settings 在未登录态下的 401 拦截问题
    ("/api/login-background", set()),
    ("/api/backgrounds", set()),
    ("/assets", set()),
    # B2b-1：渠道回调端点。免鉴权是**有意**的（渠道服务器无法持我方会话），
    # 唯一安全边界是逐渠道自实现验签 + 幂等 + 服务端角色授权（见 `core/notification/callback*.py`）。
    ("/api/notification/callback", set()),
]


# 接口全局速率限制：{:[,...]}，=用户名或
_api_rate_limit: dict[str, list[float]] = defaultdict(list)
_api_rate_lock = threading.Lock()  # 保护 _api_rate_limit 并发读写
API_RATE_LIMIT = 1000  # 每分钟最多 1000 次请求（压测放宽）
API_RATE_WINDOW = 60  # 窗口 60 秒


def verify_api_key(token: str) -> dict | None:
    """验证 API Key。返回 {key_id} 或 None。

    token 以 "pst_" 开头，提取后 SHA256 哈希查表，验证 is_active=1。

    **不返回 scopes**：`api_keys.scopes` 列历史上只写不读（没有任何调用方按它授权），
    留着会让人误以为存在按 scope 的最小权限。2026-11-03 起不再解析/暴露该字段；
    授权仍由路由的 `@require_role` 决定（管理端点要求 admin，其余端点登录即可）。
    """
    if not token.startswith("pst_"):
        return None
    actual_token = token[4:]  # 去掉 "pst_" 前缀后做 SHA256 哈希
    key_hash = hashlib.sha256(actual_token.encode()).hexdigest()
    from pilotstd.core.config import get_db_path
    from pilotstd.core.db import Database

    db = Database(get_db_path())
    row = db.fetchone(
        "SELECT key_id FROM api_keys WHERE key_hash = ? AND is_active = 1",
        (key_hash,),
    )
    if row is None:
        return None
    # 更新__
    db.execute(
        "UPDATE api_keys SET last_used_at = datetime('now', 'localtime') WHERE key_hash = ?",
        (key_hash,),
    )
    return {"key_id": row["key_id"]}

