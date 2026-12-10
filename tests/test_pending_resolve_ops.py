"""待确认「本地已有」安全子集核销 op（`pending_resolve_local`）的受控测试。

覆盖（全部临时迁移库，零生产依赖）：
- 分类选择：`same_year_part_same` / `local_newer` 进入计划，`same_year_diff_part` /
  `local_older_pending_newer` / 不可解析 / 无索引 / 年份缺失全部排除；
- 原因排除：`file_missing` / `archive_conflict` 不核销，空原因按 `pending` 纳入；
- `local_older_pending_newer` 明确计数且**永不出现在计划中**（核销 = 新版永不下载）；
- `plan_hash` 稳定、items 按标准号排序、公开视图不含路径；
- apply 只改计划内行、其它行状态不变、幂等收敛、域审计与包络审计留痕；
- dry-run 后数据变化 → `plan_stale`；事务内二次校验不一致 → 回滚（全有或全无）；
- 注册可见性（`list_op_views()` / `dry_run` 返回 `plan_token`）。
"""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path
from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.monitor import maintenance_ops, pending_resolve
from pilotstd.monitor.maintenance_ops import PlanStaleError


@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库（空库自带全部表）；每个用例独立临时文件。"""
    database = Database(str(tmp_path / "pending_resolve.db"))
    try:
        yield database
    finally:
        database.close_all()


@pytest.fixture(autouse=True)
def _reset_token_store():
    """令牌是进程内状态：每个用例前后清空，避免跨用例串味。"""
    maintenance_ops.reset_tokens()
    yield
    maintenance_ops.reset_tokens()


@pytest.fixture()
def audits(monkeypatch) -> list[dict[str, Any]]:
    """捕获框架写的包络审计（不落真实库，便于断言 detail）。"""
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    return captured


# ── 样本构造 ─────────────────────────────────────────────────
def _insert_index(
    db: Database, *, code: str, number: int, year: int, part: int = -1, name: str = ""
) -> None:
    """插入一条 `file_index` 行（part=-1 表示无分部，与生产写入一致）。"""
    real = Path(tempfile.gettempdir()) / "pilotstd_q5_pending" / (
        hashlib.sha1(f"{code}|{number}|{year}|{part}".encode()).hexdigest() + ".pdf"
    )
    real.parent.mkdir(parents=True, exist_ok=True)
    if not real.exists():
        real.write_bytes(b"x")
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (str(real), code, number, year, part, name),
    )


def _insert_pending(
    db: Database,
    standard_number: str,
    *,
    status: str = "pending",
    reason: str = "",
    source_site: str = "",
    std_name: str = "",
    found_name: str = "",
) -> int:
    """插入一条 `pending_lookup` 行并返回 id。"""
    db.execute(
        "INSERT INTO pending_lookup (standard_number, std_name, found_name, reason, status, source_site)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (standard_number, std_name, found_name, reason, status, source_site),
    )
    return int(db.fetchone("SELECT id FROM pending_lookup ORDER BY id DESC LIMIT 1")["id"])


def _build_sample(db: Database) -> dict[str, int]:
    """11 条 pending + 6 条索引：3 条进计划，8 条按分类/原因排除。"""
    _insert_index(db, code="GB/T", number=1000, year=2020, name="安全子集同名")
    _insert_index(db, code="GB/T", number=2000, year=2010, name="本地更新")
    _insert_index(db, code="GB/T", number=3000, year=2020, part=1, name="分部 1")
    _insert_index(db, code="GB/T", number=4000, year=2000, name="本地旧版")
    _insert_index(db, code="GB/T", number=5000, year=0, name="年份未知")
    _insert_index(db, code="GB/T", number=6000, year=2021, name="无显式原因候选")
    ids = {
        # 候选：同年同分部（空原因 → pending）
        "same_year": _insert_pending(db, "GB/T 1000-2020", found_name="安全子集同名"),
        # 候选：本地版本更新
        "local_newer": _insert_pending(db, "GB/T 2000-2005", source_site="csres"),
        # 候选：显式原因不是 file_missing/archive_conflict → 纳入
        "no_file_reason": _insert_pending(db, "GB/T 6000-2021", reason="no_file"),
        # 排除：同年不同分部
        "diff_part": _insert_pending(db, "GB/T 3000.2-2020"),
        # 绝不核销：本地旧版、待确认是新版
        "local_older": _insert_pending(db, "GB/T 4000-2012"),
        # 排除：索引年份缺失
        "index_year_unknown": _insert_pending(db, "GB/T 5000-2020"),
        # 排除：索引无同键行
        "no_index_match": _insert_pending(db, "GB/T 9999-2020"),
        # 排除：待确认年份缺失
        "pending_year_unknown": _insert_pending(db, "GB/T 1000"),
        # 排除：标准号不可解析
        "unparsable": _insert_pending(db, "待确认条目"),
        # 排除：同年同分部但文件已缺失
        "file_missing": _insert_pending(db, "GB/T 1000-2020", reason="file_missing"),
        # 排除：本地更新但归档冲突
        "archive_conflict": _insert_pending(db, "GB/T 2000-2005", reason="archive_conflict"),
        # 非 pending：即使分类安全也不得出现在计划/计数里
        "confirmed": _insert_pending(db, "GB/T 1000-2020", status="confirmed"),
    }
    return ids


def _status_map(db: Database) -> dict[int, str]:
    return {int(row["id"]): str(row["status"]) for row in db.fetchall("SELECT id, status FROM pending_lookup")}


def _audit_rows(db: Database) -> list[dict[str, Any]]:
    return [dict(row) for row in db.fetchall("SELECT action, resource, detail FROM audit_logs ORDER BY id")]


# ── 注册可见性 ───────────────────────────────────────────────
def test_op_is_registered_with_contract(db: Database) -> None:
    views = {item["op_id"]: item for item in maintenance_ops.list_op_views()}
    assert "pending_resolve_local" in views, "新 op 必须通过通用 /api/maintenance/ops 自动暴露"
    view = views["pending_resolve_local"]
    assert view["mutates_db"] is True
    assert view["backup_required"] is True
    assert view["dry_run_supported"] is True
    assert view["risk_level"] == maintenance_ops.RISK_MEDIUM
    assert view["timeout_seconds"] == 120
    assert list(view["categories"]) == list(pending_resolve.CANDIDATE_CATEGORIES)
    op = maintenance_ops.get_op("pending_resolve_local")
    assert op.op_id == "pending_resolve_local"
    assert all(not callable(value) for value in view.values()), "列表视图不得包含回调"


# ── dry-run：分类 / 排除 / 计数 / 排序 / 哈希 ───────────────
def test_dry_run_selects_only_safe_subset(db: Database) -> None:
    ids = _build_sample(db)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    counts = dry["counts"]
    assert counts["planned_items"] == 3, f"只有安全子集进计划，实际 {counts}"
    assert counts["planned_updates"] == 3
    assert counts["checked"] == 11, "只统计 status='pending' 的行（confirmed 行不算）"
    assert counts["by_category"] == {
        pending_resolve.CATEGORY_SAME_YEAR_PART_SAME: 2,
        pending_resolve.CATEGORY_LOCAL_NEWER: 1,
    }
    assert counts["by_reason"] == {"pending": 2, "no_file": 1}
    excluded = counts["excluded"]
    assert excluded["by_category"] == {
        pending_resolve.CATEGORY_SAME_YEAR_DIFF_PART: 1,
        pending_resolve.CATEGORY_LOCAL_OLDER_PENDING_NEWER: 1,
        pending_resolve.CATEGORY_INDEX_YEAR_UNKNOWN: 1,
        pending_resolve.CATEGORY_NO_INDEX_MATCH: 1,
        pending_resolve.CATEGORY_PENDING_YEAR_UNKNOWN: 1,
        pending_resolve.CATEGORY_UNPARSABLE: 1,
    }
    assert excluded["by_reason"] == {"file_missing": 1, "archive_conflict": 1}
    planned_numbers = [item["standard_number"] for item in dry["items"]]
    assert "GB/T 4000-2012" not in planned_numbers, "local_older_pending_newer 绝不能被核销"
    assert "GB/T 3000.2-2020" not in planned_numbers, "同年不同分部留人工"
    assert ids["same_year"] and ids["local_newer"] and ids["no_file_reason"]


def test_plan_items_are_sorted_and_public_view_has_no_paths(db: Database) -> None:
    _build_sample(db)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    numbers = [item["standard_number"] for item in dry["items"]]
    assert numbers == sorted(numbers), "计划项必须按标准号排序（确定性）"
    expected_keys = {"standard_number", "name", "category", "reason", "source_site"}
    assert all(set(item) == expected_keys for item in dry["items"]), "公开视图不得夹带路径/id 等内部字段"
    assert dry["items"][0]["name"] == "安全子集同名"
    assert all("/standards/" not in str(item) for item in dry["items"])


def test_plan_hash_is_stable_across_runs(db: Database) -> None:
    _build_sample(db)
    first = maintenance_ops.dry_run("pending_resolve_local", db.path)
    second = maintenance_ops.dry_run("pending_resolve_local", db.path)
    assert first["plan_hash"] == second["plan_hash"]
    # 与直接重算的计划哈希一致（同一实现，不含时间戳/顺序抖动）
    plan = pending_resolve.build_plan_from_db(db.path)
    assert pending_resolve.canonical_plan_hash(plan) == first["plan_hash"]
    assert first["plan_hash"] != pending_resolve.canonical_plan_hash({"items": []})


def test_local_older_pending_newer_is_counted_but_never_planned(db: Database) -> None:
    """4 条同类样本（生产 4 条）即便其它条件全符合也绝不进计划。"""
    _insert_index(db, code="API", number=610, year=2004)
    _insert_index(db, code="GB", number=50016, year=2014)
    _insert_index(db, code="GB", number=50319, year=2000)
    _insert_index(db, code="NB/T", number=47013, year=2023, part=15)
    for number in ("API 610-2012", "GB 50016-2018", "GB 50319-2013", "NB/T 47013.15-2024"):
        _insert_pending(db, number)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    assert dry["counts"]["planned_items"] == 0
    assert dry["counts"]["excluded"]["local_older_pending_newer"] == 4
    assert dry["items"] == []


def test_dry_run_is_read_only(db: Database, audits: list[dict[str, Any]]) -> None:
    _build_sample(db)
    before = _status_map(db)
    maintenance_ops.dry_run("pending_resolve_local", db.path)
    assert _status_map(db) == before, "dry-run 不得改任何 pending 状态"
    assert _audit_rows(db) == [], "dry-run 不得写域审计"
    assert audits == [], "dry-run 不得写包络审计"


# ── apply：只改计划内行 + 审计 + 幂等 ───────────────────────
def test_apply_updates_only_planned_rows_and_writes_audits(
    db: Database, tmp_path: Path, audits: list[dict[str, Any]]
) -> None:
    ids = _build_sample(db)
    before = _status_map(db)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    plan_hash = dry["plan_hash"]
    result = maintenance_ops.apply(
        "pending_resolve_local",
        dry["plan_token"],
        db.path,
        backup_fn=lambda: db.backup(str(tmp_path / "backups" / "pending.bak")),
        audit_resource="POST /api/maintenance/ops/pending_resolve_local/apply",
    )
    assert result["applied_rows"] == 3
    assert result["already_clean"] is False
    assert result["before"]["planned_updates"] == 3
    assert result["after"]["planned_updates"] == 0, "apply 后计划必须收敛为空（幂等）"
    after = _status_map(db)
    planned_ids = {ids["same_year"], ids["local_newer"], ids["no_file_reason"]}
    for pending_id in planned_ids:
        assert after[pending_id] == "resolved_local_index", "计划内行状态机推进到新状态"
        row = db.fetchone("SELECT resolved_at FROM pending_lookup WHERE id=?", (pending_id,))
        assert row["resolved_at"], "resolved_at 必须落时间戳（可回滚/可审计）"
    for pending_id, status in before.items():
        if pending_id not in planned_ids:
            assert after[pending_id] == status, f"计划外行状态不得变化: id={pending_id}"
    # 行保留（不删行）→ 总行数与插入时一致
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup")["c"] == len(before)
    # 域审计与 UPDATE 同事务：恰好 1 条，detail 只放哈希/计数
    domain = _audit_rows(db)
    assert [row["action"] for row in domain] == [pending_resolve.AUDIT_ACTION]
    assert domain[0]["resource"].endswith("/pending_resolve_local/apply")
    detail = str(domain[0]["detail"])
    assert plan_hash in detail
    assert "GB/T 4000-2012" not in detail and "/standards/" not in detail, "域审计不落业务明细/路径"
    # 包络审计（框架层）
    assert audits and audits[-1]["action"] == maintenance_ops.AUDIT_APPLY
    assert audits[-1]["detail"]["applied_rows"] == 3


def test_second_dry_run_after_apply_is_empty(db: Database, tmp_path: Path) -> None:
    _build_sample(db)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    maintenance_ops.apply(
        "pending_resolve_local", dry["plan_token"], db.path, backup_fn=lambda: db.backup(str(tmp_path / "b.bak"))
    )
    again = maintenance_ops.dry_run("pending_resolve_local", db.path)
    assert again["counts"]["planned_items"] == 0
    assert again["counts"]["planned_updates"] == 0


# ── stale：dry-run 后数据变化（框架层 + 事务内二次校验）─────
def test_apply_rejects_plan_stale_after_new_candidate_appears(db: Database, tmp_path: Path) -> None:
    ids = _build_sample(db)
    token = maintenance_ops.dry_run("pending_resolve_local", db.path)["plan_token"]
    # dry-run 之后多出一条符合安全子集的 pending → 计划哈希变化
    _insert_index(db, code="GB/T", number=7000, year=2022)
    _insert_pending(db, "GB/T 7000-2022")
    before = _status_map(db)
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("pending_resolve_local", token, db.path, backup_fn=lambda: "b.bak")
    assert exc.value.code == "plan_stale"
    assert exc.value.status_code == 409
    assert _status_map(db) == before, "plan_stale 必须整体拒绝（未改任何行）"
    assert _audit_rows(db) == []
    assert ids


def test_apply_recheck_inside_transaction_rolls_back(db: Database) -> None:
    """框架哈希校验通过后事务内二次校验仍不一致 → PlanStaleError + 回滚（全有或全无）。"""
    ids = _build_sample(db)
    plan = pending_resolve.build_plan_from_db(db.path)
    assert len(plan["items"]) == 3
    # 模拟 apply 前一刻另一进程把其中一条改成 confirmed（计划集合变化）
    db.execute("UPDATE pending_lookup SET status='confirmed' WHERE id=?", (ids["same_year"],))
    with pytest.raises(PlanStaleError):
        pending_resolve.apply_plan_from_db(db.path, plan)
    statuses = _status_map(db)
    assert statuses[ids["same_year"]] == "confirmed"
    assert statuses[ids["local_newer"]] == "pending", "事务内校验失败必须整体回滚"
    assert statuses[ids["no_file_reason"]] == "pending"
    assert _audit_rows(db) == [], "回滚后不得留下域审计"


def test_apply_empty_plan_is_noop_without_backup_or_audit(db: Database) -> None:
    _build_sample(db)
    dry = maintenance_ops.dry_run("pending_resolve_local", db.path)
    maintenance_ops.apply(
        "pending_resolve_local", dry["plan_token"], db.path, backup_fn=lambda: "unused.bak"
    )
    empty = maintenance_ops.dry_run("pending_resolve_local", db.path)
    called: list[int] = []
    result = maintenance_ops.apply(
        "pending_resolve_local", empty["plan_token"], db.path, backup_fn=lambda: called.append(1) or "x.bak"
    )
    assert result["already_clean"] is True
    assert result["applied_rows"] == 0
    assert called == [], "空计划不得触发备份"
    assert len(_audit_rows(db)) == 1, "空计划不再新增域审计（此前 apply 的 1 条保留）"
