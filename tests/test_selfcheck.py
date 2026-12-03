"""`--selfcheck` 打包产物自检测试（v0.260.0）。

契约：
1. 不启动 GUI / **不 import 构造 QApplication**（在 Qt 初始化之前返回）；
2. 关键数据文件 + 14 构建器注册表 + 关键 import 全部通过 → exit 0，写 JSON 报告；
3. 失败 exit 2（打包 windowed exe 的 stdout 不可靠，以退出码 + 报告文件为判据）；
4. 不写业务数据（报告写到指定路径）。
"""

from __future__ import annotations

import builtins
import json
from pathlib import Path

from pilotstd.core import selfcheck


def test_collect_selfcheck_results_passes_in_repo() -> None:
    """源码态：数据文件/14 构建器/关键 import 全部通过。"""
    report = selfcheck.collect_selfcheck_results()
    assert report["ok"] is True
    assert len(report["builder_modules"]) == 14
    assert report["missing_builder_refs"] == []
    names = {check["name"] for check in report["checks"]}
    assert "builders:refs" in names
    assert "import:pilotstd.manager.settings_manager" in names
    assert "import:ctypes.wintypes" in names


def test_run_selfcheck_writes_json_report(tmp_path: Path) -> None:
    """成功路径：exit 0，报告 JSON 落盘且内容自洽。"""
    report_path = tmp_path / "selfcheck.json"
    assert selfcheck.run_selfcheck(str(report_path)) == 0
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert data["schema"] == selfcheck.SELFCHECK_SCHEMA_VERSION
    assert len(data["builder_modules"]) == 14


def test_run_selfcheck_returns_2_on_missing_data(monkeypatch, tmp_path: Path) -> None:
    """失败路径：关键数据缺失 → exit 2，但仍写报告（ok=false）供 CI 判据。"""
    monkeypatch.setattr(selfcheck, "bundle_root", lambda: tmp_path)  # 空目录 → 数据文件全缺
    report_path = tmp_path / "selfcheck.json"
    assert selfcheck.run_selfcheck(str(report_path)) == 2
    data = json.loads(report_path.read_text(encoding="utf-8"))
    assert data["ok"] is False
    assert any(not check["ok"] for check in data["checks"])


def test_selfcheck_does_not_import_qt(monkeypatch) -> None:
    """硬约束：自检路径不得 import PyQt6（必须早于 Qt 初始化返回）。"""
    real_import = builtins.__import__

    def _guard(name: str, *args: object, **kwargs: object) -> object:
        if name == "PyQt6" or name.startswith("PyQt6."):
            raise AssertionError(f"selfcheck 不允许 import Qt: {name}")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _guard)
    assert selfcheck.collect_selfcheck_results()["ok"] is True


def test_main_entry_selfcheck_returns_zero(monkeypatch, tmp_path: Path) -> None:
    """`python main.py --selfcheck --report ...` 入口 plumbing：exit 0 且报告落盘。"""
    import main as entry

    report_path = tmp_path / "entry_selfcheck.json"
    monkeypatch.setattr("sys.argv", ["main.py", "--selfcheck", "--report", str(report_path)])
    assert entry.main() == 0
    assert report_path.is_file()


def test_main_entry_selfcheck_returns_2_on_failure(monkeypatch, tmp_path: Path) -> None:
    """入口失败路径：自检失败必须返回非 0（2），不得吞掉。"""
    import main as entry

    monkeypatch.setattr("sys.argv", ["main.py", "--selfcheck", "--report", str(tmp_path / "r.json")])
    monkeypatch.setattr(selfcheck, "run_selfcheck", lambda report_path: 2)
    assert entry.main() == 2
