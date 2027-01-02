"""受控维护操作框架 `pilotstd/monitor/maintenance_ops.py` 的受控测试。

覆盖（全部临时 SQLite，零生产依赖）：
- 注册表契约（只暴露本批 op、公开字段、未知 op → 404 语义、可扩展注册）；
- dry-run 零写库 + 签发令牌 + 计划哈希稳定；
- apply 必须携带有效令牌：未知/过期/已消费/归属不符/计划漂移全部拒绝；
- 单飞锁（并发 apply 拒绝）；
- apply 前自动备份 + 单事务 + 幂等 + before/after 计数；
- 审计留痕（action/detail 不含业务数据）；
- task_execution_history（dry-run/apply 成功与失败、trigger=manual）；
- 超时看门狗（进度处理器判据）；
- 93 项同类样本（92 `favorite_done_path` + 1 双表改指 `favorite_orphan_record`）。
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

import pytest

from pilotstd.core.db import Database
from pilotstd.monitor import data_repair, maintenance_ops


@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库（空库自带全部表）；每个用例独立临时文件。

    **刻意不复用** conftest 注入的 `pilotstd.db` 路径：任务执行历史/包络审计写的是
    应用库（`get_db_path()`），修复库单独一个文件，避免两类写入互相污染断言。
    """
    database = Database(str(tmp_path / "maintenance.db"))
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
def _insert_user(db: Database, username: str = "maint") -> int:
    db.execute("INSERT INTO users (username, password_hash, salt) VALUES (?, 'h', 's')", (username,))
    return int(db.fetchone("SELECT id FROM users ORDER BY id DESC LIMIT 1")["id"])


def _insert_record(db: Database, standard_number: str, publish_date: str = "") -> int:
    db.execute(
        "INSERT INTO announcement_record (source_site, pid, standard_number, fetched_at, publish_date)"
        " VALUES ('s', ?, ?, datetime('now'), ?)",
        (f"p{standard_number}-{publish_date}", standard_number, publish_date),
    )
    return int(db.fetchone("SELECT id FROM announcement_record ORDER BY id DESC LIMIT 1")["id"])


def _insert_index(db: Database, path: Path, *, code: str, number: int, year: int, name: str) -> str:
    db.execute(
        "INSERT INTO file_index (file_path, logical_code, number, year, part, std_name, status)"
        " VALUES (?, ?, ?, ?, -1, ?, '现行')",
        (str(path), code, number, year, name),
    )
    return str(path)


def _insert_done_with_path(
    db: Database, user_id: int, record_id: int, *, standard_no: str, name: str, local_path: str
) -> int:
    """插入收藏 + done 下载行（local_path 指向不存在路径），返回 favorite_downloads.id。"""
    db.execute(
        "INSERT INTO user_favorites (user_id, record_id, status, standard_number) VALUES (?, ?, 'pending', ?)",
        (user_id, record_id, standard_no),
    )
    fav_id = int(db.fetchone("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1")["id"])
    db.execute(
        "INSERT INTO favorite_downloads"
        " (favorite_id, record_id, user_id, status, local_path, standard_no, standard_name)"
        " VALUES (?, ?, ?, 'done', ?, ?, ?)",
        (fav_id, record_id, user_id, local_path, standard_no, name),
    )
    return int(db.fetchone("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1")["id"])


def _insert_orphan_pair(
    db: Database, missing_record_id: int, standard_no: str, publish_date: str = ""
) -> tuple[int, int]:
    """构造孤儿引用：关闭外键插入（模拟生产去重删行后留下的悬空 record_id）。"""
    raw = sqlite3.connect(db.path)
    try:
        raw.execute("PRAGMA foreign_keys=OFF")
        user_id = raw.execute("SELECT id FROM users ORDER BY id LIMIT 1").fetchone()[0]
        raw.execute(
            "INSERT INTO user_favorites (user_id, record_id, status, standard_number, publish_date)"
            " VALUES (?, ?, 'pending', ?, ?)",
            (user_id, missing_record_id, standard_no, publish_date),
        )
        fav_id = raw.execute("SELECT id FROM user_favorites ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.execute(
            "INSERT INTO favorite_downloads (favorite_id, record_id, user_id, status, standard_no)"
            " VALUES (?, ?, ?, 'pending', ?)",
            (fav_id, missing_record_id, user_id, standard_no),
        )
        fd_id = raw.execute("SELECT id FROM favorite_downloads ORDER BY id DESC LIMIT 1").fetchone()[0]
        raw.commit()
    finally:
        raw.close()
    return int(fav_id), int(fd_id)


