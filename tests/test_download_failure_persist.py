# 模块：测试/下载失败分类落库脚本
"""D-03 取证子项：失败行 `reason_code` 落库覆盖率 100%（代码侧保证，不依赖生产库）。

审计背景：生产 `task_queue` 6 条失败下载行 `reason_code` 全为空串，怀疑分类功能上线前旧行；
本测试锁定**代码顺序**——引擎统一走 `_persist_task()`（先 `prepare_task_for_persist()` 打标，
再 `persist()`），并断言成功/跳过不会被误打失败分类。
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pilotstd.core.db import Database
from pilotstd.download.engine import DownloadEngine
from pilotstd.download.failure_queue import prepare_task_for_persist
from pilotstd.download.models import ADOPTED_SKIP_MESSAGE, DownloadStatus, DownloadTask


@pytest.fixture()
def db(tmp_path) -> Database:
    database = Database(str(tmp_path / "tasks.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture()
def engine(tmp_path, db) -> DownloadEngine:
    return DownloadEngine(
        adapters=[],
        session_manager=MagicMock(),
        save_root=str(tmp_path / "downloads"),
        db=db,
    )


def _persisted(db: Database, standard_number: str) -> dict:
    row = db.fetchone(
        "SELECT result_json, status FROM task_queue WHERE task_type='download' AND result_json LIKE ?",
        (f"%{standard_number}%",),
    )
    assert row is not None, f"{standard_number} 未落库"
    return json.loads(row["result_json"])


# ── 一、分类器：失败必得非空 reason_code ──


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("非国标标准（代号=AQ/T），无下载适配器", "no_adapter"),
        ("无法获取下载标识(hcno): GB/T 1-2020", "requires_hcno"),
        ("网络异常: connection reset by peer", "network"),
        ("viewGb HTTP 404", "not_found"),
        ("验证码失败：会话未通过", "auth"),
        ("完全无法归类的怪错误", "other"),
    ],
)
def test_failed_task_always_gets_reason_code(message: str, expected: str) -> None:
    task = DownloadTask(standard_number="GB/T 1-2020", status=DownloadStatus.FAILED, error_message=message)
    prepare_task_for_persist(task)
    assert task.reason_code == expected
    assert task.reason_code in {
        "no_adapter",
        "requires_hcno",
        "adopted",
        "network",
        "auth",
        "not_found",
        "other",
    }


def test_success_and_skip_have_empty_reason_code() -> None:
    success = DownloadTask(standard_number="GB/T 1-2020", status=DownloadStatus.SUCCESS)
    prepare_task_for_persist(success)
    assert success.reason_code == ""
    assert success.next_retry_at == ""

    skipped = DownloadTask(
        standard_number="GB/T 2-2020",
        status=DownloadStatus.SKIPPED,
        error_message=ADOPTED_SKIP_MESSAGE,
    )
    prepare_task_for_persist(skipped)
    assert skipped.reason_code == "adopted"
    assert skipped.next_retry_at == ""


# ── 二、引擎落库顺序：失败行 reason_code 非空 ──


def test_engine_persist_failed_row_has_reason_code(engine: DownloadEngine, db: Database) -> None:
    task = DownloadTask(
        standard_number="GB/T 9-2020",
        status=DownloadStatus.FAILED,
        error_message="非国标标准（代号=AQ/T），无下载适配器",
    )
    engine._persist_task(task)
    payload = _persisted(db, "GB/T 9-2020")
    assert payload["reason_code"] == "no_adapter"
    assert payload["retryable"] is False


def test_engine_persist_retryable_failure_queues_backoff(engine: DownloadEngine, db: Database) -> None:
    task = DownloadTask(
        standard_number="GB/T 10-2020",
        status=DownloadStatus.FAILED,
        error_message="网络异常，将重试: connection reset",
    )
    engine._persist_task(task)
    payload = _persisted(db, "GB/T 10-2020")
    assert payload["reason_code"] == "network"
    assert payload["retryable"] is True
    assert payload["next_retry_at"]  # 可重试原因必须有退避时间


def test_engine_persist_success_row_has_no_reason(engine: DownloadEngine, db: Database) -> None:
    task = DownloadTask(standard_number="GB/T 11-2020", status=DownloadStatus.SUCCESS, saved_path="/lib/x.pdf")
    engine._persist_task(task)
    payload = _persisted(db, "GB/T 11-2020")
    assert payload["reason_code"] == ""
    assert payload["retryable"] is False


def test_manual_persist_without_classification_is_the_only_gap(engine: DownloadEngine, db: Database) -> None:
    """反证：绕过 `_persist_task()` 直接 store.persist 才会落空 reason_code。

    这就是 D-03 的根因形态（旧调用方顺序错），现在引擎已统一收口；本测试作为回归锚点，
    若将来有人在失败分支直接 `self._task_store.persist(task)`，覆盖率断言仍绿而此用例暴露设计裂口。
    """
    from pilotstd.download.task_store import DownloadTaskStore

    task = DownloadTask(
        standard_number="GB/T 12-2020",
        status=DownloadStatus.FAILED,
        error_message="网络异常: connection reset",
    )
    DownloadTaskStore(db).persist(task)  # 故意跳过 prepare_task_for_persist
    payload = _persisted(db, "GB/T 12-2020")
    assert payload["reason_code"] == ""

    # 走统一出口后分类补齐（同一行被覆盖）
    engine._persist_task(task)
    assert _persisted(db, "GB/T 12-2020")["reason_code"] == "network"
