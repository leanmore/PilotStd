"""A5 设置归属门禁：scope/consumer 必填、Web 不混 client、键有消费点。"""

from __future__ import annotations

from pathlib import Path

import pytest

from pilotstd.core.config.settings_schema import (
    CLIENT_SCHEMA,
    SCHEMA,
    SettingDef,
    get_all_schema_defs,
    get_client_schema,
    get_schema,
    validation_errors,
)

ROOT = Path(__file__).resolve().parents[1]
DEAD_KEYS = {
    "storage.downloads_dir",
    "network.proxy",
    "network.ua_rotation",
}


def _blob(paths: list[Path], excludes: list[str]) -> str:
    chunks: list[str] = []
    for base in paths:
        for path in base.rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if any(rel == item or rel.startswith(item + "/") for item in excludes):
                continue
            chunks.append(path.read_text(encoding="utf-8"))
    return "\n".join(chunks)


def test_all_declared_settings_have_scope_and_consumer() -> None:
    defs = get_all_schema_defs()
    assert defs
    assert validation_errors(defs, web_schema=False) == []
    assert validation_errors(SCHEMA, web_schema=True) == []


def test_web_schema_never_contains_client_scope() -> None:
    assert all(item["scope"] in {"server", "both"} for item in get_schema())
    assert "query.announcement_api_key" not in {item["key"] for item in get_schema()}
    assert "query.use_announcement_match" in {item["key"] for item in get_schema()}
    client = {item["key"]: item for item in get_client_schema()}
    assert client["query.announcement_api_key"]["scope"] == "client"
    assert client["file.clear_readonly"]["scope"] == "client"


def test_dead_settings_are_not_declared() -> None:
    declared = {item.key for item in get_all_schema_defs()}
    assert DEAD_KEYS.isdisjoint(declared)


def test_each_key_has_consumer_in_its_side() -> None:
    server_blob = _blob(
        [ROOT / "docker", ROOT / "pilotstd"],
        [
            "pilotstd/ui",
            "pilotstd/core/config/settings_schema.py",
            "pilotstd/core/config/defaults.py",
            "pilotstd/core/config/secrets.py",
            "docker/api/settings.py",
        ],
    )
    client_blob = _blob([ROOT / "pilotstd" / "ui"], [])
    for setting in get_all_schema_defs():
        if setting.scope in ("server", "both"):
            assert setting.key in server_blob, f"{setting.key}: 服务端找不到消费点"
        if setting.scope in ("client", "both"):
            assert setting.key in client_blob, f"{setting.key}: 客户端找不到消费点"


def test_counterexample_missing_scope_is_rejected() -> None:
    with pytest.raises(TypeError):
        SettingDef(key="bad", tab="query")  # type: ignore[call-arg]


def test_counterexample_web_client_scope_and_empty_consumer_are_rejected() -> None:
    bad = SettingDef(key="bad", tab="query", scope="", consumer="")
    errors = validation_errors([bad], web_schema=True)
    assert any("scope" in item for item in errors)
    assert any("consumer" in item for item in errors)

    client_in_web = SettingDef(key="client.only", tab="query", scope="client", consumer="Win")
    assert validation_errors([client_in_web], web_schema=True) == [
        "client.only: Web schema 出现 scope=client"
    ]
    assert validation_errors([client_in_web], web_schema=False) == []
    assert CLIENT_SCHEMA