def _count(db: Database, table: str) -> int:
    return int(db.fetchone(f"SELECT COUNT(*) AS c FROM {table}")["c"])


def _build_93_sample(db: Database, tmp_path: Path) -> dict[str, Any]:
    """构造与生产同类的 93 项小样本：92 条 done 路径漂移 + 1 条孤儿双表改指。"""
    user_id = _insert_user(db)
    dangling: list[dict[str, Any]] = []
    for i in range(92):
        number = 1000 + i
        std_name = f"样本标准{i}"
        standard_no = f"GB/T {number}-2020"
        # 每条收藏引用各自的公告行（user_favorites 上 (user_id, record_id) 唯一）
        record_id = _insert_record(db, standard_no)
        target = _insert_index(
            db,
            tmp_path / "standards" / f"GB  {number}-2020 {std_name}.pdf",
            code="GB",
            number=number,
            year=2020,
            name=std_name,
        )
        # 索引路径必须真实存在：修复后 done 行的 local_path 指向它才不再被判漂移（幂等收敛）
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        Path(target).write_bytes(b"%PDF")
        fd_id = _insert_done_with_path(
            db,
            user_id,
            record_id,
            standard_no=standard_no,
            name=std_name,
            local_path=str(tmp_path / "standards" / f"GB  {number}-2020  {std_name}.pdf"),
        )
        dangling.append({"fd_id": fd_id, "target": target})
    survivor = _insert_record(db, "GB/T 5000-2020")
    fav_id, orphan_fd_id = _insert_orphan_pair(db, 2074014, "GB/T 5000-2020")
    return {
        "dangling": dangling,
        "survivor": survivor,
        "orphan_fav_id": fav_id,
        "orphan_fd_id": orphan_fd_id,
    }


# ── 注册表契约 ───────────────────────────────────────────────
def test_registry_contains_only_batch_ops_with_contract_fields() -> None:
    ops = {op.op_id: op for op in maintenance_ops.list_ops()}
    assert set(ops) == {
        "data_repair",
        "pending_resolve_local",
        "standard_validity_dirty_cleanup",
        "archive_baseline_backfill",
        "root_relocation",
        "root_standard_import",
        "root_consistency",
        "root_consistency_repair",
        "hash_trust",
        "repair_233",
        "root_dirs_init",
        "attachment_url_backfill",
        "announcement_reparse",
        "announcement_backup_table_cleanup",
    }, (
        "注册表只暴露本批 op：data_repair（既有）+ pending_resolve_local（0.259.0 安全子集核销）"
        " + standard_validity_dirty_cleanup（0.267.0 脏数据清洗）"
        " + archive_baseline_backfill（0.274.8）+ root_relocation（0.274.9）"
        " + root_consistency（0.274.13）+ hash_trust（0.274.15）+ repair_233（0.274.20）"
        " + root_dirs_init（0.274.21）"
        " + attachment_url_backfill（0.274.21）"
        " + announcement_reparse（0.275.x）"
        " + announcement_backup_table_cleanup（2027-01-02，DEP-04 受控通道）"
        " + root_standard_import（2027-01-02，库根标准 PDF 受控导入）"
    )
    op = ops["data_repair"]
    assert op.mutates_db is True
    assert op.backup_required is True
    assert op.dry_run_supported is True
    assert op.risk_level in maintenance_ops.RISK_LEVELS
    assert op.timeout_seconds > 0
    view = maintenance_ops.list_op_views()[0]
    assert set(view) == {
        "op_id",
        "risk_level",
        "mutates_db",
        "backup_required",
        "dry_run_supported",
        "timeout_seconds",
        "categories",
    }
    # 回落：回调不可序列化，列表视图里不能带 callable
    assert all(not callable(value) for value in view.values())


def test_every_registered_op_has_title_and_description_in_three_locales() -> None:
    """Maintenance Ops are backend-registered but rendered in the Web UI.

    The op_id is the join key; if a new op is registered without all three
    locale entries, the maintenance page leaks the raw English id. This test
    is the safety net for that cross-layer contract.
    """
    root = Path(__file__).resolve().parent.parent
    locale_names = ("zh-CN", "zh-TW", "en")
    locales = {
        name: json.loads((root / "web" / "src" / "locales" / f"{name}.json").read_text(encoding="utf-8"))
        for name in locale_names
    }
    missing: list[str] = []
    for op in maintenance_ops.list_ops():
        for name in locale_names:
            entry = locales[name].get("maintenance", {}).get("ops", {}).get(op.op_id)
            for field in ("title", "desc"):
                value = entry.get(field) if isinstance(entry, dict) else None
                if not isinstance(value, str) or not value.strip():
                    missing.append(f"{name}: maintenance.ops.{op.op_id}.{field}")
    assert missing == [], "missing maintenance op copy:\n" + "\n".join(f"  - {item}" for item in missing)


