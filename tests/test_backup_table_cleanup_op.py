# tests/test_backup_table_cleanup_op.py
"""`announcement_backup_table_cleanup` 维护 op：受控清理迁移列级备份表（DEP-04）。

用户边界（2027-01-02）：只删 `announcement_record_bak_20261120` / `announcement_record_bak_20261125`
两张迁移列级备份表；保留 3 张 `_bak_20261125_*` 小表；删除前必须自动整库备份；不碰其它表。

覆盖：dry-run 只读盘点/计数/稳定 plan_hash；空计划幂等；apply 只 DROP 白名单两张表 +
apply 前备份（备份内仍有原表）+ 域审计/包络审计；保留表与无关表不动；plan_stale
（dry-run 后行数变化、事务内重算、白名额外计划项）；幂等收敛；API 层 token+confirm。
全部用例只操作 pytest 临时库，不触碰真实 DB/生产。
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

import docker.api.maintenance as maintenance_api
from docker.api.maintenance import router as maintenance_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.manager import get_manager_dep
from docker.session_store import get_session_store
from pilotstd.core.db import Database
from pilotstd.monitor import backup_table_cleanup as cleanup
from pilotstd.monitor import data_repair, maintenance_ops
from pilotstd.monitor.maintenance_ops import MaintenanceError, PlanStaleError

_OP_ID = cleanup.OP_ID
_BIG_1 = "announcement_record_bak_20261120"
_BIG_2 = "announcement_record_bak_20261125"
# 两张待删表的样本行数（小样本，便于断言行数=applied_rows 与审计明细）
_BIG_ROWS = {_BIG_1: 5, _BIG_2: 7}
# 用户明确保留的 3 张小表
_SMALL_ROWS = {
    "_bak_20261125_file_index_status": 3,
    "_bak_20261125_pending": 2,
    "_bak_20261125_notification_user": 4,
}
# 不在白名单的相似表/无关表：一张都不能删
_OTHER_ROWS = {
    "announcement_record_bak_20261126": 3,
    "announcement_record_bak_20261120_copy": 1,
    "unrelated_keep_me": 2,
}
_SAMPLE_ROWS_TOTAL = sum(_BIG_ROWS.values())


@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库（空库自带全部表）；每个用例独立临时文件。"""
    database = Database(str(tmp_path / "backup_cleanup.db"))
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


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_maintenance_api(_isolate_env_standard_test_creds):
    """API 契约用例启用标准测试凭证 env 隔离（与 test_api_maintenance_ops 同法）。"""
    pass


# ── 样本构造 ─────────────────────────────────────────────────
def _make_table(db: Database, name: str, count: int) -> None:
    """建一张与迁移备份表同形的样本表并插入 count 行（列内容仅用于证明审计不落业务数据）。"""
    db.execute(f'CREATE TABLE "{name}" (id INTEGER PRIMARY KEY, standard_number TEXT, superseded_by TEXT)')
    db.executemany(
        f'INSERT INTO "{name}" (id, standard_number, superseded_by) VALUES (?, ?, ?)',
        [(index, f"GB/T {index}-2020", "") for index in range(1, count + 1)],
    )


def _seed(db: Database) -> None:
    """两张待删大表 + 3 张保留小表 + 相似/无关表（全部小样本）。"""
    for name, count in {**_BIG_ROWS, **_SMALL_ROWS, **_OTHER_ROWS}.items():
        _make_table(db, name, count)


def _tables(db: Database) -> set[str]:
    return {str(row["name"]) for row in db.fetchall("SELECT name FROM sqlite_master WHERE type='table'")}


def _rows(db: Database, name: str) -> int:
    return int(db.fetchone(f'SELECT COUNT(*) AS c FROM "{name}"')["c"])


def _audit_actions(db: Database) -> list[str]:
    return [row["action"] for row in db.fetchall("SELECT action FROM audit_logs ORDER BY id")]


