import importlib.util
import json
import re
from datetime import datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "ops" / "measure_adapter_capabilities.py"


def _load():
    spec = importlib.util.spec_from_file_location("measure_adapter_capabilities_t", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_artifact_path_naming_and_append_only(tmp_path: Path) -> None:
    mod = _load()
    first = mod.artifact_path("adapter_capability", "r1", tmp_path)
    assert re.fullmatch(r"adapter_capability_r1_\d{8}-\d{6}(-\d+)?\.json", first.name)
    first.write_text("{}", encoding="utf-8")
    second = mod.artifact_path("adapter_capability", "r1", tmp_path)
    assert second != first
    assert first.exists()
    assert second.name.startswith("adapter_capability_r1_")


def test_diagnostic_prefix_used_for_replay(tmp_path: Path) -> None:
    mod = _load()
    replay = mod.artifact_path("replay_adapter_capability", "r1", tmp_path)
    assert replay.name.startswith("replay_adapter_capability_r1_")


def test_explicit_json_existing_is_refused(tmp_path: Path) -> None:
    mod = _load()
    existing = tmp_path / "adapter_capability_r1_20260101-000000.json"
    existing.write_text("{}", encoding="utf-8")
    rc = mod.main(["--live", "--sites", "std_gov", "--json", str(existing)])
    assert rc == 2
    assert existing.read_text(encoding="utf-8") == "{}"


def test_run_live_writes_native_timestamps(tmp_path: Path) -> None:
    """v0.272.x：artifact 顶层自带 started_at/finished_at（ISO 8601 带时区）。"""
    mod = _load()
    target = tmp_path / "artifact.json"
    assert mod.run_live([], target) == 0
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert set(payload) == {"started_at", "finished_at"}
    started = datetime.fromisoformat(payload["started_at"])
    finished = datetime.fromisoformat(payload["finished_at"])
    assert started.tzinfo is not None and finished.tzinfo is not None
    assert finished >= started


def test_run_live_writes_artifact_even_on_failure(tmp_path: Path, monkeypatch) -> None:
    """失败也尽量写：适配器构建抛异常时，时间戳仍落盘（异常继续向上抛）。"""
    mod = _load()
    target = tmp_path / "artifact.json"

    def boom(_sites):
        raise RuntimeError("synthetic adapter init failure")

    monkeypatch.setattr(mod, "_build_adapters", boom)
    with pytest.raises(RuntimeError):
        mod.run_live(["hbba"], target)
    payload = json.loads(target.read_text(encoding="utf-8"))
    assert payload["started_at"] and payload["finished_at"]
    assert datetime.fromisoformat(payload["started_at"]).tzinfo is not None
