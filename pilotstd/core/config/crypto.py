# 模块：项目/核心/配置/脚本
# 敏感字段加解密—从配置脚本拆分

import hashlib
import logging
import os
import tempfile
from typing import Any

# 敏感键判定统一由 `secrets.py`（密钥治理 SSOT）提供：2026-11-29 起补齐
# corpsecret / token / encoding_aes_key / secret / app_key / password 等渠道凭据，
# 避免"DB 已加密、config.json 仍明文"的双口径（见 docs/onboarding/08-known-boundaries.md）。
from .secrets import is_secret_key as _is_sensitive


def _write_bytes_atomic(path: str, data: bytes) -> None:
    """原子写密钥文件：同目录临时文件 + `os.replace`（避免并发读到半截密文）。

    测试/嵌入式场景可能同时有多个 ConfigManager 访问同一配置目录：若直接 `open(wb)`
    先截断后写入，另一线程在窗口期读到半截 DPAPI 密文会报"数据无效"（实测在 GUI
    测试中触发 Qt 事件循环异常）。`os.replace` 保证读者只看到完整旧文件或完整新文件。
    """
    directory = os.path.dirname(path) or "."
    fd, tmp_path = tempfile.mkstemp(prefix=".fernet_key.", dir=directory)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)
    except BaseException:
        try:
            os.remove(tmp_path)
        except OSError as e:
            # i18n-allow: 内部诊断日志（临时文件清理失败不改变主异常，留痕后继续抛原异常）
            logging.getLogger(__name__).warning("临时密钥文件清理失败: %s (%s)", tmp_path, e)
        raise


def _read_key_file(key_path: str) -> bytes:
    """读取 `.fernet_key` 原始字节（DPAPI 密文或旧明文，由调用方判定）。

    **禁止对二进制密文做 strip**：DPAPI 密文的最后一个字节可能是空白字符
    （0x09/0x0a/0x0d/0x20，概率约 1.2%），strip 会截断密文导致
    `CryptUnprotectData` 报"数据无效"（实测在 GUI 全量套件中随机触发）。
    旧明文 key 的尾部换行在 `_decode_key_material` 的明文分支单独处理。
    """
    with open(key_path, "rb") as f:
        return f.read()


def _decode_key_material(key_path: str, raw: bytes, logger: Any) -> bytes:
    """把文件内容解为 Fernet key：DPAPI 密文 → 旧明文（并自动升级）。

    读取顺序（权限评估 §五）：
    1. DPAPI 密文（Windows 新格式）：解密失败 → 显式 RuntimeError（不静默清空/重生成）；
    2. 旧明文 key：兼容读取一次，成功后**自动升级**为 DPAPI 密文并保留 `.bak` 供回滚。
    """
    from . import dpapi

    if dpapi.is_encrypted(raw):
        try:
            key = dpapi.unprotect(raw)
        except dpapi.DPAPIError as e:
            raise RuntimeError(  # i18n-allow: 面向本机用户的密钥恢复指引，不做多语言
                f"DPAPI 解密密钥文件失败: {key_path}（可能由其他 Windows 用户创建，"
                "或系统凭据存储不可用）。请恢复原用户环境，或从备份恢复 .fernet_key；"
                "禁止自动重建密钥（会永久损坏已加密凭据）"
            ) from e
        logger.info("已加载 DPAPI 保护的 Fernet Key: %s", key_path)  # i18n-allow: 内部诊断日志
        return key

    # 旧明文格式：只在 Windows 且 DPAPI 可用时自动升级；Linux/CI 保持原样
    legacy = raw.strip()
    if dpapi.is_supported() and legacy:
        _upgrade_legacy_key(key_path, legacy, logger)
    return legacy


