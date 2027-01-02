# tests/test_capability_book_apply.py
"""文件型维护 op `capability_book_apply`（能力书回写 P0，0.271.0）。

覆盖（临时能力书 + 临时实测文件 + 隔离 DB，零生产写入）：
- 注册：不启动 lifespan 时注册表只有原 3 个 op；ensure_registered 幂等 +1；
  lifespan 注册失败只记 ERROR 不阻断；框架 apply 明确拒绝非写库 op；
- dry-run：只读（不写 YAML/measurement、不 touch mtime）、令牌/哈希稳定、diff/不稳定/缺失明细；
- apply：备份逐字节 + round-trip 写回（只改 status 测量字段）+ 域审计 + 热加载 + 任务历史；
- 失败路径：令牌一次性/伪造/计划漂移/并发单飞 409；写失败与 reload 失败自动回滚 + 5xx；
- API 层：admin + CSRF、响应新增字段、非 admin/缺 CSRF 403。

测试不启动 FastAPI lifespan（契约：注册只在 lifespan 发生）；API 用例用最小 app + 认证中间件。
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

import docker.app as docker_app
from docker.api.maintenance import router as maintenance_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.manager import get_manager_dep
from docker.session_store import get_session_store
from pilotstd.core.audit import get_db_path
from pilotstd.core.db import Database
from pilotstd.monitor import capability_book_apply as op
from pilotstd.monitor import capability_book_writer as writer
from pilotstd.monitor import capability_measurement, maintenance_ops
from pilotstd.query.routing import service_cache

ORIGINAL_OPS = {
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
}

FIXTURE_YAML = """# 测试能力书（注释用于 round-trip 断言）
schema_version: "3.0"
sites:
  - site_id: alpha
    classification: {level1: 综合, level2: 国内综合}
    capabilities: {supported_types: [GB], industries: [], is_international: false, search_reliability: high}
    constraints: {batch_limit: 50}
    status:
      # alpha 的测量口径
      historical_hit_rate: 0.0
      measurement_status: unknown
      measured_at: null
      sample_size: 0
    notes: alpha 站
  - site_id: gamma
    classification: {level1: 综合, level2: 国内综合}
    capabilities: {supported_types: [GB], industries: [], is_international: false, search_reliability: medium}
    constraints: {batch_limit: 20}
    status:
      historical_hit_rate: 0.0
      measurement_status: measured
      measured_at: "2026-12-06"
      sample_size: 2
      measurement_a:
        run_id: round-a
        started_at: "2026-12-05T05:30:00+00:00"
        finished_at: "2026-12-05T06:00:00+00:00"
        inferred: false
        exact: 2
        semi: 0
        miss: 0
        name_hit: 0
        name_miss: 0
        sample_size: 2
        measured_at: "2026-12-05"
      measurement_b:
        run_id: round-b
        started_at: "2026-12-06T06:30:00+00:00"
        finished_at: "2026-12-06T07:00:00+00:00"
        inferred: false
        exact: 2
        semi: 0
        miss: 0
        name_hit: 0
        name_miss: 0
        sample_size: 2
        measured_at: "2026-12-06"
      measurement_aggregate: {status: exact, unstable: false}
    notes: gamma 站（两轮一致，应为 unchanged）
  - site_id: beta
    classification: {level1: 特色, level2: 按标准类型区分}
    capabilities: {supported_types: [HJ], industries: [], is_international: false, search_reliability: low}
    constraints: {batch_limit: 10}
    status:
      historical_hit_rate: 0.0
      measurement_status: unknown
      measured_at: null
      sample_size: 0
    notes: beta 站（只在 round1，缺失不写）
