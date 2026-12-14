"""0.274.20：维护操作 `repair_233`（233 漂移定点修复的 API 入口）契约测试。

核心修复语义已有 `tests/test_repair_233_027417.py` 覆盖；本文件验证**维护操作包络**：

- 注册可见性：`/api/maintenance/ops` 自动列出（通用端点，无新路由）；
- dry-run：232 pending + 1 favorite、漂移 233→0（预测）、`plan_token` 稳定且零变更；
- apply：令牌必需且不能跨 op；232/1、漂移 0、两条域审计、无 DELETE/文件移动；
- 幂等：第二次 apply 0/0、不新增域审计；数据变化后旧令牌 409 `plan_stale`。
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import docker.api.maintenance as maintenance_api  # noqa: E402
from docker.api.maintenance import router as maintenance_router  # noqa: E402
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware  # noqa: E402
from docker.manager import get_manager_dep  # noqa: E402
from docker.session_store import get_session_store  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402
from pilotstd.manager.repair_233 import (  # noqa: E402
    AUDIT_ACTION_FAVORITE,
    AUDIT_ACTION_PENDING,
    FAVORITE_REASON_CODE,
)
from pilotstd.monitor import maintenance_ops, repair_233_op  # noqa: E402
from pilotstd.monitor.maintenance_ops import MaintenanceError, PlanStaleError  # noqa: E402
from pilotstd.monitor.reconcile_checks import (  # noqa: E402
    GROUP_FAVORITE_STALE,
    GROUP_PENDING_MISSING_UNMARKED,
)

_OP_ID = "repair_233"
PENDING_TOTAL = 232
FAVORITE_ID = 123


@pytest.fixture()
def db(tmp_path: Path):
    """真实迁移库（空库自带 pending_lookup / favorite_downloads / audit_logs）。"""
    database = Database(str(tmp_path / "repair_233_op.db"))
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
def audits(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """捕获框架包络审计（不落真实库，域审计仍按 apply_233 落库）。"""
    captured: list[dict[str, Any]] = []
    monkeypatch.setattr(maintenance_ops, "write_audit", lambda **kw: captured.append(kw))
    return captured


@pytest.fixture(scope="module", autouse=True)
def _isolate_env(_isolate_env_standard_test_creds):
    """本模块的 HTTP 用例需要标准测试凭证 env 隔离。"""
    pass


def _seed_pending(db: Database, tmp_path: Path, count: int = PENDING_TOTAL) -> list[int]:
    """造 count 行 pending：file_path 非空、文件不存在、reason 为空；返回行编号。"""
    missing_dir = tmp_path / "missing_standards"  # 只拼路径，不创建目录
    rows = [(f"GB/T {i:05d}-2020", str(missing_dir / f"std_{i:05d}.pdf")) for i in range(1, count + 1)]
    db.executemany(
        "INSERT INTO pending_lookup (standard_number, file_path, status, reason) VALUES (?, ?, 'pending', '')",
        rows,
    )
    return [int(row["id"]) for row in db.fetchall("SELECT id FROM pending_lookup ORDER BY id")]


def _seed_favorite(db: Database, *, favorite_id: int = FAVORITE_ID, status: str = "failed") -> None:
    """造一条满足外键的 user_favorites + favorite_downloads（updated_at 取 2020 年）。"""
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
        " VALUES (?, ?, ?, ?, ?, '2020-01-01T00:00:00')",
        (favorite_id, int(favorite["id"]), int(record["id"]), int(user["id"]), status),
    )


def _audit_rows(db: Database) -> list[dict[str, Any]]:
    """读取域审计（按 id 升序；包络审计已被 fixtures 捕获，不落库）。"""
    return [dict(row) for row in db.fetchall("SELECT id, action, resource, detail FROM audit_logs ORDER BY id")]


def _pending_state(db: Database) -> list[tuple[int, str, str, str]]:
    """读取 pending 行的（id, status, reason, file_path），用于证明"不删行/不改路径"。"""
    return [
        (int(row["id"]), str(row["status"]), str(row["reason"]), str(row["file_path"]))
        for row in db.fetchall("SELECT id, status, reason, file_path FROM pending_lookup ORDER BY id")
    ]


def _favorite(db: Database) -> dict[str, Any]:
    """读取目标收藏行的状态三元组。"""
    row = db.fetchone(
        "SELECT status, reason_code, updated_at FROM favorite_downloads WHERE id = ?",
        (FAVORITE_ID,),
    )
    assert row is not None
    return dict(row)


# ── 注册可见性 ───────────────────────────────────────────────
def test_op_registered_with_framework_contract() -> None:
    """新 op 必须通过通用 `/api/maintenance/ops` 自动暴露（无新路由）。"""
    views = {item["op_id"]: item for item in maintenance_ops.list_op_views()}
    assert _OP_ID in views
    view = views[_OP_ID]
    assert view["mutates_db"] is True
    assert view["backup_required"] is True
    assert view["dry_run_supported"] is True
    assert view["risk_level"] == maintenance_ops.RISK_MEDIUM
    assert view["categories"] == [GROUP_PENDING_MISSING_UNMARKED, GROUP_FAVORITE_STALE]
    assert view["timeout_seconds"] == repair_233_op.DEFAULT_TIMEOUT_SECONDS


# ── dry-run ──────────────────────────────────────────────────
def test_dry_run_reports_232_and_1_without_mutation(db: Database, tmp_path: Path) -> None:
    """干跑给出 232/1、漂移 233→0，但库内零变更、不写审计。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    result = maintenance_ops.dry_run(_OP_ID, db.path)

    assert result["dry_run"] is True
    assert result["plan_token"]
    assert result["counts"]["planned_updates"] == PENDING_TOTAL + 1
    assert result["counts"]["pending_would_update"] == PENDING_TOTAL
    assert result["counts"]["favorite_would_update"] == 1
    assert result["pending"]["would_update"] == PENDING_TOTAL
    assert result["favorite"]["would_update"] == 1
    assert result["drift_before"] == {
        GROUP_PENDING_MISSING_UNMARKED: PENDING_TOTAL,
        GROUP_FAVORITE_STALE: 1,
        "total": PENDING_TOTAL + 1,
    }
    assert result["drift_after"]["total"] == 0
    assert result["pending"]["ids_truncated"] is False
    # 零写入：reason 仍为空、行数不变、收藏仍 failed、无域审计
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"] == 0
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup")["c"] == PENDING_TOTAL
    assert _favorite(db)["status"] == "failed"
    assert _audit_rows(db) == []


