# 模块：测试/下载失败 API 契约脚本
"""`GET /api/download/failures` 与 `POST /api/download/failures/retry` 契约。

覆盖（推荐#6，2026-11-29）：
1. 只读失败统计：按 reason 分组计数（固定枚举形状）+ 最近明细 + reason 过滤；
2. 参数边界：limit 越界 422、未知 reason 422、空 task_ids 422、超量 400；
3. 鉴权：两个端点均 admin-only（普通用户/匿名 403）；
4. 写端点审计：admin 成功重试写 `DOWNLOAD_RETRY_FAILURES` 审计；
5. 下载端点结果新增 `reason_code` / `retryable` 字段（默认值向后兼容）。
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from docker.api import download as download_api
from docker.manager import get_manager_dep
from pilotstd.core.db import Database
from pilotstd.download.engine import DownloadEngine
from pilotstd.download.failures import ALL_REASONS, REASON_NETWORK, REASON_NO_ADAPTER
from pilotstd.download.models import DownloadStatus, DownloadTask
from pilotstd.download.session import SessionManager
from tests._auth_helpers import admin_cookies, user_cookies


class _Env(SimpleNamespace):
    """测试环境：真实迁移库 + 真实引擎（下载执行被 mock）。"""

    def seed(self, number: str, message: str, source_site: str = "openstd_download") -> DownloadTask:
        task = DownloadTask(
            standard_number=number,
            source_site=source_site,
            status=DownloadStatus.FAILED,
            error_message=message,
        )
        self.engine._persist_task(task)
        return task


@pytest.fixture()
def env(tmp_path):
    db = Database(str(tmp_path / "api.db"))
    engine = DownloadEngine(
        [], SessionManager(min_delay=0.0, max_delay=0.0), save_root=str(tmp_path), db=db
    )
    mgr = SimpleNamespace(db=db, download_engine=engine)
    app = FastAPI()
    app.include_router(download_api.router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    namespace = _Env(client=TestClient(app, cookies=admin_cookies()), db=db, engine=engine, app=app)
    try:
        yield namespace
    finally:
        app.dependency_overrides.clear()
        db.close_all()


def _task_id(env: _Env, number: str) -> str:
    row = env.db.fetchone(
        "SELECT task_id FROM task_queue WHERE task_type='download' AND result_json LIKE ?",
        (f"%{number}%",),
    )
    assert row is not None
    return str(row["task_id"])


# ── 只读失败统计 ──


def test_failures_groups_counts_and_recent(env: _Env) -> None:
    env.seed("GB/T 1-2020", "connection reset by peer")
    env.seed("GB/T 2-2020", "Read timed out")
    env.seed("AQ/T 9-2019", "非国标标准（代号=AQ/T），无下载适配器")

    resp = env.client.get("/api/download/failures", params={"limit": 10})

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3
    assert set(body["counts"]) == set(ALL_REASONS), "counts 固定含全部枚举键"
    assert body["counts"][REASON_NETWORK] == 2
    assert body["counts"][REASON_NO_ADAPTER] == 1
    assert len(body["recent"]) == 3
    reasons = {item["reason"] for item in body["recent"]}
    assert reasons == {REASON_NETWORK, REASON_NO_ADAPTER}
    item = next(it for it in body["recent"] if it["reason"] == REASON_NETWORK)
    assert item["reason_text"] and item["reason_text"] != item["reason"]
    assert item["retryable"] is True
    assert item["task_id"].startswith("download:")
    non_retryable = next(it for it in body["recent"] if it["reason"] == REASON_NO_ADAPTER)
    assert non_retryable["retryable"] is False
    assert non_retryable["next_retry_at"] == ""


def test_failures_reason_filter_only_affects_recent(env: _Env) -> None:
    env.seed("GB/T 1-2020", "connection reset by peer")
    env.seed("AQ/T 9-2019", "非国标标准（代号=AQ/T），无下载适配器")

    body = env.client.get("/api/download/failures", params={"reason": REASON_NETWORK}).json()

    assert body["counts"][REASON_NETWORK] == 1, "counts 始终全局口径"
    assert body["counts"][REASON_NO_ADAPTER] == 1
    assert len(body["recent"]) == 1
    assert body["recent"][0]["reason"] == REASON_NETWORK


def test_failures_rejects_unknown_reason(env: _Env) -> None:
    resp = env.client.get("/api/download/failures", params={"reason": "made_up"})
    assert resp.status_code == 422


def test_failures_rejects_out_of_range_limit(env: _Env) -> None:
    assert env.client.get("/api/download/failures", params={"limit": 0}).status_code == 422
    assert env.client.get("/api/download/failures", params={"limit": 201}).status_code == 422


# ── 鉴权（admin-only）──


def test_failures_requires_admin(env: _Env) -> None:
    user_client = TestClient(env.app, cookies=user_cookies())
    assert user_client.get("/api/download/failures").status_code == 403
    anonymous = TestClient(env.app)
    assert anonymous.get("/api/download/failures").status_code == 403


def test_retry_requires_admin(env: _Env) -> None:
    env.seed("GB/T 1-2020", "connection reset by peer")
    env.engine.download_batch = MagicMock()
    user_client = TestClient(env.app, cookies=user_cookies())
    resp = user_client.post("/api/download/failures/retry", json={"task_ids": ["download:x"]})
    assert resp.status_code == 403
    env.engine.download_batch.assert_not_called()


# ── 写端点：参数边界 + 执行 + 审计 ──


def test_retry_runs_matching_failed_task_and_audits(env: _Env) -> None:
    env.seed("GB/T 1-2020", "connection reset by peer")
    task_id = _task_id(env, "GB/T 1-2020")
    done = DownloadTask(
        standard_number="GB/T 1-2020",
        status=DownloadStatus.SUCCESS,
        saved_path="/tmp/GB_T_1-2020.pdf",
        reason_code="",
        retryable=False,
    )
    env.engine.download_batch = MagicMock(return_value=([done], SimpleNamespace(total=1)))

    with patch.object(download_api, "write_audit") as audit:
        resp = env.client.post("/api/download/failures/retry", json={"task_ids": [task_id]})

    assert resp.status_code == 200
    body = resp.json()
    assert body["retried"] == 1
    assert body["results"][0]["status"] == "success"
    assert body["results"][0]["reason_code"] == ""
    # 执行的是重置过预算的失败行
    tasks = env.engine.download_batch.call_args[0][0]
    assert tasks[0].standard_number == "GB/T 1-2020"
    assert tasks[0].retry_count == 0 and tasks[0].queue_attempts == 0
    # 写端点审计
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "DOWNLOAD_RETRY_FAILURES"
    assert audit.call_args.kwargs["resource"] == "/api/download/failures/retry"
    assert audit.call_args.kwargs["detail"]["retried"] == 1


def test_retry_unknown_task_ids_is_noop(env: _Env) -> None:
    env.engine.download_batch = MagicMock()
    with patch.object(download_api, "write_audit") as audit:
        resp = env.client.post("/api/download/failures/retry", json={"task_ids": ["download:missing"]})
    assert resp.status_code == 200
    assert resp.json()["retried"] == 0
    env.engine.download_batch.assert_not_called()
    audit.assert_called_once()


def test_retry_rejects_empty_task_ids(env: _Env) -> None:
    resp = env.client.post("/api/download/failures/retry", json={"task_ids": ["  "]})
    assert resp.status_code == 422


def test_retry_rejects_too_many_task_ids(env: _Env) -> None:
    ids = [f"download:{index}" for index in range(51)]
    resp = env.client.post("/api/download/failures/retry", json={"task_ids": ids})
    assert resp.status_code == 400


# ── 下载端点结果字段（向后兼容的默认值）──


def test_download_result_item_has_failure_fields_by_default() -> None:
    """旧调用方拿到的 `reason_code` / `retryable` 默认空/False，不改变既有契约。"""
    item = download_api.DownloadResultItem(
        standard_number="GB/T 1-2020", standard_name="x", status="success", saved_path=""
    )
    assert item.reason_code == ""
    assert item.retryable is False


def test_result_item_tolerates_mock_task_without_failure_fields() -> None:
    """回归：测试替身（MagicMock）没有 reason_code/retryable 时不得把 mock 对象透传进响应。

    2026-11-29 实测：`getattr(mock, "reason_code", "")` 返回 MagicMock（truthy），
    直接进 Pydantic 触发 ResponseValidationError → 既有 `test_docker_api` 下载用例 500。
    """
    task = MagicMock()
    task.standard_number = "GB/T 1-2020"
    task.query_result = None
    task.status.value = "failed"
    task.saved_path = ""
    task.error_message = "boom"

    item = download_api._result_item(task)

    assert item["reason_code"] == ""
    assert item["retryable"] is False
