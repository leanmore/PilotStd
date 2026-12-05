# tests/test_validity_dirty_cleanup_ops.py
"""`standard_validity_dirty_cleanup` 维护 op：plan/apply 契约（C 项，v0.267.0）。

生产 3 条无意义脏记录（用户拍板：不猜标准号、不改其他行，动作=删除该 validity 行）：
`" 19001-2020"`（前导空格）、`WORD 3503-2017`、`WORD 3543-2017`（非法前缀）。
覆盖：plan 只命中已知模式 / 正常标准号不命中 / apply 只删计划行 / 审计+自动备份 /
幂等收敛 / dry-run 后数据变化 → `plan_stale`。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.monitor import maintenance_ops
from pilotstd.monitor import validity_dirty_cleanup as cleanup
from pilotstd.monitor.maintenance_ops import MaintenanceError, PlanStaleError

_OP_ID = "standard_validity_dirty_cleanup"

# 生产真实脏值（2026-12-05 生产快照）
_DIRTY_VALUES = (" 19001-2020", "WORD 3503-2017", "WORD 3543-2017")
# 正常标准号（不得误伤；含分部写法/别名写法/行标/团标）
_NORMAL_VALUES = (
    "GB/T 713-2023",
    "GB/T 713.1-2023",
    "GB/T 985-2008",
    "HG/T 20646-1999",
    "ANSI API 610-2004",
    "NBSHT 137-2013",
    "T/CCSAS 15-2022",
)


@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库（空库自带全部表）；每个用例独立临时文件。"""
    database = Database(str(tmp_path / "dirty_cleanup.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture(autouse=True)
def _reset_token_store():
    maintenance_ops.reset_tokens()
    yield
    maintenance_ops.reset_tokens()


@pytest.fixture()
def audits(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """捕获框架包络审计（不落真实库，便于断言 detail）。"""
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    return captured


def _insert(db: Database, value: str) -> int:
    db.execute(
        "INSERT INTO standard_validity (standard_number, status, created_at, updated_at)"
        " VALUES (?, '未知', '2026-07-01', '2026-07-01')",
        (value,),
    )
    row = db.fetchone("SELECT id FROM standard_validity WHERE standard_number=? ORDER BY id DESC", (value,))
    assert row is not None
    return int(row["id"])


def _values(db: Database) -> list[str]:
    return [row["standard_number"] for row in db.fetchall("SELECT standard_number FROM standard_validity ORDER BY id")]


def _sample(db: Database) -> dict[str, int]:
    ids = {f"dirty_{index}": _insert(db, value) for index, value in enumerate(_DIRTY_VALUES)}
    for value in _NORMAL_VALUES:
        _insert(db, value)
    return ids


# ── 模式识别 ─────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("value", "pattern"),
    [
        (" 19001-2020", cleanup.PATTERN_WHITESPACE),
        ("19001-2020 ", cleanup.PATTERN_WHITESPACE),
        ("WORD 3503-2017", cleanup.PATTERN_WORD_PREFIX),
        ("word 3543-2017", cleanup.PATTERN_WORD_PREFIX),
        ("19001-2020", cleanup.PATTERN_MISSING_CODE),
    ],
)
def test_classify_known_dirty_patterns(value: str, pattern: str) -> None:
    assert cleanup.classify_dirty(value) == pattern


@pytest.mark.parametrize("value", _NORMAL_VALUES + ("", None))
def test_classify_does_not_touch_normal_rows(value: str | None) -> None:
    assert cleanup.classify_dirty(value) == "", f"正常/空值不得命中脏模式: {value!r}"


# ── plan ─────────────────────────────────────────────────────
def test_plan_only_hits_known_dirty_rows(db: Database) -> None:
    _sample(db)

    plan = cleanup.build_plan_from_db(db.path)

    items = plan["items"]
    assert len(items) == 3, "只命中 3 条已知脏记录"
    assert [item["standard_number"] for item in items] == list(_DIRTY_VALUES)
    assert {item["action"] for item in items} == {cleanup.ACTION_DELETE_ROW}
    assert all(isinstance(item["id"], int) and item["id"] > 0 for item in items)
    counts = plan["counts"]
    assert counts["planned_deletes"] == 3
    assert counts["planned_updates"] == 3, "框架用 planned_updates 判收敛"
    assert counts["scanned"] == 3 + len(_NORMAL_VALUES)
    assert counts["clean"] == len(_NORMAL_VALUES), "正常行全部计为 clean（不误伤证据）"
    assert counts["by_pattern"] == {
        cleanup.PATTERN_WHITESPACE: 1,
        cleanup.PATTERN_WORD_PREFIX: 2,
    }


def test_public_plan_view_is_api_safe_and_hash_stable(db: Database) -> None:
    _sample(db)
    plan = cleanup.build_plan_from_db(db.path)

    view = cleanup.public_plan_view(plan)
    assert view["plan_hash"] == cleanup.canonical_plan_hash(plan)
    assert view["counts"]["planned_deletes"] == 3
    assert [item["standard_number"] for item in view["items"]] == list(_DIRTY_VALUES)
    # 同一数据重复 dry-run → 同一哈希（令牌绑定前提）
    assert cleanup.public_plan_view(cleanup.build_plan_from_db(db.path))["plan_hash"] == view["plan_hash"]


def test_dry_run_does_not_mutate(db: Database) -> None:
    _sample(db)
    before = _values(db)

    result = maintenance_ops.dry_run(_OP_ID, db.path)

    assert result["dry_run"] is True
    assert result["plan_token"]
    assert result["counts"]["planned_deletes"] == 3
    assert _values(db) == before


# ── apply ────────────────────────────────────────────────────
def test_apply_deletes_only_planned_rows(db: Database, audits: list[dict[str, Any]]) -> None:
    ids = _sample(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    backup_calls: list[int] = []

    result = maintenance_ops.apply(
        _OP_ID,
        dry["plan_token"],
        db.path,
        backup_fn=lambda: (backup_calls.append(1) or "/tmp/backup.db"),
        user_id=7,
        audit_resource=f"POST /api/maintenance/ops/{_OP_ID}/apply",
    )

    assert result["applied_rows"] == 3
    assert result["already_clean"] is False
    assert result["backup_file"] == "/tmp/backup.db"
    assert backup_calls == [1], "backup_required 的 op 必须先备份"
    # 只删计划内 3 行，正常行原样保留
    remaining = _values(db)
    assert set(remaining) == set(_NORMAL_VALUES)
    assert len(remaining) == len(_NORMAL_VALUES)
    assert all(_insert_absent(db, ids[f"dirty_{index}"]) for index in range(3))
    # 域审计（同一事务）与包络审计都留痕
    audit_rows = db.fetchall(
        "SELECT action, resource, detail FROM audit_logs WHERE action=?", (cleanup.AUDIT_ACTION,)
    )
    assert len(audit_rows) == 1
    detail = audit_rows[0]["detail"]
    assert dry["plan_hash"] in detail
    assert audits and audits[0]["action"] == maintenance_ops.AUDIT_APPLY
    assert audits[0]["detail"]["applied_rows"] == 3


def _insert_absent(db: Database, row_id: int) -> bool:
    return db.fetchone("SELECT id FROM standard_validity WHERE id=?", (row_id,)) is None


def test_apply_is_idempotent(db: Database, audits: list[dict[str, Any]]) -> None:
    _sample(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    maintenance_ops.apply(
        _OP_ID, dry["plan_token"], db.path, backup_fn=lambda: "/tmp/backup.db", user_id=1
    )

    second = maintenance_ops.dry_run(_OP_ID, db.path)
    assert second["counts"]["planned_deletes"] == 0
    applied = maintenance_ops.apply(
        _OP_ID, second["plan_token"], db.path, backup_fn=lambda: "/tmp/backup.db", user_id=1
    )
    assert applied["applied_rows"] == 0
    assert applied["already_clean"] is True


def test_apply_without_backup_fn_is_refused(db: Database, audits: list[dict[str, Any]]) -> None:
    _sample(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)

    with pytest.raises(MaintenanceError) as excinfo:
        maintenance_ops.apply(_OP_ID, dry["plan_token"], db.path, user_id=1)

    assert excinfo.value.code == "backup_unavailable"
    assert len(_values(db)) == 3 + len(_NORMAL_VALUES), "拒绝执行时一行都不能删"


def test_apply_after_data_change_is_stale_and_rolls_back(
    db: Database, audits: list[dict[str, Any]]
) -> None:
    _sample(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    # dry-run 后数据变化（新增一条脏行）→ 计划哈希变化 → 409 语义、全有或全无
    _insert(db, "WORD 9999-2020")

    with pytest.raises(PlanStaleError):
        maintenance_ops.apply(
            _OP_ID, dry["plan_token"], db.path, backup_fn=lambda: "/tmp/backup.db", user_id=1
        )

    assert len(_values(db)) == 4 + len(_NORMAL_VALUES), "plan_stale 不得删任何行"
    assert db.fetchall("SELECT id FROM audit_logs WHERE action=?", (cleanup.AUDIT_ACTION,)) == []


def test_apply_inside_transaction_conflict_rolls_back(
    db: Database, audits: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """事务内二次校验不一致 → PlanStaleError 回滚（全有或全无）。"""
    _sample(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    original = cleanup.canonical_plan_hash
    calls = {"n": 0}

    def _flaky(plan: dict[str, Any]) -> str:
        calls["n"] += 1
        # 第一、二次（dry-run / apply 前重算）一致；第三次（事务内重算）故意不一致
        return original(plan) if calls["n"] != 3 else "0" * 64

    monkeypatch.setattr(cleanup, "canonical_plan_hash", _flaky)

    with pytest.raises(PlanStaleError):
        maintenance_ops.apply(
            _OP_ID, dry["plan_token"], db.path, backup_fn=lambda: "/tmp/backup.db", user_id=1
        )
    assert len(_values(db)) == 3 + len(_NORMAL_VALUES)


# ── 注册可见性 / 通用 ops 端点契约 ───────────────────────────
def test_op_registered_with_framework_contract() -> None:
    views = {item["op_id"]: item for item in maintenance_ops.list_op_views()}
    assert _OP_ID in views, "新 op 必须通过通用 /api/maintenance/ops 自动暴露（无新路由）"
    view = views[_OP_ID]
    assert view["mutates_db"] is True
    assert view["backup_required"] is True
    assert view["dry_run_supported"] is True
    assert view["risk_level"] == maintenance_ops.RISK_MEDIUM
    assert cleanup.PATTERNS == tuple(view["categories"])
