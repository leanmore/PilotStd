"""密钥治理契约（2026-11-29，feat(core) 0.231.0）。

覆盖四条不可回退的边界：
1. **来源优先级**：环境变量 > 加密配置（Fernet）> 旧明文配置；
2. **迁移**：旧明文首启自动加密、备份本身也加密、幂等、失败可回滚；
3. **掩码**：设置/通知读接口只回 `***`/host 掩码，日志与审计不出现明文；
4. **写入**：`PUT /api/settings` 密钥字段 admin-only + 审计（只记键名），
   掩码/留空 = 不修改、`null` = 清除、明文保存后落盘为密文。

测试只使用固定假密钥（`fake-*`），禁止把任何真实凭据写入仓库或快照。
"""

import json
import logging
import os
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from pilotstd.core.config import ConfigManager
from pilotstd.core.config import secrets as secret_registry
from pilotstd.core.config.crypto import has_plaintext_sensitive
from pilotstd.core.config.migrate import migrate_plaintext_secrets


@pytest.fixture()
def clean_secret_env(monkeypatch):
    """清掉本机/CI 可能存在的密钥环境变量，避免环境差异导致假绿/假红。"""
    for names in secret_registry.ENV_NAMES.values():
        for name in names:
            monkeypatch.delenv(name, raising=False)
    for channel in secret_registry.CHANNEL_ENV_FIELDS:
        for name in secret_registry.channel_env_vars(channel).values():
            monkeypatch.delenv(name, raising=False)


def _write_config(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _read_raw(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


PLAINTEXT_CONFIG = {
    "notification": {
        "channels": {
            "telegram": {"enabled": True, "bot_token": "fake-bot-token-001", "chat_id": "100"},
            "wechat": {"corpsecret": "fake-corp-secret-002", "corpid": "ww_fake"},
        }
    },
    "ocr": {"baidu_api_key": "fake-baidu-ak-003"},
    "query": {"announcement_api_key": "fake-announce-key-004"},
}


# ══════════════════════════════════════════════════════════════════════
# 1. 来源优先级：env > 加密配置 > 旧明文
# ══════════════════════════════════════════════════════════════════════


def test_env_overrides_encrypted_config_and_not_persisted(tmp_path, monkeypatch, clean_secret_env):
    path = tmp_path / "config.json"
    _write_config(path, {"notification": {"channels": {"telegram": {"bot_token": "fake-file-token"}}}})
    ConfigManager(str(path))  # 首启加密落盘

    monkeypatch.setenv("PILOTSTD_TELEGRAM_BOT_TOKEN", "fake-env-token")
    monkeypatch.setenv("PILOTSTD_OCR_BAIDU_API_KEY", "fake-env-ocr")
    monkeypatch.setenv("PILOTSTD_QUERY_ANNOUNCEMENT_API_KEY", "fake-env-announce")
    cfg = ConfigManager(str(path))

    assert cfg.get("notification.channels.telegram.bot_token") == "fake-env-token"
    assert cfg.get("ocr.baidu_api_key") == "fake-env-ocr"
    assert cfg.get("query.announcement_api_key") == "fake-env-announce"
    # 环境变量只是读取覆盖层：save() 不得把部署密钥固化进用户配置
    cfg.save()
    raw_text = path.read_text(encoding="utf-8")
    for leaked in ("fake-env-token", "fake-env-ocr", "fake-env-announce"):
        assert leaked not in raw_text
    assert has_plaintext_sensitive(_read_raw(path)) is False


def test_legacy_env_alias_still_works(tmp_path, monkeypatch, clean_secret_env):
    monkeypatch.setenv("OCR_BAIDU_API_KEY", "fake-legacy-ocr")
    cfg = ConfigManager(str(tmp_path / "config.json"))
    assert cfg.get("ocr.baidu_api_key") == "fake-legacy-ocr"


def test_channel_env_overrides_precede_encrypted_db(tmp_path, monkeypatch, clean_secret_env):
    """渠道实际发送读取的 CredentialHelper：env > DB 密文（且 env 不会被 set_channel 落库）。"""
    from pilotstd.core.notification._credentials import CredentialHelper

    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: str(empty_db))
    helper = CredentialHelper(MagicMock(), str(tmp_path))
    db = helper._db
    encrypted = helper._fernet.encrypt(json.dumps({"bot_token": "fake-db-token", "chat_id": "100"}).encode()).decode()
    db.fetchone.return_value = {"credentials": encrypted}
    db.fetchall.return_value = [{"channel": "telegram", "credentials": encrypted}]

    monkeypatch.setenv("PILOTSTD_TELEGRAM_BOT_TOKEN", "fake-env-token")
    assert helper.get_channel(1, "telegram")["bot_token"] == "fake-env-token"
    assert helper.get_channel(1, "telegram", include_env=False)["bot_token"] == "fake-db-token"
    assert helper.get_all(1)["telegram"]["bot_token"] == "fake-env-token"

    helper.set_channel(1, "telegram", {"chat_id": "200"})
    insert_args = db.execute.call_args[0]
    stored = json.loads(helper._fernet.decrypt(insert_args[1][2].encode()).decode())
    assert stored["bot_token"] == "fake-db-token", "环境变量值不得被写入 DB"
    assert stored["chat_id"] == "200"


def test_env_only_channel_visible_without_db_row(tmp_path, monkeypatch, clean_secret_env):
    from pilotstd.core.notification._credentials import CredentialHelper

    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: str(empty_db))
    monkeypatch.setenv("PILOTSTD_TELEGRAM_BOT_TOKEN", "fake-env-only")
    helper = CredentialHelper(MagicMock(), str(tmp_path))
    helper._db.fetchall.return_value = []
    helper._db.fetchone.return_value = None
    assert helper.get_all(1)["telegram"]["bot_token"] == "fake-env-only"
    assert helper.get_channel(1, "telegram") == {"bot_token": "fake-env-only"}