"""


def _write_measurements(data_dir: Path) -> None:
    """写两轮实测：alpha 变 semi/不稳定、gamma 不变、beta 只在一轮、delta 不在能力书。"""
    directory = data_dir / "capability_measurements"
    directory.mkdir(parents=True, exist_ok=True)
    round1 = {
        "run_id": "round-a",
        "started_at": "2026-12-05T05:30:00+00:00",
        "finished_at": "2026-12-05T06:00:00+00:00",
        "inferred": False,
        "timestamp_source": "raw",
        "sites": {
            "alpha": {"exact": 1, "semi": 0, "miss": 0},
            "gamma": {"exact": 2, "semi": 0, "miss": 0},
            "beta": {"exact": 1, "semi": 0, "miss": 0},
            "delta": {"exact": 1, "semi": 0, "miss": 0},
        },
    }
    round2 = {
        "run_id": "round-b",
        "started_at": "2026-12-06T06:30:00+00:00",
        "finished_at": "2026-12-06T07:00:00+00:00",
        "inferred": False,
        "timestamp_source": "raw",
        "sites": {
            "alpha": {"exact": 0, "semi": 1, "miss": 0},
            "gamma": {"exact": 2, "semi": 0, "miss": 0},
            "delta": {"exact": 1, "semi": 0, "miss": 0},
        },
    }
    (directory / "round-a.json").write_text(json.dumps(round1), encoding="utf-8")
    (directory / "round-b.json").write_text(json.dumps(round2), encoding="utf-8")


@pytest.fixture(autouse=True)
def _isolate_process_state():
    """注册表/令牌/路由单例是进程级状态：每个用例前后清空。"""
    maintenance_ops.unregister_op(op.OP_ID)
    maintenance_ops.reset_tokens()
    service_cache.reset_routing_service()
    yield
    maintenance_ops.unregister_op(op.OP_ID)
    maintenance_ops.reset_tokens()
    service_cache.reset_routing_service()


@pytest.fixture()
def book(tmp_path: Path, monkeypatch) -> Path:
    """临时能力书（含注释）+ 两轮实测；op 的默认路径解析指向它。"""
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    yaml_path = config_dir / "site_capabilities.yaml"
    yaml_path.write_text(FIXTURE_YAML, encoding="utf-8", newline="")
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(capability_measurement, "get_data_dir", lambda: str(data_dir))
    _write_measurements(data_dir)
    monkeypatch.setattr(op, "_resolve_yaml_path", lambda path=None: str(yaml_path))
    return yaml_path


@pytest.fixture()
def registered(book: Path):
    """注册文件型 op（等价 lifespan 的注册结果）。"""
    op.ensure_registered()
    yield book


def _round_ids() -> list[str]:
    return ["round-a", "round-b"]


def _read_audit_rows() -> list[dict[str, Any]]:
    database = Database(get_db_path())
    try:
        rows = database.fetchall("SELECT id, action, resource, detail FROM audit_logs ORDER BY id")
        return [dict(row) for row in rows]
    finally:
        database.close()


def _task_items(task_name: str) -> list[dict[str, Any]]:
    from pilotstd.core import task_history

    return task_history.get_task_runs(task_name)["items"]


def _bump_mtime(path: Path) -> None:
    current = path.stat().st_mtime_ns
    os.utime(path, ns=(current + 1_000_000, current + 1_000_000))


def _apply_failure(callable_: Any) -> maintenance_ops.MaintenanceError:
    with pytest.raises(maintenance_ops.MaintenanceError) as exc:
        callable_()
    return exc.value


# ── 注册（lifespan）────────────────────────────────────────────
class TestRegistration:
    def test_without_lifespan_only_original_three_ops(self) -> None:
        assert {item.op_id for item in maintenance_ops.list_ops()} == ORIGINAL_OPS

    def test_ensure_registered_is_idempotent(self) -> None:
        first = op.ensure_registered()
        second = op.ensure_registered()
        assert first is second
        assert {item.op_id for item in maintenance_ops.list_ops()} == ORIGINAL_OPS | {op.OP_ID}
        assert first.mutates_db is False, "文件型 op 不写库（写文件）"
        assert first.backup_required is False, "框架 DB 备份不适用于文件型 op（op 内做文件备份）"
        assert first.dry_run_supported is True
        assert first.risk_level == maintenance_ops.RISK_MEDIUM
        assert first.timeout_seconds == op.TIMEOUT_SECONDS

    def test_lifespan_helper_registers_op(self) -> None:
        docker_app._register_file_maintenance_ops()  # noqa: SLF001 - 启动期注册入口
        assert op.OP_ID in {item.op_id for item in maintenance_ops.list_ops()}

    def test_lifespan_registration_failure_is_non_fatal(self, monkeypatch, caplog) -> None:
        """决策：注册失败 logger.error 后继续启动（不 fail-fast）。"""

        def broken() -> None:
            raise RuntimeError("synthetic registration failure")

        monkeypatch.setattr(op, "ensure_registered", broken)
        import logging

        with caplog.at_level(logging.ERROR, logger="docker.app"):
            docker_app._register_file_maintenance_ops()  # noqa: SLF001
        assert any("registration failed" in record.message for record in caplog.records)
        assert {item.op_id for item in maintenance_ops.list_ops()} == ORIGINAL_OPS

    def test_framework_apply_rejects_file_op(self, registered: Path) -> None:
        """框架 apply 只支持写库 op：文件型 op 必须显式 422（不静默走 DB 备份）。"""
        token = op.dry_run_op(_round_ids())["plan_token"]
        error = _apply_failure(lambda: maintenance_ops.apply(op.OP_ID, token, "unused.db"))
        assert error.code == "apply_not_supported"
        assert error.status_code == 422


# ── dry-run ────────────────────────────────────────────────────
class TestDryRun:
    def test_dry_run_is_read_only_and_returns_diff(self, registered: Path) -> None:
        config_dir = registered.parent
        yaml_before = registered.read_bytes()
        yaml_mtime = registered.stat().st_mtime_ns
        measurements_before = {
            path.name: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in (config_dir.parent / "data" / "capability_measurements").glob("*.json")
        }
        result = op.dry_run_op(_round_ids())
        assert result["op_id"] == op.OP_ID
        assert result["dry_run"] is True
        assert len(result["plan_hash"]) == 64
        assert result["plan_token"]
        assert result["expires_in_seconds"] == maintenance_ops.PLAN_TOKEN_TTL_SECONDS
        assert result["sites_changed"] == 1
        assert result["sites_unchanged"] == 1
        assert result["unstable"] == ["alpha"]
        assert result["missing"] == ["beta"]
        assert result["unknown"] == ["delta"]
        changed_fields = {item["field"] for item in result["diff"] if item["site_id"] == "alpha"}
        assert changed_fields == set(op.STATUS_FIELDS)
        alpha_round_b = next(item for item in result["diff"] if item["field"] == "measurement_b")
        assert alpha_round_b["after"]["run_id"] == "round-b"
        assert alpha_round_b["before"] is None
        assert result["counts"]["rounds"] == _round_ids()
        assert result["counts"]["interval_seconds"] == 25 * 3600
        # 只读：YAML/实测文件逐字节与 mtime 均不变
        assert registered.read_bytes() == yaml_before
        assert registered.stat().st_mtime_ns == yaml_mtime
        for path in (config_dir.parent / "data" / "capability_measurements").glob("*.json"):
            data, mtime = measurements_before[path.name]
            assert path.read_bytes() == data
            assert path.stat().st_mtime_ns == mtime
        assert _read_audit_rows() == [], "dry-run 不得写审计"

    def test_dry_run_hash_is_stable(self, registered: Path) -> None:
        first = op.dry_run_op(_round_ids())
        second = op.dry_run_op(_round_ids())
        assert first["plan_hash"] == second["plan_hash"]

    @pytest.mark.parametrize(
        ("rounds", "code"),
        [
            ([], "rounds_required"),
            (["only-one"], "rounds_required"),
            (["round-a", "round-a"], "rounds_invalid"),
            (["../escape", "round-b"], "rounds_invalid"),
            (["round-a", "missing"], "measurement_missing"),
        ],
    )
    def test_dry_run_invalid_rounds(self, registered: Path, rounds: list[str], code: str) -> None:
        error = _apply_failure(lambda: op.dry_run_op(rounds))
        assert error.code == code
        assert error.status_code == 422

    def test_dry_run_interval_too_short(self, registered: Path) -> None:
        measurements = registered.parent.parent / "data" / "capability_measurements"
        payload = json.loads((measurements / "round-b.json").read_text(encoding="utf-8"))
        payload["finished_at"] = "2026-12-05T07:00:00+00:00"  # 距 r1 仅 1h
        (measurements / "round-b.json").write_text(json.dumps(payload), encoding="utf-8")
        error = _apply_failure(lambda: op.dry_run_op(_round_ids()))
        assert error.code == "rounds_interval_too_short"
        assert error.status_code == 422

    def test_dry_run_requires_registered_op(self, book: Path) -> None:
        error = _apply_failure(lambda: op.dry_run_op(_round_ids()))
        assert error.code == "op_not_found"
        assert error.status_code == 404


# ── apply ─────────────────────────────────────────────────────
class TestApply:
    def test_apply_writes_backup_audit_and_reloads(self, registered: Path) -> None:
        config_dir = registered.parent
        original = registered.read_bytes()
        started = datetime.now(timezone.utc)
        dry = op.dry_run_op(_round_ids())
        result = op.apply_op(dry["plan_token"], user_id=7, from_ip="10.0.0.8")
        assert result["applied"] is True
        assert result["already_clean"] is False
        assert result["applied_rows"] == 1
        assert result["plan_hash"] == dry["plan_hash"]
        assert result["reloaded"] is True
        assert result["audit_id"] > 0
        backup = Path(result["backup_path"])
        assert backup.exists() and backup.name.startswith("site_capabilities.yaml" + writer.BACKUP_SUFFIX)
        assert backup.read_bytes() == original, "apply 前备份必须与原始文件逐字节一致"
        assert not list(config_dir.glob("*.tmp")), "原子写不得残留 .tmp"
        text = registered.read_text(encoding="utf-8")
        assert text.count(writer.MARKER_LINE) == 1, "文件头标记幂等"
        data = yaml.safe_load(text)
        sites = {site["site_id"]: site for site in data["sites"]}
        assert set(sites) == {"alpha", "beta", "gamma"}, "不得新增/删除站点（delta 是能力书外站点）"
        alpha = sites["alpha"]["status"]
        assert alpha["measurement_status"] == "measured"
        assert alpha["measured_at"] == "2026-12-06"
        assert alpha["sample_size"] == 1
        assert alpha["measurement_a"] == {
            "run_id": "round-a",
            "started_at": "2026-12-05T05:30:00+00:00",
            "finished_at": "2026-12-05T06:00:00+00:00",
            "inferred": False,
            "exact": 1,
            "semi": 0,
            "miss": 0,
            "sample_size": 1,
            "measured_at": "2026-12-05",
        }
        assert alpha["measurement_b"] == {
            "run_id": "round-b",
            "started_at": "2026-12-06T06:30:00+00:00",
            "finished_at": "2026-12-06T07:00:00+00:00",
            "inferred": False,
            "exact": 0,
            "semi": 1,
            "miss": 0,
            "sample_size": 1,
            "measured_at": "2026-12-06",
        }
        assert alpha["measurement_aggregate"] == {"status": "semi", "unstable": True}
        assert alpha["historical_hit_rate"] == 0.0, "路由排序字段不得被写回改动"
        assert sites["gamma"]["status"]["measurement_aggregate"] == {"status": "exact", "unstable": False}
        before = yaml.safe_load(original)
        before_sites = {site["site_id"]: site for site in before["sites"]}
        for site_id in ("alpha", "gamma"):
            assert sites[site_id]["capabilities"] == before_sites[site_id]["capabilities"]
            assert sites[site_id]["constraints"] == before_sites[site_id]["constraints"]
            assert sites[site_id]["notes"] == before_sites[site_id]["notes"]
        # 热加载：单例指向新文件（与 apply 同一临时能力书）
        assert service_cache._SINGLETON is not None
        assert service_cache._SINGLETON.capabilities_path == str(registered.resolve())
        assert service_cache._SINGLETON.get_route_chain("GB/T 1.1-2020").sites
        # 域审计：动作/资源/元信息（不含业务明细）
        rows = _read_audit_rows()
        assert [row["action"] for row in rows] == [op.AUDIT_ACTION]
        detail = json.loads(rows[0]["detail"])
        assert detail["plan_hash"] == dry["plan_hash"]
        assert detail["sites_changed"] == 1
        assert detail["backup_path"] == result["backup_path"]
        assert detail["reloaded"] is True
        assert detail["from_ip"] == "10.0.0.8"
        assert rows[0]["resource"] == op.AUDIT_RESOURCE
        assert rows[0]["id"] == result["audit_id"]
        # 任务执行历史（/monitor/tasks 可见）
        apply_runs = _task_items(maintenance_ops.TASK_APPLY)
        assert apply_runs and apply_runs[0]["status"] == "success"
        assert apply_runs[0]["trigger"] == "manual"
        assert apply_runs[0]["duration_ms"] is not None
        assert started <= datetime.now(timezone.utc)

    def test_apply_after_write_is_already_clean(self, registered: Path) -> None:
        dir_before = sorted(path.name for path in registered.parent.glob("*.bak.*"))
        first = op.apply_op(op.dry_run_op(_round_ids())["plan_token"])
        second_dry = op.dry_run_op(_round_ids())
        assert second_dry["sites_changed"] == 0, "apply 后重新 dry-run 必须收敛"
        assert second_dry["sites_unchanged"] == 2
        second = op.apply_op(second_dry["plan_token"])
        assert second["already_clean"] is True
        assert second["applied"] is False
        assert second["applied_rows"] == 0
        assert second["backup_path"] == ""
        assert second["reloaded"] is False
        dir_after = sorted(path.name for path in registered.parent.glob("*.bak.*"))
        assert len(dir_after) == len(dir_before) + 1, "空计划 apply 不得再生成备份"
        assert first["applied"] is True

    def test_apply_token_is_single_use(self, registered: Path) -> None:
        token = op.dry_run_op(_round_ids())["plan_token"]
        op.apply_op(token)
        error = _apply_failure(lambda: op.apply_op(token))
        assert error.code == "plan_token_invalid"
        assert error.status_code == 409

    def test_apply_forged_token(self, registered: Path) -> None:
        error = _apply_failure(lambda: op.apply_op("forged-token"))
        assert error.code == "plan_token_invalid"
        assert error.status_code == 409

    def test_apply_plan_stale_after_measurement_changed(self, registered: Path) -> None:
        original = registered.read_bytes()
        token = op.dry_run_op(_round_ids())["plan_token"]
        measurements = registered.parent.parent / "data" / "capability_measurements"
        payload = json.loads((measurements / "round-b.json").read_text(encoding="utf-8"))
        payload["sites"]["alpha"] = {"exact": 0, "semi": 0, "miss": 1}
        (measurements / "round-b.json").write_text(json.dumps(payload), encoding="utf-8")
        error = _apply_failure(lambda: op.apply_op(token))
        assert error.code == "plan_stale"
        assert error.status_code == 409
        assert registered.read_bytes() == original, "计划漂移拒绝执行且不改文件"
        actions = [row["action"] for row in _read_audit_rows()]
        assert actions == [op.AUDIT_ACTION_FAILED]

    def test_concurrent_apply_rejected_by_single_flight(self, registered: Path) -> None:
        token = op.dry_run_op(_round_ids())["plan_token"]
        lock = maintenance_ops._acquire_op_lock(op.OP_ID)  # noqa: SLF001 - 模拟另一 apply 在跑
        try:
            error = _apply_failure(lambda: op.apply_op(token))
        finally:
            lock.release()
        assert error.code == "op_locked"
        assert error.status_code == 409

    def test_write_failure_rolls_back_and_leaves_no_tmp(self, registered: Path, monkeypatch) -> None:
        original = registered.read_bytes()
        token = op.dry_run_op(_round_ids())["plan_token"]

        def broken_write(_path: Any, _text: str) -> None:
            raise writer.WriterError("yaml_write_failed", "synthetic disk failure")

        monkeypatch.setattr(writer, "write_atomic", broken_write)
        error = _apply_failure(lambda: op.apply_op(token))
        assert error.code == "yaml_write_failed"
        assert error.status_code == 500
        assert registered.read_bytes() == original
        assert not list(registered.parent.glob("*.tmp"))
        assert [row["action"] for row in _read_audit_rows()] == [op.AUDIT_ACTION_FAILED]

    def test_reload_failure_rolls_back_file_and_reload(self, registered: Path, monkeypatch) -> None:
        original = registered.read_bytes()
        service = service_cache.get_routing_service(str(registered))
        token = op.dry_run_op(_round_ids())["plan_token"]
        calls: list[str] = []

        def flaky_reload(path: str) -> None:
            calls.append(path)
            if len(calls) == 1:
                raise yaml.YAMLError("synthetic reload failure")
            service_cache.reload_routing_service(path, force=True)

        monkeypatch.setattr(op, "_reload", flaky_reload)
        error = _apply_failure(lambda: op.apply_op(token))
        assert error.code == "reload_failed"
        assert error.status_code == 500
        assert registered.read_bytes() == original, "reload 失败必须自动恢复备份（逐字节）"
        assert len(calls) == 2, "回滚后必须再 reload 一次（把旧文件重新装回单例）"
        assert not list(registered.parent.glob("*.tmp"))
        assert [row["action"] for row in _read_audit_rows()] == [op.AUDIT_ACTION_FAILED]
        # 旧单例仍可用（reload 失败不得让查询链 500）
        assert service.get_route_chain("GB/T 1.1-2020").sites


# ── API 层（admin + CSRF + 响应字段）──────────────────────────
def _make_token(role: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _login(client: TestClient, role: str = "admin") -> None:
    token = _make_token(role)
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture()
def client(book: Path):
    """最小应用：maintenance 路由 + 认证中间件；DB 用真实迁移库替身。"""
    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    database = Database(str(book.parent / "app.db"))
    mgr = MagicMock()
    mgr.db = database
    app.dependency_overrides[get_manager_dep] = lambda: mgr
    with TestClient(app) as test_client:
        yield test_client
    database.close_all()


@pytest.fixture(scope="module", autouse=True)
def _isolate_env(_isolate_env_standard_test_creds):
    """启用标准测试凭证 env 隔离。"""
    pass


class TestApi:
    def test_file_op_not_listed_before_lifespan(self, client: TestClient) -> None:
        _login(client)
        response = client.get("/api/maintenance/ops")
        assert response.status_code == 200
        assert {item["op_id"] for item in response.json()["ops"]} == ORIGINAL_OPS

    def test_admin_dry_run_returns_diff_and_token(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client)
        _csrf(client)
        response = client.post("/api/maintenance/ops/capability_book_apply/dry-run", json={"rounds": _round_ids()})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["op_id"] == op.OP_ID
        assert body["sites_changed"] == 1
        assert body["sites_unchanged"] == 1
        assert body["unstable"] == ["alpha"]
        assert body["rounds"] == _round_ids()
        assert body["plan_token"]
        assert len(body["diff"]) == len(op.STATUS_FIELDS)

    def test_admin_apply_returns_file_op_fields(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client)
        _csrf(client)
        dry = client.post("/api/maintenance/ops/capability_book_apply/dry-run", json={"rounds": _round_ids()})
        token = dry.json()["plan_token"]
        response = client.post(
            "/api/maintenance/ops/capability_book_apply/apply",
            json={"plan_token": token, "confirm": True},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["op_id"] == op.OP_ID
        assert body["applied"] is True
        assert body["reloaded"] is True
        assert body["backup_path"] and Path(body["backup_path"]).exists()
        assert body["audit_id"] > 0
        assert body["plan_hash"] == dry.json()["plan_hash"]

    def test_dry_run_without_rounds_422(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client)
        _csrf(client)
        response = client.post("/api/maintenance/ops/capability_book_apply/dry-run", json={})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "rounds_required"

    def test_apply_confirm_required_422(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client)
        _csrf(client)
        response = client.post(
            "/api/maintenance/ops/capability_book_apply/apply",
            json={"plan_token": "x", "confirm": False},
        )
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "confirmation_required"

    def test_non_admin_403(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client, "user")
        _csrf(client)
        response = client.post("/api/maintenance/ops/capability_book_apply/dry-run", json={"rounds": _round_ids()})
        assert response.status_code == 403

    def test_missing_csrf_403(self, client: TestClient) -> None:
        op.ensure_registered()
        _login(client)
        response = client.post("/api/maintenance/ops/capability_book_apply/dry-run", json={"rounds": _round_ids()})
        assert response.status_code == 403

    def test_unknown_file_op_rejected_422(self, client: TestClient) -> None:
        """未知的 `mutates_db=false` op 必须显式 422，不得静默走 DB/文件路径。"""
        dummy = maintenance_ops.MaintenanceOp(
            op_id="dummy_file_op",
            risk_level=maintenance_ops.RISK_LOW,
            mutates_db=False,
            backup_required=False,
            dry_run_supported=True,
            timeout_seconds=30,
        )
        maintenance_ops.register_op(dummy)
        try:
            _login(client)
            _csrf(client)
            dry = client.post("/api/maintenance/ops/dummy_file_op/dry-run", json={"rounds": []})
            assert dry.status_code == 422
            assert dry.json()["detail"]["code"] == "dry_run_unsupported"
            applied = client.post(
                "/api/maintenance/ops/dummy_file_op/apply",
                json={"plan_token": "x", "confirm": True},
            )
            assert applied.status_code == 422
            assert applied.json()["detail"]["code"] == "apply_not_supported"
        finally:
            maintenance_ops.unregister_op("dummy_file_op")

    def test_unknown_op_404(self, client: TestClient) -> None:
        _login(client)
        _csrf(client)
        response = client.post("/api/maintenance/ops/nope/dry-run", json={"rounds": _round_ids()})
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "op_not_found"


def test_backup_dir_is_clean_after_suite() -> None:
    """占位：确保测试未写仓库能力书（真实基线只能被 writer 测试读到临时副本）。"""
    baseline = Path(__file__).resolve().parent.parent / "config" / "site_capabilities.yaml"
    assert writer.MARKER_LINE not in writer.read_text(baseline), "测试不得把标记写进仓库基线能力书"


class TestBookVersionWriteback:
    """0.272.0：apply 成功写回后版本 = max(当前,镜像)+1；重启 bootstrap 不得覆盖。"""

    @staticmethod
    def _today_stamp() -> str:
        return f"{date.today():%Y%m%d}"

    def test_next_book_version_rules(self) -> None:
        stamp = self._today_stamp()
        today = date.today()
        assert op.next_book_version(f"{stamp}.2", f"{stamp}.5") == f"{stamp}.6", "同日取 max+1"
        assert op.next_book_version("20200101.9", None, today=today) == f"{stamp}.1", "跨日重置 N=1"
        assert op.next_book_version(None, None, today=today) == f"{stamp}.1", "无基线 → 当日 .1"
        assert op.next_book_version(None, "20200102.3", today=today) == f"{stamp}.1", "镜像更旧也跨日重置"
        assert op.next_book_version("20200101.9", f"{stamp}.1", today=today) == f"{stamp}.2", "镜像当日优先"

    def _write_image_book(self, tmp_path: Path, version: str) -> Path:
        image = tmp_path / "image-defaults" / "site_capabilities.yaml"
        image.parent.mkdir(parents=True, exist_ok=True)
        image.write_text(f'schema_version: "3.0"\nbook_version: "{version}"\nsites: []\n', encoding="utf-8")
        return image

    def test_apply_without_image_falls_back_to_today_dot_one(self, registered: Path) -> None:
        assert op.read_book_version(registered) is None, "夹具能力书无 book_version（按旧/0）"
        result = op.apply_op(op.dry_run_op(_round_ids())["plan_token"])
        after = yaml.safe_load(registered.read_text(encoding="utf-8"))
        assert result["book_version_before"] is None
        assert result["book_version_after"] == after["book_version"]
        parsed = op.parse_book_version(after["book_version"])
        assert parsed is not None and parsed[0] == date.today()

    def test_apply_bumps_above_image_then_bootstrap_keeps(
        self, registered: Path, tmp_path: Path, monkeypatch
    ) -> None:
        from docker import bootstrap_capabilities as boot

        stamp = self._today_stamp()
        image = self._write_image_book(tmp_path, f"{stamp}.7")
        monkeypatch.setenv("CAPABILITY_IMAGE_PATH", str(image))
        result = op.apply_op(op.dry_run_op(_round_ids())["plan_token"])
        after = yaml.safe_load(registered.read_text(encoding="utf-8"))
        new_version = op.parse_book_version(after["book_version"])
        image_version = op.parse_book_version(f"{stamp}.7")
        assert new_version is not None and image_version is not None
        assert new_version > image_version, "回写后版本必须大于镜像版本（否则重启会被旧镜像覆盖）"
        assert result["book_version_after"] == after["book_version"]
        # 重启 bootstrap：镜像 <= 卷 → kept，不备份、不覆盖（apply 自身的备份不算）
        backups_after_apply = sorted(path.name for path in registered.parent.glob("*.bak.*"))
        before = registered.read_bytes()
        assert boot.bootstrap_capabilities(image, registered) == "kept"
        assert registered.read_bytes() == before
        assert sorted(path.name for path in registered.parent.glob("*.bak.*")) == backups_after_apply

    def test_dry_run_does_not_touch_book_version(self, registered: Path) -> None:
        before = registered.read_bytes()
        op.dry_run_op(_round_ids())
        assert registered.read_bytes() == before
        assert "book_version" not in registered.read_text(encoding="utf-8")
