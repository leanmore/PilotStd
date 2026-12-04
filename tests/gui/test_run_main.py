"""D-16：`_run_main.run()` 入口可测化（此前整函数 pragma 排除）。

用替身替换 QApplication/MainWindow/LoggerManager/ConfigManager/ProjectManager，
验证启动顺序与窗口展示；`app.exec()` 返回 0（不真的进入事件循环）。

2026-12-04（v0.264.0）追加：启动预创建下载目录改为解析后的 data 目录
（`_ensure_downloads_dir`），覆盖「exe 目录只读/不可写」与「未注入路径端口」两种场景。
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

pytest.importorskip("PyQt6")


def _path_set(tmp_path: Path, source: str = "portable"):
    """构造全部指向临时目录的 PathSet。"""
    from pilotstd.core.config.host_paths import PathSet

    data = tmp_path / "data"
    return PathSet(
        config_dir=str(tmp_path / "config"),
        data_dir=str(data),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(data / "backups"),
        model_dir=str(data / "models"),
        source=source,
    )


class TestEnsureDownloadsDir:
    """下载目录必须落在解析后的 data 目录，绝不写 exe 目录（只读/U 盘场景）。"""

    def test_uses_data_dir_not_executable_dir(self, tmp_path, monkeypatch) -> None:
        """注入 PathSet + 伪造 exe 路径：下载目录 = data_dir/downloads，exe 同级不创建。"""
        import sys

        from pilotstd.core.config import host_paths
        from pilotstd.ui.main_window.parts import _run_main as run_main

        path_set = _path_set(tmp_path)
        host_paths.configure_static(path_set)
        exe_dir = tmp_path / "usb-readonly"
        exe_dir.mkdir()
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        try:
            created = run_main._ensure_downloads_dir()
        finally:
            host_paths.reset()
        assert created is not None
        assert Path(created) == Path(path_set.data_dir) / "downloads"
        assert (Path(path_set.data_dir) / "downloads").is_dir()
        # 旧行为（exe 同级 downloads）不得再出现
        assert not (exe_dir / "downloads").exists()

    def test_permission_error_is_warning_not_crash(self, tmp_path, monkeypatch, caplog) -> None:
        """目录创建失败（只读/U 盘）只记 WARNING，返回 None，不抛异常阻断启动。"""
        from pilotstd.core.config import host_paths
        from pilotstd.ui.main_window.parts import _run_main as run_main

        host_paths.configure_static(_path_set(tmp_path))
        try:

            def _deny(*_args, **_kwargs):
                raise PermissionError("read-only filesystem")

            monkeypatch.setattr(run_main.os, "makedirs", _deny)
            with caplog.at_level(logging.WARNING):
                assert run_main._ensure_downloads_dir() is None
        finally:
            host_paths.reset()
        assert any("pre-create downloads dir failed" in record.getMessage() for record in caplog.records)

    def test_host_paths_not_injected_never_writes_exe_dir(self, tmp_path, monkeypatch) -> None:
        """未注入解析器（降级默认语义）时也不写 exe 目录。"""
        import sys

        from pilotstd.core.config import host_paths
        from pilotstd.core.config.host_paths import PathSet
        from pilotstd.ui.main_window.parts import _run_main as run_main

        fallback_data = tmp_path / "fallback-data"
        fallback = PathSet(
            config_dir=str(fallback_data),
            data_dir=str(fallback_data),
            log_dir=str(tmp_path / "logs"),
            backup_dir=str(fallback_data / "backups"),
            model_dir=str(fallback_data / "models"),
            source="default",
        )
        host_paths.reset()
        monkeypatch.setattr(host_paths, "default_path_set", lambda: fallback)
        exe_dir = tmp_path / "exe-dir"
        exe_dir.mkdir()
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        try:
            created = run_main._ensure_downloads_dir()
        finally:
            host_paths.reset()
        assert created is not None
        assert Path(created) == fallback_data / "downloads"
        assert not (exe_dir / "downloads").exists()

    def test_frozen_without_injection_skips_with_warning(self, tmp_path, monkeypatch, caplog) -> None:
        """冻结态未注入路径端口：明确 WARNING 并放弃预创建（默认语义会写 `_MEIPASS`）。"""
        from pilotstd.core.config import host_paths
        from pilotstd.ui.main_window.parts import _run_main as run_main

        host_paths.reset()
        monkeypatch.setattr("pilotstd.core.frozen.is_frozen", lambda: True)
        try:
            with caplog.at_level(logging.WARNING):
                assert run_main._ensure_downloads_dir() is None
        finally:
            host_paths.reset()
        assert any("host paths not configured" in record.getMessage() for record in caplog.records)
        assert not (tmp_path / "downloads").exists()


def test_run_boots_window_and_exits(monkeypatch) -> None:
    from pilotstd.ui.main_window.parts import _run_main as run_main

    calls: dict[str, object] = {}

    class FakeApp:
        def __init__(self, argv):
            calls["argv"] = list(argv)
            self.aboutToQuit = type("Sig", (), {"connect": lambda self, fn: calls.update(quit_hooked=fn)})()

        def setStyle(self, style: str) -> None:
            calls["style"] = style

        def exec(self) -> int:
            calls["exec"] = True
            return 0

    class FakeWindow:
        def __init__(self, cfg, prj):
            calls["window"] = (cfg, prj)

        def _apply_theme(self) -> None:
            calls["theme"] = True

        def _apply_icon(self) -> None:
            calls["icon"] = True

        def show(self) -> None:
            calls["shown"] = True

        def _init_manager(self) -> None:
            calls["init_manager"] = True

        def show_welcome_if_needed(self) -> None:
            calls["welcome"] = True

    import pilotstd.ui.main_window as mw

    monkeypatch.setattr(run_main, "QApplication", FakeApp)
    monkeypatch.setattr(run_main, "qInstallMessageHandler", lambda handler: calls.update(handler=handler))
    monkeypatch.setattr(run_main, "QTimer", type("T", (), {"singleShot": staticmethod(lambda ms, fn: None)}))
    monkeypatch.setattr(mw, "MainWindow", FakeWindow)
    monkeypatch.setattr("pilotstd.core.config.ConfigManager", lambda: "cfg")
    monkeypatch.setattr("pilotstd.core.project.ProjectManager", lambda: "prj")
    monkeypatch.setattr("pilotstd.core.logger.LoggerManager", lambda level: calls.update(logger=level))
    monkeypatch.setattr("pilotstd.core.frozen.is_frozen", lambda: False)

    with pytest.raises(SystemExit) as exc:
        run_main.run()

    assert exc.value.code == 0
    assert calls["style"] == "Fusion"
    assert calls["window"] == ("cfg", "prj")
    assert calls["shown"] is True
    assert calls["exec"] is True
    assert "handler" in calls and "quit_hooked" in calls