# ══════════════════════════════════════════════════════════════════════
# 2. 迁移：加密落盘 + 备份加密 + 幂等 + 失败回滚
# ══════════════════════════════════════════════════════════════════════


def test_plaintext_migration_encrypts_and_backs_up(tmp_path):
    path = tmp_path / "config.json"
    _write_config(path, PLAINTEXT_CONFIG)

    cfg = ConfigManager(str(path))

    raw = _read_raw(path)
    assert not has_plaintext_sensitive(raw)
    assert raw["notification"]["channels"]["telegram"]["bot_token"].startswith("gAAAAA")
    assert raw["notification"]["channels"]["wechat"]["corpsecret"].startswith("gAAAAA")
    assert raw["ocr"]["baidu_api_key"].startswith("gAAAAA")
    assert raw["query"]["announcement_api_key"].startswith("gAAAAA")
    # 迁移前后功能等价：内存侧仍是明文，通知发送/查询逻辑无需改动
    assert cfg.get("notification.channels.telegram.bot_token") == "fake-bot-token-001"
    assert cfg.get("query.announcement_api_key") == "fake-announce-key-004"

    backups = list(tmp_path.glob("config.json.pre-secrets.*.bak"))
    assert len(backups) == 1, "首次迁移必须留一份可回滚备份"
    backup_raw = _read_raw(backups[0])
    assert not has_plaintext_sensitive(backup_raw), "备份不得成为新的明文泄露面"
    assert backup_raw["ocr"]["baidu_api_key"].startswith("gAAAAA")

    # 幂等：再次启动不产生新备份、不改内容
    before = path.read_text(encoding="utf-8")
    ConfigManager(str(path))
    assert path.read_text(encoding="utf-8") == before
    assert len(list(tmp_path.glob("config.json.pre-secrets.*.bak"))) == 1


def test_migration_noop_when_no_plaintext(tmp_path, monkeypatch, clean_secret_env):
    """没有明文时迁移函数直接 no-op（不产生备份、不写盘）。"""
    path = tmp_path / "config.json"
    _write_config(path, {"storage": {"root_dir": "/standards"}})
    cfg = ConfigManager(str(path))
    before = path.read_text(encoding="utf-8")
    report = migrate_plaintext_secrets(cfg, str(path))
    assert report["migrated"] is False and report["noop"] is True
    assert path.read_text(encoding="utf-8") == before
    assert not list(tmp_path.glob("config.json.pre-secrets.*.bak"))


