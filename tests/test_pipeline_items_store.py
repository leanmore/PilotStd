# 模块：测试/管道逐条存储脚本
"""`pipeline_items` 子表 + v80 迁移契约（颗粒度审计批次3）。

覆盖：
1. v80 注册/schema 版本/幂等（重复执行不炸、不重复插）；
2. 表结构：唯一键 `(run_id, standard_number)`；
3. `PipelineItemStore`：状态推进、阶段历史、原因清空、批级汇总/partial；
4. 分页/过滤契约：`total` 为过滤后行数、`by_status` 为整次运行分布；
5. 失败不阻断主链路：脏 run_id/无条目等边界不抛异常。
"""

from __future__ import annotations

import pytest

from pilotstd.core.db import CURRENT_SCHEMA_VERSION, MIGRATIONS, Database
from pilotstd.core.db._migrate_v80_pipeline_items import _migrate_v80_pipeline_items
from pilotstd.task.pipeline_items import PipelineItemStore


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    """模块级真实库：跑完整迁移链（含 v80）。"""
    path = tmp_path_factory.mktemp("v80") / "items.db"
    database = Database(str(path))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture()
def store(db: Database) -> PipelineItemStore:
    """独立 run_id 的 store，避免用例间状态串扰。"""
    return PipelineItemStore(db)


# ── 一、v80 迁移 ──


def test_v80_registered_and_schema_version() -> None:
    assert MIGRATIONS[80] is _migrate_v80_pipeline_items
    assert CURRENT_SCHEMA_VERSION >= 80


