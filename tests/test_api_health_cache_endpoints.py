"""D-13 补测：/api/health 与 /api/cache/* 端点（此前函数级零覆盖）。

健康检查无需鉴权；缓存端点为 admin（require_role 读 Request cookie），
故直接构造 starlette Request 并注入 admin JWT，避免依赖完整 AuthMiddleware。
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from jose import jwt
from starlette.requests import Request

from docker.auth import ADMIN_ROLE, COOKIE_NAME, SECRET


def _request(path: str, client: str = "127.0.0.1", admin: bool = True) -> Request:
    headers = []
    if admin:
        token = jwt.encode({"sub": "1", "role": ADMIN_ROLE}, SECRET, algorithm="HS256")
        headers.append((b"cookie", f"{COOKIE_NAME}={token}".encode()))
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": path,
            "headers": headers,
            "query_string": b"",
            "server": ("testserver", 80),
            "client": (client, 1234),
            "scheme": "http",
        }
    )


def test_health_ok(monkeypatch) -> None:
    from docker import manager as manager_module
    from docker.api import health as health_module
    from docker.api.health import health_check

    mgr = MagicMock()
    mgr.db.fetchone.return_value = {"ok": 1}
    mgr.monitor_service = object()
    mgr.parser = object()
    monkeypatch.setattr(manager_module, "get_manager", lambda: mgr)
    monkeypatch.setattr(
        health_module, "_check_disk", lambda _m: {"free_mb": 9000.0, "threshold_mb": 500.0, "ok": True}
    )
    monkeypatch.setattr(
        health_module,
        "_check_scheduler",
        lambda _m: {"heartbeat_at": None, "age_seconds": 1.0, "ok": True},
    )
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.setenv("APP_VERSION", "v-test")

    response = health_check(_request("/api/health"))
    data = json.loads(response.body)

    assert response.status_code == 200
    assert data["status"] == "ok"
    assert data["version"] == "v-test"
    assert data["services"] == {"database": True, "monitor_service": True, "parser": True}
    assert set(data["capability_book"]) == {
        "version",
        "source",
        "valid",
        "measured_at",
        "age_days",
        "stale",
    }
    assert data["capability_book"]["source"] in {"volume", "image"}


class TestHealthCapabilityBook:
    """v0.272.0：/api/health 只读能力书字段（卷优先、镜像回退；非法标注不阻塞）。

    2026-12-07 起增加陈旧告警 `measured_at`/`age_days`/`stale`（30 天阈值）。
    """

    @staticmethod
    def _book(tmp_path, name: str, version: str | None, measured_at: str | None = None) -> str:
        directory = tmp_path / name
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "site_capabilities.yaml"
        lines = ['schema_version: "3.0"']
        if version is not None:
            lines.append(f'book_version: "{version}"')
        lines.append("sites:")
        lines.append("  - site_id: alpha")
        lines.append("    status:")
        lines.append(f'      measured_at: "{measured_at}"' if measured_at is not None else "      measured_at: null")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)

    @staticmethod
    def _age(version: str | None) -> int | None:
        """与实现同口径计算 book_version 日期的年龄（测试不写死日期）。"""
        from datetime import date

        if version is None:
            return None
        day = date(int(version[:4]), int(version[4:6]), int(version[6:8]))
        return max(0, (date.today() - day).days)

    def _read(self, monkeypatch, volume: str, image: str) -> dict:
        from docker.api import health as health_module

        monkeypatch.setenv("CAPABILITY_VOLUME_PATH", volume)
        monkeypatch.setenv("CAPABILITY_IMAGE_PATH", image)
        return health_module._check_capability_book()

    def test_volume_preferred(self, tmp_path, monkeypatch) -> None:
        age = self._age("20261207")
        result = self._read(
            monkeypatch,
            self._book(tmp_path, "volume", "20261207.2"),
            self._book(tmp_path, "image", "20261201.1"),
        )
        assert result == {
            "version": "20261207.2",
            "source": "volume",
            "valid": True,
            "measured_at": None,
            "age_days": age,
            "stale": age > 30,
        }

    def test_image_fallback_when_volume_missing(self, tmp_path, monkeypatch) -> None:
        age = self._age("20261201")
        result = self._read(
            monkeypatch,
            str(tmp_path / "absent" / "site_capabilities.yaml"),
            self._book(tmp_path, "image", "20261201.1"),
        )
        assert result == {
            "version": "20261201.1",
            "source": "image",
            "valid": True,
            "measured_at": None,
            "age_days": age,
            "stale": age > 30,
        }

    def test_none_when_both_missing(self, tmp_path, monkeypatch) -> None:
        result = self._read(
            monkeypatch,
            str(tmp_path / "a" / "site_capabilities.yaml"),
            str(tmp_path / "b" / "site_capabilities.yaml"),
        )
        assert result == {
            "version": None,
            "source": "none",
            "valid": False,
            "measured_at": None,
            "age_days": None,
            "stale": None,
        }

    def test_invalid_version_is_annotated_not_raised(self, tmp_path, monkeypatch) -> None:
        result = self._read(
            monkeypatch,
            self._book(tmp_path, "volume", "bad-version"),
            self._book(tmp_path, "image", "20261201.1"),
        )
        assert result == {
            "version": "bad-version",
            "source": "volume",
            "valid": False,
            "measured_at": None,
            "age_days": None,
            "stale": None,
        }

    def test_unparsable_volume_falls_back_to_image(self, tmp_path, monkeypatch) -> None:
        broken = tmp_path / "volume" / "site_capabilities.yaml"
        broken.parent.mkdir(parents=True)
        broken.write_text("schema_version: [\n", encoding="utf-8")
        result = self._read(monkeypatch, str(broken), self._book(tmp_path, "image", "20261201.1"))
        assert result["source"] == "image" and result["valid"] is True


class TestCapabilityBookStale:
    """#2：能力书 30 天陈旧告警（造旧版本号能触发；只读、不改状态码）。"""

    STALE_DAYS = 30

    def _read(self, tmp_path, monkeypatch, payload: str) -> dict:
        from docker.api import health as health_module

        path = tmp_path / "config" / "site_capabilities.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(payload, encoding="utf-8")
        monkeypatch.setenv("CAPABILITY_VOLUME_PATH", str(path))
        monkeypatch.setenv("CAPABILITY_IMAGE_PATH", str(tmp_path / "absent-image" / "site_capabilities.yaml"))
        return health_module._check_capability_book()

    @staticmethod
    def _book(version: str | None, measured_at: str | None) -> str:
        lines = ['schema_version: "3.0"']
        if version is not None:
            lines.append(f'book_version: "{version}"')
        lines.append("sites:")
        lines.append("  - site_id: alpha")
        lines.append("    status:")
        lines.append(f'      measured_at: "{measured_at}"' if measured_at is not None else "      measured_at: null")
        return "\n".join(lines) + "\n"

    def test_old_book_version_triggers_stale(self, tmp_path, monkeypatch) -> None:
        result = self._read(tmp_path, monkeypatch, self._book("20200101.1", None))
        assert result["valid"] is True
        assert result["stale"] is True
        assert result["age_days"] > self.STALE_DAYS

    def test_older_of_version_and_measurement_decides(self, tmp_path, monkeypatch) -> None:
        """较旧者口径：book_version 很旧 + 测量很新 → 仍判陈旧（任一侧陈旧即告警）。"""
        from datetime import date

        fresh = date.today().isoformat()
        result = self._read(tmp_path, monkeypatch, self._book("20200101.1", fresh))
        assert result["measured_at"] == fresh
        assert result["stale"] is True
        assert result["age_days"] > self.STALE_DAYS

    def test_recent_version_and_measurement_not_stale(self, tmp_path, monkeypatch) -> None:
        from datetime import date

        recent = date.today().isoformat()
        version = f"{date.today():%Y%m%d}.1"
        result = self._read(tmp_path, monkeypatch, self._book(version, recent))
        assert result["stale"] is False
        assert result["age_days"] == 0

    def test_stale_is_null_when_no_dates(self, tmp_path, monkeypatch) -> None:
        result = self._read(tmp_path, monkeypatch, self._book(None, None))
        assert result["stale"] is None and result["age_days"] is None

    def test_stale_field_degrades_status_code(self, tmp_path, monkeypatch) -> None:
        """陈旧告警：health 返回 207/degraded（Docker healthcheck 仍视为可用，外部监控可告警）。"""
        import json
        from unittest.mock import MagicMock

        from docker import manager as manager_module
        from docker.api import health as health_module
        from docker.api.health import health_check

        self._read(tmp_path, monkeypatch, self._book("20200101.1", None))
        mgr = MagicMock()
        mgr.db.fetchone.return_value = {"ok": 1}
        mgr.monitor_service = object()
        mgr.parser = object()
        monkeypatch.setattr(manager_module, "get_manager", lambda: mgr)
        monkeypatch.setattr(
            health_module, "_check_disk", lambda _m: {"free_mb": 9000.0, "threshold_mb": 500.0, "ok": True}
        )
        monkeypatch.setattr(
            health_module, "_check_scheduler", lambda _m: {"heartbeat_at": None, "age_seconds": 1.0, "ok": True}
        )
        monkeypatch.delenv("ENV", raising=False)
        response = health_check(_request("/api/health"))
        data = json.loads(response.body)
        assert response.status_code == 207
        assert data["status"] == "degraded"
        assert data["capability_book"]["stale"] is True