def test_migration_rollback_on_write_failure(tmp_path, monkeypatch):
    """迁移失败必须回滚到原明文文件（应用仍可启动；不留在半迁移状态）。"""
    path = tmp_path / "config.json"
    _write_config(path, {"ocr": {"baidu_api_key": "fake-rollback-ak"}})
    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: str(empty_db))

    class _BrokenConfig:
        _data: dict = {}

        def save(self) -> None:
            raise OSError("disk full")

    report = migrate_plaintext_secrets(_BrokenConfig(), str(path))
    assert report["migrated"] is False
    assert report["error"]
    restored = _read_raw(path)
    assert restored["ocr"]["baidu_api_key"] == "fake-rollback-ak", "失败必须回滚到原文件"


def test_migration_backup_encrypt_failure_and_remove_failure_reports_residual(tmp_path, monkeypatch, clean_secret_env):
    """OBS-05：加密备份失败且删除明文也失败 → migrated=True 但 error 如实报残留路径，不写 removed。"""
    path = tmp_path / "config.json"
    _write_config(path, PLAINTEXT_CONFIG)
    import pilotstd.core.config.migrate as migrate_mod

    real_migrate = migrate_mod.migrate_plaintext_secrets
    monkeypatch.setattr(
        migrate_mod,
        "migrate_plaintext_secrets",
        lambda *_a, **_k: {"migrated": False, "noop": True, "backup": None, "error": None},
    )
    cfg = ConfigManager(str(path))
    monkeypatch.setattr(migrate_mod, "migrate_plaintext_secrets", real_migrate)
    real_write = __import__("pilotstd.core.config.migrate", fromlist=["_write_atomic_json"])._write_atomic_json
    real_remove = os.remove

    def fail_backup(path_arg: str, data: dict, **kwargs: object) -> None:
        if str(path_arg).endswith(".bak"):
            raise OSError("encrypt backup denied")
        real_write(path_arg, data)

    def deny_remove(path_arg: str) -> None:
        if str(path_arg).endswith(".bak"):
            raise PermissionError("backup file is locked")
        real_remove(path_arg)

    monkeypatch.setattr("pilotstd.core.config.migrate._write_atomic_json", fail_backup)
    monkeypatch.setattr("pilotstd.core.config.migrate.os.remove", deny_remove)
    report = migrate_plaintext_secrets(cfg, str(path))
    backups = list(tmp_path.glob("config.json.pre-secrets.*.bak"))
    assert report["migrated"] is True
    assert isinstance(report["error"], str)
    assert "明文备份删除失败" in report["error"] and "需人工清理" in report["error"]
    assert str(backups[0]) in report["error"]
    assert "removed" not in report["error"]
    assert len(backups) == 1 and backups[0].exists(), "删失败必须如实留下明文备份供人工清理"
    assert not has_plaintext_sensitive(_read_raw(path)), "主配置仍是密文"


def test_migration_backup_encrypt_failure_with_successful_remove_keeps_original_report(
    tmp_path, monkeypatch, clean_secret_env
):
    """加密备份失败但删除成功：保留原行为/原文案 migrated=True，且明文备份确已删除。"""
    path = tmp_path / "config.json"
    _write_config(path, PLAINTEXT_CONFIG)
    import pilotstd.core.config.migrate as migrate_mod

    real_migrate = migrate_mod.migrate_plaintext_secrets
    monkeypatch.setattr(
        migrate_mod,
        "migrate_plaintext_secrets",
        lambda *_a, **_k: {"migrated": False, "noop": True, "backup": None, "error": None},
    )
    cfg = ConfigManager(str(path))
    monkeypatch.setattr(migrate_mod, "migrate_plaintext_secrets", real_migrate)
    real_write = __import__("pilotstd.core.config.migrate", fromlist=["_write_atomic_json"])._write_atomic_json

    def fail_backup(path_arg: str, data: dict, **kwargs: object) -> None:
        if str(path_arg).endswith(".bak"):
            raise OSError("encrypt backup denied")
        real_write(path_arg, data)

    monkeypatch.setattr("pilotstd.core.config.migrate._write_atomic_json", fail_backup)
    report = migrate_plaintext_secrets(cfg, str(path))
    assert report["migrated"] is True
    assert report["error"] == "backup encryption failed; plaintext backup removed: encrypt backup denied"
    assert not list(tmp_path.glob("config.json.pre-secrets.*.bak"))
    assert not has_plaintext_sensitive(_read_raw(path))


