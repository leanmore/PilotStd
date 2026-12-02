# tests/gui/test_aggregate_factory.py
"""B2：Desktop 聚合服务工厂测试（便携 config 路径 + 装配契约）。

锁定：
  - 便携 exe 路径优先级：exe 同级 config → _MEIPASS/config → 源码树 config；
  - 全部找不到 → 返回 None（聚合降级为无路由，不是报错）；
  - `build_aggregation_service` 用管理器现状装配（站点顺序/适配器/能力判定），
    走 Core 真实 `AggregationService`（fake 适配器，不联网）；
  - 工厂不 import docker（宿主零 import）。
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from pilotstd.platform import aggregate_factory as factory


def _write_capabilities(directory: Path) -> Path:
    """在目录下写一个最小可用 config/site_capabilities.yaml 并返回其路径。"""
    config_dir = directory / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    path = config_dir / "site_capabilities.yaml"
    source = Path(factory.__file__).resolve().parents[2] / "config" / "site_capabilities.yaml"
    path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    return path


class TestCapabilitiesPathResolution:
    def test_portable_exe_config_wins(self, tmp_path, monkeypatch):
        """便携 exe 同级 config 优先（用户可改），其次才是 _MEIPASS。"""
        exe_dir = tmp_path / "portable"
        meipass = tmp_path / "meipass"
        exe_path = _write_capabilities(exe_dir)
        _write_capabilities(meipass)
        monkeypatch.setattr(factory, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
        assert factory.resolve_capabilities_path() == exe_path

    def test_meipass_fallback_when_exe_dir_missing(self, tmp_path, monkeypatch):
        """exe 同级没有 config 时回退 _MEIPASS/config（单文件打包内容）。"""
        exe_dir = tmp_path / "portable"
        exe_dir.mkdir()
        meipass = tmp_path / "meipass"
        meipass_path = _write_capabilities(meipass)
        monkeypatch.setattr(factory, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
        assert factory.resolve_capabilities_path() == meipass_path

    def test_source_tree_config_when_not_frozen(self, monkeypatch):
        """源码/开发模式回退仓库根 config/（便携检测仅影响前两级）。"""
        monkeypatch.setattr(factory, "is_frozen", lambda: False)
        path = factory.resolve_capabilities_path()
        assert path is not None
        assert path.name == "site_capabilities.yaml"
        assert (path.parents[1] / "pilotstd").is_dir()

    def test_missing_everywhere_returns_none(self, tmp_path, monkeypatch):
        """三级都找不到 → None（服务回退站点顺序，聚合仍可用）。"""
        monkeypatch.setattr(factory, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "elsewhere" / "PilotStd.exe"))
        if hasattr(sys, "_MEIPASS"):
            monkeypatch.delattr(sys, "_MEIPASS", raising=False)
        missing = tmp_path / "no-such" / "site_capabilities.yaml"
        monkeypatch.setattr(factory, "_source_capabilities_candidate", lambda: missing)
        assert factory.resolve_capabilities_path() is None

    def test_candidates_do_not_assume_install_dir(self, tmp_path, monkeypatch):
        """候选路径只来自 exe/_MEIPASS/源码树，绝不出现 Program Files/安装目录假设。"""
        monkeypatch.setattr(factory, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(tmp_path / "PilotStd.exe"))
        monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "meipass"), raising=False)
        candidates = factory.capabilities_candidates()
        assert candidates[0] == tmp_path / "config" / "site_capabilities.yaml"
        assert candidates[1] == tmp_path / "meipass" / "config" / "site_capabilities.yaml"


class TestServiceAssembly:
    def test_build_service_with_fake_engine(self, tmp_path):
        """工厂装配真实 AggregationService：fake 适配器返回一条命中。"""
        class FakeAdapter:
            site_name = "std_gov"

            def _search_candidates(self, query: str):
                """返回一条可合并的命中（服务只读 standard_number/standard_name/status）。"""
                return [
                    SimpleNamespace(
                        standard_number="GB/T 1-2020",
                        standard_name="标准化导则",
                        status="现行",
                        is_found=lambda: True,
                    )
                ]

        class FakeEngine:
            def get_all_sites(self):
                """已装配站点顺序。"""
                return ["std_gov"]

            def get_adapter(self, site: str):
                """按站点名返回适配器。"""
                return FakeAdapter() if site == "std_gov" else None

        mgr = SimpleNamespace(query_engine=FakeEngine(), cfg=None, db=None)
        missing = tmp_path / "missing.yaml"
        service = factory.build_aggregation_service(mgr, capabilities_path=missing)
        result = service.search("GB/T 1-2020")
        assert result.enabled is True
        assert [item.standard_number for item in result.items] == ["GB/T 1-2020"]
        assert result.stats["sites_total"] == 1
        assert result.stats["sites_detail"][0]["site"] == "std_gov"
        # GB 标准能力兜底可下载 → 排序里带 downloadable 因子
        assert result.items[0].rank_reason

    def test_missing_engine_degrades_without_raise(self):
        """管理器没有 query_engine 时仍返回可用服务（0 站点，不抛）。"""
        service = factory.build_aggregation_service(SimpleNamespace())
        result = service.search("压力容器")
        assert result.enabled is True
        assert result.items == []

    def test_is_aggregate_enabled_reads_config(self):
        """配置开关读取：False 关闭；缺键/异常按默认开启。"""
        assert factory.is_aggregate_enabled(None) is True
        assert factory.is_aggregate_enabled(SimpleNamespace(get=lambda k, d=None: False)) is False

        def boom(*_args, **_kwargs):
            """模拟配置桩读取异常。"""
            raise RuntimeError("cfg broken")

        assert factory.is_aggregate_enabled(SimpleNamespace(get=boom)) is True

    def test_configured_max_sites_reads_config(self):
        """候选站点上限从统一配置键读；缺失/非法返回 None（交给服务默认值）。"""
        assert factory.configured_max_sites(None) is None
        assert factory.configured_max_sites(SimpleNamespace(get=lambda k, d=None: 3)) == 3
        assert factory.configured_max_sites(SimpleNamespace(get=lambda k, d=None: "0")) is None
        assert factory.configured_max_sites(SimpleNamespace(get=lambda k, d=None: "bad")) is None

        def boom(*_args, **_kwargs):
            """模拟配置桩读取异常。"""
            raise RuntimeError("cfg broken")

        assert factory.configured_max_sites(SimpleNamespace(get=boom)) is None

    def test_factory_does_not_import_docker(self):
        """宿主边界：Desktop 工厂不得出现 docker 导入（两端外壳零 import，按 AST 判定）。"""
        import ast

        source = Path(factory.__file__).read_text(encoding="utf-8")
        modules: list[str] = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.append(node.module or "")
        assert not [name for name in modules if name.split(".")[0] == "docker"]


class TestFactoryI18nIndependent:
    @pytest.mark.parametrize("lang", ("zh_CN", "zh_TW", "en"))
    def test_disabled_entry_hint_keys_exist(self, lang):
        """入口置灰提示走三语文件（G-047：不得在 UI 硬编码中文）。"""
        import json

        repo = Path(factory.__file__).resolve().parents[2]
        dictionary = json.loads((repo / "pilotstd" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        for key in (
            "toolbar_aggregate",
            "toolbar_aggregate_tooltip",
            "menu_aggregate_search",
            "aggregate_disabled_hint",
        ):
            assert key in dictionary, f"{lang} 缺键 {key}"
