"""T3 真实 LLM 冒烟脚本：prepare 安全默认、无凭据 blocked、mock 自检、防泄漏。"""

# 约定：只测临时库/mock/无凭据路径；不发起任何真实网络/云端请求，不读取生产密钥。
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_SMOKE_PATH = ROOT / "scripts" / "compliance_llm_real_smoke.py"
_SPEC = importlib.util.spec_from_file_location("compliance_llm_real_smoke", _SMOKE_PATH)
assert _SPEC and _SPEC.loader
smoke = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(smoke)

SECRET = "sk-SMOKE-DO-NOT-PRINT-987"
ENV_NAMES = ("LLM_SMOKE_BASE_URL", "LLM_SMOKE_MODEL", "PILOTSTD_LLM_API_KEY", "OPENAI_API_KEY")


def _clear_env(monkeypatch) -> None:
    for name in ENV_NAMES:
        monkeypatch.delenv(name, raising=False)


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_preflight_blocked_without_credentials(monkeypatch, tmp_path, capsys) -> None:
    _clear_env(monkeypatch)
    out = tmp_path / "preflight.json"
    assert smoke.main(["--mode", "preflight", "--out", str(out)]) == 2
    data = _load(out)
    assert data["status"] == "blocked" and data["real_call"] is False and data["no_network"] is True
    assert "base_url" in data["missing"] and "model" in data["missing"]
    assert "api_key" not in json.dumps(data).lower()
    assert "credential" in capsys.readouterr().out


def test_preflight_cloud_requires_key_and_never_prints_it(monkeypatch, tmp_path, capsys) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("LLM_SMOKE_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("LLM_SMOKE_MODEL", "smoke-model")
    out = tmp_path / "preflight.json"
    assert smoke.main(["--mode", "preflight", "--out", str(out)]) == 2
    assert _load(out)["missing"] == ["credential"]
    monkeypatch.setenv("PILOTSTD_LLM_API_KEY", SECRET)
    assert smoke.main(["--mode", "preflight", "--out", str(out)]) == 0
    data = _load(out)
    assert data["status"] == "ready" and data["credential_present"] is True
    assert data["no_network"] is True
    captured = capsys.readouterr().out
    assert SECRET not in captured and SECRET not in json.dumps(data)
    assert "api_key" not in json.dumps(data).lower()


def test_run_is_blocked_without_credentials_no_network(monkeypatch, tmp_path, capsys) -> None:
    _clear_env(monkeypatch)
    from pilotstd.llm.openai_compatible import OpenAICompatibleProvider

    def _never(self, req):  # 不会被调用；用于证明无出站
        raise AssertionError("real provider must not be called without credentials")

    monkeypatch.setattr(OpenAICompatibleProvider, "complete", _never)
    out = tmp_path / "run.json"
    assert smoke.main(["--mode", "run", "--out", str(out)]) == 2
    data = _load(out)
    assert data["status"] == "blocked" and data["real_call"] is False and data["no_network"] is True
    assert "review_id" not in data and "llm_call_log_rows" not in data
    assert "api_key" not in json.dumps(data).lower()


def test_mock_selfcheck_uses_temp_env_and_records_log_budget(monkeypatch, tmp_path, capsys) -> None:
    _clear_env(monkeypatch)
    from pilotstd.core.config.host_paths import is_configured

    out = tmp_path / "mock.json"
    assert smoke.main(["--mode", "mock_selfcheck", "--out", str(out)]) == 0
    data = _load(out)
    assert data["mode"] == "mock_selfcheck" and data["real_call"] is False and data["provider"] == "mock"
    assert data["completed"] is True and data["status"] == "completed"
    assert data["temporary_env"] is True and data["production_writes"] is False
    assert data["scheduler_started"] is False
    rows = data["llm_call_log_rows"]
    assert len(rows) >= 2 and {r["status"] for r in rows} == {"ok"}
    budget = data["budget_usage"][0]
    assert budget["calls_used"] == len(rows)
    assert data["manual_quality_review"]["status"] == "pending"
    assert data["quality"]["gold_set_status"] == "missing" or data["quality"].get("gold_set_status") is None
    assert "api_key" not in json.dumps(data).lower()
    assert is_configured() is False


def test_budget_arguments_must_be_positive(tmp_path) -> None:
    out = tmp_path / "bad.json"
    assert smoke.main(["--mode", "mock_selfcheck", "--max-calls", "0", "--out", str(out)]) == 1
    assert not out.exists()


def test_mock_selfcheck_does_not_leak_env_secret(monkeypatch, tmp_path, capsys) -> None:
    _clear_env(monkeypatch)
    monkeypatch.setenv("PILOTSTD_LLM_API_KEY", SECRET)
    out = tmp_path / "mock.json"
    assert smoke.main(["--mode", "mock_selfcheck", "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8") + capsys.readouterr().out
    assert SECRET not in text and "api_key" not in text.lower()