# ══════════════════════════════════════════════════════════════════════
# 3. 掩码与日志脱敏
# ══════════════════════════════════════════════════════════════════════


def test_mask_secret_forms():
    assert secret_registry.mask_secret("") == ""
    assert secret_registry.mask_secret(None) == ""
    assert secret_registry.mask_secret("fake-token") == "***"
    assert secret_registry.mask_secret("fake-token") == secret_registry.MASKED_VALUE
    assert secret_registry.mask_secret("fake-token", last4=True) == "***oken"
    assert secret_registry.mask_secret("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=fake", url=True) == (
        "https://qyapi.weixin.qq.com***"
    )
    # 幂等：已掩码值原样返回，避免二次掩码/前端误判
    assert secret_registry.mask_secret("***") == "***"
    assert secret_registry.mask_secret("***1234") == "***1234"


def test_secret_key_registry_covers_channel_credentials():
    from pilotstd.core.notification.channel_spec import CHANNEL_SPECS, masked_field_names

    for spec in CHANNEL_SPECS:
        fields = {f.name for f in spec.fields}
        assert set(secret_registry.CHANNEL_ENV_FIELDS[spec.name]) == fields, (
            f"{spec.name} 环境变量字段清单与 channel_spec 漂移"
        )
    # 渠道侧"需掩码字段"必须与密钥治理 SSOT 完全一致（不准各维护一份）
    declared = set().union(*secret_registry.CHANNEL_SECRET_FIELDS.values())
    assert declared == set(masked_field_names())
    # 标识类不是密钥：不得被加密/掩码误伤
    for key in (
        "notification.channels.wechat.corpid",
        "notification.channels.telegram.chat_id",
        "notification.web_base_url",
        "storage.root_dir",
    ):
        assert secret_registry.is_secret_key(key) is False, key


def test_settings_read_masks_ocr_and_hides_win_announcement_key(tmp_path):
    from docker.api.settings import get_settings

    path = tmp_path / "config.json"
    _write_config(path, PLAINTEXT_CONFIG)
    cfg = ConfigManager(str(path))
    mgr = MagicMock()
    mgr.cfg = cfg
    # 绕过角色装饰器（鉴权链由下方 HTTP 级用例覆盖），只验证读接口掩码
    payload = get_settings.__wrapped__(request=MagicMock(), mgr=mgr)

    assert payload["ocr"]["baidu_api_key"] == "***"
    assert payload["ocr"]["baidu_api_key"] != "fake-baidu-ak-003"
    # Web 不再回显/暴露 Win 客户端专用公告缓存密钥
    assert "announcement_api_key" not in payload["query"]
    text = json.dumps(payload, ensure_ascii=False)
    for plaintext in ("fake-baidu-ak-003", "fake-announce-key-004"):
        assert plaintext not in text