def test_health_degraded_when_db_unavailable(monkeypatch) -> None:
    from docker import manager as manager_module
    from docker.api import health as health_module
    from docker.api.health import health_check

    mgr = MagicMock()
    mgr.db.fetchone.side_effect = RuntimeError("db down")
    mgr.monitor_service = object()
    mgr.parser = None
    monkeypatch.setattr(manager_module, "get_manager", lambda: mgr)
    monkeypatch.setattr(
        health_module, "_check_disk", lambda _m: {"free_mb": 9000.0, "threshold_mb": 500.0, "ok": True}
    )
    monkeypatch.setattr(
        health_module,
        "_check_scheduler",
        lambda _m: {"heartbeat_at": None, "age_seconds": 1.0, "ok": True},
    )
    monkeypatch.delenv("ENV", raising=False)

    response = health_check(_request("/api/health"))
    data = json.loads(response.body)
    assert response.status_code == 500
    assert data["status"] == "down"
    assert data["services"]["database"] is False
    assert data["services"]["parser"] is False


def test_health_production_rejects_public_ip(monkeypatch) -> None:
    from docker.api.health import health_check

    monkeypatch.setenv("ENV", "production")
    with pytest.raises(HTTPException) as exc:
        health_check(_request("/api/health", client="8.8.8.8"))
    assert exc.value.status_code == 403


