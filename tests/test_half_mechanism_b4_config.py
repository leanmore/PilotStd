# tests/test_half_mechanism_b4_config.py
"""B4 反例测试：配置版本终态 + 显式保存审计（配置链 Web/core/Win）。"""

from __future__ import annotations

import json

from pilotstd.core.config.manager import CONFIG_SCHEMA_VERSION, ConfigManager
from pilotstd.core.db import Database


def test_config_version_is_written_and_stable(tmp_path) -> None:
    """配置必须有版本终态：首次保存写 meta.config_version，重载不重复迁移。"""
    cfg_path = tmp_path / "config.json"
    cfg = ConfigManager(str(cfg_path))
    cfg.set("appearance.theme", "dark")
    cfg.save()

    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    assert data["meta"]["config_version"] == CONFIG_SCHEMA_VERSION
    assert data["meta"].get("last_migrated_at")

    migrated_at = data["meta"]["last_migrated_at"]
    reloaded = ConfigManager(str(cfg_path))
    assert reloaded.config_version == CONFIG_SCHEMA_VERSION
    data2 = json.loads(cfg_path.read_text(encoding="utf-8"))
    # 版本已是最新：重载不应再次改写迁移时间
    assert data2["meta"]["last_migrated_at"] == migrated_at


def test_explicit_save_writes_audit(tmp_path, monkeypatch) -> None:
    """Win 设置页的显式保存必须写 SETTINGS_WRITE 审计。"""
    db_path = str(tmp_path / "b4_config.db")
    # 先建 ConfigManager 以生成 .fernet_key（Database 迁移可能种子加密凭证）
    cfg = ConfigManager(str(tmp_path / "config.json"))
    db = Database(db_path)
    monkeypatch.setattr("pilotstd.core.config.get_db_path", lambda: db_path)
    monkeypatch.setattr("pilotstd.core.config.paths.get_db_path", lambda: db_path)
    cfg.set("appearance.theme", "dark")

    cfg.save(audit=True)

    row = db.fetchone("SELECT action, detail FROM audit_logs WHERE action='SETTINGS_WRITE'")
    assert row is not None
    assert "config_manager" in row["detail"]
    db.close_all()