def test_pipeline_items_table_created(db: Database) -> None:
    tables = {row["name"] for row in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "pipeline_items" in tables
    columns = {row["name"] for row in db.fetchall("PRAGMA table_info(pipeline_items)")}
    assert {
        "run_id",
        "standard_number",
        "standard_name",
        "status",
        "stage",
        "reason_code",
        "reason",
        "duration_ms",
        "stage_history",
        "created_at",
        "updated_at",
    } <= columns


def test_favorite_downloads_stage_columns_added(db: Database) -> None:
    """D-02：收藏下载链补 stage/stage_started_at/stage_finished_at 三列。"""
    columns = {row["name"] for row in db.fetchall("PRAGMA table_info(favorite_downloads)")}
    assert {"stage", "stage_started_at", "stage_finished_at"} <= columns


def test_migration_is_idempotent(db: Database) -> None:
    """重复执行迁移：不抛异常、不破坏已有行、不重复建表。"""
    rows_before = db.fetchall("SELECT COUNT(*) AS cnt FROM pipeline_items")[0]["cnt"]
    _migrate_v80_pipeline_items(db)
    _migrate_v80_pipeline_items(db)
    rows_after = db.fetchall("SELECT COUNT(*) AS cnt FROM pipeline_items")[0]["cnt"]
    assert rows_before == rows_after


def test_pipeline_items_unique_per_run_and_number(store: PipelineItemStore, db: Database) -> None:
    store.mark("run-uniq", "GB/T 1-2020", "found")
    store.mark("run-uniq", "GB/T 1-2020", "downloaded")
    rows = db.fetchall("SELECT * FROM pipeline_items WHERE run_id=?", ("run-uniq",))
    assert len(rows) == 1
    assert rows[0]["status"] == "downloaded"
    # 不同 run 同一标准号 = 两行（每次运行独立事实）
    store.mark("run-uniq-2", "GB/T 1-2020", "found")
    assert db.fetchall("SELECT * FROM pipeline_items WHERE standard_number=?", ("GB/T 1-2020",)).__len__() >= 2


# ── 二、状态推进 ──


def test_mark_records_stage_history_and_duration(store: PipelineItemStore) -> None:
    run_id = "run-history"
    store.mark(run_id, "GB/T 2-2020", "querying")
    store.mark(run_id, "GB/T 2-2020", "found", standard_name="甲标准")
    store.mark(run_id, "GB/T 2-2020", "downloading")
    store.mark(run_id, "GB/T 2-2020", "downloaded", duration_ms=1500)
    item = store.list_items(run_id)["items"][0]
    assert item["status"] == "downloaded"
    assert item["standard_name"] == "甲标准"  # 空名不覆盖已有名称
    assert item["duration_ms"] == 1500
    stages = [entry["stage"] for entry in item["stage_history"]]
    assert stages == ["query", "query", "download", "download"]
    statuses = [entry["status"] for entry in item["stage_history"]]
    assert statuses == ["querying", "found", "downloading", "downloaded"]
    assert item["stage_history"][-1]["duration_ms"] == 1500


def test_success_transition_clears_previous_failure_reason(store: PipelineItemStore) -> None:
    """失败后重试成功不得继续显示旧失败原因（页面会误导用户）。"""
    run_id = "run-clear"
    store.mark(run_id, "GB/T 3-2020", "failed", reason_code="network", reason="网络异常")
    assert store.list_items(run_id)["items"][0]["reason_code"] == "network"
    store.mark(run_id, "GB/T 3-2020", "downloaded")
    item = store.list_items(run_id)["items"][0]
    assert item["status"] == "downloaded"
    assert item["reason_code"] == ""
    assert item["reason"] == ""


def test_skip_keeps_reason_code(store: PipelineItemStore) -> None:
    """跳过是业务终态，原因（如 adopted）必须保留，否则用户不知道为何没下载。"""
    run_id = "run-skip"
    store.mark(run_id, "GB/T 4-2020", "skipped", reason_code="adopted", reason="采标受限")
    item = store.list_items(run_id)["items"][0]
    assert item["reason_code"] == "adopted"
    assert item["reason"] == "采标受限"


def test_stage_history_is_capped(store: PipelineItemStore) -> None:
    """阶段历史保留上限 24 条，避免重试/续跑把行撑爆。"""
    run_id = "run-cap"
    for _ in range(40):
        store.mark(run_id, "GB/T 5-2020", "failed", reason_code="other")
    item = store.list_items(run_id)["items"][0]
    assert len(item["stage_history"]) == 24


# ── 三、批级汇总（D-05）──


def test_summary_partial_and_distribution(store: PipelineItemStore) -> None:
    run_id = "run-partial"
    store.mark(run_id, "GB/T 10-2020", "archived")
    store.mark(run_id, "GB/T 11-2020", "archived")
    store.mark(run_id, "GB/T 12-2020", "failed", reason_code="permission")
    store.mark(run_id, "GB/T 13-2020", "skipped")
    summary = store.summary(run_id)
    assert summary["total"] == 4
    assert summary["succeeded"] == 2
    assert summary["failed"] == 1
    assert summary["skipped"] == 1
    assert summary["batch_status"] == "partial"
    # 分布固定含全部状态键（前端按枚举渲染，不依赖"出现过的键"）
    assert set(summary["by_status"]) >= {"pending", "failed", "archived"}
    assert summary["by_status"]["not_found"] == 0


def test_summary_all_failed_is_failed(store: PipelineItemStore) -> None:
    run_id = "run-allfailed"
    store.mark(run_id, "GB/T 20-2020", "failed", reason_code="other")
    store.mark(run_id, "GB/T 21-2020", "failed", reason_code="other")
    assert store.summary(run_id)["batch_status"] == "failed"


def test_summary_no_items_is_completed(store: PipelineItemStore) -> None:
    assert store.summary("run-empty")["batch_status"] == "completed"


# ── 四、分页/过滤 ──


def test_list_items_pagination_and_status_filter(store: PipelineItemStore) -> None:
    run_id = "run-page"
    for index in range(7):
        store.mark(run_id, f"GB/T 30{index}-2020", "archived")
    store.mark(run_id, "GB/T 309-2020", "failed", reason_code="move_error")

    page = store.list_items(run_id, limit=3, offset=0)
    assert page["total"] == 8
    assert page["run_total"] == 8
    assert len(page["items"]) == 3

    filtered = store.list_items(run_id, status="failed")
    assert filtered["total"] == 1
    assert filtered["items"][0]["standard_number"] == "GB/T 309-2020"
    # by_status 是整次运行口径，不受过滤影响
    assert filtered["by_status"]["archived"] == 7
    assert filtered["run_total"] == 8


def test_list_items_limit_is_clamped(store: PipelineItemStore) -> None:
    """limit 上限 500 / 下限 1：防止一次拉爆内存或返回空页。"""
    assert store.list_items("run-x", limit=0)["limit"] == 1
    assert store.list_items("run-x", limit=100000)["limit"] == 500


# ── 五、失败不阻断 ──


def test_mark_ignores_empty_keys(store: PipelineItemStore) -> None:
    """空 run_id/标准号直接忽略（调用方失败出口不必再包 try）。"""
    store.mark("", "GB/T 1-2020", "found")
    store.mark("run-y", "", "found")
    assert store.list_items("run-y")["run_total"] == 0


def test_mark_swallows_db_errors() -> None:
    """写状态失败只记日志：可观测性缺陷不能反过来搞挂下载/归档主流程。"""

    class _BrokenDB:
        def execute(self, *args, **kwargs):
            raise RuntimeError("db is broken")

        def fetchone(self, *args, **kwargs):
            raise RuntimeError("db is broken")

        def fetchall(self, *args, **kwargs):
            raise RuntimeError("db is broken")

    broken = PipelineItemStore(_BrokenDB())
    broken.mark("run-z", "GB/T 1-2020", "found")  # 不抛
    assert broken.summary("run-z")["total"] == 0
    assert broken.list_items("run-z")["items"] == []


def test_delete_run_items(store: PipelineItemStore) -> None:
    run_id = "run-del"
    store.mark(run_id, "GB/T 40-2020", "found")
    assert store.delete_run_items(run_id) == 1
    assert store.summary(run_id)["total"] == 0