def test_plan_hash_is_stable_across_dry_runs(db: Database, tmp_path: Path) -> None:
    """同一数据重复 dry-run → 同一 `plan_hash`（令牌绑定前提）。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    first = maintenance_ops.dry_run(_OP_ID, db.path)
    second = maintenance_ops.dry_run(_OP_ID, db.path)

    assert first["plan_hash"] == second["plan_hash"]
    assert first["plan_hash"] != repair_233_op.canonical_plan_hash({"pending": {"ids": []}, "favorite": {}})


# ── apply 令牌契约 ───────────────────────────────────────────
def test_apply_requires_plan_token(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    """缺令牌/伪造令牌 → 409 `plan_token_invalid`，库内零变更。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)

    with pytest.raises(MaintenanceError) as excinfo:
        maintenance_ops.apply(_OP_ID, "", db.path, backup_fn=lambda: "unused.bak")

    assert excinfo.value.code == "plan_token_invalid"
    assert excinfo.value.status_code == 409
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup WHERE reason = 'file_missing'")["c"] == 0
    assert _audit_rows(db) == []
    assert audits == []


def test_apply_rejects_token_from_another_op(db: Database, tmp_path: Path) -> None:
    """令牌属于另一个 op → 409 `plan_token_mismatch`。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    other = maintenance_ops._issue_token(maintenance_ops.get_op("data_repair"), "h", {})  # noqa: SLF001

    with pytest.raises(MaintenanceError) as excinfo:
        maintenance_ops.apply(_OP_ID, other, db.path, backup_fn=lambda: "unused.bak")

    assert excinfo.value.code == "plan_token_mismatch"
    assert _audit_rows(db) == []


# ── apply 语义 ───────────────────────────────────────────────
def test_apply_updates_232_and_1_with_drift_zero(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    """apply 232/1、漂移 0、两条域审计、行不删/路径不变。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    pending_before = _pending_state(db)
    dry = maintenance_ops.dry_run(_OP_ID, db.path)

    result = maintenance_ops.apply(
        _OP_ID,
        dry["plan_token"],
        db.path,
        backup_fn=lambda: "/tmp/repair_233_backup.db",
        audit_resource=f"POST /api/maintenance/ops/{_OP_ID}/apply",
    )

    assert result["applied_rows"] == PENDING_TOTAL + 1
    assert result["already_clean"] is False
    assert result["before"]["pending_would_update"] == PENDING_TOTAL
    assert result["before"]["favorite_would_update"] == 1
    assert result["before"]["drift_before"]["total"] == PENDING_TOTAL + 1
    assert result["after"]["planned_updates"] == 0
    assert result["after"]["drift_after"]["total"] == 0
    # 232 行仍在：status 不变、reason 改为 file_missing、file_path 原样（无删除/移动）
    pending_after = _pending_state(db)
    assert len(pending_after) == PENDING_TOTAL
    assert {status for _, status, _, _ in pending_after} == {"pending"}
    assert {reason for _, _, reason, _ in pending_after} == {"file_missing"}
    assert [(row_id, path) for row_id, _, _, path in pending_after] == [
        (row_id, path) for row_id, _, _, path in pending_before
    ]
    # 收藏目标行被放弃且带机器原因码
    favorite = _favorite(db)
    assert favorite["status"] == "abandoned"
    assert favorite["reason_code"] == FAVORITE_REASON_CODE
    assert favorite["updated_at"] != "2020-01-01T00:00:00"
    # 域审计由 apply_233 写，动作与顺序可追溯；detail 不落路径
    domain = _audit_rows(db)
    assert [row["action"] for row in domain] == [AUDIT_ACTION_PENDING, AUDIT_ACTION_FAVORITE]
    assert result["audit_ids"] == [int(row["id"]) for row in domain]
    assert result["audit_log_id"] == result["audit_ids"][-1]
    assert all("/standards/" not in str(row["detail"]) for row in domain)
    assert "no_adapter_for_type" in json.dumps(domain[1]["detail"], ensure_ascii=False)
    # 包络审计（框架层）
    assert audits and audits[-1]["action"] == maintenance_ops.AUDIT_APPLY
    assert audits[-1]["detail"]["applied_rows"] == PENDING_TOTAL + 1