def test_notification_config_read_masks_webhook_and_secrets(tmp_path, clean_secret_env):
    from docker.api.notification_config import get_config

    cfg = ConfigManager(str(tmp_path / "config.json"))
    cfg.set("notification.channels.feishu.webhook_url", "https://open.feishu.cn/open-apis/bot/v2/hook/fake-token")
    cfg.save()

    helper = MagicMock()
    helper.MASKED_VALUES = secret_registry.MASKED_VALUES
    helper.get_all.return_value = {
        "feishu": {
            "webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/fake-token",
            "secret": "fake-sign-secret",
            "app_id": "cli_fake",
        }
    }
    mgr = MagicMock()
    mgr.cfg = cfg
    mgr.notification_mgr.enabled = True
    mgr.notification_mgr._cred_helper = helper
    payload = get_config(request=MagicMock(), mgr=mgr, user_id=1)

    feishu = payload["channels"]["feishu"]
    assert feishu["webhook_url"] == "https://open.feishu.cn***"
    assert feishu["secret"] == "***"
    assert feishu["app_id"] == "cli_fake", "标识类字段照常回显"
    assert "fake-token" not in json.dumps(payload, ensure_ascii=False)
    assert "fake-sign-secret" not in json.dumps(payload, ensure_ascii=False)


def test_credential_write_does_not_log_plaintext(tmp_path, monkeypatch, caplog):
    from pilotstd.core.notification._credentials import CredentialHelper

    empty_db = tmp_path / "empty.db"
    sqlite3.connect(empty_db).close()
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: str(empty_db))
    helper = CredentialHelper(MagicMock(), str(tmp_path))
    helper._db.fetchone.return_value = None
    caplog.set_level(logging.DEBUG)
    helper.set_channel(1, "telegram", {"bot_token": "fake-secret-log-probe"})
    assert "fake-secret-log-probe" not in caplog.text


# ══════════════════════════════════════════════════════════════════════
# 4. 设置写端点：admin + 审计；掩码/留空不修改、明文加密落盘
# ══════════════════════════════════════════════════════════════════════


def _settings_client(monkeypatch, cfg):
    """构造带 AuthMiddleware 的最小 settings 应用（复用真实鉴权链）。"""
    from datetime import datetime, timedelta, timezone

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from jose import jwt

    from docker.api.settings import router as settings_router
    from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
    from docker.manager import get_manager_dep
    from docker.session_store import get_session_store

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(settings_router)
    mgr = MagicMock()
    mgr.cfg = cfg
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    client = TestClient(app)

    def _login(role: str) -> None:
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

    monkeypatch.setattr("docker.api.settings.update_job", lambda *a, **k: None)
    return client, _login


def test_settings_secret_write_requires_admin_and_audits(tmp_path, monkeypatch, clean_secret_env):
    path = tmp_path / "config.json"
    _write_config(path, {"ocr": {"baidu_api_key": "fake-existing-key"}})
    cfg = ConfigManager(str(path))
    audits: list[dict] = []
    monkeypatch.setattr("pilotstd.core.audit.write_audit", lambda **kw: audits.append(kw))
    client, login = _settings_client(monkeypatch, cfg)

    # 非 admin：403，且不得写盘
    login("user")
    denied = client.put("/api/settings", json={"ocr": {"baidu_api_key": "fake-user-key"}})
    assert denied.status_code == 403
    assert cfg.get("ocr.baidu_api_key") == "fake-existing-key"

    # admin：掩码回显 / 留空 = 不修改（以 OCR 密钥验证通用语义）
    login("admin")
    assert (
        client.put(
            "/api/settings",
            json={"ocr": {"baidu_api_key": "***"}},
        ).status_code
        == 200
    )
    assert cfg.get("ocr.baidu_api_key") == "fake-existing-key"

    # admin：新明文 → 加密落盘 + 审计只记键名
    assert client.put("/api/settings", json={"ocr": {"baidu_api_key": "fake-new-ocr-key"}}).status_code == 200
    assert cfg.get("ocr.baidu_api_key") == "fake-new-ocr-key"
    raw_text = path.read_text(encoding="utf-8")
    assert "fake-new-ocr-key" not in raw_text, "明文密钥不得落盘"
    assert _read_raw(path)["ocr"]["baidu_api_key"].startswith("gAAAAA")

    secret_audits = [a for a in audits if a.get("action") == "SETTINGS_SECRET_WRITE"]
    assert secret_audits, "密钥写入必须留审计"
    detail = json.dumps(secret_audits[-1].get("detail"), ensure_ascii=False)
    assert "ocr.baidu_api_key" in detail
    assert "fake-new-ocr-key" not in detail, "审计不得记录密钥值"


