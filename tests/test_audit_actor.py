# tests/test_audit_actor.py
"""AuditPort（V4）：Desktop actor provider 注入 + write_audit 旧签名兼容。

覆盖：
1. 注入 provider 后，`detail` 自动带 Windows 操作者字段（actor/actor_source/…）；
2. 调用方显式提供的 detail 字段优先，不被 provider 覆盖；
3. 未注入 provider（Web/服务端路径）行为与改造前一致：只有调用方 detail，user_id 走 ContextVar；
4. provider 异常不阻断业务（审计是旁路），且不带半成品字段；
5. `pilotstd/platform/desktop_operator.py` 身份探测与安装接线。
"""

from __future__ import annotations

import pytest

from pilotstd.core import audit
from pilotstd.core.db import Database


@pytest.fixture(autouse=True)
def _reset_actor_provider():
    """每个用例前后清空 provider，杜绝跨用例身份污染。"""
    audit.configure_actor_provider(None)
    yield
    audit.configure_actor_provider(None)


@pytest.fixture
def audit_db(tmp_path, monkeypatch):
    """把审计写入/读取重定向到已建表的临时库，返回库路径。"""
    db_path = str(tmp_path / "audit.db")
    Database(db_path).close()  # 建 schema
    monkeypatch.setattr(audit, "get_db_path", lambda: db_path)
    return db_path


class TestActorInjection:
    """Desktop 注入的本地操作者信息合并进 detail。"""

    def test_actor_fields_merged_into_detail(self, audit_db):
        audit.configure_actor_provider(
            lambda: {
                "actor": "alice",
                "actor_domain": "PC-01",
                "actor_source": "windows_account",
                "actor_privilege": "standard_user",
            }
        )
        audit.write_audit("ARCHIVE_MOVE", "desktop://archive", {"saved": 2})
        rows = audit.read_audit(limit=1)
        assert len(rows) == 1
        assert rows[0]["action"] == "ARCHIVE_MOVE"
        assert rows[0]["resource"] == "desktop://archive"
        detail = rows[0]["detail"]
        assert detail["saved"] == 2
        assert detail["actor"] == "alice"
        assert detail["actor_source"] == "windows_account"

    def test_explicit_detail_wins_over_provider(self, audit_db):
        audit.configure_actor_provider(lambda: {"actor": "provider-user"})
        audit.write_audit("CLEAN_EMPTY_DIRS", "desktop://cleanup", {"actor": "explicit-user"})
        detail = audit.read_audit(limit=1)[0]["detail"]
        assert detail["actor"] == "explicit-user"

    def test_worker_audit_without_actor_is_allowed(self, audit_db):
        audit.configure_actor_provider(None)
        audit.write_audit("BACKUP_CREATE", "desktop://backup/exit", {"result": "ok"})
        row = audit.read_audit(limit=1)[0]
        assert row["detail"] == {"result": "ok"}
        assert row["user_id"] is None

    def test_provider_exception_does_not_block_write(self, audit_db):
        def _boom() -> dict[str, str]:
            raise RuntimeError("identity probe down")

        audit.configure_actor_provider(_boom)
        audit.write_audit("UPDATE_REPLACE", "desktop://update", {"filename": "p.exe"})
        detail = audit.read_audit(limit=1)[0]["detail"]
        assert detail == {"filename": "p.exe"}  # 无半成品 actor 字段


class TestLegacySignature:
    """旧签名保持兼容（位置参数/关键字/显式 user_id）。"""

    def test_positional_and_user_id(self, audit_db):
        audit.write_audit("SETTINGS_WRITE", "PUT /api/settings", {"changed_keys": ["storage"]}, 7)
        row = audit.read_audit(limit=1)[0]
        assert row["user_id"] == 7
        assert row["detail"]["changed_keys"] == ["storage"]

    def test_defaults(self, audit_db):
        audit.write_audit("NOOP")
        row = audit.read_audit(limit=1)[0]
        assert row["resource"] == ""
        assert row["detail"] == {}


class TestDesktopOperator:
    """Windows 账户身份探测与安装。"""

    def test_detect_operator_fields(self):
        from pilotstd.platform.desktop_operator import detect_operator

        op = detect_operator()
        assert op.actor
        assert op.source == "windows_account"
        assert op.privilege in ("standard_user", "local_admin")
        detail = op.audit_detail()
        assert detail["actor"] == op.actor
        assert detail["actor_source"] == "windows_account"

    def test_install_actor_provider_wires_audit(self, audit_db):
        from pilotstd.platform.desktop_operator import DesktopOperator, install_actor_provider

        op = DesktopOperator(actor="bob", domain="PC-02", privilege="local_admin")
        installed = install_actor_provider(op)
        assert installed is op
        audit.write_audit("ARCHIVE_MOVE", "desktop://archive", {"saved": 1})
        detail = audit.read_audit(limit=1)[0]["detail"]
        assert detail["actor"] == "bob"
        assert detail["actor_domain"] == "PC-02"
        assert detail["actor_privilege"] == "local_admin"
