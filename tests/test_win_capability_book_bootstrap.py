"""#7 Win 能力书启动比对：与 Docker **同规则** + 单测覆盖（不依赖 Docker 运行环境）。

覆盖三层：
1. Win 实现（`pilotstd/platform/capability_book_bootstrap.py`）的场景矩阵：
   播种 / 包内更新备份覆盖 / 包内旧保留 / 同版本同 hash / 同版本异 hash / 版本非法 /
   旧书无版本 / 用户书损坏 / 双缺失 fail-fast / IO 失败不 fail-fast；
2. **跨实现矩阵**：同一场景分别跑 Docker `docker/bootstrap_capabilities.py` 与 Win 实现，
   断言动作、最终用户文件内容、备份数量一致（Docker 禁 import pilotstd、Win 禁 import docker，
   两份实现必然存在；由本测试锁同规则，改一侧必须同步另一侧）；
3. 启动接线：冻结态路径解析（exe 同级 vs `_MEIPASS`）、路由读侧 override、`main` 集成。
"""

from __future__ import annotations

import importlib.util
import logging
import re
import sys
from pathlib import Path
from typing import Any

import pytest

from pilotstd.core.capability_book_version import format_book_version, parse_book_version
from pilotstd.platform import capability_book_bootstrap as win_bootstrap

ROOT = Path(__file__).resolve().parent.parent
DOCKER_BOOTSTRAP = ROOT / "docker" / "bootstrap_capabilities.py"
BACKUP_NAME_RE = re.compile(r"site_capabilities\.yaml\.bak\.\d{14}(?:-\d+)?")

#: 场景：名称 → (包内版本, 用户版本/None, 内容是否与包内相同, 用户文件是否存在)
SCENARIOS: dict[str, dict[str, Any]] = {
    "user_missing_image_valid": {"image": "20261207.1", "user": None, "same": False},
    "image_newer": {"image": "20261207.2", "user": "20261207.1", "same": False},
    "image_older": {"image": "20261206.1", "user": "20261207.1", "same": False},
    "same_version_same_hash": {"image": "20261207.1", "user": "20261207.1", "same": True},
    "same_version_diff_hash": {"image": "20261207.1", "user": "20261207.1", "same": False},
    "image_version_invalid": {"image": "not-a-version", "user": "20261207.1", "same": False},
    "user_version_invalid": {"image": "20261207.1", "user": "2026-12-07", "same": False},
    "user_no_version": {"image": "20261207.1", "user": "__NO_VERSION__", "same": False},
}


def _book_text(version: str, marker: str = "") -> str:
    """构造最小合法能力书 YAML（字段只用于比对，不需要完整站点集）。"""
    lines = ['schema_version: "3.0"']
    if version != "__NO_VERSION__":
        lines.append(f'book_version: "{version}"')
    if marker:
        lines.append(f"notes: {marker}")
    return "\n".join(lines) + "\n"


def _write_book(path: Path, version: str, marker: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_book_text(version, marker), encoding="utf-8")


def _make_case(base: Path, scenario: dict[str, Any]) -> tuple[Path, Path]:
    """按场景在 base 下生成 image/user 两份能力书，返回路径。"""
    image = base / "image" / "config" / "site_capabilities.yaml"
    user = base / "user" / "config" / "site_capabilities.yaml"
    _write_book(image, scenario["image"], marker="image")
    if scenario["user"] is not None:
        marker = "image" if scenario["same"] else "user"
        _write_book(user, scenario["user"], marker=marker)
    return image, user


def _backups(user: Path) -> list[Path]:
    return sorted(user.parent.glob(user.name + ".bak.*"))


def _load_docker_module() -> Any:
    """按文件路径加载 Docker 启动脚本（纯 stdlib+PyYAML，可独立 import）。"""
    spec = importlib.util.spec_from_file_location("_docker_bootstrap_capabilities", DOCKER_BOOTSTRAP)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ── 1. Win 实现场景矩阵 ────────────────────────────────────────────────


