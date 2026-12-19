"""CredentialHelper — 用户渠道凭证 CRUD（SQLite + Fernet 加密）。"""

from __future__ import annotations

import hashlib
import json as _json
import logging
from typing import Any, cast

from pilotstd.core.time_utils import iso_now

# 掩码校验文案与 API 层（docker/api/notification_config.py）**共用同一 i18n 键**，
# 保证"核心层校验、接口层展示"两处文案不漂移
from pilotstd.i18n import t

logger = logging.getLogger(__name__)

# 系统默认用户 ID：迁移引导目标用户（语义化，消除魔法数字）
SYSTEM_DEFAULT_USER_ID = 1

# 统一掩码占位符常量（P2-2 O-3 加固）：禁止硬编码，供前端回显与底层校验共用
MASKED_VALUE = "***"


def normalize_credential_values(data: dict[str, Any]) -> dict[str, str]:
    """渠道凭证值统一去首尾空白（保留数字字符串，如 `agentid=" 1000002"` → `"1000002"`）。

    生产实测（A-27）：配置值带前导/尾随空格会被拼进 OAuth/菜单 URL，触发
    “URL 含非法字符”并把菜单同步打成 500。**读取与写入共用这一个归一函数**：
    读取时即时归一（DB 里的存量脏值无需立刻改库也能正常使用），写入时落库即干净。
    """
    return {str(k): (v.strip() if isinstance(v, str) else str(v)) for k, v in data.items()}


