"""V4-10：任务时间戳为 NULL 时 /api/tasks 不得 500，空值返回空串。"""

from __future__ import annotations

from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api.tasks import router as tasks_router
from docker.auth import get_current_user_id
from docker.manager import get_manager_dep
from tests._auth_helpers import admin_cookies


def _client(row: dict) -> TestClient:
    mq = MagicMock()
    mq.get_all.return_value = [row]
    mgr = MagicMock()
    mgr.task_queue = mq

    app = FastAPI()
    app.include_router(tasks_router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    app.dependency_overrides[get_current_user_id] = lambda: 1
    return TestClient(app, cookies=admin_cookies(), raise_server_exceptions=False)


def _row(**overrides):
    base = {
        "task_id": "t-null",
        "task_type": "download",
        "status": "running",
        "total_items": 1,
        "completed_items": 0,
        "failed_items": 0,
        "retry_count": 0,
        "max_retries": 3,
        "queue_name": "default",
        "error_log": "",
        "result_json": "",
        "created_at": "2026-12-13 01:00:00",
        "started_at": None,
        "finished_at": None,
    }
    base.update(overrides)
    return base


def test_tasks_list_tolerates_null_timestamps() -> None:
    r = _client(_row()).get("/api/tasks")

    assert r.status_code == 200, r.text
    item = r.json()["items"][0]
    assert item["started_at"] == ""
    assert item["finished_at"] == ""


def test_tasks_list_keeps_real_timestamps() -> None:
    r = _client(
        _row(started_at="2026-12-13 01:01:00", finished_at="2026-12-13 01:02:00")
    ).get("/api/tasks")

    assert r.status_code == 200
    item = r.json()["items"][0]
    assert item["started_at"] == "2026-12-13 01:01:00"
    assert item["finished_at"] == "2026-12-13 01:02:00"


def test_task_item_timestamp_fields_stay_str() -> None:
    from docker.api.tasks import TaskItem

    assert TaskItem.model_fields["started_at"].annotation is str
    assert TaskItem.model_fields["finished_at"].annotation is str
