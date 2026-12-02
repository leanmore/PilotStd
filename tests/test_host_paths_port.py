# tests/test_host_paths_port.py
"""StoragePathsPort（V3）单元测试：PathSet 契约、缓存、Core 路径/日志消费端口。"""

from __future__ import annotations

import os

import pytest

from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet


@pytest.fixture(autouse=True)
def _reset_paths():
    """每个用例前后清空端口状态，杜绝跨用例路径污染。"""
    host_paths.reset()
    yield
    host_paths.reset()


def _fake_path_set(tmp_path) -> PathSet:
    """构造一个全部指向临时目录的 PathSet。"""
    return PathSet(
        config_dir=str(tmp_path / "cfg"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(tmp_path / "data" / "backups"),
        model_dir=str(tmp_path / "data" / "models"),
        source="portable",
    )


class TestPathSet:
    """值对象契约。"""

    def test_db_path_derived_from_data_dir(self, tmp_path):
        ps = _fake_path_set(tmp_path)
        assert ps.db_path == os.path.join(ps.data_dir, "pilotstd.db")

    def test_as_dict_contains_all_fields(self, tmp_path):
        data = _fake_path_set(tmp_path).as_dict()
        assert set(data) == {"config_dir", "data_dir", "log_dir", "backup_dir", "model_dir", "source"}
        assert data["source"] == "portable"

    def test_default_path_set_preserves_server_semantics(self):
        ps = host_paths.default_path_set()
        assert ps.data_dir == os.path.join(host_paths._REPO_ROOT, "data")
        assert ps.log_dir == os.path.join(host_paths._REPO_ROOT, "logs")
        assert ps.config_dir == ps.data_dir
        assert ps.source == "default"


class TestPort:
    """注入/缓存/重置语义。"""

    def test_configure_caches_resolver_result(self, tmp_path):
        calls: list[int] = []

        class _CountingResolver:
            def resolve(self) -> PathSet:
                calls.append(1)
                return _fake_path_set(tmp_path)

        host_paths.configure(_CountingResolver())
        first = host_paths.current()
        second = host_paths.current()
        assert first is second
        assert len(calls) == 1

    def test_configure_static_exposes_path_set(self, tmp_path):
        ps = _fake_path_set(tmp_path)
        host_paths.configure_static(ps)
        assert host_paths.current() == ps
        assert host_paths.is_configured() is True

    def test_reset_restores_default_semantics(self):
        host_paths.configure_static(PathSet("/a", "/b", "/c", "/d", "/e"))
        host_paths.reset()
        assert host_paths.is_configured() is False
        assert host_paths.current().source == "default"

    def test_configure_invalidates_cache(self, tmp_path):
        host_paths.configure_static(_fake_path_set(tmp_path))
        assert host_paths.current().source == "portable"
        host_paths.configure_static(host_paths.default_path_set())
        assert host_paths.current().source == "default"


class TestCoreConsumers:
    """Core 的 paths/logger 必须只消费端口结果。"""

    def test_paths_module_follows_port(self, tmp_path):
        from pilotstd.core.config import paths

        ps = _fake_path_set(tmp_path)
        host_paths.configure_static(ps)
        assert paths.get_data_dir() == ps.data_dir
        assert paths._get_config_dir() == ps.config_dir

    def test_logger_dir_follows_port(self, tmp_path):
        from pilotstd.core import logger as logger_mod

        ps = _fake_path_set(tmp_path)
        host_paths.configure_static(ps)
        assert logger_mod._get_log_dir() == ps.log_dir

    def test_core_paths_module_has_no_frozen_or_appdata_logic(self):
        """V3 证据：Core 路径/日志模块不再有 frozen/executable/APPDATA 代码分支。

        用 AST 判定（docstring 里解释"已删除哪些分支"属于文档，不应误报）。
        """
        import ast
        from pathlib import Path

        root = Path(__file__).resolve().parent.parent
        for rel in ("pilotstd/core/config/paths.py", "pilotstd/core/logger.py"):
            tree = ast.parse((root / rel).read_text(encoding="utf-8"))
            attrs = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
            assert "executable" not in attrs, rel
            modules = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    modules.add(node.module)
                elif isinstance(node, ast.Import):
                    modules.update(alias.name for alias in node.names)
            assert not any(module.endswith("frozen") for module in modules), rel
        # 日志目录不再读环境变量回退（paths.py 仍允许读 STANDARD_ROOT：库根是用户配置语义）
        logger_tree = ast.parse((root / "pilotstd/core/logger.py").read_text(encoding="utf-8"))
        logger_attrs = {node.attr for node in ast.walk(logger_tree) if isinstance(node, ast.Attribute)}
        assert "environ" not in logger_attrs
