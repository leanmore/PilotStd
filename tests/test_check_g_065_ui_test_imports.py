"""G-065 反例与正例：tests/unit/ui 的 PyQt6 导入必须在导入前 pytest.importorskip。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "check_g_065_ui_test_imports.py"


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)], capture_output=True, text=True, encoding="utf-8"
    )


def test_unguarded_pyqt6_import_is_red(tmp_path: Path) -> None:
    """无 importorskip 的 from PyQt6 import QWidget 必须阻断（full 作业会收集失败）。"""
    p = tmp_path / "tests" / "unit" / "ui" / "test_bad.py"
    p.parent.mkdir(parents=True)
    p.write_text("from PyQt6.QtWidgets import QWidget\n", encoding="utf-8")
    result = _run(tmp_path)
    assert result.returncode == 1
    assert "test_bad.py:1" in result.stdout and "importorskip" in result.stdout


def test_guarded_pyqt6_import_passes(tmp_path: Path) -> None:
    """先 importorskip 再 from PyQt6 导入是合法惯例，通过并计数。"""
    p = tmp_path / "tests" / "unit" / "ui" / "test_ok.py"
    p.parent.mkdir(parents=True)
    p.write_text(
        'import pytest\npytest.importorskip("PyQt6", reason="后端无 GUI 依赖")\nfrom PyQt6.QtWidgets import QWidget\n',
        encoding="utf-8",
    )
    result = _run(tmp_path)
    assert result.returncode == 0 and "共 1 文件" in result.stdout


def test_guard_after_import_and_plain_helpers_are_distinguished(tmp_path: Path) -> None:
    """import 之后的守卫不算；纯逻辑无 PyQt6 的文件不误报。"""
    base = tmp_path / "tests" / "unit" / "ui"
    base.mkdir(parents=True)
    (base / "test_late.py").write_text(
        'import PyQt6.QtCore\npytest.importorskip("PyQt6")\n', encoding="utf-8"
    )
    (base / "test_logic.py").write_text('"""strings PyQt6 not import"""\nx = 1\n', encoding="utf-8")
    result = _run(tmp_path)
    assert result.returncode == 1 and "test_late.py:1" in result.stdout
    assert "test_logic.py" not in result.stdout and "共 2 文件" in result.stdout


def test_repository_has_no_unguarded_ui_unit_pyqt6_imports() -> None:
    """当前仓 tests/unit/ui 通过 G-065；PyQt 用例应放在 tests/gui 由 GUI 作业真执行。"""
    result = _run(Path(__file__).resolve().parent.parent)
    assert result.returncode == 0, result.stdout