def _upgrade_legacy_key(key_path: str, raw: bytes, logger: Any) -> None:
    """把旧明文 key 升级为 DPAPI 密文，保留 `.bak` 明文供回滚；失败不阻断启动。"""
    from . import dpapi

    backup_path = key_path + ".bak"
    try:
        if not os.path.exists(backup_path):
            _write_bytes_atomic(backup_path, raw)
            if os.name != "nt":
                os.chmod(backup_path, 0o600)
        protected = dpapi.protect(raw)
        _write_bytes_atomic(key_path, protected)
        # i18n-allow: 内部诊断日志（密钥只留路径与指纹，不含密钥本身）
        logger.info("旧明文 Fernet Key 已升级为 DPAPI 密文: %s（备份: %s）", key_path, backup_path)
    except (OSError, dpapi.DPAPIError) as e:
        # 升级失败保留旧明文继续可用：功能优先，但必须警告（不得静默）
        logger.warning("Fernet Key DPAPI 升级失败，继续使用明文 key: %s (%s)", key_path, e)  # i18n-allow: 内部诊断日志


def _write_new_key(key_path: str, new_key: bytes, logger: Any) -> None:
    """持久化新生成的 Fernet key：Windows 写 DPAPI 密文，其他平台明文 + 0600。"""
    from . import dpapi

    payload = new_key
    if dpapi.is_supported():
        try:
            payload = dpapi.protect(new_key)
        except dpapi.DPAPIError as e:  # 仍以明文保存并告警：保住新 key 可用；代价是只剩文件权限保护
            logger.warning("新 Fernet Key 的 DPAPI 加密失败，回退明文存储: %s", e)  # i18n-allow: 内部诊断日志
    _write_bytes_atomic(key_path, payload)
    # 权限位只对 `POSIX` 有意义；`Windows` 的访问控制由 `DPAPI` 保证（`chmod` 无效）
    if os.name != "nt":
        os.chmod(key_path, 0o600)


def get_fernet_key_material(config_dir: str) -> bytes:
    """返回 Fernet Key 原始 material（诊断/指纹用；Windows DPAPI 密文自动解密）。

    公开辅助：调用方（凭证指纹、诊断）不再依赖 `cryptography` 的私有属性
    `Fernet._signing_key/_encryption_key`（新版 rust 实现已无这些属性）。
    旧明文 key 在 Windows 上会顺带触发既有自动升级流程（与 `_get_fernet` 同口径）。
    """
    import logging

    # 先走 _get_fernet：确保文件存在（首次初始化/旧明文升级）并与加密路径同口径
    _get_fernet(config_dir)
    key_path = os.path.join(config_dir, ".fernet_key")
    raw = _read_key_file(key_path)
    return _decode_key_material(key_path, raw, logging.getLogger(__name__))


