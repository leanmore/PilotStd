# 模块：测试/收藏下载链阶段机脚本
"""收藏下载链阶段细分（D-02）：stage / stage_started_at / stage_finished_at。

覆盖：
1. v80 迁移补列 + 存量行按 status 回填阶段（幂等）；
2. `download_to_inbox` 各阶段写库：download → archive → index → done；
3. 失败出口保留"最后阶段"并写 `stage_finished_at`（能判断卡在哪一步）；
4. 复用已有文件路径直接落 done 阶段。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from pilotstd.core.db import Database


def _sql_calls(mock_db: MagicMock) -> list[str]:
    return [str(call.args[0]) if call.args else "" for call in mock_db.execute.call_args_list]


# ── 一、迁移补列与回填 ──


def test_migration_backfills_stage_from_status(tmp_path) -> None:
    from pilotstd.core.db._migrate_v80_pipeline_items import _migrate_v80_pipeline_items

    db = Database(str(tmp_path / "stage.db"))
    try:
        # 迁移回填只需 favorite_downloads 本表事实；测试最小库无父表行，关外键避免干扰
        db.execute("PRAGMA foreign_keys=OFF")
        # 构造 v78 形态的历史行（stage 为空）：迁移回填必须能从 status 推断阶段
        for index, status in enumerate(("downloading", "archiving", "done", "failed", "pending")):
            db.execute(
                "INSERT INTO favorite_downloads (favorite_id, record_id, status, created_at, updated_at)"
                " VALUES (?, ?, ?, '2026-11-01 00:00:00', '2026-11-01 00:00:00')",
                (index + 1, index + 1, status),
            )
        _migrate_v80_pipeline_items(db)
        rows = {
            row["status"]: row["stage"]
            for row in db.fetchall("SELECT status, stage FROM favorite_downloads")
        }
        assert rows["downloading"] == "download"
        assert rows["archiving"] == "archive"
        assert rows["done"] == "done"
        # failed/pending 无法唯一映射阶段 → 留空由读侧回退（不猜测）
        assert rows["failed"] == ""
        assert rows["pending"] == ""
        # done 行补结束时间
        done = db.fetchone("SELECT stage_finished_at FROM favorite_downloads WHERE status='done'")
        assert done["stage_finished_at"]
    finally:
        db.close_all()


# ── 二、download_to_inbox 阶段推进 ──


def _run_download(tmp_path, mock_db: MagicMock, fetch_result) -> None:
    """跑一遍 download_to_inbox（外部依赖全部 mock），db 用 MagicMock 捕获 SQL。"""
    from pilotstd.tasks.favorite_download import download_to_inbox

    mock_db.execute.return_value.fetchone.side_effect = [
        {"standard_number": "GB/T 1-2020"},
    ]
    mock_db.fetchone.return_value = {"standard_type": "NationalStd"}
    mock_mgr = MagicMock()
    mock_mgr.download_engine.fetch_bytes.return_value = fetch_result
    with patch("pilotstd.tasks.favorite_download.Database", return_value=mock_db), \
        patch("pilotstd.tasks.favorite_download.get_db_path", return_value=":memory:"), \
        patch("pilotstd.tasks.favorite_download._find_in_file_index", side_effect=[None, "/lib/GB/x.pdf"]), \
        patch("pilotstd.tasks.favorite_download._get_inbox_dir", return_value=tmp_path / "inbox"), \
        patch(
            "pilotstd.tasks.favorite_download._load_cached_query_result",
            return_value=MagicMock(hcno="ABC", is_adopted=False),
        ), \
        patch("pilotstd.tasks.favorite_download._archive_inbox_file", return_value=None), \
        patch("pilotstd.tasks.favorite_download._notify_download_started"), \
        patch("pilotstd.tasks.favorite_download._notify_download_complete"), \
        patch("pilotstd.tasks.favorite_download._notify_download_failed"), \
        patch("pilotstd.manager.facade.StandardManager", return_value=mock_mgr), \
        patch("time.sleep"):
        download_to_inbox(favorite_id=1, user_id=100, record_id=42)


def test_success_path_records_all_stages(tmp_path) -> None:
    mock_db = MagicMock()
    _run_download(tmp_path, mock_db, (b"%PDF-1.4 content", ""))
    sqls = "\n".join(_sql_calls(mock_db))

    assert "status = 'downloading', stage = 'download'" in sqls
    assert "stage_started_at = datetime('now')" in sqls
    assert "status = 'archiving', stage = 'archive'" in sqls
    assert "stage = 'index'" in sqls
    assert "status = 'done', stage = 'done'" in sqls
    assert "stage_finished_at = datetime('now')" in sqls


def test_failure_path_keeps_last_stage_and_finished_at(tmp_path) -> None:
    """下载失败（fetch 返回错误）：失败行要带"最后阶段 + 结束时间"，否则无法判断卡点。"""
    mock_db = MagicMock()
    _run_download(tmp_path, mock_db, (None, "connection reset by peer"))
    sqls = "\n".join(_sql_calls(mock_db))
    failed_sqls = [sql for sql in _sql_calls(mock_db) if "status = 'failed'" in sql]
    assert failed_sqls, "失败出口必须写 failed 状态"
    assert any("stage = CASE WHEN status = 'downloading' THEN 'download'" in sql for sql in failed_sqls)
    assert any("stage_finished_at = datetime('now')" in sql for sql in failed_sqls)
    # 失败也必须是"进入过下载阶段"之后
    assert "stage = 'download'" in sqls


# ── 三、复用已有文件 ──


def test_reuse_existing_file_marks_stage_done() -> None:
    from pilotstd.tasks.favorite_download import _reuse_existing_file

    mock_db = MagicMock()
    with patch("pilotstd.tasks.favorite_download._find_in_file_index", return_value="/lib/GB/x.pdf"), \
        patch("pilotstd.tasks.favorite_download._notify_download_complete"):
        reused = _reuse_existing_file(mock_db, favorite_id=1, standard_number="GB/T 1-2020", user_id=1, notify=False)
    assert reused is True
    sql = str(mock_db.execute.call_args.args[0])
    assert "status = 'done', stage = 'done'" in sql
    assert "stage_finished_at = datetime('now')" in sql
