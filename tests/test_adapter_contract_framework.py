"""契约快照框架自身的受控测试：**失败信息必须可读、且指名 selector/字段**。

本文件不测站点，只测 `tests/_adapter_contract.py` 的失败语义——避免出现
「测试红了但看不出是哪个 selector 缺了」这类二次排障成本。
"""

from pathlib import Path

import pytest

from tests import _adapter_contract as ac


class _FakeSelectorScope:
    """最小 select/select_one 替身，用于制造「selector 未命中」场景。"""

    def select_one(self, _selector: str):
        return None

    def select(self, _selector: str) -> list[object]:
        return []


class TestFailureMessages:
    """每条失败信息都必须包含：站点名 + 具体 selector/字段 +（适用时）重抓命令。"""

    def test_missing_fixture_names_site_and_refresh_command(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(ac, "FIXTURE_ROOT", tmp_path)
        with pytest.raises(ac.ContractDrift) as exc:
            ac.load_text("demo_site", "search_x.html")
        message = str(exc.value)
        assert "demo_site" in message
        assert "缺少 fixture" in message
        assert "capture_adapter_fixtures.py --site demo_site --live" in message

    def test_missing_selector_names_selector_and_field(self) -> None:
        with pytest.raises(ac.ContractDrift) as exc:
            ac.select_one(_FakeSelectorScope(), "div.never", "demo_site", "标准号")
        message = str(exc.value)
        assert "demo_site" in message
        assert "div.never" in message
        assert "标准号" in message

    def test_select_all_reports_expected_and_actual_count(self) -> None:
        with pytest.raises(ac.ContractDrift) as exc:
            ac.select_all(_FakeSelectorScope(), "div.panel", "demo_site", "结果块", min_count=2)
        message = str(exc.value)
        assert "命中 0 个" in message and "≥2" in message and "div.panel" in message

    def test_missing_json_key_lists_field_names(self) -> None:
        with pytest.raises(ac.ContractDrift) as exc:
            ac.require_keys({"a": 1}, ["a", "a100", "a298"], "demo_site", "results[0]")
        message = str(exc.value)
        assert "a100" in message and "a298" in message and "results[0]" in message

    def test_field_mismatch_shows_expected_and_actual(self) -> None:
        with pytest.raises(ac.ContractDrift) as exc:
            ac.assert_field("实际值", "期望值", "demo_site", "标准名称")
        message = str(exc.value)
        assert "标准名称" in message and "期望值" in message and "实际值" in message

    def test_invalid_json_is_contract_drift(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setattr(ac, "FIXTURE_ROOT", tmp_path)
        (tmp_path / "demo_site").mkdir()
        (tmp_path / "demo_site" / "bad.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(ac.ContractDrift) as exc:
            ac.load_json("demo_site", "bad.json")
        assert "不是合法 JSON" in str(exc.value)


class TestRealFixturesLoadable:
    """6 个受保护站点的 fixture 必须都在位（契约测试可离线回放的前提）。"""

    EXPECTED_SITES = ("std_gov", "csres", "cssn", "dbba", "ttbz", "api_webstore")

    @pytest.mark.parametrize("site", EXPECTED_SITES)
    def test_fixture_exists(self, site: str) -> None:
        matches = list((ac.FIXTURE_ROOT / site).glob("search_*"))
        assert matches, f"{site} 缺少 search_* fixture，请运行抓取脚本"
        for path in matches:
            assert path.stat().st_size < 300 * 1024, f"{path} 超过 300KB，请换更小样本"