def test_settings_secret_null_clears(tmp_path, monkeypatch, clean_secret_env):
    path = tmp_path / "config.json"
    _write_config(path, {"ocr": {"baidu_api_key": "fake-existing-key"}})
    cfg = ConfigManager(str(path))
    monkeypatch.setattr("pilotstd.core.audit.write_audit", lambda **kw: None)
    client, login = _settings_client(monkeypatch, cfg)
    login("admin")
    assert client.put("/api/settings", json={"ocr": {"baidu_api_key": None}}).status_code == 200
    assert cfg.get("ocr.baidu_api_key") == ""


def test_web_settings_ownership_hides_client_and_dead_keys(tmp_path, monkeypatch, clean_secret_env):
    """A1/A6：Web 设置/读写不暴露 Win 公告密钥与死项；use_announcement_match 可读写。"""
    path = tmp_path / "config.json"
    _write_config(path, {"query": {"announcement_api_key": "fake-announce-key-004"}})
    cfg = ConfigManager(str(path))
    client, login = _settings_client(monkeypatch, cfg)
    login("admin")

    payload = client.get("/api/settings").json()
    assert "announcement_api_key" not in payload["query"]
    assert "file" not in payload and "network" not in payload
    assert "downloads_dir" not in payload["storage"]
    assert payload["query"]["use_announcement_match"] is False

    unwanted_dir = str(tmp_path / "web-downloads")
    assert (
        client.put(
            "/api/settings",
            json={
                "query": {"announcement_api_key": "web-new-key", "use_announcement_match": True},
                "storage": {"downloads_dir": unwanted_dir},
                "file": {"clear_readonly": False},
                "network": {"proxy": "http://web-proxy", "ua_rotation": False},
            },
        ).status_code
        == 200
    )
    assert cfg.get("query.announcement_api_key") == "fake-announce-key-004"
    assert cfg.get("query.use_announcement_match") is True
    assert cfg.get("storage.downloads_dir") != unwanted_dir
    assert cfg.get("file.clear_readonly") is not False
    assert cfg.get("network.proxy") != "http://web-proxy"
    assert cfg.get("network.ua_rotation") is not False


def test_llm_api_key_registry_encryption_and_env_priority(tmp_path, monkeypatch, clean_secret_env):
    assert "llm.api_key" in secret_registry.EXPLICIT_SECRET_KEYS
    assert secret_registry.ENV_NAMES["llm.api_key"] == ("PILOTSTD_LLM_API_KEY", "OPENAI_API_KEY")
    assert secret_registry.is_secret_key("llm.api_key") is True
    path = tmp_path / "config.json"
    _write_config(path, {"llm": {"api_key": "fake-llm-key-007", "enabled": True, "provider": "mock"}})
    cfg = ConfigManager(str(path))
    # 配置明文在读取侧兼容，但写入时必须加密落盘；env 覆盖不回写 config。
    assert secret_registry.resolve_secret(cfg, "llm.api_key") == "fake-llm-key-007"
    monkeypatch.setenv("PILOTSTD_LLM_API_KEY", "fake-env-llm-key-008")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key-009")
    assert secret_registry.resolve_secret(cfg, "llm.api_key") == "fake-env-llm-key-008"
    monkeypatch.delenv("PILOTSTD_LLM_API_KEY")
    assert secret_registry.resolve_secret(cfg, "llm.api_key") == "fake-openai-key-009"
    # 新明文经 ConfigManager 加密落盘，文件不出现明文；env 值不写入文件。
    cfg.set("llm.api_key", "fake-llm-key-010")
    cfg.save()
    raw_text = path.read_text(encoding="utf-8")
    assert "fake-llm-key-010" not in raw_text and "fake-openai-key-009" not in raw_text
    assert _read_raw(path)["llm"]["api_key"].startswith("gAAAAA")


