# tests/test_run_capability_measurement_round.py
"""能力书「下一轮测量」全链路 runner（2026-12-07）。

覆盖（**临时 FastAPI 应用 + 临时能力书/数据卷/产物目录/审计库**，零生产写入）：
- 审批边界三档：默认 **只 dry-run、绝不 apply**；`--apply` 缺 `--confirm` → UsageError；
  `--confirm` 单独出现 / `--dry-run-only --apply` → CLI exit 2（不触达网络）；
- changes：dry-run 有变更 → `--apply --confirm` 真正写回 → op 返回 `book_version` 递增、
  `/api/health` 的 `capability_book.version` 与新版本一致、域审计 `CAPABILITY_BOOK_APPLY` 落库；
- no-change：先 apply 使能力书与两轮聚合一致，再次同一输入 → dry-run `sites_changed=0`、
  apply 档返回 `already_clean=true` 且 `book_version` 不变、upload 幂等 `duplicate=true`；
- upload conflict：同名不同 hash → 409 → `ChainError`，能力书零写入；
- 凭证不出现在输出：登录失败/成功都不打印用户名密码（`PILOTSTD_ADMIN_*` 环境变量）。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from docker.api.maintenance import router as maintenance_router
from docker.api.maintenance_upload import router as upload_router
from docker.auth import COOKIE_NAME, SECRET, AuthMiddleware
from docker.manager import get_manager_dep
from docker.session_store import get_session_store
from pilotstd.core.audit import get_db_path
from pilotstd.core.db import Database
from pilotstd.monitor import capability_book_apply as op
from pilotstd.monitor import capability_measurement, maintenance_ops
from pilotstd.query.routing import service_cache

ROOT = Path(__file__).resolve().parents[1]
RUNNER_PATH = ROOT / "scripts" / "ops" / "run_capability_measurement_round.py"
OUTPUT_DIR_NAME = "converted_measurements"


class _FrozenDate(date):
    """health 能力书陈旧度固定日期：避免 30 天窗口随真实日历到期后翻转测试。"""

    @classmethod
    def today(cls):
        return cls(2026, 12, 23)


FIXTURE_YAML = """# 测试能力书（runner 全链路；站点 s00 初始 unknown，聚合后应被写回）
schema_version: "3.0"
book_version: "20261207.1"
sites:
  - site_id: s00
    classification: {level1: 综合, level2: 国内综合}
    capabilities: {supported_types: [GB], industries: [], is_international: false, search_reliability: high}
    constraints: {batch_limit: 50}
    status:
      historical_hit_rate: 0.0
      measurement_status: unknown
      measured_at: null
      sample_size: 0