# ── dry-run：只读盘点 / 计数 / 哈希 ───────────────────────────
def test_dry_run_is_read_only_and_counts_two_whitelisted_tables(
    db: Database, audits: list[dict[str, Any]]
) -> None:
    _seed(db)
    before_tables = _tables(db)
    before_rows = {name: _rows(db, name) for name in {**_BIG_ROWS, **_SMALL_ROWS, **_OTHER_ROWS}}
    before_audits = _audit_actions(db)

    dry = maintenance_ops.dry_run(_OP_ID, db.path)

    assert dry["dry_run"] is True
    assert dry["op_id"] == _OP_ID
    assert dry["plan_token"]
    assert len(dry["plan_hash"]) == 64
    counts = dry["counts"]
    assert counts["planned_tables"] == 2
    assert counts["planned_updates"] == 2, "框架用 planned_updates 判计划非空（=待删表数）"
    assert counts["rows_total"] == _SAMPLE_ROWS_TOTAL
    assert counts["tables"] == [
        {"name": _BIG_1, "rows": 5, "action": cleanup.ACTION_DROP_TABLE},
        {"name": _BIG_2, "rows": 7, "action": cleanup.ACTION_DROP_TABLE},
    ]
    assert isinstance(counts["db_size_mb"], float) and counts["db_size_mb"] > 0
    assert isinstance(counts["free_pages"], int)
    # 3 张保留小表只读盘点展示（action=keep），不进入 items/plan_hash
    assert counts["preserved_tables"] == [
        {"name": name, "rows": count, "action": cleanup.ACTION_KEEP_TABLE}
        for name, count in _SMALL_ROWS.items()
    ]
    assert counts["preserved_rows_total"] == sum(_SMALL_ROWS.values())
    # dry-run 不写库：表集合/行数/审计行全部不变，也没有域审计
    assert _tables(db) == before_tables
    assert {name: _rows(db, name) for name in before_rows} == before_rows
    assert _audit_actions(db) == before_audits == []
    assert audits == [], "dry-run 连包络审计都不写（失败/成功均由框架语义决定）"
    # 同一数据重复 dry-run → 同一 plan_hash（令牌绑定前提）
    again = maintenance_ops.dry_run(_OP_ID, db.path)
    assert again["plan_hash"] == dry["plan_hash"]
    assert again["counts"]["tables"] == counts["tables"]


