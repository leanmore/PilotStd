# tests/test_main_boot_paths.py
"""桌面入口启动底座：路径全失败弹窗退出 + 崩溃日志写入解析后的 logs 目录。

不启动真实 GUI：`main.main()` 在路径解析阶段返回（失败分支），或直接测
`_crash_log_path()` 的目录选择逻辑；弹窗函数被替换为记录器。

2026-12-04（v0.264.0）追加：`.env` 从**解析后的 config 目录**加载（便携配置来源），
onefile 的 `_MEIPASS` 旧位置不再读取；系统环境变量优先级最高。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import main as main_module
from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet
from pilotstd.platform import portable_paths

_ENV_KEY = "PILOTSTD_ENV_LOAD_TEST_MARKER"


def _path_set(tmp_path: Path, *, source: str = "portable") -> PathSet:
    """构造全部指向临时目录的 PathSet。"""
    data = tmp_path / "data"
    return PathSet(
        config_dir=str(tmp_path / "config"),
        data_dir=str(data),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(data / "backups"),
        model_dir=str(data / "models"),
        source=source,
    )


class TestNoWritableDataDir:
    """三级探测全部失败：弹窗提示 + 非 0 退出（绝不静默半死）。"""

    def test_dialog_and_exit_code(self, monkeypatch):
        def _boom(**_kwargs) -> PathSet:
            raise portable_paths.NoWritableDataDir("no writable data directory; tried: /a, /b, /c")

        monkeypatch.setattr(portable_paths, "configure_portable_paths", _boom)
        shown: list[str] = []
        monkeypatch.setattr(main_module, "_show_no_writable_dialog", shown.append)

        assert main_module.main() == 1
        assert len(shown) == 1
        assert "no writable" in shown[0]


class TestCrashLogLocation:
    """崩溃日志必须写到解析后的 data/logs 目录（exe 目录只读也能写）。"""

    def test_uses_resolved_log_dir(self, tmp_path, monkeypatch):
        host_paths.configure_static(_path_set(tmp_path))
        try:
            path = Path(main_module._crash_log_path())
            assert path == tmp_path / "logs" / "crash_log.txt"
            assert path.parent.is_dir()
        finally:
            host_paths.reset()

    def test_falls_back_to_temp_when_log_dir_unavailable(self, tmp_path, monkeypatch):
        blocked = tmp_path / "blocked"
        blocked.write_text("file, not dir", encoding="utf-8")
        host_paths.configure_static(
            PathSet(
                config_dir=str(blocked / "c"),
                data_dir=str(blocked / "d"),
                log_dir=str(blocked / "logs"),
                backup_dir=str(blocked / "b"),
                model_dir=str(blocked / "m"),
            )
        )
        try:
            path = Path(main_module._crash_log_path())
            assert path.name == "crash_log.txt"
            assert path.parent.is_dir()
        finally:
            host_paths.reset()


class TestEnvLoading:
    """`.env` 来源 = 解析后的 config 目录（便携配置口径，2026-12-04 v0.264.0）。"""

    def test_loads_from_resolved_config_dir(self, tmp_path, monkeypatch):
        """解析出的 config 目录下 `.env` 被加载（路径解析之后、日志/SUPERUSER 之前）。"""
        env_dir = tmp_path / "config"
        env_dir.mkdir()
        (env_dir / ".env").write_text(f"{_ENV_KEY}=from-config-dir\n", encoding="utf-8")
        path_set = PathSet(
            config_dir=str(env_dir),
            data_dir=str(tmp_path / "data"),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(tmp_path / "b"),
            model_dir=str(tmp_path / "m"),
            source="portable",
        )
        monkeypatch.delenv(_ENV_KEY, raising=False)
        monkeypatch.setattr(portable_paths, "configure_portable_paths", lambda **_kw: path_set)
        loaded = main_module._bootstrap_paths_and_env()
        assert loaded is path_set
        assert os.environ.get(_ENV_KEY) == "from-config-dir"

    def test_never_reads_meipass_old_location(self, tmp_path, monkeypatch):
        """onefile 的 `_MEIPASS/.env`（旧 `__file__` 位置）不得被读取。"""
        meipass = tmp_path / "_MEI12345"
        meipass.mkdir()
        (meipass / ".env").write_text(f"{_ENV_KEY}=from-meipass\n", encoding="utf-8")
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        path_set = PathSet(
            config_dir=str(config_dir),
            data_dir=str(tmp_path / "data"),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(tmp_path / "b"),
            model_dir=str(tmp_path / "m"),
            source="portable",
        )
        monkeypatch.delenv(_ENV_KEY, raising=False)
        monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
        monkeypatch.setattr(portable_paths, "configure_portable_paths", lambda **_kw: path_set)
        main_module._bootstrap_paths_and_env()
        assert _ENV_KEY not in os.environ

    def test_system_env_wins_over_env_file(self, tmp_path, monkeypatch):
        """系统环境变量优先级最高（`load_dotenv(override=False)`）。"""
        config_dir = tmp_path / "config"
        config_dir.mkdir()
        (config_dir / ".env").write_text(f"{_ENV_KEY}=from-file\n", encoding="utf-8")
        monkeypatch.setenv(_ENV_KEY, "from-system")
        assert main_module._load_env_file(str(config_dir)) is True
        assert os.environ[_ENV_KEY] == "from-system"

    def test_missing_env_file_is_silent(self, tmp_path):
        """目录下无 `.env` 时静默返回 False（正常状态，不制造噪声）。"""
        assert main_module._load_env_file(str(tmp_path)) is False

    def test_dev_source_falls_back_to_repo_root(self, tmp_path, monkeypatch):
        """开发环境（source=dev）兼容仓库根 `.env`（改造前模块级 load_dotenv 的位置）。"""
        monkeypatch.delenv(_ENV_KEY, raising=False)
        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        (repo_root / ".env").write_text(f"{_ENV_KEY}=from-dev-root\n", encoding="utf-8")
        path_set = PathSet(
            config_dir=str(tmp_path / "data"),
            data_dir=str(tmp_path / "data"),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(tmp_path / "b"),
            model_dir=str(tmp_path / "m"),
            source="dev",
        )
        monkeypatch.setattr(portable_paths, "configure_portable_paths", lambda **_kw: path_set)
        monkeypatch.setattr(main_module, "_REPO_ROOT", str(repo_root))
        main_module._bootstrap_paths_and_env()
        assert os.environ.get(_ENV_KEY) == "from-dev-root"

    def test_portable_source_does_not_fall_back(self, tmp_path, monkeypatch):
        """便携态（source=portable）找不到 config 目录 `.env` 时**不回退** exe 同级/仓库根。"""
        monkeypatch.delenv(_ENV_KEY, raising=False)
        repo_root = tmp_path / "repo"
        repo_root.mkdir()
        (repo_root / ".env").write_text(f"{_ENV_KEY}=should-not-load\n", encoding="utf-8")
        path_set = PathSet(
            config_dir=str(tmp_path / "config"),
            data_dir=str(tmp_path / "data"),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(tmp_path / "b"),
            model_dir=str(tmp_path / "m"),
            source="portable",
        )
        monkeypatch.setattr(portable_paths, "configure_portable_paths", lambda **_kw: path_set)
        monkeypatch.setattr(main_module, "_REPO_ROOT", str(repo_root))
        main_module._bootstrap_paths_and_env()
        assert _ENV_KEY not in os.environ

