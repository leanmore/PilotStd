import importlib.util
import re
from pathlib import Path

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