class TestWinReconcileMatrix:
    @pytest.mark.parametrize("name", list(SCENARIOS))
    def test_scenario(self, name: str, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        scenario = SCENARIOS[name]
        image, user = _make_case(tmp_path, scenario)
        original_user = user.read_bytes() if user.is_file() else b""

        with caplog.at_level(logging.INFO, logger="pilotstd.platform.capability_book_bootstrap"):
            report = win_bootstrap.reconcile_capability_book(image, user)

        if name == "user_missing_image_valid":
            assert report["action"] == "seeded"
            assert user.is_file() and user.read_bytes() == image.read_bytes()
        elif name == "image_newer":
            assert report["action"] == "updated"
            assert user.read_bytes() == image.read_bytes()
            assert len(_backups(user)) == 1, "覆盖前必须留备份"
            assert BACKUP_NAME_RE.match(_backups(user)[0].name) is not None
            assert report["backup"]
        elif name == "image_older":
            assert report["action"] == "kept"
            assert user.read_bytes() == original_user
        elif name == "same_version_same_hash":
            assert report["action"] == "kept"
            assert not _backups(user)
        elif name == "same_version_diff_hash":
            assert report["action"] == "kept", "同版本异 hash 不得覆盖用户文件"
            assert user.read_bytes() == original_user
            assert any(record.levelno >= logging.ERROR for record in caplog.records)
        elif name in {"image_version_invalid", "user_version_invalid"}:
            assert report["action"] == "kept"
            assert user.read_bytes() == original_user
            assert any(record.levelno >= logging.ERROR for record in caplog.records)
        elif name == "user_no_version":
            assert report["action"] == "updated", "旧书无版本按 0/旧处理（合法包内书备份+覆盖）"
            assert user.read_bytes() == image.read_bytes()
            assert len(_backups(user)) == 1

    def test_user_missing_and_image_invalid_is_only_fatal(self, tmp_path: Path) -> None:
        """唯一拒绝启动条件：用户缺失 + 包内非法。"""
        image = tmp_path / "image" / "config" / "site_capabilities.yaml"
        image.parent.mkdir(parents=True)
        image.write_text(": 不是映射\n- [", encoding="utf-8")
        user = tmp_path / "user" / "config" / "site_capabilities.yaml"

        with pytest.raises(win_bootstrap.CapabilityBookBootstrapFatalError):
            win_bootstrap.reconcile_capability_book(image, user)
        assert not user.exists()

    def test_broken_user_file_is_kept(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        """用户书损坏（YAML 不可解析）→ 保留原文件、ERROR，不覆盖。"""
        image = tmp_path / "image" / "config" / "site_capabilities.yaml"
        _write_book(image, "20261207.1")
        user = tmp_path / "user" / "config" / "site_capabilities.yaml"
        user.parent.mkdir(parents=True)
        user.write_bytes(b"\xff\xfe not utf8")

        with caplog.at_level(logging.ERROR):
            report = win_bootstrap.reconcile_capability_book(image, user)

        assert report["action"] == "kept"
        assert user.read_bytes() == b"\xff\xfe not utf8"
        assert any("无法解析" in record.message for record in caplog.records)

    def test_copy_atomic_cleans_tmp_on_failure(self, tmp_path: Path, monkeypatch) -> None:
        """原子覆盖失败：不留 `.tmp`（只读/磁盘满场景不污染用户目录）。"""
        user = tmp_path / "user.yaml"
        user.write_text("old", encoding="utf-8")
        image = tmp_path / "image.yaml"
        image.write_text("new", encoding="utf-8")
        monkeypatch.setattr(win_bootstrap.os, "replace", lambda *_a, **_k: (_ for _ in ()).throw(OSError("deny")))
        with pytest.raises(OSError):
            win_bootstrap._copy_atomic(image, user)
        assert not list(tmp_path.glob("*.tmp"))


# ── 2. 跨实现矩阵：Win 规则 == Docker 规则 ─────────────────────────────


class TestWinMatchesDocker:
    @pytest.mark.parametrize("name", list(SCENARIOS))
    def test_same_action_and_outcome(self, name: str, tmp_path: Path) -> None:
        scenario = SCENARIOS[name]
        docker = _load_docker_module()

        win_image, win_user = _make_case(tmp_path / "win", scenario)
        docker_image, docker_user = _make_case(tmp_path / "docker", scenario)

        win_report = win_bootstrap.reconcile_capability_book(win_image, win_user)
        docker_action = docker.bootstrap_capabilities(docker_image, docker_user)

        assert win_report["action"] == docker_action, f"{name}: Win={win_report['action']} Docker={docker_action}"
        # 最终用户文件内容逐字节一致（播种/覆盖/保留三种结果都不许有实现差异）
        assert win_user.read_bytes() == docker_user.read_bytes(), name
        # 备份数量一致（同秒冲突后缀不影响计数）
        assert len(_backups(win_user)) == len(_backups(docker_user)), name

    def test_fatal_condition_matches(self, tmp_path: Path) -> None:
        """双缺失 + 包内非法：两边都拒绝（各自异常类型）。"""
        docker = _load_docker_module()
        for impl in ("win", "docker"):
            base = tmp_path / impl
            image = base / "image" / "site_capabilities.yaml"
            image.parent.mkdir(parents=True)
            image.write_text("::bad", encoding="utf-8")
            user = base / "user" / "site_capabilities.yaml"
            if impl == "win":
                with pytest.raises(win_bootstrap.CapabilityBookBootstrapFatalError):
                    win_bootstrap.reconcile_capability_book(image, user)
            else:
                with pytest.raises(docker.BootstrapFatalError):
                    docker.bootstrap_capabilities(image, user)


# ── 3. 版本契约 / 冻结路径 / 读侧 override / main 集成 ─────────────────


class TestBookVersionContract:
    def test_parse_valid(self) -> None:
        assert parse_book_version("20261207.1") is not None
        assert format_book_version(parse_book_version("20261207.1")) == "20261207.1"  # type: ignore[arg-type]

    @pytest.mark.parametrize("bad", ["", "20261207", "20261207.0", "20261332.1", "2026-12-07.1", None, 20261207])
    def test_parse_invalid(self, bad: object) -> None:
        assert parse_book_version(bad) is None

    def test_win_and_docker_parse_agree(self) -> None:
        docker = _load_docker_module()
        for value in ("20261207.1", "20261207.0", "20261332.1", "2026-12-07.1", "20261207.2", None):
            assert parse_book_version(value) == docker.parse_book_version(value), value


class TestFrozenPathBootstrap:
    def test_dev_mode_is_noop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(win_bootstrap, "is_frozen", lambda: False)
        report = win_bootstrap.bootstrap_win_capability_book()
        assert report["action"] == "skipped"
        assert report["user_valid"] is False

    def test_frozen_seeds_user_book_from_meipass(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """冻结态：包内 `_MEIPASS/config/` 书 → exe 同级 config/ 用户书（首次运行播种）。"""
        exe_dir = tmp_path / "usb"
        exe_dir.mkdir()
        meipass = tmp_path / "_MEI123"
        _write_book(meipass / "config" / "site_capabilities.yaml", "20261207.1")
        monkeypatch.setattr(win_bootstrap, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)

        report = win_bootstrap.bootstrap_win_capability_book()

        user = exe_dir / "config" / "site_capabilities.yaml"
        assert report["action"] == "seeded"
        assert user.is_file()
        assert report["user_path"] == str(user)
        assert report["user_valid"] is True

    def test_frozen_readonly_dir_degrades_without_fatal(self, tmp_path: Path, monkeypatch) -> None:
        """只读 U 盘：播种 IO 失败只返回 action=error（不 fail-fast）。"""
        exe_dir = tmp_path / "usb"
        exe_dir.mkdir()
        meipass = tmp_path / "_MEI456"
        _write_book(meipass / "config" / "site_capabilities.yaml", "20261207.1")
        monkeypatch.setattr(win_bootstrap, "is_frozen", lambda: True)
        monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))
        monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
        monkeypatch.setattr(
            win_bootstrap, "_copy_atomic", lambda *_a, **_k: (_ for _ in ()).throw(OSError("read-only"))
        )

        report = win_bootstrap.bootstrap_win_capability_book()

        assert report["action"] == "error"
        assert report["user_valid"] is False


class TestRoutingPathOverride:
    def test_override_takes_effect_and_is_resettable(self, tmp_path: Path) -> None:
        from pilotstd.query.routing import service_cache

        service_cache.reset_capabilities_path_override()
        try:
            user = tmp_path / "config" / "site_capabilities.yaml"
            _write_book(user, "20261207.1")
            service_cache.set_capabilities_path_override(str(user))
            assert service_cache.capabilities_path_override() == str(user)
            assert service_cache._resolve_path(None) == str(user)
            # 显式入参优先级高于注入
            assert service_cache._resolve_path("/explicit.yaml") == "/explicit.yaml"
        finally:
            service_cache.reset_capabilities_path_override()
        assert service_cache.capabilities_path_override() is None


class TestMainIntegration:
    def test_main_bootstrap_sets_override(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """main 启动接线：报告 user_valid → 注入路由读侧用户书。"""
        import main as entry
        from pilotstd.query.routing import service_cache

        user = tmp_path / "config" / "site_capabilities.yaml"
        _write_book(user, "20261207.1")
        monkeypatch.setattr(
            win_bootstrap,
            "bootstrap_win_capability_book",
            lambda: {"action": "seeded", "user_path": str(user), "user_valid": True},
        )
        service_cache.reset_capabilities_path_override()
        try:
            ok = entry._bootstrap_capability_book(logging.getLogger("test"))
            assert ok is True
            assert service_cache.capabilities_path_override() == str(user)
        finally:
            service_cache.reset_capabilities_path_override()

    def test_main_bootstrap_fatal_returns_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """唯一 fail-fast：返回 False（调用方退出码 1）+ 弹窗（替身）。"""
        import main as entry

        def _raise() -> dict[str, Any]:
            raise win_bootstrap.CapabilityBookBootstrapFatalError("both unavailable")

        dialogs: list[str] = []
        monkeypatch.setattr(win_bootstrap, "bootstrap_win_capability_book", _raise)
        monkeypatch.setattr(entry, "_show_capability_book_fatal_dialog", lambda detail: dialogs.append(detail))

        assert entry._bootstrap_capability_book(logging.getLogger("test")) is False
        assert dialogs and "both unavailable" in dialogs[0]
