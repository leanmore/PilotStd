"""N-01：`notification_log.level` 落库、历史回填与日志 API 读列（2026-12-01）。

颗粒度审计 N-01：`notification_log` 无 level 列，`docker/api/notification_logs.py`
只能按"事件声明级别唯一 → 类别名映射 → info"反推；同一事件按分支产出
info/warning/error 时真实级别不可还原（生产 200 条抽样中 59 条 info 正文含失败措辞）。

本文件锁定三条：
1. v79 迁移：补列 + 按事件/类别语义保守回填（多级别事件回填 info）、幂等；
2. 写入端 `NotificationOps.log`：落 `msg.level`（空值按 info）；
3. 日志 API：**优先读列**，列缺失/为空时才回退事件规格派生。
"""

from __future__ import annotations

import sqlite3
from unittest.mock import MagicMock

import pytest

import docker.api.notification_logs as logs_api
from pilotstd.core.notification._manager_ops import NotificationOps


def _minimal_log_table(conn: sqlite3.Connection) -> None:
    """构造 v79 之前的 notification_log 最小形态（只有迁移会读的列）。

    先用**中性表名**建表再 RENAME：Schema 一致性门禁（`check_schema_consistency.py`）
    要求测试替身若以生产表名建表，列集必须与生产表完全一致；本用例只关心迁移逻辑，
    故意不建全 27 列，故走"中性名 + RENAME"的官方豁免路径。
    """
    conn.execute(
        "CREATE TABLE nl_v78_probe ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "event_type TEXT NOT NULL DEFAULT '', "
        "notify_event TEXT NOT NULL DEFAULT '', "
        "sent_at TEXT NOT NULL DEFAULT ''"
        ")"
    )
    conn.execute("ALTER TABLE nl_v78_probe RENAME TO notification_log")


class _Conn:
    """把 sqlite3 连接包成迁移函数需要的 fetchall/execute 接口。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def execute(self, sql: str, params: tuple = ()):  # noqa: ANN001
        cur = self._conn.execute(sql, params)
        self._conn.commit()
        return cur

    def fetchall(self, sql: str, params: tuple = ()):  # noqa: ANN001
        return self._conn.execute(sql, params).fetchall()


@pytest.fixture()
def legacy_conn() -> _Conn:
    """v78 形态的 notification_log 库（含各语义类别的历史行）。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    _minimal_log_table(conn)
    rows = [
        ("archive_failed", "", "2026-11-01T00:00:00"),
        ("security_alert", "", "2026-11-01T00:00:00"),
        # 聚合行：event_type 是类别名，语义在 notify_event
        ("batch_summary", "task_failure", "2026-11-01T00:00:00"),
        # 多级别事件：历史行无法还原分支 ⇒ 保守 info
        ("batch_query_summary", "batch_summary", "2026-11-01T00:00:00"),
        ("auto_backup", "", "2026-11-01T00:00:00"),
    ]
    conn.executemany(
        "INSERT INTO notification_log (event_type, notify_event, sent_at) VALUES (?, ?, ?)", rows
    )
    conn.commit()
    return _Conn(conn)


def _levels(conn: sqlite3.Connection) -> dict[str, str]:
    return {
        row["event_type"]: row["level"]
        for row in conn.execute("SELECT event_type, level FROM notification_log")
    }


def test_v79_adds_level_column_and_backfills_by_semantics(legacy_conn: _Conn) -> None:
    """补列 + 回填：唯一级别事件/类别走真实级别，多级别事件保守 info。"""
    from pilotstd.core.db._migrate_v79_notification_log_level import (
        _migrate_v79_notification_log_level,
    )

    _migrate_v79_notification_log_level(legacy_conn)
    cols = {row["name"]: row for row in legacy_conn.fetchall("PRAGMA table_info(notification_log)")}
    assert "level" in cols
    assert cols["level"]["dflt_value"] == "'info'"
    assert int(cols["level"]["notnull"]) == 1
    assert _levels(legacy_conn._conn) == {
        "archive_failed": "error",
        "security_alert": "warning",
        "batch_summary": "error",  # notify_event=task_failure ⇒ error
        "batch_query_summary": "info",  # 多级别事件：保守值，不可用于统计断言
        "auto_backup": "info",  # info/error 两分支事件：保守值
    }


def test_v79_is_idempotent_and_does_not_downgrade_stored_levels(legacy_conn: _Conn) -> None:
    """重入安全：已存在的非 info 值不被覆盖，第二遍无副作用。"""
    from pilotstd.core.db._migrate_v79_notification_log_level import (
        _migrate_v79_notification_log_level,
    )

    _migrate_v79_notification_log_level(legacy_conn)
    legacy_conn.execute(
        "UPDATE notification_log SET level='warning' WHERE event_type='archive_failed'"
    )
    _migrate_v79_notification_log_level(legacy_conn)  # 第二次
    assert _levels(legacy_conn._conn)["archive_failed"] == "warning", "不得把已有级别覆盖回 error"


