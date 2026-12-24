# 模块：项目/核心/配置/_密钥治理脚本
"""密钥来源、敏感判定与掩码的**单一数据源（SSOT）**。

密钥取值优先级（从高到低，全局统一）：

1. **环境变量**（本模块 `ENV_NAMES` 声明）——部署时注入，进程内只读；
2. **加密配置**（`config.json` 经 Fernet 加密；主密钥在 `{DATA_DIR}/.fernet_key`，权限 0600、不入库）；
3. **旧明文配置**——只在读取侧兼容；`ConfigManager` 启动时检测到明文即迁移加密并备份
   （见 `migrate.migrate_plaintext_secrets`）。

设计约束：
- 本模块是**纯数据 + 纯函数叶子**：不 import `config.manager` / `notification`，避免循环导入；
- "哪些键算密钥"只在这里声明，`crypto.py`（落盘加密）、`docker/api`（回显掩码）、
  `notification._credentials`（渠道凭据）都从这里派生，**禁止各自维护第二份清单**；
- 环境变量值**不回写** `config.json`：它只作为读取侧覆盖层（`ConfigManager.get`），
  避免"某次 save 把部署密钥固化进用户配置"这类隐式泄露。
"""

from __future__ import annotations

import os
import re
from typing import Any, Mapping

# 掩码占位符：API 读接口统一返回值（前端"含 * 即不提交"据此判定）
MASK = "***"
MASKED_VALUE = MASK
# 历史/兼容掩码形态（写入侧识别为"未修改"，不落库）
MASKED_VALUES = frozenset({"***", "•••", "******", "MASKED_", "**********"})
# 本系统自己产出的掩码形如 `***` 或 `***abcd`（后 4 位）
_MASKED_PATTERN = re.compile(r"^\*{3,}[A-Za-z0-9]{0,4}$")

# 非渠道的显式密钥键（值即完整配置键）
EXPLICIT_SECRET_KEYS = frozenset(
    {
        "query.announcement_api_key",
        # 对端公告缓存与 OCR 云端密钥
        "ocr.baidu_api_key",
        "ocr.baidu_secret_key",
        "ocr.tencent_secret_id",
        "ocr.tencent_secret_key",
        "ocr.aliyun_access_key_id",
        "ocr.aliyun_access_key_secret",
        # 可信 IP：CookieCloud 凭据与加密主密钥
        "wechat_ip.encrypt_secret",
        "wechat_ip.cookiecloud_key",
        "wechat_ip.cookiecloud_password",
        "llm.api_key",
    }
)

# 通知渠道字段清单（用于派生环境变量名与加密判定）。
# 与 `notification/channel_spec_data.py` 的字段声明由
# `tests/test_secrets_governance.py::test_channel_field_registry_matches_spec` 锁定，
# 防止两处清单漂移（本模块刻意不 import 通知包，避免 config → notification 的循环依赖）。
CHANNEL_ENV_FIELDS: dict[str, tuple[str, ...]] = {
    "wechat": ("webhook_url", "corpid", "agentid", "corpsecret", "proxy_url", "touser", "token", "encoding_aes_key"),
    "dingtalk": (
        "webhook_url",
        "secret",
        "app_key",
        "app_secret",
        "robot_code",
        "card_template_id",
        "open_conversation_id",
    ),
    "feishu": ("webhook_url", "secret", "app_id", "app_secret", "receive_id", "receive_id_type"),
    "telegram": ("bot_token", "chat_id"),
}

# 渠道中**必须加密落盘/掩码回显**的字段（标识类 corpid/agentid/app_key 之外的凭据）。
# 注意：webhook_url 含 access_token/签名查询串，按密钥处理（2026-11-29 密钥治理）。
CHANNEL_SECRET_FIELDS: dict[str, frozenset[str]] = {
    "wechat": frozenset({"webhook_url", "corpsecret", "token", "encoding_aes_key"}),
    "dingtalk": frozenset({"webhook_url", "secret", "app_secret", "app_key"}),
    "feishu": frozenset({"webhook_url", "secret", "app_secret"}),
    "telegram": frozenset({"bot_token"}),
}