def test_unknown_op_is_404_semantics() -> None:
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.get_op("no_such_op")
    assert exc.value.code == "op_not_found"
    assert exc.value.status_code == 404


def test_register_op_extends_registry_and_rejects_duplicates() -> None:
    extra = maintenance_ops.MaintenanceOp(
        op_id="test_probe",
        risk_level=maintenance_ops.RISK_LOW,
        mutates_db=False,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=5,
        plan_fn=lambda **_kw: {},
        render_fn=lambda **_kw: {"plan_hash": "", "counts": {}},
        apply_fn=lambda **_kw: {},
    )
    try:
        maintenance_ops.register_op(extra)
        assert maintenance_ops.get_op("test_probe") is extra
        with pytest.raises(maintenance_ops.MaintenanceError) as exc:
            maintenance_ops.register_op(extra)
        assert exc.value.code == "duplicate_op"
    finally:
        maintenance_ops.unregister_op("test_probe")


# ── dry-run：只读 + 令牌 + 计划哈希 ──────────────────────────
def test_dry_run_is_read_only_and_issues_token(db: Database, tmp_path: Path) -> None:
    sample = _build_93_sample(db, tmp_path)
    before_rows = db.fetchall("SELECT id, local_path FROM favorite_downloads ORDER BY id")
    result = maintenance_ops.dry_run("data_repair", db.path)
    after_rows = db.fetchall("SELECT id, local_path FROM favorite_downloads ORDER BY id")
    assert before_rows == after_rows, "dry-run 不得改任何业务数据"
    assert _count(db, "audit_logs") == 0, "dry-run 不得写审计"
    assert maintenance_ops.dry_run("data_repair", db.path)["plan_hash"] == result["plan_hash"], (
        "同一数据计划哈希必须稳定"
    )
    assert result["dry_run"] is True
    assert result["op_id"] == "data_repair"
    assert result["plan_token"]
    assert result["expires_in_seconds"] == maintenance_ops.PLAN_TOKEN_TTL_SECONDS
    assert result["counts"]["planned_items"] == 93, f"92 路径 + 1 孤儿 = 93 项，实际 {result['counts']}"
    assert result["counts"]["planned_updates"] == 94, "孤儿项需双表改指（下载表 + 收藏表）"
    assert sample["dangling"][0]["target"].endswith(".pdf")


def test_dry_run_unknown_op_404() -> None:
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.dry_run("nope", "x.db")
    assert exc.value.status_code == 404


# ── apply：令牌校验 ─────────────────────────────────────────
def test_apply_rejects_unknown_token(db: Database) -> None:
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", "forged-token", db.path)
    assert exc.value.code == "plan_token_invalid"
    assert exc.value.status_code == 409


def test_apply_rejects_token_from_another_op() -> None:
    extra = maintenance_ops.MaintenanceOp(
        op_id="test_other",
        risk_level=maintenance_ops.RISK_LOW,
        mutates_db=False,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=5,
        plan_fn=lambda **_kw: {},
        render_fn=lambda **_kw: {"plan_hash": "", "counts": {}},
    )
    try:
        maintenance_ops.register_op(extra)
        token = maintenance_ops._issue_token(maintenance_ops.get_op("test_other"), "h", {})  # noqa: SLF001
        with pytest.raises(maintenance_ops.MaintenanceError) as exc:
            maintenance_ops.apply("data_repair", token, "unused.db")
        assert exc.value.code == "plan_token_mismatch"
    finally:
        maintenance_ops.unregister_op("test_other")


def test_apply_rejects_expired_token(db: Database, monkeypatch) -> None:
    monkeypatch.setattr(maintenance_ops, "PLAN_TOKEN_TTL_SECONDS", -1)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path)
    assert exc.value.code == "plan_token_expired"


def test_apply_rejects_stale_plan_after_data_changed(db: Database, tmp_path: Path) -> None:
    sample = _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    # 干跑后数据变了（模拟其他写入）→ 重算计划哈希不匹配
    fd_id = sample["dangling"][0]["fd_id"]
    db.execute("UPDATE favorite_downloads SET local_path='changed-by-someone.pdf' WHERE id=?", (fd_id,))
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: "")
    assert exc.value.code == "plan_stale"
    assert exc.value.status_code == 409


