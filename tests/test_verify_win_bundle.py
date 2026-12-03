"""`scripts/verify_win_bundle.py` 产物 PYZ 校验工具单测（v0.260.0）。

工具本体在 CI/本地对**真实 exe** 跑（onefile 内嵌 PYZ），这里用替身模块名集合覆盖
判定逻辑：14/14 构建器、关键模块清单缺失必须非零退出。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "verify_win_bundle.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("verify_win_bundle", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["verify_win_bundle"] = module
    spec.loader.exec_module(module)
    return module


def test_required_modules_source_is_python_module() -> None:
    """清单唯一真相在 `pilotstd/platform/win_required_modules.py`。

    为什么不是 `desktop/*.txt`：repo-compliance 的 `FILENAME_BLACKLIST` 含 `*.txt` 且
    `desktop/` 不在 `WHITELIST_PREFIXES`（PR #148 实测被拦）。Python 模块在 `pilotstd/`
    白名单内，且可被 spec/校验脚本/测试直接 import。
    """
    from pilotstd.platform.win_required_modules import REQUIRED_MODULES

    assert len(REQUIRED_MODULES) >= 33
    assert all("." in module for module in REQUIRED_MODULES)
    assert len([m for m in REQUIRED_MODULES if m.startswith("pilotstd.core.notification._builders_")]) == 14
    # 旧 txt 清单必须删除（避免两份清单漂移 + repo-compliance 拦截）
    assert not (ROOT / "desktop" / "win_required_modules.txt").exists()
    # 校验工具默认读取同一份模块清单
    module = _load_script()
    assert module.load_required_modules() == list(REQUIRED_MODULES)


def test_check_bundle_all_present_passes(monkeypatch) -> None:
    module = _load_script()
    required = module.load_required_modules()
    monkeypatch.setattr(module, "read_pyz_module_names", lambda artifact: set(required) | {"pilotstd"})
    missing, found, total = module.check_bundle(Path("dist/PilotStd.exe"), required, 14)
    assert missing == []
    assert len(found) == 14
    assert total == len(required) + 1


def test_check_bundle_missing_builder_fails(monkeypatch) -> None:
    module = _load_script()
    required = module.load_required_modules()
    broken = set(required) - {"pilotstd.core.notification._builders_monitor"}
    monkeypatch.setattr(module, "read_pyz_module_names", lambda artifact: broken)
    missing, found, _total = module.check_bundle(Path("dist/PilotStd.exe"), required, 14)
    assert "pilotstd.core.notification._builders_monitor" in missing
    assert len(found) == 13
    assert module.main(["dist/PilotStd.exe"]) == 1


def test_find_builder_modules_excludes_registry() -> None:
    module = _load_script()
    names = {
        "pilotstd.core.notification._builders_monitor",
        "pilotstd.core.notification._builders_system",
        "pilotstd.core.notification._builders_registry",
        "pilotstd.manager.settings_manager",
    }
    assert module.find_builder_modules(names) == [
        "pilotstd.core.notification._builders_monitor",
        "pilotstd.core.notification._builders_system",
    ]


def test_main_returns_two_when_artifact_unreadable(monkeypatch) -> None:
    module = _load_script()

    def _raise(artifact: Path) -> set[str]:
        raise RuntimeError("not a PyInstaller archive")

    monkeypatch.setattr(module, "read_pyz_module_names", _raise)
    assert module.main(["dist/PilotStd.exe"]) == 2


def test_force_utf8_stdio_handles_cp1252_console(monkeypatch):
    """Windows 控制台默认 cp1252 时，打印中文不得 UnicodeEncodeError（v0.260.1 CI 红回归）。"""
    import io
    import sys

    from scripts.verify_win_bundle import _force_utf8_stdio

    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", errors="strict")
    monkeypatch.setattr(sys, "stdout", stream)
    _force_utf8_stdio()
    print("[VERIFY][PASS] 关键模块存在")
    stream.flush()
    assert stream.encoding.lower() == "utf-8"
