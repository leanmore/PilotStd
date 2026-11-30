"""C-01：通知日志 `level=` 只读筛选（历史回填值 vs 新数据真值口径）。

背景（颗粒度审计 C-01 / N-01）：v79 给 `notification_log` 加 `level` 列并落真实业务级别；
v79 之前的历史行是迁移时的**保守回填值**（多级别事件一律 `info`），不可当真实级别做
统计断言。本文件锁定：

1. `GET /api/notification/logs?level=` 是**只读**筛选，按落库 `level` 列精确匹配；
2. 不传 `level` 时 SQL 不追加该条件（旧行为零变化）；
3. 非法 level 值在 API 边界 422（不把脏值传进 SQL）。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import docker.api.notification_logs as logs_api
from pilotstd.core.notification._manager_ops import NotificationOps


class _FakeDb:
    """最小 DB 替身：只记录 SQL/参数并返回空结果。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple]] = []

    def fetchone(self, sql, params):
        self.calls.append((sql, tuple(params)))
        return {"cnt": 0}

    def fetchall(self, sql, params):
        self.calls.append((sql, tuple(params)))
        return []


def _ops() -> tuple[NotificationOps, _FakeDb]:
    db = _FakeDb()
    return NotificationOps(SimpleNamespace(_db=db)), db


def test_get_logs_level_filter_uses_stored_column() -> None:
    """level 过滤落在落库列上（`level = ?`，值走参数占位符）。"""
    ops, db = _ops()
    ops.get_logs(level="warning")
    count_sql, count_params = db.calls[0]
    assert "level = ?" in count_sql
    assert count_params == ("warning",)
    # total 与 items 共用同一 WHERE（筛选后条数不会对不上）
    list_sql, list_params = db.calls[1]
    assert "level = ?" in list_sql
    assert list_params[:1] == ("warning",)
    assert list_params[-2:] == (20, 0)


def test_get_logs_without_level_keeps_old_query() -> None:
    """不传 level：SQL 不含 level 条件（旧调用方行为零变化）。"""
    ops, db = _ops()
    ops.get_logs()
    assert all("level = ?" not in sql for sql, _ in db.calls)


def _client() -> tuple[TestClient, MagicMock]:
    app = FastAPI()
    app.include_router(logs_api.router)
    nmgr = MagicMock()
    nmgr.ops.get_logs.return_value = {"items": [], "total": 0, "page": 1, "size": 20}
    app.dependency_overrides[logs_api._get_notification_mgr] = lambda: nmgr
    app.dependency_overrides[logs_api._get_user_id] = lambda: 1
    return TestClient(app), nmgr


def test_api_passes_level_to_ops() -> None:
    """API 边界把合法 level 透传给 ops（只读筛选，不改任何权限/写路径）。"""
    client, nmgr = _client()
    resp = client.get("/api/notification/logs", params={"level": "warning"})
    assert resp.status_code == 200
    assert nmgr.ops.get_logs.call_args.kwargs["level"] == "warning"


def test_api_without_level_passes_none() -> None:
    """缺省不筛选：level=None 传给 ops（保持既有行为）。"""
    client, nmgr = _client()
    resp = client.get("/api/notification/logs")
    assert resp.status_code == 200
    assert nmgr.ops.get_logs.call_args.kwargs["level"] is None


@pytest.mark.parametrize("bad", ["fatal", "WARNING", "warn", "1"])
def test_api_rejects_invalid_level(bad: str) -> None:
    """非法 level 在 API 边界 422，不把脏值传进 SQL。"""
    client, nmgr = _client()
    resp = client.get("/api/notification/logs", params={"level": bad})
    assert resp.status_code == 422
    nmgr.ops.get_logs.assert_not_called()