# 显式密钥键 → 环境变量候选（**新名优先、旧名兼容**；首个非空值生效）。
ENV_NAMES: dict[str, tuple[str, ...]] = {
    "query.announcement_api_key": ("PILOTSTD_QUERY_ANNOUNCEMENT_API_KEY", "PILOTSTD_ANNOUNCEMENT_API_KEY"),
    "ocr.baidu_api_key": ("PILOTSTD_OCR_BAIDU_API_KEY", "OCR_BAIDU_API_KEY"),
    "ocr.baidu_secret_key": ("PILOTSTD_OCR_BAIDU_SECRET_KEY", "OCR_BAIDU_SECRET_KEY"),
    "ocr.tencent_secret_id": ("PILOTSTD_OCR_TENCENT_SECRET_ID", "OCR_TENCENT_SECRET_ID"),
    "ocr.tencent_secret_key": ("PILOTSTD_OCR_TENCENT_SECRET_KEY", "OCR_TENCENT_SECRET_KEY"),
    "ocr.aliyun_access_key_id": ("PILOTSTD_OCR_ALIYUN_ACCESS_KEY_ID", "OCR_ALIYUN_ACCESS_KEY_ID"),
    "ocr.aliyun_access_key_secret": ("PILOTSTD_OCR_ALIYUN_ACCESS_KEY_SECRET", "OCR_ALIYUN_ACCESS_KEY_SECRET"),
    "wechat_ip.encrypt_secret": ("PILOTSTD_WECHAT_IP_ENCRYPT_SECRET", "WECHAT_IP_ENCRYPT_SECRET"),
    "wechat_ip.cookiecloud_key": ("PILOTSTD_WECHAT_IP_COOKIECLOUD_KEY",),
    "wechat_ip.cookiecloud_password": ("PILOTSTD_WECHAT_IP_COOKIECLOUD_PASSWORD",),
    "llm.api_key": ("PILOTSTD_LLM_API_KEY", "OPENAI_API_KEY"),
}

# 敏感键后缀（沿用历史口径并补全实测渠道字段；下划线写法是项目主流命名）。
_SENSITIVE_SUFFIXES = (
    ".api_key",
    ".secret_key",
    ".secret_id",
    ".access_key_id",
    ".access_key_secret",
    ".bot_token",
    ".app_secret",
    ".app_key",
    ".webhook_url",
    ".encrypt_secret",
    ".corpsecret",
    ".secret",
    ".token",
    ".encoding_aes_key",
    ".password",
    ".proxy_url",
    "_api_key",
    "_secret_key",
    "_secret_id",
    "_access_key_id",
    "_access_key_secret",
)


def channel_env_vars(channel: str) -> dict[str, str]:
    """渠道 → {字段名: 环境变量名}（`PILOTSTD_<CHANNEL>_<FIELD>` 约定）。"""
    return {field: f"PILOTSTD_{channel.upper()}_{field.upper()}" for field in CHANNEL_ENV_FIELDS.get(channel, ())}


def _first_env(names: tuple[str, ...]) -> str:
    """返回候选环境变量中首个非空值（去首尾空白）；全空返回空串。"""
    for name in names:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def env_config_overrides() -> dict[str, str]:
    """收集当前环境下所有密钥/渠道凭据覆盖值（配置键 → 明文值）。

    调用方：`ConfigManager` 在构造/重载时缓存本快照；`CredentialHelper` 逐渠道取用。
    环境变量值不写入 `config.json`。
    """
    overrides: dict[str, str] = {}
    for key, names in ENV_NAMES.items():
        value = _first_env(names)
        if value:
            overrides[key] = value
    for channel, fields in CHANNEL_ENV_FIELDS.items():
        env_vars = channel_env_vars(channel)
        for field in fields:
            value = _first_env((env_vars[field],))
            if value:
                overrides[f"notification.channels.{channel}.{field}"] = value
    return overrides


def channel_env_overrides(channel: str) -> dict[str, str]:
    """单个渠道的环境变量覆盖（字段名 → 值），供渠道凭证读取叠加。"""
    env_vars = channel_env_vars(channel)
    result: dict[str, str] = {}
    for field in CHANNEL_ENV_FIELDS.get(channel, ()):
        value = _first_env((env_vars[field],))
        if value:
            result[field] = value
    return result


def env_source_name(config_key: str) -> str:
    """返回该配置键当前生效的环境变量名（未设置返回空串），供运维/测试核对来源。"""
    names = ENV_NAMES.get(config_key)
    if names:
        for name in names:
            if (os.environ.get(name) or "").strip():
                return name
    if config_key.startswith("notification.channels."):
        parts = config_key.split(".")
        if len(parts) == 4:
            channel, field = parts[2], parts[3]
            name = channel_env_vars(channel).get(field, "")
            if name and (os.environ.get(name) or "").strip():
                return name
    return ""