class CredentialHelper:
    """用户渠道凭证读写。

    复用 config.json 的 Fernet 密钥（.fernet_key）。
    凭证在 DB 中存储为加密的 JSON 字符串。
    """

    # 掩码特征集合（兼容不同前端风格），命中即视为"未修改"跳过写回
    MASKED_VALUES = {"***", "•••", "******", "MASKED_", "**********"}
    # 允许用空串显式清除的非敏感字段（URL/账号标识/可选路由字段）。
    # 敏感字段（secret/token/password 类）不在集合内：空串仍表示"未修改"，避免误清凭据。
    CLEARABLE_EMPTY_FIELDS = frozenset(
        {
            # `wechat`：群机器人 URL、应用标识、代理、收件人
            "webhook_url",
            "proxy_url",
            "corpid",
            "agentid",
            "touser",
            # `dingtalk`：群机器人 URL、应用机器人标识/模板/会话
            "robot_code",
            "card_template_id",
            "open_conversation_id",
            # `feishu`：群机器人 URL、应用标识/收件人/类型
            "app_id",
            "receive_id",
            "receive_id_type",
            # `telegram`：会话标识
            "chat_id",
        }
    )

    def __init__(self, db: Any, config_dir: str) -> None:
        self._db = db
        from pilotstd.core.config.crypto import _get_fernet, get_fernet_key_material

        self._fernet = _get_fernet(config_dir)
        # 保存密钥原文，供指纹校验（哈希摘要前缀）使用；不读取 `cryptography` 私有属性
        # （新版 rust Fernet 无 `_signing_key`/`_encryption_key`，CI 实证 AttributeError）。
        self._fernet_key: bytes = get_fernet_key_material(config_dir)

    # ── 读取 ─────────────────────────────────────────────────

    def get_all(self, user_id: int, *, include_env: bool = True) -> dict[str, dict[str, str]]:
        """获取某用户所有渠道凭证，返回 {channel: {key: value}}。

        纯只读（CQS）：仅查询 DB 并解密，无任何写入副作用。
        DB 为空时返回空 dict，不回退 config.json（回退由显式迁移方法承担）。
        `include_env=False` 只读 DB（供迁移判断"库里是否已有数据"，避免环境变量让迁移误判）。
        环境变量优先级最高：DB/配置里的同名字段被 `PILOTSTD_<CHANNEL>_<FIELD>` 覆盖（不落库）。
        """
        rows = self._db.fetchall(
            'SELECT "channel", "credentials" FROM "user_credentials" WHERE "user_id"=?',
            (user_id,),
        )
        result: dict[str, dict[str, str]] = {}
        for row in rows:
            ch_name = row["channel"] if isinstance(row, dict) else row[0]
            try:
                cred_raw = row["credentials"] if isinstance(row, dict) else row[1]
                decrypted = self._decrypt_credentials(cred_raw, user_id, ch_name)
                # 读取即归一：DB 存量值（如 `agentid=" 1000002"`）无需改库也能正确使用
                merged = normalize_credential_values(decrypted)
                if include_env:
                    merged.update(self._env_overrides(ch_name))
                result[ch_name] = merged
            # 一行解密或归一失败只跳过该渠道，其他渠道凭证仍要能读出来；warning 只记渠道名、没带异常与堆栈。
            # 若该渠道没有环境变量覆盖，它不会出现在结果里，调用方会按未配置处理，不报错也不发送。
            except Exception:
                logger.warning("解密渠道 %s 凭证失败，跳过", ch_name)
        if include_env:
            self._merge_env_only_channels(result)
        return result

    def get_channel(self, user_id: int, channel: str, *, include_env: bool = True) -> dict[str, str] | None:
        """读取某渠道凭证，校验 Key 指纹；旧格式自动惰性迁移为新格式。

        `include_env=False` 返回纯 DB 值（写入合并用，防止把环境变量值落库）。
        """
        raw = self._get_channel_raw(user_id, channel)
        if raw is None:
            if include_env:
                env = self._env_overrides(channel)
                return env or None
            return None
        if include_env:
            raw.update(self._env_overrides(channel))
        return raw

    @staticmethod
    def _env_overrides(channel: str) -> dict[str, str]:
        """渠道级环境变量覆盖（延迟 import，避免 config 包与通知包的导入环）。"""
        from pilotstd.core.config.secrets import channel_env_overrides

        return channel_env_overrides(channel)

    def _merge_env_only_channels(self, result: dict[str, dict[str, str]]) -> None:
        """把"仅环境变量配置"的渠道补进读取结果（DB 无行也能在接口显示已配置）。"""
        from pilotstd.core.config.secrets import CHANNEL_ENV_FIELDS

        for channel in CHANNEL_ENV_FIELDS:
            if channel in result:
                continue
            env = self._env_overrides(channel)
            if env:
                result[channel] = env

    def _get_channel_raw(self, user_id: int, channel: str) -> dict[str, str] | None:
        """纯 DB 读取：解密该渠道凭证（写入合并/迁移判断专用，不含环境变量）。"""
        row = self._db.fetchone(
            'SELECT "credentials" FROM "user_credentials" WHERE "user_id"=? AND "channel"=?',
            (user_id, channel),
        )
        if not row:
            return None
        cred_raw = row["credentials"] if isinstance(row, dict) else row[0]
        try:
            decrypted = self._decrypt_credentials(cred_raw, user_id, channel)
            return normalize_credential_values(decrypted)
        # 解密失败只告警并按“没有该记录”返回 None，让 get_channel 能回退环境变量、读取接口不因一条坏密文抛错。
        # 但 set_channel 也把 None 当合并基准，此时保存只留本次提交的字段，其余旧字段会丢，
        # 需整套重填（此风险待作者确认）。
        except Exception:
            logger.warning("解密渠道 %s 凭证失败", channel)
            return None

    def _key_fingerprint(self) -> str:
        """返回当前加密密钥的 8 位哈希指纹（十六进制前缀）。"""
        return hashlib.sha256(self._fernet_key).hexdigest()[:8]

    def _decrypt_credentials(self, cred_raw: str, user_id: int, channel: str) -> dict[str, str]:
        """解密凭据；识别指纹新格式，旧格式首次读取时惰性迁移。"""
        # 新格式：版本号 + 指纹 + 密文三字段结构
        try:
            payload = _json.loads(cred_raw)
        # 旧版本把 Fernet 令牌直接存成裸字符串而非 JSON；解析失败要落到下面的旧格式解密并惰性迁移，
        # 不能当损坏丢掉已有凭据。
        # 真正不是 Fernet 的脏数据会在下一步 decrypt 抛错，仍由调用方按解密失败处理。
        except _json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and payload.get("v") == 1 and payload.get("ct"):
            stored_fp = payload.get("fp") or ""
            current_fp = self._key_fingerprint()
            if stored_fp != current_fp:
                raise ValueError(
                    f"Fernet key fingerprint mismatch: stored={stored_fp}, "
                    f"current={current_fp}. Please reconfigure."
                )
            plain = self._fernet.decrypt(payload["ct"].encode()).decode()
            return cast("dict[str, str]", _json.loads(plain))
        # 旧格式：整体为加密密文，解密后惰性迁移补写指纹
        plain = self._fernet.decrypt(cred_raw.encode()).decode()
        result = cast("dict[str, str]", _json.loads(plain))
        self._migrate_to_new_format(user_id, channel, result)
        return result

    def _migrate_to_new_format(self, user_id: int, channel: str, data: dict) -> None:
        """将旧格式凭据迁移为带指纹的新格式（直接写库，禁止调用写入方法防递归）。"""
        encrypted = self._fernet.encrypt(_json.dumps(data, ensure_ascii=False).encode()).decode()
        payload = _json.dumps({"v": 1, "fp": self._key_fingerprint(), "ct": encrypted}, ensure_ascii=False)
        self._db.execute(
            "UPDATE user_credentials SET credentials = ?, updated_at = ? "
            "WHERE user_id = ? AND channel = ?",
            (payload, iso_now(), user_id, channel),
        )

    # ── 写入 ─────────────────────────────────────────────────

    def set_channel(self, user_id: int, channel: str, credentials: dict[str, Any]) -> None:
        """合并语义写入渠道凭证，仅覆盖传入的非掩码字段。

        P2-2 O-3 加固：拒绝掩码占位符作为真实凭证写入——检测到掩码值时
        抛出 ValueError（不静默跳过、不写入任何字段），强制调用方感知。
        日志仅记录键名与值长度，严禁打印原始值（脱敏）。

        :raises ValueError: 当检测到掩码占位符或非法类型时
        """
        # 防御性校验：任何字段值为掩码占位符 → 整体拒绝（原子性，防部分写入）
        for k, v in credentials.items():
            if isinstance(v, str) and v.strip() in self.MASKED_VALUES:
                logger.warning(
                    "拒绝写入掩码占位符: channel=%s key=%s value_len=%d",
                    channel, k, len(v),
                    extra={"source_type": "credential_helper", "user_id": user_id},
                )
                raise ValueError(
                    t("notification.api.credential_masked_field").format(field=k)
                )

        # 合并基准必须用"纯 DB 值"：若用含环境变量的读取结果，用户改别的字段时
        # 会把环境变量里的密钥一并落库（env 只应作为读取侧覆盖，见 config/secrets.py）。
        existing = self._get_channel_raw(user_id, channel) or {}
        # 存量值读取时已归一；这里保证既有替身/异常实现返回的脏值也不会被回写放大
        merged: dict[str, str] = normalize_credential_values(existing)
        for k, v in credentials.items():
            # 渠道凭证整表按字符串字典加密保存（normalize_credential_values 会归一为字符串），enabled 也落成
            # 'true'/'false'，避免同一字段混存布尔与字符串。
            # 读取侧按字符串规则归一；写入方要传布尔，非空字符串 'false' 在这里会被真值判断写成 'true'。
            if k == "enabled":
                merged[k] = "true" if v else "false"
            # 拦截空值（清空语义），防止覆盖真实凭据；类型安全：非 str 值转 str 写入
            elif isinstance(v, str) and v.strip() == "":
                # 代理地址等非敏感可选字段：空串 = 显式清除（否则旧值永远删不掉）
                if k in self.CLEARABLE_EMPTY_FIELDS:
                    merged.pop(k, None)
                continue
            else:
                # 保存即归一（A-27：`agentid=" 1000002"` 这类手滑空格不落库）
                merged[k] = v.strip() if isinstance(v, str) else str(v)
        plain = _json.dumps(merged, ensure_ascii=False)
        encrypted = self._fernet.encrypt(plain.encode()).decode()
        self._db.execute(
            'INSERT OR REPLACE INTO "user_credentials"'
            ' ("user_id", "channel", "credentials", "updated_at")'
            " VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
            (user_id, channel, encrypted),
        )

    def delete_channel(self, user_id: int, channel: str) -> None:
        """删除某渠道凭证。"""
        self._db.execute(
            'DELETE FROM "user_credentials" WHERE "user_id"=? AND "channel"=?',
            (user_id, channel),
        )

    # ── 显式迁移（CQS：唯一含写入副作用的入口，首次启动引导） ──

    def migrate_from_config_if_empty(self, user_id: int = SYSTEM_DEFAULT_USER_ID) -> bool:
        """从 config.json 迁移凭证到 DB（显式、幂等、并发安全）。

        仅在首次启动引导时由 NotificationManager 调用一次：
        - DB 已有凭证 → 跳过（幂等快速路径）
        - config.json 无有效凭证 → 跳过
        - 写入冲突（多进程并发）→ 捕获并返回 False，不崩溃
        """
        # 1. 检查是否已存在（快速路径）——只读 DB：环境变量覆盖不应让迁移被跳过，
        #    否则一旦以后撤掉 env，旧 config.json 里的凭据就没有迁移来源了。
        if self.get_all(user_id, include_env=False):
            logger.debug("用户 %s 凭证已存在于数据库，跳过迁移", user_id)
            return False

        # 2. 读取 config.json（纯读取，无副作用）
        fallback = self._try_fallback_from_config()
        if not fallback:
            logger.warning("配置文件中缺少有效渠道凭证，跳过迁移")
            return False

        # 3. 执行写入（并发冲突由 INSERT OR REPLACE 幂等 + 异常捕获保证）
        try:
            for channel, creds in fallback.items():
                self.set_channel(user_id, channel, creds)
            logger.info("已从配置文件迁移渠道凭证到数据库，用户 %s", user_id)
            return True
        except Exception as e:
            # 捕获并发写入或其他异常，保证启动不崩溃
            logger.warning("迁移跳过（并发写入或已存在数据）: %s", e)
            return False

    # ── 配置回退读取（纯读取，无写副作用） ─────────────────

    def _try_fallback_from_config(self) -> dict[str, dict[str, str]] | None:
        """从 config.json 读取旧渠道配置（纯读取，仅供显式迁移使用）。"""
        try:
            from pilotstd.core.config import ConfigManager as _CM

            cfg = _CM()
            channels = (cfg._data.get("notification") or {}).get("channels") or {}
            if not channels:
                return None
            result: dict[str, dict[str, str]] = {}
            for ch_name, ch_cfg in channels.items():
                if isinstance(ch_cfg, dict) and ch_cfg:
                    cleaned = {k: str(v) for k, v in ch_cfg.items() if isinstance(v, str)}
                    if cleaned:
                        result[ch_name] = cleaned
            return result if result else None
        # 迁移前读取旧 config.json 的尽力尝试：导入、读配置或取结构任一步失败都按“没有可迁移凭据”返回 None，让启动继续。
        # 调用方只记一条缺少有效凭证的 warning，真实异常和堆栈不会出现在这里或调用方（排障信息缺失待作者确认）。
        except Exception:
            return None