def test_v79_new_rows_default_to_info(legacy_conn: _Conn) -> None:
    from pilotstd.core.db._migrate_v79_notification_log_level import (
        _migrate_v79_notification_log_level,
    )

    _migrate_v79_notification_log_level(legacy_conn)
    legacy_conn.execute(
        "INSERT INTO notification_log (event_type, sent_at) VALUES ('unknown_event', '2026-11-02')"
    )
    assert _levels(legacy_conn._conn)["unknown_event"] == "info"


def test_v79_skips_missing_table() -> None:
    """残库/最小测试夹具没有通知表时不得阻断启动（缺表跳过）。"""
    from pilotstd.core.db._migrate_v79_notification_log_level import (
        _migrate_v79_notification_log_level,
    )

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    _migrate_v79_notification_log_level(_Conn(conn))  # 不抛即可


def test_full_migration_chain_has_level_column(tmp_path) -> None:
    """真实迁移链（v2→v79）产出的 schema 必须有 level 列（TEXT NOT NULL DEFAULT 'info'）。"""
    from pilotstd.core.db import CURRENT_SCHEMA_VERSION, Database

    assert CURRENT_SCHEMA_VERSION >= 79
    db = Database(str(tmp_path / "chain.db"))
    try:
        row = db.fetchone("SELECT MAX(version) AS v FROM _schema_version")
        assert row is not None and row["v"] == CURRENT_SCHEMA_VERSION
        cols = {r["name"]: r for r in db.fetchall("PRAGMA table_info(notification_log)")}
        assert "level" in cols
        assert cols["level"]["type"] == "TEXT"
        assert int(cols["level"]["notnull"]) == 1
    finally:
        db.close()


class _FakeMgr:
    def __init__(self, db: MagicMock) -> None:
        self._db = db


def _log_params(msg) -> dict:  # noqa: ANN001

    db = MagicMock()
    NotificationOps(_FakeMgr(db)).log(
        "batch_query_summary", "wechat", msg, "success", "", "2026-12-01T00:00:00"
    )
    sql, params = db.execute.call_args[0]
    cols = [c.strip() for c in sql.split("(", 1)[1].split(")", 1)[0].split(",")]
    return dict(zip(cols, params))


def test_write_path_persists_message_level() -> None:
    """写入端落 `msg.level`：多级别事件的真实级别第一次可落库（此前恒无列可落）。"""
    from pilotstd.core.notification.channel import NotificationMessage

    row = _log_params(NotificationMessage(title="T", level="warning"))
    assert row["level"] == "warning"


def test_write_path_defaults_empty_level_to_info() -> None:
    from pilotstd.core.notification.channel import NotificationMessage

    msg = NotificationMessage(title="T")
    msg.level = ""  # 防御：非构建器路径可能没有显式级别
    assert _log_params(msg)["level"] == "info"


# ── 日志 API：列优先、规格派生兜底 ───────────────────────────────────────────


def _api_items(monkeypatch, rows: list[dict]) -> list[dict]:  # noqa: ANN001
    monkeypatch.setattr(logs_api, "get_current_role", lambda request: "admin")
    nmgr = MagicMock()
    nmgr.ops.get_logs.return_value = {"items": rows, "total": len(rows), "page": 1, "size": 20}
    nmgr._cfg.get.return_value = []
    result = logs_api.get_logs(
        request=MagicMock(),
        page=1,
        page_size=20,
        channel=None,
        status=None,
        start_date=None,
        end_date=None,
        is_read=None,
        all=True,
        user_id=None,
        nmgr=nmgr,
        current_user=1,
    )
    return result["items"]


def _row(**overrides) -> dict:
    row = {
        "id": 1,
        "event_type": "archive_complete",
        "channel": "wechat",
        "title": "归档完成：本批 3 个标准",
        "body": "本批 3 个标准",
        "standard_number": None,
        "status": "success",
        "error_msg": None,
        "sent_at": "2026-12-01T00:00:00",
        "is_read": 0,
        "failed_items": "[]",
        "notify_event": "batch_summary",
        "task_context": "",
    }
    row.update(overrides)
    return row


def test_api_reads_stored_level_over_event_derivation(monkeypatch) -> None:
    """归档事件旧口径会被派生为 info；有列时必须返回列里真实的 warning。"""
    items = _api_items(monkeypatch, [_row(level="warning")])
    assert items[0]["level"] == "warning"


def test_api_falls_back_when_level_column_missing(monkeypatch) -> None:
    """旧库/最小夹具没有 level 列（或空值）⇒ 回退事件规格派生。"""
    items = _api_items(monkeypatch, [_row(event_type="security_alert", notify_event="")])
    assert items[0]["level"] == "warning"


def test_level_of_prefers_stored_value() -> None:
    assert logs_api._level_of({"event_type": "archive_complete", "level": "error"}) == "error"
    assert logs_api._level_of({"event_type": "task_failure", "level": ""}) == "error"
    assert logs_api._level_of({"event_type": "totally_unknown"}) == "info"
