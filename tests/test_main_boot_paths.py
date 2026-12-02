# tests/test_main_boot_paths.py
"""桌面入口启动底座：路径全失败弹窗退出 + 崩溃日志写入解析后的 logs 目录。

不启动真实 GUI：`main.main()` 在路径解析阶段返回（失败分支），或直接测
`_crash_log_path()` 的目录选择逻辑；弹窗函数被替换为记录器。
"""

from __future__ import annotations

from pathlib import Path

import main as main_module
from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet
from pilotstd.platform import portable_paths


def _path_set(tmp_path: Path) -> PathSet:
    """构造全部指向临时目录的 PathSet。"""
    data = tmp_path / "data"
    return PathSet(
        config_dir=str(data),
        data_dir=str(data),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(data / "backups"),
        model_dir=str(data / "models"),
        source="portable",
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
