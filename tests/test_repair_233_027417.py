"""0.274.17 PR6：233 漂移定点修复（232 pending 缺件 + 1 收藏停滞）。

用**真实迁移库**（`Database` 自动跑迁移链），只造数据、不 mock 判定口径：

- 干跑：232/1、漂移 233→0（预测），库内零变更；
- 应用：232/1、行不删、审计两条、收藏保持 `abandoned` + `no_adapter_for_type`；
- 幂等：第二次应用 0/0、不新增审计、漂移保持 0；
- 严格审计：审计落点写失败 → 抛 `AuditWriteError` 且两组都不更新；
- 只碰目标收藏行：其它非终态行即使落库也不改。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from pilotstd.core.db import Database
from pilotstd.manager.repair_233 import (
    AUDIT_ACTION_FAVORITE,
    AUDIT_ACTION_PENDING,
    FAVORITE_REASON_CODE,
    AuditWriteError,
    apply_233,
    preview_233,
)
from pilotstd.monitor.reconcile_checks import (
    GROUP_FAVORITE_STALE,
    GROUP_PENDING_MISSING_UNMARKED,
)

PENDING_TOTAL = 232
FAVORITE_ID = 123
OTHER_FAVORITE_ID = 456


def _make_db(tmp_path) -> Database:
    """建真实迁移库（空库自带 pending_lookup / favorite_downloads / audit_logs）。"""
    return Database(str(tmp_path / "pilotstd.db"))


def _seed_pending(db: Database, tmp_path, count: int = PENDING_TOTAL) -> list[int]:
    """造 count 行 pending：file_path 非空、文件不存在、reason 为空；返回行编号。"""
    missing_dir = tmp_path / "missing_standards"  # 只拼路径，不创建目录
    rows = [(f"GB/T {i:05d}-2020", str(missing_dir / f"std_{i:05d}.pdf")) for i in range(1, count + 1)]
    db.executemany(
        "INSERT INTO pending_lookup (standard_number, file_path, status, reason) VALUES (?, ?, 'pending', '')",
        rows,
    )
    return [int(row["id"]) for row in db.fetchall("SELECT id FROM pending_lookup ORDER BY id")]


def _seed_favorite(
    db: Database,
    *,
    favorite_id: int = FAVORITE_ID,
    status: str = "failed",
    updated_at: str = "2020-01-01T00:00:00",
) -> None:
    """造一条 user_favorites + favorite_downloads（满足外键），updated_at 可指定。"""
    user = db.fetchone("SELECT id FROM users ORDER BY id LIMIT 1")
    if user is None:
        db.execute("INSERT INTO users (username, password_hash, salt) VALUES ('t', 'h', 's')")
        user = db.fetchone("SELECT id FROM users ORDER BY id LIMIT 1")
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at)"
        " VALUES ('s', ?, 'GB/T 1234-2020', datetime('now'))",
        (f"pid-{favorite_id}",),
    )
    record = db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")
    db.execute(
        "INSERT INTO user_favorites (user_id, record_id, status) VALUES (?, ?, 'pending')",
        (int(user["id"]), int(record["id"])),
    )
    favorite = db.fetchone("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1")
    db.execute(
        "INSERT INTO favorite_downloads (id, favorite_id, record_id, user_id, status, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (favorite_id, int(favorite["id"]), int(record["id"]), int(user["id"]), status, updated_at),
    )


def _audit_rows(db: Database) -> list[dict]:
    """读取全部审计行（按 id 升序）。"""
    return db.fetchall("SELECT id, action, detail FROM audit_logs ORDER BY id")


def _favorite(db: Database, favorite_id: int = FAVORITE_ID) -> dict:
    """读取目标收藏行的状态三元组。"""
    row = db.fetchone(
        "SELECT status, reason_code, updated_at FROM favorite_downloads WHERE id = ?",
        (favorite_id,),
    )
    assert row is not None
    return row


def test_dry_run_reports_232_and_1_without_mutation(tmp_path) -> None:
    """干跑给出 232/1、漂移 233→0，但库内零变更、不写审计。"""
    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    result = preview_233(db)

    assert result["dry_run"] is True
    assert result["pending"]["would_update"] == PENDING_TOTAL
    assert result["favorite"]["would_update"] == 1
    assert result["drift_before"] == {
        GROUP_PENDING_MISSING_UNMARKED: PENDING_TOTAL,
        GROUP_FAVORITE_STALE: 1,
        "total": PENDING_TOTAL + 1,
    }
    assert result["drift_after"]["total"] == 0
    assert result["audit"] == {"ids": [], "actions": []}
    # 无写入：reason 仍为空、行数不变、收藏仍是 failed、无审计
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup")["c"] == PENDING_TOTAL
    favorite = _favorite(db)
    assert favorite["status"] == "failed"
    assert favorite["reason_code"] == ""
    assert _audit_rows(db) == []


def test_apply_updates_232_and_1_keeps_rows_and_audits(tmp_path) -> None:
    """应用：只改 reason/收藏状态，不删行；两条审计含计数、编号区间与上一状态。"""
    db = _make_db(tmp_path)
    pending_ids = _seed_pending(db, tmp_path)
    _seed_favorite(db)

    result = apply_233(db)

    assert result["dry_run"] is False
    assert result["pending"]["would_update"] == PENDING_TOTAL
    assert result["pending"]["updated"] == PENDING_TOTAL
    assert result["favorite"]["would_update"] == 1
    assert result["favorite"]["updated"] == 1
    assert result["drift_after"]["total"] == 0
    # 行不删、状态不改：232 行仍在且都是 pending + file_missing
    rows = db.fetchall("SELECT status, reason FROM pending_lookup")
    assert len(rows) == PENDING_TOTAL
    assert {row["status"] for row in rows} == {"pending"}
    assert {row["reason"] for row in rows} == {"file_missing"}
    # 收藏被放弃且带机器原因码
    favorite = _favorite(db)
    assert favorite["status"] == "abandoned"
    assert favorite["reason_code"] == FAVORITE_REASON_CODE
    assert favorite["updated_at"] != "2020-01-01T00:00:00"
    # 审计：先 pending 后 favorite，内容可追溯
    audits = _audit_rows(db)
    assert [row["action"] for row in audits] == [AUDIT_ACTION_PENDING, AUDIT_ACTION_FAVORITE]
    pending_detail = json.loads(audits[0]["detail"])
    assert pending_detail["count"] == PENDING_TOTAL
    assert pending_detail["reason"] == "file_missing"
    assert pending_detail["ids"] == pending_ids
    assert pending_detail["id_range"] == [pending_ids[0], pending_ids[-1]]
    assert pending_detail["ids_truncated"] is False
    favorite_detail = json.loads(audits[1]["detail"])
    assert favorite_detail["favorite_download_id"] == FAVORITE_ID
    assert favorite_detail["previous_status"] == "failed"
    assert favorite_detail["status"] == "abandoned"
    assert favorite_detail["reason_code"] == FAVORITE_REASON_CODE
    assert result["audit"]["ids"] == [int(row["id"]) for row in audits]
    assert result["audit"]["actions"] == [AUDIT_ACTION_PENDING, AUDIT_ACTION_FAVORITE]


def test_second_apply_is_idempotent(tmp_path) -> None:
    """第二次应用 0/0、不新增审计、漂移仍为 0，收藏保持 abandoned + reason。"""
    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    first = apply_233(db)
    first_audit_ids = [int(row["id"]) for row in _audit_rows(db)]

    second = apply_233(db)

    assert second["pending"]["would_update"] == 0
    assert second["pending"]["updated"] == 0
    assert second["favorite"]["would_update"] == 0
    assert second["favorite"]["updated"] == 0
    assert second["audit"] == {"ids": [], "actions": []}
    assert second["drift_before"]["total"] == 0
    assert second["drift_after"]["total"] == 0
    assert [int(row["id"]) for row in _audit_rows(db)] == first_audit_ids
    assert first["audit"]["ids"] == first_audit_ids
    favorite = _favorite(db)
    assert favorite["status"] == "abandoned"
    assert favorite["reason_code"] == FAVORITE_REASON_CODE


def test_audit_failure_blocks_both_groups(tmp_path) -> None:
    """审计落点写失败：抛 AuditWriteError，两组都不更新、不产生审计。"""

    class _FailingLedger:
        """审计落点替身：任何写入都失败。"""

        def execute(self, sql: str, params: tuple = ()) -> None:
            """模拟审计库不可写。"""
            raise RuntimeError("ledger unavailable")

    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    with pytest.raises(AuditWriteError):
        apply_233(db, ledger=_FailingLedger())

    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"] == 0
    favorite = _favorite(db)
    assert favorite["status"] == "failed"
    assert favorite["reason_code"] == ""
    assert _audit_rows(db) == []


def test_only_target_favorite_row_is_touched(tmp_path) -> None:
    """其它非终态收藏行即使存在也不改（本修复只处理目标编号）。"""
    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    _seed_favorite(
        db,
        favorite_id=OTHER_FAVORITE_ID,
        status="failed",
        updated_at=(datetime.now(timezone.utc) + timedelta(days=1)).isoformat(
            timespec="seconds"
        ),  # 未来时间 → 不计入 30 天停滞漂移
    )

    result = apply_233(db)

    assert result["favorite"]["updated"] == 1
    assert result["drift_after"]["total"] == 0
    other = _favorite(db, OTHER_FAVORITE_ID)
    assert other["status"] == "failed"
    assert other["reason_code"] == ""


def test_favorite_audit_failure_skips_only_favorite_group(tmp_path) -> None:
    """审计只在收藏组失败：待确认组已按计划落地，收藏组不更新且不写审计。"""

    class _FavoriteFailingLedger:
        """审计落点替身：待确认审计正常写，收藏审计失败。"""

        def __init__(self, db: Database) -> None:
            """保存真实库连接（待确认审计照常落库）。"""
            self._db = db

        def execute(self, sql: str, params: tuple = ()) -> object:
            """收藏审计动作抛错，其余动作透传。"""
            if len(params) > 1 and params[1] == AUDIT_ACTION_FAVORITE:
                raise RuntimeError("favorite audit unavailable")
            return self._db.execute(sql, params)

    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    with pytest.raises(AuditWriteError):
        apply_233(db, ledger=_FavoriteFailingLedger(db))

    marked = db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"]
    assert marked == PENDING_TOTAL
    favorite = _favorite(db)
    assert favorite["status"] == "failed"
    assert favorite["reason_code"] == ""
    audits = _audit_rows(db)
    assert [row["action"] for row in audits] == [AUDIT_ACTION_PENDING]


def test_missing_favorite_id_is_reported_without_error(tmp_path) -> None:
    """目标收藏行不存在：只标记存在性为假、不抛错，pending 组照常修复。"""
    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)

    result = apply_233(db)

    assert result["favorite"]["exists"] is False
    assert result["favorite"]["would_update"] == 0
    assert result["favorite"]["updated"] == 0
    assert result["pending"]["updated"] == PENDING_TOTAL
    assert result["audit"]["actions"] == [AUDIT_ACTION_PENDING]
    assert result["drift_after"]["total"] == 0


def test_cli_dry_run_reports_counts_and_writes_nothing(tmp_path, capsys) -> None:
    """命令行默认干跑：JSON 输出 232/1，退出码 0，库内零变更。"""
    from scripts.ops import repair_233 as cli

    db = _make_db(tmp_path)
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    code = cli.main(["--db", db.path, "--json"])
    payload = json.loads(capsys.readouterr().out)

    assert code == 0
    assert payload["dry_run"] is True
    assert payload["pending"]["would_update"] == PENDING_TOTAL
    assert payload["favorite"]["would_update"] == 1
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"] == 0
    assert _favorite(db)["status"] == "failed"
    assert _audit_rows(db) == []