"""

EARLIER_ROUND = {
    "run_id": "pair-a",
    "started_at": "2026-12-06T05:30:00+08:00",
    "finished_at": "2026-12-06T06:00:00+08:00",
    "inferred": False,
    "timestamp_source": "raw",
    "sites": {"s00": {"exact": 3, "semi": 0, "miss": 0, "name_hit": 1, "name_miss": 0, "sample_size": 4}},
}


def _load_runner() -> Any:
    """按文件路径加载 runner（scripts 不是包）。"""
    spec = importlib.util.spec_from_file_location("_run_capability_measurement_round", RUNNER_PATH)
    assert spec and spec.loader, f"无法加载 {RUNNER_PATH}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


RUNNER = _load_runner()


def _raw_rows() -> list[dict[str, Any]]:
    """一站的 4 行（3 标准号 + 1 名称），全部 exact 命中。"""
    terms = ["GB/T 1.1-2020", "GB 50015-2019", "JB/T 13964-2020"]
    rows: list[dict[str, Any]] = [
        {"term": term, "kind": f"number{index}", "ok": True, "count": 1,
         "first_number": term, "elapsed_ms": 10}
        for index, term in enumerate(terms, start=1)
    ]
    rows.append({"term": "压力容器", "kind": "name", "ok": True, "count": 5,
                 "first_number": "GB 50015-2019", "elapsed_ms": 10})
    return rows


def _raw_artifact() -> dict[str, Any]:
    """24 站 raw（转换契约要求恰好 24 站），顶层自带原生 started_at/finished_at。"""
    payload: dict[str, Any] = {
        "started_at": "2026-12-07T12:10:24+08:00",
        "finished_at": "2026-12-07T12:12:13+08:00",
    }
    payload.update({f"s{index:02d}": _raw_rows() for index in range(24)})
    return payload


def _write_raw(tmp_path: Path) -> Path:
    path = tmp_path / "raw_adapter_capability_20261207-121024.json"
    path.write_text(json.dumps(_raw_artifact(), ensure_ascii=False), encoding="utf-8")
    return path


class _TestClientTransport:
    """把 FastAPI TestClient 适配成 runner 的 `Transport`（进程内临时服务）。"""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    def request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> tuple[int, Any]:
        response = self.client.request(method, path, json=payload)
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, {"text": response.text}


def _make_token(role: str = "admin") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": "1", "role": role, "iat": now, "exp": now + timedelta(hours=2)},
        SECRET,
        algorithm="HS256",
    )


def _login(client: TestClient) -> None:
    token = _make_token()
    get_session_store().add(token, 1, "test", ttl_seconds=3600)
    client.cookies.set(COOKIE_NAME, token)


def _csrf(client: TestClient) -> None:
    client.cookies.set("csrf_token", "test_csrf")
    client.headers["X-CSRF-Token"] = "test_csrf"


@pytest.fixture(scope="module", autouse=True)
def _isolate_env_runner_creds(_isolate_env_standard_test_creds):
    """本模块启用标准测试凭证 env 隔离（JWT_SECRET 等）。"""
    pass


@pytest.fixture(autouse=True)
def _clean_process_state():
    """注册表/令牌/路由单例是进程级状态：每个用例前后清空。"""
    maintenance_ops.unregister_op(op.OP_ID)
    maintenance_ops.reset_tokens()
    service_cache.reset_routing_service()
    yield
    maintenance_ops.unregister_op(op.OP_ID)
    maintenance_ops.reset_tokens()
    service_cache.reset_routing_service()


@pytest.fixture()
def env(tmp_path: Path, monkeypatch) -> SimpleNamespace:
    """临时能力书 + 数据卷（较早一轮）+ 审计库 + 进程内 FastAPI 服务。"""
    config = tmp_path / "config"
    config.mkdir()
    book = config / "site_capabilities.yaml"
    book.write_text(FIXTURE_YAML, encoding="utf-8")

    data = tmp_path / "data"
    measurements = data / "capability_measurements"
    measurements.mkdir(parents=True)
    (measurements / "pair-a.json").write_text(json.dumps(EARLIER_ROUND, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(capability_measurement, "get_data_dir", lambda: str(data))
    monkeypatch.setattr(capability_measurement, "image_measurements_dir", lambda: tmp_path / "image-measurements")
    monkeypatch.setattr(op, "_resolve_yaml_path", lambda path=None: str(book))

    database = Database(str(tmp_path / "app.db"))
    mgr = MagicMock()
    mgr.db = database
    import docker.api.health as health_module
    import docker.manager as manager_module

    monkeypatch.setattr(health_module, "date", _FrozenDate)
    monkeypatch.setattr(manager_module, "get_manager", lambda: mgr)
    monkeypatch.setenv("CAPABILITY_VOLUME_PATH", str(book))
    monkeypatch.setenv("CAPABILITY_IMAGE_PATH", str(tmp_path / "absent-image" / "site_capabilities.yaml"))
    monkeypatch.setenv("ENV", "development")
    # 陈旧判定的时间基准与 health 的 disk/心跳无关：这里让 health 状态码稳定（不降级）
    monkeypatch.setattr(
        health_module, "_check_disk", lambda _m: {"free_mb": 9000.0, "threshold_mb": 500.0, "ok": True}
    )
    monkeypatch.setattr(
        health_module, "_check_scheduler", lambda _m: {"heartbeat_at": None, "age_seconds": 1.0, "ok": True}
    )

    app = FastAPI()
    app.add_middleware(AuthMiddleware)
    app.include_router(maintenance_router)
    app.include_router(upload_router)
    app.include_router(health_module.router)
    app.dependency_overrides[get_manager_dep] = lambda: mgr

    op.ensure_registered()
    client = TestClient(app)
    _login(client)
    _csrf(client)
    try:
        yield SimpleNamespace(
            tmp_path=tmp_path,
            book=book,
            data=data,
            client=client,
            transport=_TestClientTransport(client),
            raw_path=_write_raw(tmp_path),
            output_dir=tmp_path / OUTPUT_DIR_NAME,
        )
    finally:
        database.close_all()


def _chain(env: SimpleNamespace, *, apply: bool = False, confirm: bool = False, run_id: str = "new-round") -> dict:
    return RUNNER.run_chain(
        env.transport,
        run_id=run_id,
        pair_with="pair-a",
        raw_path=env.raw_path,
        output_dir=env.output_dir,
        apply=apply,
        confirm=confirm,
    )


def _book_version(path: Path) -> str | None:
    return yaml.safe_load(path.read_text(encoding="utf-8")).get("book_version")


class TestApprovalBoundary:
    def test_default_mode_does_dry_run_but_never_applies(self, env: SimpleNamespace) -> None:
        result = _chain(env)
        assert result["mode"] == "dry_run_only"
        assert result["applied"] is False
        assert result["upload"]["written"] is True
        assert result["dry_run"]["sites_changed"] == 1
        assert result["dry_run"]["plan_token"], "人工确认档需要令牌"
        assert _book_version(env.book) == "20261207.1", "默认档绝不写回能力书"

    def test_apply_without_confirm_is_rejected_before_any_write(self, env: SimpleNamespace) -> None:
        with pytest.raises(RUNNER.UsageError):
            _chain(env, apply=True, confirm=False)
        assert _book_version(env.book) == "20261207.1"
        assert not (env.output_dir / "new-round.json").exists(), "参数校验失败时不得先写产物"

    def test_cli_rejects_confirm_without_apply(self, env: SimpleNamespace) -> None:
        code = RUNNER.main(
            ["--raw", str(env.raw_path), "--run-id", "new-round", "--pair-with", "pair-a", "--confirm"]
        )
        assert code == 2

    def test_cli_rejects_dry_run_only_with_apply(self, env: SimpleNamespace) -> None:
        code = RUNNER.main(
            [
                "--raw", str(env.raw_path), "--run-id", "new-round", "--pair-with", "pair-a",
                "--dry-run-only", "--apply", "--confirm",
            ]
        )
        assert code == 2

    def test_cli_rejects_apply_without_confirm(self, env: SimpleNamespace) -> None:
        code = RUNNER.main(
            ["--raw", str(env.raw_path), "--run-id", "new-round", "--pair-with", "pair-a", "--apply"]
        )
        assert code == 2


class TestLiveMeasurement:
    """`--live` 装配：测量脚本按文件路径加载、产物写入指定目录（不联网，注入替身）。"""

    def test_unknown_sites_rejected_before_running(self, tmp_path: Path) -> None:
        with pytest.raises(RUNNER.UsageError):
            RUNNER.run_measurement("new-round", ["no-such-site"], tmp_path)

    def test_live_measurement_writes_artifact_into_directory(self, tmp_path: Path, monkeypatch) -> None:
        class _FakeMeasure:
            SAMPLES = {"s00": {"numbers": [], "name": ""}}

            @staticmethod
            def artifact_path(stem: str, run_id: str, directory: Path) -> Path:
                return directory / f"{stem}_{run_id}.json"

            @staticmethod
            def run_live(sites: list[str], target: Path) -> int:
                target.write_text(json.dumps(_raw_artifact(), ensure_ascii=False), encoding="utf-8")
                return 0

        monkeypatch.setattr(RUNNER, "_load_module", lambda _name, _path: _FakeMeasure)
        target = RUNNER.run_measurement("new-round", None, tmp_path)
        assert target.is_file()
        payload = json.loads(target.read_text(encoding="utf-8"))
        assert payload["started_at"] and payload["finished_at"]


class TestChainChanges:
    def test_apply_writes_book_version_and_health_is_queryable(self, env: SimpleNamespace) -> None:
        result = _chain(env, apply=True, confirm=True)
        assert result["applied"] is True
        before = result["health_before"]["capability_book"]["version"]
        after = result["health"]["capability_book"]["version"]
        assert before == "20261207.1"
        assert after != before, "回写后 book_version 必须递增"
        assert op.parse_book_version(after) > op.parse_book_version(before)
        assert _book_version(env.book) == after
        assert result["health"]["capability_book"]["stale"] is False
        # 域审计落库（复用既有 audit_logs，不新增表）
        audits = Database(get_db_path()).fetchall("SELECT action FROM audit_logs ORDER BY id")
        assert op.AUDIT_ACTION in {row["action"] for row in audits}

    def test_no_change_round_is_idempotent_and_keeps_version(self, env: SimpleNamespace) -> None:
        first = _chain(env, apply=True, confirm=True)
        assert first["applied"] is True
        version_after_first = _book_version(env.book)

        second = _chain(env, apply=True, confirm=True)
        assert second["dry_run"]["sites_changed"] == 0
        assert second["already_clean"] is True
        assert second["applied"] is False
        assert second["upload"]["duplicate"] is True, "同名同 hash 必须幂等"
        assert _book_version(env.book) == version_after_first, "no-change 不得改 book_version"
        assert second["health"]["capability_book"]["version"] == version_after_first


class TestChainFailures:
    def test_upload_conflict_aborts_chain_without_writing_book(self, env: SimpleNamespace) -> None:
        conflict = env.data / "capability_measurements" / "new-round.json"
        conflict.write_text(json.dumps({"run_id": "new-round", "sites": {"s00": {"exact": 9, "semi": 0, "miss": 0}}}),
                            encoding="utf-8")
        with pytest.raises(RUNNER.ChainError) as exc:
            _chain(env)
        assert "409" in str(exc.value)
        assert _book_version(env.book) == "20261207.1", "upload 冲突不得写能力书"


class TestCredentialHygiene:
    def test_login_never_prints_credentials(self, monkeypatch, capsys) -> None:
        """用户名/密码只进请求体；成功/失败输出都不得出现密码明文。"""
        password = "super-secret-password"
        monkeypatch.setenv(RUNNER.ENV_ADMIN_USER, "admin")
        monkeypatch.setenv(RUNNER.ENV_ADMIN_PASSWORD, password)

        class _FakeResponse:
            status_code = 200

        class _FakeCookies(dict):
            def get(self, key, default=None):
                return "csrf-token" if key == "csrf_token" else default

        class _FakeSession:
            def __init__(self) -> None:
                self.cookies = _FakeCookies()
                self.headers: dict[str, str] = {}
                self.posts: list[dict[str, Any]] = []

            def post(self, url, data=None, timeout=None):
                self.posts.append({"url": url, "data": data})
                return _FakeResponse()

        fake_requests = SimpleNamespace(Session=_FakeSession)
        monkeypatch.setitem(sys.modules, "requests", fake_requests)
        session = RUNNER._login_session("http://127.0.0.1:8000")
        assert session.headers["X-CSRF-Token"] == "csrf-token"
        assert session.posts[0]["data"]["password"] == password  # 凭证只允许进请求体
        captured = capsys.readouterr()
        assert password not in captured.out and password not in captured.err

    def test_missing_credentials_is_usage_error(self, monkeypatch) -> None:
        monkeypatch.delenv(RUNNER.ENV_ADMIN_USER, raising=False)
        monkeypatch.delenv(RUNNER.ENV_ADMIN_PASSWORD, raising=False)
        with pytest.raises(RUNNER.UsageError):
            RUNNER._login_session("http://127.0.0.1:8000")