def test_llm_settings_schema_masks_key_and_has_password_field(tmp_path, clean_secret_env):
    from docker.api.settings import TAB_SCOPES, get_settings
    from pilotstd.core.config.settings_schema import get_schema

    defs = {item["key"]: item for item in get_schema()}
    llm_keys = {
        "llm.enabled",
        "llm.provider",
        "llm.base_url",
        "llm.model",
        "llm.api_key",
        "llm.temperature",
        "llm.max_tokens",
        "llm.max_calls_per_day",
        "llm.max_tokens_per_day",
    }
    assert llm_keys <= set(defs)
    assert defs["llm.api_key"]["field_type"] == "password"
    assert all(defs[key]["tab"] == "llm" and defs[key]["scope"] == "server" for key in llm_keys)
    assert TAB_SCOPES["llm"] == "system-admin"
    path = tmp_path / "config.json"
    _write_config(path, {"llm": {"enabled": True, "provider": "openai_compatible", "api_key": "fake-llm-key-011"}})
    cfg = ConfigManager(str(path))
    mgr = MagicMock()
    mgr.cfg = cfg
    payload = get_settings.__wrapped__(request=MagicMock(), mgr=mgr)
    assert payload["llm"]["api_key"] == "***"
    assert payload["llm"]["enabled"] is True
    assert "llm.max_calls_per_day" in defs
    text = json.dumps(payload, ensure_ascii=False)
    assert "fake-llm-key-011" not in text


def test_llm_settings_write_admin_audits_without_plaintext(tmp_path, monkeypatch, clean_secret_env):
    path = tmp_path / "config.json"
    _write_config(path, {"llm": {"enabled": False, "provider": "mock"}})
    cfg = ConfigManager(str(path))
    audits: list[dict] = []
    monkeypatch.setattr("pilotstd.core.audit.write_audit", lambda **kw: audits.append(kw))
    client, login = _settings_client(monkeypatch, cfg)

    login("user")
    denied = client.put(
        "/api/settings",
        json={"llm": {"enabled": True, "api_key": "fake-llm-key-012"}},
    )
    assert denied.status_code == 403
    assert cfg.get("llm.api_key", "") == ""

    login("admin")
    ok = client.put(
        "/api/settings",
        json={
            "llm": {
                "enabled": True,
                "provider": "openai_compatible",
                "base_url": "https://api.example.com/v1",
                "model": "model-x",
                "api_key": "fake-llm-key-012",
                "max_calls_per_day": 7,
                "max_tokens_per_day": 12345,
            }
        },
    )
    assert ok.status_code == 200
    assert cfg.get("llm.api_key") == "fake-llm-key-012"
    assert cfg.get("llm.max_calls_per_day") == 7
    raw_text = path.read_text(encoding="utf-8")
    assert "fake-llm-key-012" not in raw_text
    assert _read_raw(path)["llm"]["api_key"].startswith("gAAAAA")
    masked = client.get("/api/settings")
    assert masked.status_code == 200
    assert masked.json()["llm"]["api_key"] == "***"
    assert "fake-llm-key-012" not in masked.text
    secret_audits = [a for a in audits if a.get("action") == "SETTINGS_SECRET_WRITE"]
    assert secret_audits
    detail = json.dumps(secret_audits[-1].get("detail"), ensure_ascii=False)
    assert "llm.api_key" in detail and "fake-llm-key-012" not in detail
    # 掩码/空串不修改已保存密钥；null 才清除。
    assert client.put("/api/settings", json={"llm": {"api_key": "***"}}).status_code == 200
    assert cfg.get("llm.api_key") == "fake-llm-key-012"
    assert client.put("/api/settings", json={"llm": {"api_key": None}}).status_code == 200
    assert cfg.get("llm.api_key", "") == ""


def test_g043_sensitive_routes_includes_settings_write(monkeypatch):
    from pathlib import Path

    scripts_dir = Path(__file__).resolve().parents[1] / "scripts"
    monkeypatch.syspath_prepend(str(scripts_dir))
    from check_sensitive_endpoint_audit import SENSITIVE_ROUTES

    assert "PUT /api/settings" in SENSITIVE_ROUTES
    assert "llm" in SENSITIVE_ROUTES["PUT /api/settings"].lower()