def test_cache_get_and_put_config(monkeypatch) -> None:
    from docker.api import cache as cache_api

    fake = MagicMock()
    monkeypatch.setattr(cache_api, "CacheManager", lambda db: fake)

    assert cache_api.get_config(_request("/api/cache/config"), mgr=MagicMock()) is fake.get_config.return_value

    body = {"max_size_mb": 64, "ignored": "x"}
    assert cache_api.put_config(_request("/api/cache/config"), body, mgr=MagicMock()) == {"ok": True}
    fake.set_config.assert_called_once_with("max_size_mb", 64)


def test_cache_cleanup_writes_audit(monkeypatch) -> None:
    from docker.api import cache as cache_api

    fake = MagicMock()
    fake.get_stats.return_value = {"size_mb": 1.5}
    monkeypatch.setattr(cache_api, "CacheManager", lambda db: fake)
    audit = MagicMock()
    monkeypatch.setattr(cache_api, "write_audit", audit)

    result = cache_api.trigger_cleanup(_request("/api/cache/cleanup"), mgr=MagicMock())

    assert result == {"ok": True, "stats": {"size_mb": 1.5}}
    fake.cleanup.assert_called_once_with(force=True)
    audit.assert_called_once()
    assert audit.call_args.kwargs["action"] == "CACHE_CLEANUP"
