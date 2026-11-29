"""`scripts/ops/capture_adapter_fixtures.py` 的受控测试（**全离线**，不联网）。

契约快照 fixture 的生成脚本本身也需要门禁：
- 默认必须离线（不构造网络会话）；
- 体积护栏、元数据写入、站点选择等纯逻辑可单测；
- 6 个受保护站点必须与契约测试的站点集合一致，避免「抓了但没人测 / 测了但没抓」。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

OPS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "ops"
sys.path.insert(0, str(OPS_DIR))

import capture_adapter_fixtures as cap  # noqa: E402

REQUIRED_SITES = {"std_gov", "csres", "cssn", "dbba", "ttbz", "api_webstore"}


class _NoNetworkSession:
    """离线哨兵：dry-run 若构造 requests.Session 就立即失败。"""

    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("dry-run 不得构造网络会话（默认必须离线）")


class _BadJsonResponse:
    """模拟站点返回 HTML 错误页：`.json()` 抛 ValueError。"""

    status_code = 200

    def json(self) -> Any:
        raise ValueError("Expecting value: line 1 column 1 (char 0)")


def _case(site: str = "std_gov") -> cap.CaseSpec:
    """构造一个不联网的用例描述（fetcher 不会被调用）。"""
    return cap.CaseSpec(
        site=site,
        case="search_demo",
        keyword="GB/T 1",
        fetcher=lambda _session, _keyword: None,  # type: ignore[arg-type,return-value]
        note="演示用例",
        plan="GET https://example.invalid/?q={kw}",
    )


class TestOfflineDefault:
    """默认（无 --live）必须只打印计划，不联网。"""

    @pytest.mark.parametrize("argv", [["--dry-run"], []])
    def test_no_network_session_created(self, argv: list[str], monkeypatch, capsys) -> None:
        monkeypatch.setattr(cap.requests, "Session", _NoNetworkSession)
        assert cap.main(argv) == 0
        output = capsys.readouterr().out
        assert "[DRY-RUN]" in output

    def test_plan_lists_sites_and_target_paths(self, capsys) -> None:
        assert cap.main(["--dry-run"]) == 0
        output = capsys.readouterr().out
        for site in REQUIRED_SITES:
            assert site in output
        assert "search_gbt_35081.html" in output

    def test_site_filter_limits_plan(self, capsys) -> None:
        assert cap.main(["--site", "std_gov", "--dry-run"]) == 0
        output = capsys.readouterr().out
        assert "std_gov" in output
        assert "cssn" not in output


class TestCaseRegistry:
    """用例注册表契约：受保护站点集合与契约测试一致。"""

    def test_required_sites_covered(self) -> None:
        sites = {spec.site for spec in cap.build_cases()}
        assert sites == REQUIRED_SITES, f"抓取脚本站点集与契约测试不一致：{sites}"

    def test_unknown_site_rejected(self) -> None:
        with pytest.raises(SystemExit) as exc:
            cap._select_sites("no_such_site")
        assert "未知站点" in str(exc.value)


class TestWriteFixture:
    """fixture 落盘 + 元数据 + 体积护栏。"""

    def test_writes_fixture_and_meta(self, tmp_path: Path) -> None:
        result = cap.FetchResult(text='{"results": []}\n', url="https://example.invalid/api", status=200, kind="json")
        path, size = cap.write_fixture(tmp_path, _case("cssn"), result)
        assert path == tmp_path / "cssn" / "search_demo.json"
        assert path.read_text(encoding="utf-8") == result.text
        assert size == len(result.text.encode("utf-8"))

        meta = json.loads((tmp_path / "cssn" / "capture_meta.json").read_text(encoding="utf-8"))
        entry = meta["cases"]["search_demo"]
        assert entry["url"] == "https://example.invalid/api"
        assert entry["keyword"] == "GB/T 1"
        assert entry["sha256"] == cap._sha256(result.text)
        assert entry["captured_at"]

    def test_oversize_fixture_rejected(self, tmp_path: Path) -> None:
        result = cap.FetchResult(
            text="x" * (cap.MAX_FIXTURE_BYTES + 1), url="https://example.invalid", status=200, kind="html"
        )
        with pytest.raises(cap.CaptureError) as exc:
            cap.write_fixture(tmp_path, _case("std_gov"), result)
        assert "上限" in str(exc.value)
        assert not (tmp_path / "std_gov" / "search_demo.html").exists()

    def test_invalid_json_rejected(self) -> None:
        with pytest.raises(cap.CaptureError) as exc:
            cap._json_result(_BadJsonResponse())  # type: ignore[arg-type]
        assert "不是合法 JSON" in str(exc.value)
