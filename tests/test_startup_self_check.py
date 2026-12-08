"""Win 启动后台自检（归档管道 v2，D7）契约测试。

契约：
1. **只读非阻断**：`run_startup_self_check()` 不抛异常；`start_background_self_check()`
   立即返回 daemon 线程（主窗口不被阻塞），后台异常只记 ERROR；
2. **报告**：默认写 `<host_paths.current().log_dir>/startup_self_check.json`
   （数据/logs 目录，不写程序目录），含 时间 / 库根 / 检查项 / 结果 / 跳过原因；
3. **只读库/U 盘**：明确 `skipped=True` + `skip_reason`，写操作检查项结果 `skipped`；
4. **不 import Qt / FastAPI**：与 `pilotstd/core/selfcheck.py` 同口径（后台线程不拉起 GUI 栈）；
5. **启动接线**：`main.py` 桌面 GUI 分支调用 `_start_startup_self_check()`；
   装配失败只记 ERROR、不阻断启动（可 mock）。
"""

from __future__ import annotations

import builtins
import json
import logging
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

import main as main_entry
from pilotstd.core import _self_check
from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet


@pytest.fixture(autouse=True)
def _reset_startup_self_check_state():
    """每个用例重置后台单飞状态，避免线程状态跨用例污染。"""
    _self_check._reset_background_state()
    yield
    _self_check._reset_background_state()


def _write_library(tmp_path: Path) -> Path:
    """建一个可读可写的临时库根（测试不碰生产库/U 盘）。"""
    library = tmp_path / "library"
    library.mkdir()
    (library / "GB").mkdir()
    return library


# ── 报告格式与成功路径 ────────────────────────────────────────────────


def test_run_startup_self_check_writes_report_with_required_fields(tmp_path: Path) -> None:
    """成功路径：报告落盘，含 时间/库根/检查项/结果/跳过原因。"""
    library = _write_library(tmp_path)
    report_path = tmp_path / "logs" / _self_check.REPORT_FILENAME

    report = _self_check.run_startup_self_check(library_root=str(library), report_path=str(report_path))

    assert report_path.is_file()
    data = json.loads(report_path.read_text(encoding="utf-8"))
    # 时间（ISO 8601，可被 datetime 解析）
    datetime.fromisoformat(data["checked_at"])
    # 库根
    assert Path(data["library_root"]) == library
    # 检查项 / 结果 / 跳过原因
    assert isinstance(data["checks"], list) and data["checks"]
    for check in data["checks"]:
        assert set(check) >= {"name", "result", "skip_reason"}
        assert check["result"] in {"ok", "failed", "skipped"}
    results = {check["name"]: check["result"] for check in data["checks"]}
    assert results["library:readable"] == "ok"
    assert results["library:writable"] == "ok"
    assert data["skipped"] is False
    assert data["skip_reason"] == ""
    assert data["ok"] is True
    assert data["report_written"] is True
    assert report["schema"] == _self_check.REPORT_SCHEMA_VERSION