def test_second_apply_is_idempotent(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    """第二次 dry-run/apply 0/0、不新增域审计、漂移保持 0、行仍不删。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    first = maintenance_ops.dry_run(_OP_ID, db.path)
    maintenance_ops.apply(
        _OP_ID,
        first["plan_token"],
        db.path,
        backup_fn=lambda: "/tmp/repair_233_backup.db",
    )
    domain_ids = [int(row["id"]) for row in _audit_rows(db)]

    second = maintenance_ops.dry_run(_OP_ID, db.path)
    result = maintenance_ops.apply(
        _OP_ID,
        second["plan_token"],
        db.path,
        backup_fn=lambda: "should-not-be-called.bak",
    )

    assert second["counts"]["planned_updates"] == 0
    assert second["drift_before"]["total"] == 0
    assert result["applied_rows"] == 0
    assert result["already_clean"] is True
    assert result["audit_ids"] == []
    assert [int(row["id"]) for row in _audit_rows(db)] == domain_ids
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup")["c"] == PENDING_TOTAL
    favorite = _favorite(db)
    assert favorite["status"] == "abandoned"
    assert favorite["reason_code"] == FAVORITE_REASON_CODE


def test_apply_rejects_plan_stale_after_data_change(db: Database, tmp_path: Path, audits: list[dict[str, Any]]) -> None:
    """dry-run 后新增一条缺件 pending → 旧令牌 409 `plan_stale`，不产生任何修改/审计。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    token = maintenance_ops.dry_run(_OP_ID, db.path)["plan_token"]
    _seed_pending(db, tmp_path, count=1)  # 数据变化：计划哈希变化
    before = _pending_state(db)

    with pytest.raises(PlanStaleError) as excinfo:
        maintenance_ops.apply(_OP_ID, token, db.path, backup_fn=lambda: "unused.bak")

    assert excinfo.value.code == "plan_stale"
    assert excinfo.value.status_code == 409
    assert _pending_state(db) == before
    assert _audit_rows(db) == []


# ── HTTP 真实入口：通用 ops 端点（无新路由）─────────────────
def _login(client: TestClient) -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    token = jwt.encode(
        {"sub": "1", "role": "admin", "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture()
def api_client(db: Database, monkeypatch: pytest.MonkeyPatch):
    """最小应用：maintenance 路由 + 认证中间件；manager 用真实 DB 替身。"""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    mgr = MagicMock()
    mgr.db = db
    mgr.notification_mgr = MagicMock()
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    monkeypatch.setattr(maintenance_api.maintenance_ops, "write_audit", lambda **kw: None)
    yield TestClient(app)


def test_http_ops_list_dry_run_and_apply(db: Database, tmp_path: Path, api_client: TestClient) -> None:
    """走真实 HTTP：列表 → dry-run → apply（令牌 + confirm），证明用户无需容器 shell。"""
    _seed_pending(db, tmp_path)
    _seed_favorite(db)
    _login(api_client)

    listed = api_client.get("/api/maintenance/ops")
    assert listed.status_code == 200
    assert _OP_ID in {item["op_id"] for item in listed.json()["ops"]}

    dry = api_client.post(f"/api/maintenance/ops/{_OP_ID}/dry-run")
    assert dry.status_code == 200
    dry_body = dry.json()
    assert dry_body["counts"]["pending_would_update"] == PENDING_TOTAL
    assert dry_body["counts"]["favorite_would_update"] == 1
    assert dry_body["counts"]["drift_after"]["total"] == 0

    applied = api_client.post(
        f"/api/maintenance/ops/{_OP_ID}/apply",
        json={"plan_token": dry_body["plan_token"], "confirm": True},
    )
    assert applied.status_code == 200
    body = applied.json()
    assert body["applied_rows"] == PENDING_TOTAL + 1
    assert body["after"]["planned_updates"] == 0
    assert len(body["audit_ids"]) == 2
    assert body["audit_log_id"] == body["audit_ids"][-1]
    assert db.fetchone("SELECT COUNT(*) AS c FROM pending_lookup")["c"] == PENDING_TOTAL
    assert _favorite(db)["status"] == "abandoned"