def _get_fernet(config_dir: str) -> Any:
    """获取 Fernet 加密实例（挂载 config 目录场景专用）。

    设计原则：
    - 仅信任 {config_dir}/.fernet_key 文件，不依赖环境变量或 DB 存储
    - 文件存在 → 直接用（Windows 分支为 DPAPI 密文，自动兼容旧明文并升级）
    - 文件缺失 + DB 有旧密文 → 显式报错（禁止静默生成新 Key）
    - 文件缺失 + DB 无旧密文 → 生成新 Key 并写入文件（首次初始化）
    """
    import logging
    import sqlite3

    from cryptography.fernet import Fernet

    from pilotstd.core.config.paths import get_db_path

    logger = logging.getLogger(__name__)

    key_path = os.path.join(config_dir, ".fernet_key")

    # ===== 1. 优先读取密钥文件（DPAPI 密文 / 旧明文）=====
    if os.path.exists(key_path):
        try:
            raw = _read_key_file(key_path)
            key = _decode_key_material(key_path, raw, logger)
            if key:
                return Fernet(key)
        except RuntimeError:
            # DPAPI 解密失败等"必须让用户处置"的错误：原样上抛，不静默重建
            raise
        except Exception as e:
            logger.error("读取 Key 文件失败: %s", e)
            raise RuntimeError(f"Key 文件 {key_path} 读取失败，请检查权限或内容完整性") from e

    # ===== 2. 文件不存在，执行安全保护检查 =====
    logger.warning("Key 文件 %s 不存在，正在检查 DB 中是否已有加密数据...", key_path)

    has_old_data = False
    conn = None
    try:
        db_path = get_db_path()
        conn = sqlite3.connect(db_path)
        # 检查是否存在 Fernet 加密特征前缀 gAAAAA
        cur = conn.execute("SELECT 1 FROM user_credentials WHERE credentials LIKE 'gAAAAA%' LIMIT 1")
        has_old_data = cur.fetchone() is not None
    except sqlite3.Error as e:
        # DB 尚未初始化或表不存在，视为全新安装
        logger.warning("无法查询 DB（可能为全新安装）: %s", e)
        has_old_data = False
    finally:
        if conn is not None:
            conn.close()

    # ===== 3. 有旧密文但无密钥 → 严禁自动生成，必须报错 =====
    if has_old_data:
        raise RuntimeError(
            f"❌ Fernet Key 文件 ({key_path}) 缺失，但数据库中已存在加密凭证！\n"
            "自动生成新 Key 将导致所有旧凭证永久损坏。\n"
            "解决方案：\n"
            "  1. 从备份恢复原始 .fernet_key 文件到挂载目录；\n"
            "  2. 或清空 user_credentials 表后重启容器重新配置。"
        )

    # ===== 4. 无旧密文 → 全新安装，生成新密钥并持久化 =====
    logger.info("未检测到旧加密数据，判定为全新安装，生成新 Fernet Key...")
    new_key = Fernet.generate_key()

    # 确保 config 目录存在（兼容挂载目录首次为空的情况）
    os.makedirs(config_dir, exist_ok=True)

    _write_new_key(key_path, new_key, logger)

    logger.info("新 Key 已保存至 %s（POSIX 权限 0600；Windows 为 DPAPI 密文）", key_path)
    # 2026-10-17（体检 D-21）：**不要再把密钥本身打进日志**。原为
    # `logger.info("【重要】请立即备份此 Key: %s", new_key.decode())` ⇒ Fernet 主密钥会进入
    # `logs/` 与容器日志，能读日志者即可解密 config.json 里的全部敏感字段（凭据/令牌/密码）。
    # 备份指引改为"给路径 + 指纹"：用户照路径备份文件即可；指纹只用于核对两份备份是否同一把。
    fingerprint = hashlib.sha256(new_key).hexdigest()[:12]
    logger.info(
        "【重要】请立即备份密钥文件 %s（sha256 指纹 %s，仅用于核对备份一致性，不可用于解密）",
        key_path,
        fingerprint,
    )

    return Fernet(new_key)


def _walk_sensitive(data: dict[str, Any], *, encrypt: bool, fernet: Any, prefix: str = "") -> dict[str, Any]:
    """递归遍历嵌套字典，对所有敏感字段加密/解密。内存中始终明文。"""
    result: dict[str, Any] = {}
    for k, v in data.items():
        full_key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            result[k] = _walk_sensitive(v, encrypt=encrypt, fernet=fernet, prefix=full_key)
        elif isinstance(v, str) and v and _is_sensitive(full_key):
            if encrypt:
                result[k] = fernet.encrypt(v.encode()).decode()
            else:
                if v.startswith("gAAAAA"):
                    try:
                        result[k] = fernet.decrypt(v.encode()).decode()
                    except Exception:
                        # 已知可忽略：Fernet 解密失败回退空值，下游有兜底分支
                        result[k] = ""
                else:
                    result[k] = v
        else:
            result[k] = v
    return result


def has_plaintext_sensitive(data: dict[str, Any], prefix: str = "") -> bool:
    """是否还有敏感字段以明文存放（用于「读出→加密→写回」的一次性自愈）。

    递归遍历时拼接完整键路径（与 `_walk_sensitive` 同口径）；只有字符串、非空、
    且**不是** Fernet 密文（`gAAAAA` 前缀）才算明文。
    """
    for k, v in data.items():
        full_key = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            if has_plaintext_sensitive(v, full_key):
                return True
        elif isinstance(v, str) and v and not v.startswith("gAAAAA") and _is_sensitive(full_key):
            return True
    return False