def test_default_report_path_is_under_resolved_data_dir(tmp_path: Path) -> None:
    """默认报告路径 = 宿主端口解析出的**数据目录**/logs 下，不写程序目录。"""
    library = _write_library(tmp_path)
    path_set = PathSet(
        config_dir=str(tmp_path / "config"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(tmp_path / "data" / "backups"),
        model_dir=str(tmp_path / "data" / "models"),
        source="portable",
    )
    host_paths.configure_static(path_set)
    try:
        target = _self_check.default_report_path()
        report = _self_check.run_startup_self_check(library_root=str(library))
        assert target == Path(path_set.data_dir) / "logs" / _self_check.REPORT_FILENAME
        assert target.is_file()
        assert report["report_path"] == str(target)
        # 报告不进 exe 同级（便携态程序目录），只在数据区 logs 下
        assert Path(path_set.log_dir) not in target.parents
    finally:
        host_paths.reset()


# ── 只读库 / U 盘跳过 ───────────────────────────────────────────────


def test_read_only_library_skips_with_reason(tmp_path: Path, monkeypatch) -> None:
    """只读库（U 盘写保护/只读共享）：整体 skip，写操作检查项 skip 且写明原因。"""
    library = _write_library(tmp_path)
    report_path = tmp_path / "logs" / _self_check.REPORT_FILENAME
    monkeypatch.setattr(_self_check, "is_library_read_only", lambda _path: True)

    report = _self_check.run_startup_self_check(library_root=str(library), report_path=str(report_path))

    assert report["skipped"] is True
    assert report["skip_reason"] == _self_check.SKIP_LIBRARY_READ_ONLY
    writable = next(c for c in report["checks"] if c["name"] == "library:writable")
    assert writable["result"] == "skipped"
    assert writable["skip_reason"] == _self_check.SKIP_LIBRARY_READ_ONLY
    assert report["ok"] is True
    assert report_path.is_file()


def test_is_library_read_only_without_write_access(tmp_path: Path, monkeypatch) -> None:
    """目录不可写 ⇒ 只读（os.access 回退路径，不创建任何探测文件）。"""
    library = _write_library(tmp_path)
    monkeypatch.setattr(_self_check, "_windows_volume_is_read_only", lambda _path: False)
    monkeypatch.setattr(_self_check.os, "access", lambda _path, _mode: False)
    assert _self_check.is_library_read_only(library) is True

    monkeypatch.setattr(_self_check.os, "access", lambda _path, _mode: True)
    assert _self_check.is_library_read_only(library) is False
    # 只读探测不得在库根留下文件
    assert list(library.iterdir()) == [library / "GB"]


def test_is_library_read_only_honours_read_only_volume(tmp_path: Path, monkeypatch) -> None:
    """卷级写保护（U 盘）⇒ 只读，即使 os.access 在 Windows 上不可靠。"""
    library = _write_library(tmp_path)
    monkeypatch.setattr(_self_check, "_windows_volume_is_read_only", lambda _path: True)
    monkeypatch.setattr(_self_check.os, "access", lambda _path, _mode: True)
    assert _self_check.is_library_read_only(library) is True


def test_missing_library_is_skipped_not_failed(tmp_path: Path) -> None:
    """库根不存在（首次运行/未配置）：skip 而不是失败，启动不因自检受阻。"""
    report_path = tmp_path / "logs" / _self_check.REPORT_FILENAME
    report = _self_check.run_startup_self_check(
        library_root=str(tmp_path / "not-configured"), report_path=str(report_path)
    )

    assert report["skipped"] is True
    assert report["skip_reason"] == _self_check.SKIP_LIBRARY_MISSING
    assert report["ok"] is True
    assert report_path.is_file()
    skipped = {c["name"] for c in report["checks"] if c["result"] == "skipped"}
    assert {"library:readable", "library:writable"} <= skipped


def test_unreadable_library_fails_but_never_raises(
    tmp_path: Path, monkeypatch, caplog: pytest.LogCaptureFixture
) -> None:
    """库根存在但不可读：检查项 failed + ERROR 日志，函数仍不抛（不阻断启动）。"""
    library = _write_library(tmp_path)
    monkeypatch.setattr(_self_check, "_probe_library_readable", lambda _path: (False, "permission denied"))
    with caplog.at_level(logging.ERROR, logger=_self_check.LOGGER_NAME):
        report = _self_check.run_startup_self_check(
            library_root=str(library),
            report_path=str(tmp_path / "logs" / _self_check.REPORT_FILENAME),
        )

    assert report["ok"] is False
    failed = {c["name"] for c in report["checks"] if c["result"] == "failed"}
    assert "library:readable" in failed
    assert any(record.levelno >= logging.ERROR for record in caplog.records)


def test_report_write_failure_logs_error_and_returns(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """报告目录不可写：只记 ERROR，不抛异常（启动继续）。"""
    library = _write_library(tmp_path)
    blocked = tmp_path / "blocked"
    blocked.write_text("not a directory", encoding="utf-8")

    with caplog.at_level(logging.ERROR, logger=_self_check.LOGGER_NAME):
        report = _self_check.run_startup_self_check(library_root=str(library), report_path=str(blocked / "report.json"))

    assert report["report_written"] is False
    assert any(record.levelno >= logging.ERROR for record in caplog.records)


# ── 后台入口：非阻塞 / daemon / 单飞 / 吞错 ──────────────────────────


def test_background_start_returns_before_work_finishes(tmp_path: Path, monkeypatch) -> None:
    """后台入口立即返回 daemon 线程：主窗口初始化不被自检阻塞。"""
    started = threading.Event()
    release = threading.Event()

    def _slow_run(**_kwargs: object) -> dict[str, object]:
        started.set()
        release.wait(timeout=10)
        return {}

    monkeypatch.setattr(_self_check, "run_startup_self_check", _slow_run)
    thread = _self_check.start_background_self_check(
        library_root=str(tmp_path / "library"),
        report_path=str(tmp_path / "logs" / "r.json"),
    )
    assert thread is not None
    try:
        assert thread.daemon is True
        assert started.wait(timeout=5)
        assert thread.is_alive()  # 工作未完成而 start 已返回 = 非阻塞
    finally:
        release.set()
        thread.join(timeout=10)
    assert not thread.is_alive()


def test_background_worker_swallows_errors_and_logs_error(caplog: pytest.LogCaptureFixture, monkeypatch) -> None:
    """后台异常只记 ERROR（不把异常抛进线程 excepthook / 不阻断启动）。"""

    def _boom(**_kwargs: object) -> dict[str, object]:
        raise RuntimeError("boom")

    monkeypatch.setattr(_self_check, "run_startup_self_check", _boom)
    with caplog.at_level(logging.ERROR, logger=_self_check.LOGGER_NAME):
        thread = _self_check.start_background_self_check()
        assert thread is not None
        thread.join(timeout=10)

    assert not thread.is_alive()
    assert any(record.levelno >= logging.ERROR for record in caplog.records)
    assert "boom" in caplog.text


def test_background_start_is_single_flight(tmp_path: Path, monkeypatch) -> None:
    """重复调用不并发起多个自检线程（第二次返回 None）。"""
    release = threading.Event()

    def _blocked_run(**_kwargs: object) -> dict[str, object]:
        release.wait(timeout=10)
        return {}

    monkeypatch.setattr(_self_check, "run_startup_self_check", _blocked_run)
    first = _self_check.start_background_self_check()
    second = _self_check.start_background_self_check()
    assert first is not None
    try:
        assert second is None
    finally:
        release.set()
        first.join(timeout=10)


# ── 不 import Qt / FastAPI ─────────────────────────────────────────


def test_run_does_not_import_qt_or_fastapi(tmp_path: Path, monkeypatch) -> None:
    """后台自检路径不得拉起 PyQt6 / FastAPI（Win 打包与后端 job 都无这些依赖）。"""
    library = _write_library(tmp_path)
    real_import = builtins.__import__

    def _guard(
        name: str,
        globals: Any = None,
        locals: Any = None,
        fromlist: Any = (),
        level: int = 0,
    ) -> Any:
        root = name.split(".")[0]
        if root in {"PyQt6", "PyQt5", "fastapi"}:
            raise AssertionError(f"启动自检不允许 import {name}")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", _guard)
    report = _self_check.run_startup_self_check(
        library_root=str(library),
        report_path=str(tmp_path / "logs" / _self_check.REPORT_FILENAME),
    )
    assert report["ok"] is True


# ── 库根解析 ────────────────────────────────────────────────────────


def test_resolve_library_root_prefers_standard_root_env(tmp_path: Path, monkeypatch) -> None:
    """STANDARD_ROOT 环境变量优先（与 get_library_root 同口径）。"""
    env_root = tmp_path / "env-library"
    monkeypatch.setenv("STANDARD_ROOT", str(env_root))
    assert _self_check.resolve_library_root() == str(env_root)


def test_resolve_library_root_falls_back_to_config(tmp_path: Path, monkeypatch) -> None:
    """无 STANDARD_ROOT 时读配置 storage.root_dir；缺失时退回默认库根。"""
    monkeypatch.delenv("STANDARD_ROOT", raising=False)
    cfg_root = tmp_path / "cfg-library"

    class _Config:
        def get(self, key: str, default: object = None) -> object:
            return str(cfg_root) if key == "storage.root_dir" else default

    assert _self_check.resolve_library_root(_Config()) == str(cfg_root)
    # 默认值路径不依赖仓库真实 config.json：指向不存在的临时配置文件
    from pilotstd.core.config import manager as config_manager

    monkeypatch.setattr(config_manager, "default_config_path", lambda: str(tmp_path / "missing.json"))
    assert _self_check.resolve_library_root()  # 默认值非空且绝对路径


def test_resolve_library_root_reads_config_file_read_only(tmp_path: Path, monkeypatch) -> None:
    """无 config 对象时只读 config.json 的 storage.root_dir：不创建/不改写配置文件。"""
    monkeypatch.delenv("STANDARD_ROOT", raising=False)
    cfg_path = tmp_path / "config.json"
    original = json.dumps({"storage": {"root_dir": str(tmp_path / "cfg-library")}})
    cfg_path.write_text(original, encoding="utf-8")
    from pilotstd.core.config import manager as config_manager

    monkeypatch.setattr(config_manager, "default_config_path", lambda: str(cfg_path))
    assert _self_check.resolve_library_root() == str(tmp_path / "cfg-library")
    # 只读：文件字节不变、未产生 .tmp/.bak 等写盘残留
    assert cfg_path.read_text(encoding="utf-8") == original
    assert sorted(p.name for p in tmp_path.glob("config.json*")) == ["config.json"]


# ── main.py 启动接线（可 mock）──────────────────────────────────────


def test_main_startup_helper_delegates_to_background_entry(monkeypatch) -> None:
    """`main._start_startup_self_check()` 走后台入口（不直接同步跑检查）。"""
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(_self_check, "start_background_self_check", lambda **kwargs: calls.append(kwargs))

    main_entry._start_startup_self_check(logging.getLogger("test-startup-self-check"))
    assert calls == [{}]


def test_main_startup_helper_swallows_assembly_errors(caplog: pytest.LogCaptureFixture, monkeypatch) -> None:
    """自检装配失败只记 ERROR：启动不得因自检本身失败而中断。"""

    def _boom(**_kwargs: object) -> None:
        raise RuntimeError("no thread")

    monkeypatch.setattr(_self_check, "start_background_self_check", _boom)
    with caplog.at_level(logging.ERROR):
        main_entry._start_startup_self_check(logging.getLogger("test-startup-self-check"))
    assert any(record.levelno >= logging.ERROR for record in caplog.records)


def test_main_gui_branch_starts_background_self_check(tmp_path: Path, monkeypatch) -> None:
    """桌面 GUI 启动分支实际调用 `_start_startup_self_check()`（其余依赖全 mock）。"""
    import types

    from pilotstd.core import logger as logger_module
    from pilotstd.platform import desktop_operator, portable_paths, single_instance

    path_set = PathSet(
        config_dir=str(tmp_path / "config"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        backup_dir=str(tmp_path / "data" / "backups"),
        model_dir=str(tmp_path / "data" / "models"),
        source="portable",
    )
    monkeypatch.setattr(portable_paths, "configure_portable_paths", lambda **_kw: path_set)
    monkeypatch.setattr(
        logger_module.LoggerManager,
        "get_logger",
        staticmethod(lambda name: logging.getLogger(name)),
    )
    monkeypatch.setattr(main_entry, "_bootstrap_capability_book", lambda _logger: True)
    monkeypatch.setattr(desktop_operator, "install_actor_provider", lambda: None)
    monkeypatch.setenv("SUPERUSER", "superadmin")

    released: list[bool] = []

    class _FakeGuard:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def acquire(self) -> bool:
            return True

        def release(self) -> None:
            released.append(True)

    monkeypatch.setattr(single_instance, "SingleInstanceGuard", _FakeGuard)
    started: list[bool] = []
    ran: list[bool] = []
    monkeypatch.setattr(main_entry, "_start_startup_self_check", lambda _logger: started.append(True))
    fake_ui = types.ModuleType("pilotstd.ui.main_window")
    fake_ui.run = lambda guard=None: ran.append(True)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "pilotstd.ui.main_window", fake_ui)
    monkeypatch.setattr(sys, "argv", ["main.py"])

    assert main_entry.main() == 0
    assert started == [True]
    assert ran == [True]
    assert released == [True]


def test_windows_acl_write_probe_reports_writable_temp_dir(tmp_path) -> None:
    """ACL 写探测本身只读：普通可写目录返回 True（拒写 ACL 场景由集成脚本验证）。"""
    from pilotstd.core._self_check import _windows_directory_acl_allows_write

    assert _windows_directory_acl_allows_write(tmp_path) is True