def test_apply_token_is_single_use(db: Database, tmp_path: Path) -> None:
    _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: db.backup(str(tmp_path / "b1.bak")))
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path)
    assert exc.value.code == "plan_token_invalid"


# ── apply：备份 / 单事务 / 幂等 / before-after ───────────────
def test_apply_generates_backup_and_is_idempotent(db: Database, tmp_path: Path) -> None:
    sample = _build_93_sample(db, tmp_path)
    before = maintenance_ops.dry_run("data_repair", db.path)
    backups: list[str] = []

    def backup_fn() -> str:
        path = db.backup(str(tmp_path / "backups" / "maint.bak"))
        backups.append(path)
        return path

    result = maintenance_ops.apply(
        "data_repair",
        before["plan_token"],
        db.path,
        backup_fn=backup_fn,
        audit_resource="POST /api/maintenance/ops/data_repair/apply",
    )
    assert backups and Path(backups[0]).exists(), "apply 前必须生成备份文件"
    assert result["backup_file"] == backups[0]
    assert result["applied_rows"] == 94, f"92 路径 + 2 孤儿改指 = 94 行，实际 {result['applied_rows']}"
    assert result["already_clean"] is False
    assert result["before"]["planned_updates"] == 94
    assert result["after"]["planned_updates"] == 0, "apply 后计划必须收敛为空（幂等）"
    # 抽查：done 路径已改指唯一索引路径；孤儿的下载表与收藏表都改指存活行
    fixed = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (sample["dangling"][0]["fd_id"],))
    assert fixed["local_path"] == sample["dangling"][0]["target"]
    orphan_fd = db.fetchone("SELECT record_id FROM favorite_downloads WHERE id=?", (sample["orphan_fd_id"],))
    orphan_fav = db.fetchone("SELECT record_id FROM user_favorites WHERE id=?", (sample["orphan_fav_id"],))
    assert orphan_fd["record_id"] == sample["survivor"]
    assert orphan_fav["record_id"] == sample["survivor"]
    # 域审计（与 UPDATE 同事务）恰好 1 条
    assert _count(db, "audit_logs") == 1
    domain_audit = db.fetchone("SELECT action, resource FROM audit_logs")
    assert domain_audit["action"] == data_repair.AUDIT_ACTION
    assert domain_audit["resource"].endswith("/apply")


def test_apply_empty_plan_is_noop_without_backup_or_audit(db: Database, tmp_path: Path) -> None:
    """计划为空的 apply：不备份、不开事务、不写审计（幂等空计划语义）。"""
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    called: list[int] = []
    result = maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: called.append(1) or "x.bak")
    assert result["already_clean"] is True
    assert result["applied_rows"] == 0
    assert called == [], "空计划不得触发备份"
    assert _count(db, "audit_logs") == 0


def test_apply_requires_backup_when_backup_fn_missing(db: Database, tmp_path: Path) -> None:
    _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path, backup_fn=None)
    assert exc.value.code == "backup_unavailable"
    assert _count(db, "audit_logs") == 0


def test_apply_aborts_when_backup_fails(db: Database, tmp_path: Path) -> None:
    _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: "")
    assert exc.value.code == "backup_failed"
    assert _count(db, "audit_logs") == 0