def test_plan_hash_is_sorted_json_sha256_of_name_rows_action(db: Database) -> None:
    _seed(db)
    plan = cleanup.build_plan_from_db(db.path)
    expected_rows = [
        {"name": _BIG_1, "rows": 5, "action": "drop_table"},
        {"name": _BIG_2, "rows": 7, "action": "drop_table"},
    ]
    # 与写入顺序无关：按表名排序后 JSON 的 sha256；表名/行数/动作任一变化都必须换哈希
    blob = json.dumps(expected_rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert cleanup.canonical_plan_hash(plan) == hashlib.sha256(blob.encode("utf-8")).hexdigest()
    assert cleanup.canonical_plan_hash(cleanup.build_plan_from_db(db.path)) == cleanup.canonical_plan_hash(plan)
    # 行数变化 → 哈希变化（plan_stale 的判据）
    db.execute(f'INSERT INTO "{_BIG_2}" (id, standard_number, superseded_by) VALUES (99, "GB/T 99-2020", "")')
    assert cleanup.canonical_plan_hash(cleanup.build_plan_from_db(db.path)) != cleanup.canonical_plan_hash(plan)


def test_empty_plan_is_already_clean_without_backup_or_audit(
    db: Database, audits: list[dict[str, Any]]
) -> None:
    """两张表都不存在（已清理/全新库）→ planned_updates=0，不报错、不备份、不写域审计。"""
    _make_table(db, "_bak_20261125_pending", 2)  # 只留一张保留小表，验证空计划仍可盘点
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    assert dry["plan_hash"] == cleanup.canonical_plan_hash({"items": []}), "空计划哈希稳定"
    assert dry["counts"]["planned_tables"] == 0
    assert dry["counts"]["planned_updates"] == 0
    assert dry["counts"]["rows_total"] == 0
    assert dry["counts"]["tables"] == []
    assert dry["items"] == []
    assert [item["name"] for item in dry["counts"]["preserved_tables"]] == ["_bak_20261125_pending"]
    calls: list[int] = []
    result = maintenance_ops.apply(
        _OP_ID,
        dry["plan_token"],
        db.path,
        backup_fn=lambda: calls.append(1) or "/tmp/should-not-be-used.bak",
        user_id=1,
    )
    assert result["already_clean"] is True
    assert result["applied_rows"] == 0
    assert result["backup_file"] == ""
    assert result["audit_log_id"] == 0
    assert result["after"]["planned_updates"] == 0
    assert calls == [], "空计划不得触发备份"
    assert _audit_actions(db) == [], "空计划不得写域审计"
    assert audits and audits[-1]["action"] == maintenance_ops.AUDIT_APPLY
    assert audits[-1]["detail"]["outcome"] == "noop"


# ── apply：只删白名单两张表 + 备份 + 审计 ─────────────────────
def test_apply_drops_only_whitelisted_tables_with_backup_and_domain_audit(
    db: Database, tmp_path: Path, audits: list[dict[str, Any]]
) -> None:
    _seed(db)
    before_tables = _tables(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    backup_calls: list[str] = []

    def backup_fn() -> str:
        path = db.backup(str(tmp_path / "backups" / "maint_backup_table_cleanup.bak"))
        backup_calls.append(path)
        return path

    result = maintenance_ops.apply(
        _OP_ID,
        dry["plan_token"],
        db.path,
        backup_fn=backup_fn,
        user_id=7,
        audit_resource=f"POST /api/maintenance/ops/{_OP_ID}/apply",
    )

    assert result["applied_rows"] == _SAMPLE_ROWS_TOTAL, "applied_rows = 被删两张表的行数总和"
    assert result["already_clean"] is False
    assert backup_calls == [result["backup_file"]], "backup_required：apply 前必须先整库备份"
    backup_path = Path(result["backup_file"])
    assert backup_path.exists()
    assert result["before"]["planned_tables"] == 2
    assert result["after"]["planned_tables"] == 0
    assert result["after"]["planned_updates"] == 0
    assert result["after"]["rows_total"] == 0
    assert result["after"]["tables"] == []
    # 备份是删除前的整库快照：两张待删表与行数都还在备份里（回滚依据）
    backup_conn = sqlite3.connect(str(backup_path))
    try:
        backup_tables = {
            str(row[0]) for row in backup_conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {_BIG_1, _BIG_2} <= backup_tables
        for name, count in _BIG_ROWS.items():
            assert backup_conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] == count
    finally:
        backup_conn.close()
    # 只删白名单两张表：3 张保留小表 + 相似/无关表 + 既有系统表全部原样存在
    after_tables = _tables(db)
    assert _BIG_1 not in after_tables and _BIG_2 not in after_tables
    assert after_tables == before_tables - {_BIG_1, _BIG_2}
    for name, count in {**_SMALL_ROWS, **_OTHER_ROWS}.items():
        assert _rows(db, name) == count, f"非白名单表 {name} 不得被改动"
    # 域审计（与 DROP 同事务）恰好 1 条：只含 plan_hash/counts/表名/行数，不落业务数据
    domain = db.fetchall(
        "SELECT action, resource, detail, user_id FROM audit_logs WHERE action=?", (cleanup.AUDIT_ACTION,)
    )
    assert len(domain) == 1
    assert domain[0]["user_id"] == 7
    assert domain[0]["resource"] == f"POST /api/maintenance/ops/{_OP_ID}/apply"
    detail = json.loads(domain[0]["detail"])
    assert set(detail) == {"plan_hash", "counts", "tables"}
    assert detail["plan_hash"] == dry["plan_hash"]
    assert detail["tables"] == [
        {"name": _BIG_1, "rows": 5, "action": "drop_table"},
        {"name": _BIG_2, "rows": 7, "action": "drop_table"},
    ]
    assert detail["counts"]["rows_total"] == _SAMPLE_ROWS_TOTAL
    assert result["audit_log_id"] > 0
    assert "GB/T" not in domain[0]["detail"], "审计 detail 不得落标准号等业务数据"
    # 包络审计：成功 + before/after + backup_file，不含业务明细
    envelope = audits[-1]
    assert envelope["action"] == maintenance_ops.AUDIT_APPLY
    assert envelope["detail"]["op_id"] == _OP_ID
    assert envelope["detail"]["plan_hash"] == dry["plan_hash"]
    assert envelope["detail"]["applied_rows"] == _SAMPLE_ROWS_TOTAL
    assert envelope["detail"]["before"]["tables"] == dry["counts"]["tables"]
    assert envelope["detail"]["after"]["tables"] == []
    assert envelope["detail"]["backup_file"] == str(backup_path)
    assert "plans" not in envelope["detail"] and "items" not in envelope["detail"]


def test_apply_is_idempotent_after_cleanup(db: Database, audits: list[dict[str, Any]]) -> None:
    _seed(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    first = maintenance_ops.apply(_OP_ID, dry["plan_token"], db.path, backup_fn=lambda: "/tmp/b.bak", user_id=1)
    assert first["applied_rows"] == _SAMPLE_ROWS_TOTAL

    second = maintenance_ops.dry_run(_OP_ID, db.path)
    assert second["counts"]["planned_tables"] == 0
    assert second["counts"]["planned_updates"] == 0
    assert second["counts"]["rows_total"] == 0
    assert second["counts"]["tables"] == []
    assert second["plan_hash"] == cleanup.canonical_plan_hash({"items": []})
    # 3 张保留小表仍在，dry-run 仍只读盘点它们
    assert [item["name"] for item in second["counts"]["preserved_tables"]] == list(_SMALL_ROWS)
    calls: list[int] = []
    applied = maintenance_ops.apply(
        _OP_ID, second["plan_token"], db.path, backup_fn=lambda: calls.append(1) or "/tmp/b2.bak", user_id=1
    )
    assert applied["already_clean"] is True
    assert applied["applied_rows"] == 0
    assert applied["after"]["planned_updates"] == 0
    assert calls == [], "幂等空计划不得再次备份"
    domain_actions = [row["action"] for row in db.fetchall("SELECT action FROM audit_logs")]
    assert domain_actions.count(cleanup.AUDIT_ACTION) == 1, "幂等空计划不得重复写域审计"
    for name, count in _SMALL_ROWS.items():
        assert _rows(db, name) == count


# ── plan_stale：dry-run 后数据变化 / 事务内重算 / 白名额外计划项 ──
def test_apply_after_row_change_is_stale_and_keeps_tables(
    db: Database, audits: list[dict[str, Any]]
) -> None:
    _seed(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    # dry-run 后行数变化（新增一行）→ plan_hash 变化 → 409 语义、全有或全无
    db.execute(f'INSERT INTO "{_BIG_2}" (id, standard_number, superseded_by) VALUES (99, "GB/T 99-2020", "")')
    calls: list[int] = []
    with pytest.raises(PlanStaleError) as excinfo:
        maintenance_ops.apply(
            _OP_ID,
            dry["plan_token"],
            db.path,
            backup_fn=lambda: calls.append(1) or "/tmp/stale.bak",
            user_id=1,
        )
    assert excinfo.value.code == "plan_stale"
    assert excinfo.value.status_code == 409
    assert calls == [], "计划已漂移时不得进入备份/删除阶段"
    assert _BIG_1 in _tables(db) and _BIG_2 in _tables(db)
    assert _rows(db, _BIG_2) == 8
    assert _audit_actions(db) == [], "plan_stale 不得留下域审计"
    assert audits[-1]["action"] == maintenance_ops.AUDIT_APPLY_FAILED
    assert audits[-1]["detail"]["error_code"] == "plan_stale"


def test_in_transaction_recheck_rolls_back_when_rows_change(db: Database) -> None:
    """绕过框架预检直接 apply 旧计划：事务内重算哈希不一致 → PlanStaleError 回滚。"""
    _seed(db)
    plan = cleanup.build_plan_from_db(db.path)
    db.execute(f'INSERT INTO "{_BIG_2}" (id, standard_number, superseded_by) VALUES (99, "GB/T 99-2020", "")')
    conn = data_repair.open_connection(db.path, write=True)
    try:
        with pytest.raises(PlanStaleError):
            cleanup.apply_plan(conn, plan, user_id=1)
    finally:
        conn.close()
    assert _BIG_1 in _tables(db) and _BIG_2 in _tables(db), "事务内校验失败必须整体回滚"
    assert _audit_actions(db) == []


def test_apply_refuses_plan_item_outside_whitelist(db: Database) -> None:
    """计划里出现白名单外/动作不符的表名 → 拒绝执行，绝不 DROP 任意表。"""
    _seed(db)
    forged = {
        "items": [
            {"name": "unrelated_keep_me", "rows": 2, "action": "drop_table"},
            {"name": _BIG_1, "rows": 5, "action": "drop_table"},
        ],
        "counts": {"planned_updates": 2, "rows_total": 7},
    }
    conn = data_repair.open_connection(db.path, write=True)
    try:
        with pytest.raises(PlanStaleError):
            cleanup.apply_plan(conn, forged, user_id=1)
    finally:
        conn.close()
    assert "unrelated_keep_me" in _tables(db), "白名单外的表不得被 DROP"
    assert _BIG_1 in _tables(db), "计划含非法项时一张表都不能删"
    assert _audit_actions(db) == []


# ── 框架 apply 令牌 ─────────────────────────────────────────
def test_framework_apply_rejects_unknown_token(db: Database, audits: list[dict[str, Any]]) -> None:
    _seed(db)
    with pytest.raises(MaintenanceError) as excinfo:
        maintenance_ops.apply(_OP_ID, "forged-token", db.path, backup_fn=lambda: "/tmp/b.bak", user_id=1)
    assert excinfo.value.code == "plan_token_invalid"
    assert excinfo.value.status_code == 409
    assert _BIG_1 in _tables(db) and _BIG_2 in _tables(db)
    assert _audit_actions(db) == []
    assert audits == [], "令牌校验失败在进入执行前拒绝，不写包络审计"


def test_apply_without_backup_fn_is_refused(db: Database) -> None:
    _seed(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)
    with pytest.raises(MaintenanceError) as excinfo:
        maintenance_ops.apply(_OP_ID, dry["plan_token"], db.path, user_id=1)
    assert excinfo.value.code == "backup_unavailable"
    assert _BIG_1 in _tables(db) and _BIG_2 in _tables(db)
    assert _audit_actions(db) == []


# ── API 层：dry-run 通用端点 + apply 必须 token+confirm ──────
def _make_token(role: str = "admin") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)}, SECRET, algorithm="HS256"
    )


def _login(client: TestClient, role: str = "admin") -> None:
    token = _make_token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """最小应用：维护路由 + 认证中间件；manager.db 指向带样本表的临时库。"""
    database = Database(str(tmp_path / "api_app.db"))
    _seed(database)
    maintenance_ops.reset_tokens()
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    mgr = MagicMock()
    mgr.db = database
    mgr.notification_mgr = MagicMock()
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(maintenance_api.maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    test_client = TestClient(app)
    test_client.captured_audits = captured  # type: ignore[attr-defined]
    yield test_client, database
    maintenance_ops.reset_tokens()
    database.close_all()


def test_api_dry_run_exposes_counts_and_apply_needs_token_and_confirm(api_client) -> None:
    client, app_db = api_client
    _login(client)
    _csrf(client)
    dry_resp = client.post(f"/api/maintenance/ops/{_OP_ID}/dry-run")
    assert dry_resp.status_code == 200, dry_resp.text
    dry = dry_resp.json()
    assert dry["op_id"] == _OP_ID
    assert dry["dry_run"] is True
    assert dry["counts"]["planned_tables"] == 2
    assert dry["counts"]["planned_updates"] == 2
    assert dry["counts"]["rows_total"] == _SAMPLE_ROWS_TOTAL
    assert dry["counts"]["tables"] == [
        {"name": _BIG_1, "rows": 5, "action": "drop_table"},
        {"name": _BIG_2, "rows": 7, "action": "drop_table"},
    ], "通用响应模型不承载表清单时，counts.tables 必须原样返回表名/行数"
    assert _BIG_1 in _tables(app_db), "dry-run 不得删表"
    token = dry["plan_token"]

    # 1) confirm != true → 422，令牌不消费、表不删
    r = client.post(f"/api/maintenance/ops/{_OP_ID}/apply", json={"plan_token": token, "confirm": False})
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "confirmation_required"
    assert _BIG_1 in _tables(app_db) and _BIG_2 in _tables(app_db)

    # 2) 伪造令牌 → 409，表不删
    r = client.post(f"/api/maintenance/ops/{_OP_ID}/apply", json={"plan_token": "forged", "confirm": True})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "plan_token_invalid"
    assert _BIG_1 in _tables(app_db)

    # 3) 原令牌 + confirm=true → 执行成功，自动备份落盘
    r = client.post(f"/api/maintenance/ops/{_OP_ID}/apply", json={"plan_token": token, "confirm": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["op_id"] == _OP_ID
    assert body["applied_rows"] == _SAMPLE_ROWS_TOTAL
    assert body["already_clean"] is False
    assert body["before"]["planned_updates"] == 2
    assert body["after"]["planned_updates"] == 0
    backup = Path(body["backup_file"])
    assert backup.exists() and backup.parent.name == "backups"
    assert _BIG_1 not in _tables(app_db) and _BIG_2 not in _tables(app_db)
    for name, count in _SMALL_ROWS.items():
        assert _rows(app_db, name) == count
    assert _audit_actions(app_db) == [cleanup.AUDIT_ACTION]
    assert client.captured_audits[-1]["action"] == maintenance_ops.AUDIT_APPLY  # type: ignore[attr-defined]
    assert client.captured_audits[-1]["detail"]["applied_rows"] == _SAMPLE_ROWS_TOTAL  # type: ignore[attr-defined]

    # 4) 令牌一次性：重放 → 409
    r = client.post(f"/api/maintenance/ops/{_OP_ID}/apply", json={"plan_token": token, "confirm": True})
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "plan_token_invalid"