def is_secret_key(config_key: str) -> bool:
    """配置键是否为密钥（决定是否加密落盘；与渠道清单/后缀双口径）。"""
    if config_key in EXPLICIT_SECRET_KEYS:
        return True
    if config_key.startswith("notification.channels."):
        parts = config_key.split(".")
        # 用 >=4 而非 ==4：带尾随后缀的键仍按所属渠道字段加密，避免换形键漏保护。
        if len(parts) >= 4 and parts[2] in CHANNEL_SECRET_FIELDS:
            return parts[3] in CHANNEL_SECRET_FIELDS[parts[2]]
    return any(config_key.endswith(suffix) for suffix in _SENSITIVE_SUFFIXES)


def is_masked_value(value: Any) -> bool:
    """值是否为"未修改"掩码（精确历史形态或本系统 `***`/`***abcd`）。"""
    if not isinstance(value, str):
        return False
    text = value.strip()
    return text in MASKED_VALUES or bool(_MASKED_PATTERN.fullmatch(text))


def mask_secret(value: Any, *, url: bool = False, last4: bool = False) -> str:
    """把明文密钥转为可安全回显的掩码；空值返回空串，已掩码值保持原样（幂等）。

    - `url=True`：URL 类凭据保留 `scheme://host`，其余（路径/查询串）折叠为 `***`；
    - `last4=True`：长度足够时返回 `***` + 后 4 位，便于用户核对"填的是哪一把"。
    """
    if value is None:
        return ""
    text = str(value).strip()
    if not text:
        return ""
    if is_masked_value(text):
        return text
    if url and "://" in text:
        from urllib.parse import urlsplit

        try:
            parts = urlsplit(text)
        except ValueError:
            return MASK
        if parts.scheme and parts.netloc:
            return f"{parts.scheme}://{parts.netloc}{MASK}"
        return MASK
    if last4 and len(text) > 4:  # len<=4 若也附尾会拼出整个短密钥；故仅 len>4 才附后四位，短值只回 ***
        return f"{MASK}{text[-4:]}"
    return MASK


def resolve_secret(config: Any, config_key: str, default: str = "") -> str:
    """按"环境变量 > 配置（已解密）"解析单个密钥值（只读，无副作用）。"""
    env_value = env_config_overrides().get(config_key)
    if env_value:
        return env_value
    value = config.get(config_key, default) if config is not None else default
    return "" if value is None else str(value)


def secret_source(config: Any, config_key: str) -> str:
    """返回密钥来源：`env` / `config` / `unset`（不回显值本身）。"""
    if env_source_name(config_key) or env_config_overrides().get(config_key):
        return "env"
    if config is not None and config.get(config_key):
        return "config"
    return "unset"


def apply_settings_payload(
    config: Any,
    data: Mapping[str, Any],
    mappings: Mapping[str, str],
    readonly_keys: frozenset[str] | set[str] = frozenset(),
) -> dict[str, list[str]]:
    """把 `PUT /api/settings` 载荷写入配置，并返回审计所需的信息（不含任何值）。

    密钥字段写语义（前端"留空表示不修改"的契约）：
    - `***` / `***abcd` 等掩码回显 → 跳过（避免把掩码覆盖成真实密钥）；
    - 空串/纯空白 → 跳过（用户没填 = 不修改）；
    - `None`（JSON `null`）→ 显式清除（唯一的删除入口）；
    - 其余明文 → 交给 `ConfigManager.save()` 加密落盘（明文本只存在于内存边界）。
    """
    secret_keys: list[str] = []
    if not isinstance(data, Mapping):
        return {"secret_keys": secret_keys}
    for category, prefix in mappings.items():
        section = data.get(category)
        if not isinstance(section, Mapping):
            continue
        for key, value in section.items():
            full_key = f"{prefix}.{key}"
            if full_key in readonly_keys:
                continue
            if is_secret_key(full_key):
                if value is None:
                    config.set(full_key, "")
                    secret_keys.append(full_key)
                elif isinstance(value, str) and (not value.strip() or is_masked_value(value)):
                    continue
                else:
                    config.set(full_key, value)
                    secret_keys.append(full_key)
            else:
                config.set(full_key, value)
    return {"secret_keys": secret_keys}