# ── 单飞锁 ──────────────────────────────────────────────────
def test_concurrent_apply_on_same_op_is_rejected(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    """同一 op 的第二个 apply 在第一个未结束时必须 409 `op_locked`。"""
    from pilotstd.core import task_history

    started = threading.Event()
    release = threading.Event()
    entered: list[str] = []

    def slow_apply(**_kwargs: Any) -> dict[str, Any]:
        entered.append("apply")
        started.set()
        assert release.wait(10), "测试自身超时"
        return {"applied_rows": 1, "audit_log_id": 0}

    slow_op = maintenance_ops.MaintenanceOp(
        op_id="test_slow",
        risk_level=maintenance_ops.RISK_MEDIUM,
        mutates_db=True,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=5,
        plan_fn=lambda **_kw: {},
        render_fn=lambda **_kw: {"plan_hash": "0" * 64, "counts": {"planned_updates": 1}},
        apply_fn=slow_apply,
    )
    maintenance_ops.register_op(slow_op)
    task_history._set_db_override(db)
    tokens = [maintenance_ops.dry_run("test_slow", db.path)["plan_token"] for _ in range(2)]
    errors: list[maintenance_ops.MaintenanceError] = []

    def first() -> None:
        maintenance_ops.apply("test_slow", tokens[0], db.path)

    def second() -> None:
        try:
            maintenance_ops.apply("test_slow", tokens[1], db.path)
        except maintenance_ops.MaintenanceError as exc:
            errors.append(exc)

    try:
        t1 = threading.Thread(target=first)
        t1.start()
        assert started.wait(10), "第一个 apply 未进入执行"
        t2 = threading.Thread(target=second)
        t2.start()
        t2.join(10)
        release.set()
        t1.join(10)
    finally:
        release.set()
        maintenance_ops.unregister_op("test_slow")
        task_history._set_db_override(None)
    assert errors and errors[0].code == "op_locked"
    assert errors[0].status_code == 409
    assert entered == ["apply"], "第二个请求不得进入 apply 回调"
    assert audits and audits[-1]["action"] in {maintenance_ops.AUDIT_APPLY, maintenance_ops.AUDIT_APPLY_FAILED}
    assert any(
        entry["action"] == maintenance_ops.AUDIT_APPLY_FAILED
        and entry["detail"].get("error_code") == "op_locked"
        for entry in audits
    ), "op_locked 必须写失败审计"
    skipped_rows = db.fetchall(
        "SELECT status, error_message FROM task_execution_history WHERE task_name = ? AND status = 'skipped'",
        (maintenance_ops.TASK_APPLY,),
    )
    assert skipped_rows and skipped_rows[0]["error_message"] == "locked"


# ── 审计 ────────────────────────────────────────────────────
def test_apply_writes_envelope_audit_without_business_payload(
    db: Database, tmp_path: Path, audits: list[dict[str, Any]]
) -> None:
    _build_93_sample(db, tmp_path)
    before = maintenance_ops.dry_run("data_repair", db.path)
    maintenance_ops.apply(
        "data_repair",
        before["plan_token"],
        db.path,
        backup_fn=lambda: db.backup(str(tmp_path / "b.bak")),
        user_id=7,
        audit_resource="POST /api/maintenance/ops/data_repair/apply",
        audit_extra={"from_ip": "127.0.0.1"},
    )
    assert len(audits) == 1
    entry = audits[0]
    assert entry["action"] == maintenance_ops.AUDIT_APPLY
    assert entry["user_id"] == 7
    assert entry["resource"] == "POST /api/maintenance/ops/data_repair/apply"
    detail = entry["detail"]
    assert detail["op_id"] == "data_repair"
    assert detail["plan_hash"] == before["plan_hash"]
    assert detail["applied_rows"] == 94
    assert detail["before"]["planned_updates"] == 94
    assert detail["after"]["planned_updates"] == 0
    assert detail["from_ip"] == "127.0.0.1"
    assert "duration_ms" in detail
    assert "plans" not in detail and "items" not in detail, "审计 detail 不得含业务数据/路径清单"


def test_apply_failure_writes_failed_audit(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    db.execute("UPDATE favorite_downloads SET local_path='drifted-away.pdf' WHERE id=1")
    with pytest.raises(maintenance_ops.MaintenanceError):
        maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: "b.bak")
    assert audits[-1]["action"] == maintenance_ops.AUDIT_APPLY_FAILED
    assert audits[-1]["detail"]["error_code"] == "plan_stale"
    assert "plans" not in audits[-1]["detail"]


# ── task_execution_history（/monitor/tasks 可见）─────────────
def test_dry_run_and_apply_are_recorded_in_task_history(db: Database, tmp_path: Path) -> None:
    from pilotstd.core import task_history

    _build_93_sample(db, tmp_path)
    before = maintenance_ops.dry_run("data_repair", db.path)
    maintenance_ops.apply(
        "data_repair", before["plan_token"], db.path, backup_fn=lambda: db.backup(str(tmp_path / "b.bak"))
    )
    rows = task_history.get_task_runs("maintenance_op_dry_run")["items"]
    assert rows and rows[0]["status"] == "success"
    assert rows[0]["trigger"] == "manual"
    applies = task_history.get_task_runs("maintenance_op_apply")["items"]
    assert applies and applies[0]["status"] == "success"
    assert applies[0]["trigger"] == "manual"
    assert applies[0]["duration_ms"] is not None


def test_apply_stale_plan_records_error_in_task_history(db: Database, tmp_path: Path) -> None:
    from pilotstd.core import task_history

    _build_93_sample(db, tmp_path)
    token = maintenance_ops.dry_run("data_repair", db.path)["plan_token"]
    db.execute("UPDATE favorite_downloads SET local_path='drifted.pdf' WHERE id=1")
    with pytest.raises(maintenance_ops.MaintenanceError):
        maintenance_ops.apply("data_repair", token, db.path, backup_fn=lambda: "b.bak")
    applies = task_history.get_task_runs("maintenance_op_apply")["items"]
    assert applies and applies[0]["status"] == "error"
    assert applies[0]["error_message"] and len(applies[0]["error_message"]) <= 1000


def test_failed_dry_run_records_error_in_task_history(tmp_path: Path) -> None:
    from pilotstd.core import task_history

    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.dry_run("data_repair", str(tmp_path / "missing.db"))
    assert exc.value.code == "database_unavailable"
    rows = task_history.get_task_runs("maintenance_op_dry_run")["items"]
    assert rows and rows[0]["status"] == "error"


# ── 超时看门狗 ──────────────────────────────────────────────
def test_deadline_watchdog_signals_expiry(monkeypatch) -> None:
    import time as _time

    expired = data_repair._deadline_watchdog(_time.monotonic() - 1)  # noqa: SLF001
    alive = data_repair._deadline_watchdog(_time.monotonic() + 60)  # noqa: SLF001
    assert expired() == 1
    assert alive() == 0


def test_apply_timeout_is_mapped_to_controlled_error(db: Database, monkeypatch, audits: list[dict[str, Any]]) -> None:
    import pilotstd.monitor.data_repair as dr

    def boom(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        raise dr.PlanTimeoutError("interrupted")

    # 注册表里的 plan_fn 在调用时按模块属性查找 build_plan_from_db → 打补丁即生效
    monkeypatch.setattr(dr, "build_plan_from_db", boom)
    token = maintenance_ops._issue_token(maintenance_ops.get_op("data_repair"), "h" * 64, {})  # noqa: SLF001
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        maintenance_ops.apply("data_repair", token, db.path)
    assert exc.value.code == "apply_timeout"
    assert audits[-1]["action"] == maintenance_ops.AUDIT_APPLY_FAILED


# ── 93 项同类样本：干跑 → apply → 复核 ───────────────────────
def test_93_item_sample_repair_roundtrip(db: Database, tmp_path: Path) -> None:
    sample = _build_93_sample(db, tmp_path)
    dry = maintenance_ops.dry_run("data_repair", db.path)
    assert dry["counts"]["planned_items"] == 93
    result = maintenance_ops.apply(
        "data_repair", dry["plan_token"], db.path, backup_fn=lambda: db.backup(str(tmp_path / "b.bak"))
    )
    assert result["applied_rows"] == 94
    remaining = db.fetchone(
        "SELECT COUNT(*) AS c FROM favorite_downloads WHERE status='done' AND (local_path IS NULL OR local_path='')"
    )
    assert remaining["c"] == 0, "全部 done 路径漂移应已修复"
    # 每条 done 行的 local_path 都应指向该标准号对应的索引路径（唯一候选）
    for item in sample["dangling"][:5]:
        row = db.fetchone("SELECT local_path FROM favorite_downloads WHERE id=?", (item["fd_id"],))
        assert row["local_path"] == item["target"]
    # 修复后重新干跑必须为空（幂等收敛）
    again = maintenance_ops.dry_run("data_repair", db.path)
    assert again["counts"]["planned_updates"] == 0

def test_execute_apply_accepts_relocatable_as_planned_count() -> None:
    """root_relocation 的 relocatable 不能被误判为空计划（0.274.12）。"""
    import time

    op = maintenance_ops.MaintenanceOp(
        op_id="fake_root_relocation",
        risk_level=maintenance_ops.RISK_LOW,
        mutates_db=True,
        backup_required=False,
        dry_run_supported=True,
        timeout_seconds=5,
        plan_fn=lambda **_: {"counts": {"relocatable": 2}},
        render_fn=lambda **_: {"plan_hash": "h", "counts": {"relocatable": 2}},
        apply_fn=lambda **_: {"applied_rows": 2},
    )
    record = maintenance_ops.PlanTokenRecord(
        token="t", op_id=op.op_id, plan_hash="h", counts={"relocatable": 2}, expires_at=time.time() + 60
    )

    result = maintenance_ops._execute_apply(  # noqa: SLF001
        op, record, ":memory:", None, 1, "resource"
    )

    assert result["applied_rows"] == 2
    assert result["already_clean"] is False
