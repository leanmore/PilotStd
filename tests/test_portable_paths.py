# tests/test_portable_paths.py
"""便携版路径三级探测（V3）：exe 同级 → %APPDATA% → %TEMP%，全失败抛 NoWritableDataDir。"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pilotstd.core.config import host_paths
from pilotstd.platform import portable_paths
from pilotstd.platform.portable_paths import (
    NoWritableDataDir,
    PortablePathsResolver,
    configure_portable_paths,
    describe_paths,
)


@pytest.fixture(autouse=True)
def _reset_paths():
    """每个用例前后清空端口状态。"""
    host_paths.reset()
    yield
    host_paths.reset()


def _blocked_path(tmp_path: Path, name: str) -> str:
    """构造一个"父路径是文件、无法创建子目录"的路径，用于稳定模拟不可写。"""
    blocker = tmp_path / name
    blocker.write_text("file, not a directory", encoding="utf-8")
    return str(blocker / "child")


def _make_exe(tmp_path: Path) -> str:
    """在临时目录中创建 exe 占位文件，返回其路径。"""
    exe = tmp_path / "PilotStd.exe"
    exe.write_bytes(b"")
    return str(exe)


class TestDevMode:
    """非冻结（开发）环境：沿用仓库内目录，不写 .venv。"""

    def test_resolve_returns_dev_source(self, monkeypatch):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: False)
        ps = PortablePathsResolver(executable="/nonexistent/PilotStd.exe").resolve()
        assert ps.source == "dev"
        assert ps.data_dir == host_paths.default_path_set().data_dir
        assert ps.log_dir == host_paths.default_path_set().log_dir


class TestPortableProbe:
    """冻结环境三级探测：命中即返回并标记来源。"""

    def test_portable_level_next_to_exe(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = _make_exe(tmp_path)
        ps = PortablePathsResolver(
            executable=exe,
            appdata_root=str(tmp_path / "appdata" / "PilotStd"),
            temp_root=str(tmp_path / "temp" / "PilotStd"),
        ).resolve()
        assert ps.source == portable_paths.SOURCE_PORTABLE
        assert ps.data_dir == str(tmp_path / "data")
        assert Path(ps.data_dir).is_dir() and Path(ps.log_dir).is_dir()
        # 探测临时文件必须清理干净
        assert not (Path(ps.data_dir) / ".write_test").exists()

    def test_fallback_to_appdata_when_exe_dir_not_writable(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = os.path.join(_blocked_path(tmp_path, "exe_dir"), "PilotStd.exe")
        appdata = str(tmp_path / "appdata" / "PilotStd")
        ps = PortablePathsResolver(
            executable=exe,
            appdata_root=appdata,
            temp_root=str(tmp_path / "temp" / "PilotStd"),
        ).resolve()
        assert ps.source == portable_paths.SOURCE_APPDATA
        assert ps.config_dir == appdata
        assert ps.data_dir == appdata
        assert ps.log_dir == str(Path(appdata) / "logs")

    def test_fallback_to_temp_when_both_unwritable(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = os.path.join(_blocked_path(tmp_path, "exe_dir"), "PilotStd.exe")
        temp = str(tmp_path / "temp" / "PilotStd")
        ps = PortablePathsResolver(
            executable=exe,
            appdata_root=_blocked_path(tmp_path, "appdata_blocker"),
            temp_root=temp,
        ).resolve()
        assert ps.source == portable_paths.SOURCE_TEMP
        assert ps.data_dir == temp

    def test_all_levels_unwritable_raises(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = os.path.join(_blocked_path(tmp_path, "exe_dir"), "PilotStd.exe")
        resolver = PortablePathsResolver(
            executable=exe,
            appdata_root=_blocked_path(tmp_path, "appdata_blocker"),
            temp_root=_blocked_path(tmp_path, "temp_blocker"),
        )
        with pytest.raises(NoWritableDataDir) as exc_info:
            resolver.resolve()
        # 异常信息必须包含尝试过的候选目录（弹窗里给用户/支持排障）
        assert "no writable data directory" in str(exc_info.value)

    def test_candidates_order_is_portable_first(self):
        resolver = PortablePathsResolver(executable="/x/PilotStd.exe", appdata_root="/a", temp_root="/t")
        candidates = resolver.candidates()
        assert [source for _root, source, _split in candidates] == ["portable", "appdata", "temp"]
        assert candidates[0][0].endswith("x")
        assert candidates[1][0] == "/a"
        assert candidates[2][0] == "/t"


class TestConfigureAndDiagnostics:
    """入口注入与设置页诊断数据。"""

    def test_configure_injects_port(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = _make_exe(tmp_path)
        ps = configure_portable_paths(
            executable=exe,
            appdata_root=str(tmp_path / "appdata" / "PilotStd"),
            temp_root=str(tmp_path / "temp" / "PilotStd"),
        )
        assert host_paths.current() == ps
        assert host_paths.current().source == portable_paths.SOURCE_PORTABLE
        # Core 消费面同步切换
        from pilotstd.core.config import paths

        assert paths.get_data_dir() == ps.data_dir

    def test_describe_paths_reports_source_writable_and_disk(self, monkeypatch, tmp_path):
        monkeypatch.setattr(portable_paths, "is_frozen", lambda: True)
        exe = _make_exe(tmp_path)
        ps = configure_portable_paths(executable=exe, appdata_root=str(tmp_path / "a"), temp_root=str(tmp_path / "t"))
        diag = describe_paths()
        assert diag["source"] == "portable"
        assert diag["writable"] is True
        assert diag["disk_total_bytes"] > 0
        assert diag["disk_free_bytes"] >= 0
        assert diag["db_path"] == ps.db_path
        assert diag["migration_hint_key"] == "storage.diag.hint.portable"

    def test_describe_paths_accepts_explicit_path_set(self, tmp_path):
        from pilotstd.core.config.host_paths import PathSet

        ps = PathSet(
            config_dir=str(tmp_path),
            data_dir=str(tmp_path),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(tmp_path / "backups"),
            model_dir=str(tmp_path / "models"),
            source="appdata",
        )
        diag = describe_paths(ps)
        assert diag["source"] == "appdata"
        assert diag["migration_hint_key"] == "storage.diag.hint.appdata"
