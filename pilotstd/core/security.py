# 模块：项目/核心/脚本
# 密码安全模块—支持（新）与2/256（旧，兼容过渡）
import hashlib
import secrets
from typing import cast

from passlib.context import CryptContext  # type: ignore[import-untyped]

# 上下文，标记旧算法为
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# 2参数（与容器/脚本保持一致）
# 这个迭代数用于校验 Docker 端 PBKDF2 哈希；应用层新建/改密已走 bcrypt，但容器首次初始化仍会写 PBKDF2。
# 改值或算法必须同步生成端与校验端，否则存量/初始化哈希会验不过，所以必须与容器/脚本端同值。
# 为何取 10 万次、是否要两端同批升级待作者确认。
PBKDF2_ITERATIONS = 100_000
PBKDF2_ALGORITHM = "sha256"


def is_bcrypt_hash(hashed: str) -> bool:
    """判断是否为 bcrypt 哈希"""
    return hashed.startswith("$2b$") if hashed else False


def get_password_hash(password: str) -> str:
    """使用 bcrypt 生成密码哈希（新用户注册、修改密码）"""
    return cast(str, _pwd_context.hash(password))


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    验证密码 — 桌面端格式
    桌面端旧格式：salt:hexdigest（简单 SHA256，一轮）
    新格式：bcrypt（$2b$...）
    """
    if not hashed_password:
        return False

    if is_bcrypt_hash(hashed_password):
        return cast(bool, _pwd_context.verify(plain_password, hashed_password))

    # 桌面端旧格式：:
    if ":" in hashed_password:
        salt, digest = hashed_password.split(":", 1)
        if len(digest) == 64:
            computed = hashlib.sha256((salt + plain_password).encode()).hexdigest()
            return computed == digest

    return False


def verify_password_with_salt(
    plain_password: str,
    password_hash: str,
    salt: str,
) -> bool:
    """
    验证密码 — Docker 端格式
    Docker 端旧格式：password_hash 是 PBKDF2-HMAC-SHA256 输出，salt 独立存储
    新格式：password_hash 是 bcrypt，salt 列被忽略
    """
    if not password_hash:
        return False

    if is_bcrypt_hash(password_hash):
        return cast(bool, _pwd_context.verify(plain_password, password_hash))

    # 端旧格式：2--256
    if salt:
        computed = hashlib.pbkdf2_hmac(
            PBKDF2_ALGORITHM,
            plain_password.encode(),
            salt.encode(),
            PBKDF2_ITERATIONS,
        ).hex()
        return computed == password_hash

    return False


def needs_upgrade(hashed_password: str) -> bool:
    """检查密码哈希是否需要升级到 bcrypt"""
    if not hashed_password:
        return True
    return not is_bcrypt_hash(hashed_password)


def generate_salt() -> str:
    """生成随机盐值（用于兼容旧表字段）"""
    return secrets.token_hex(16)
