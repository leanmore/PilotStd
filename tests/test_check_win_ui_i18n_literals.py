"""G-061（Win UI i18n 文案门禁）的受控测试。

## 测试方式

把门禁模块的 `PROJECT_ROOT` / `UI_ROOT` / `DEFAULT_BASELINE` 指向临时沙箱，
调 `main([])` —— 与 CI 完全相同的默认代码路径（`collect_files` → AST 扫描 →
基线豁免 → 退出码）。仓库零改动（临时文件写入 pytest `tmp_path`）。

## 为什么必须有负向用例

正向只能证明"能报"；必须同时证明"不乱报"：中文注释/docstring 是 G-012 强制要求，
日志是既有边界（`docs/onboarding/08-known-boundaries.md`），`_()` 包裹是已翻译。
若门禁把它们判违规就是**自我否证**，会被 `# i18n-allow` 淹没。

## 判别力

`test_without_allow_marker_fails` / `test_docstring_next_code_still_reported` 锁定
"豁免是标记带来的，而非漏报"；`test_repository_is_clean` 钉住真实仓库 0 违规。
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
GATE_PATH = ROOT / "scripts" / "check_win_ui_i18n_literals.py"


def _load_gate():
    spec = importlib.util.spec_from_file_location("check_win_ui_i18n_literals", GATE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_win_ui_i18n_literals"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """把门禁扫描根/基线指向临时沙箱，返回 (gate, ui_dir, baseline_path)。"""
    gate = _load_gate()
    ui = tmp_path / "pilotstd" / "ui"
    ui.mkdir(parents=True)
    baseline = tmp_path / "win_ui_i18n_baseline.json"
    monkeypatch.setattr(gate, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(gate, "UI_ROOT", ui)
    monkeypatch.setattr(gate, "DEFAULT_BASELINE", baseline)
    return gate, ui, baseline


def _write_baseline(path: Path, exempt: dict[str, str] | None = None) -> None:
    path.write_text(
        json.dumps({"version": 1, "exempt_files": exempt or {}}, ensure_ascii=False),
        encoding="utf-8",
    )


def _no_baseline(path: Path) -> None:
    if path.exists():
        path.unlink()


def _run(gate, argv: list[str] | None = None) -> int:
    return gate.main(argv or [])


def test_new_ui_chinese_literal_fails(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text('MSG = "保存成功"\n', encoding="utf-8")
    assert _run(gate) == 1


def test_clean_file_passes(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text('MSG = "saved"\n', encoding="utf-8")
    assert _run(gate) == 0


def test_without_allow_marker_fails(sandbox) -> None:
    """判别力：同一字符串去掉 `# i18n-allow` 后必须转为 FAIL。"""
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text('X = "中文"  # i18n-allow: 业务数据\n', encoding="utf-8")
    assert _run(gate) == 0
    (ui / "a.py").write_text('X = "中文"\n', encoding="utf-8")
    assert _run(gate) == 1


def test_i18n_allow_previous_line(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text('# i18n-allow: 业务数据\nX = "中文"\n', encoding="utf-8")
    assert _run(gate) == 0


def test_logger_call_is_exempt(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        'import logging\nlogger = logging.getLogger(__name__)\nlogger.info("扫描失败: %s", 1)\n',
        encoding="utf-8",
    )
    assert _run(gate) == 0, "日志调用按既有边界保留中文"


def test_logger_alias_is_exempt(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        'import logging\nlogr = logging.getLogger(__name__)\nlogr.info("进度 %d", 1)\n',
        encoding="utf-8",
    )
    assert _run(gate) == 0, "logr 等日志别名同样豁免"


def test_docstring_is_exempt(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        '"""模块中文说明。"""\n\n\ndef f() -> int:\n    """函数中文说明。"""\n    return 1\n',
        encoding="utf-8",
    )
    assert _run(gate) == 0, "docstring 中文是 G-012 强制要求"


def test_attribute_docstring_is_exempt(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        'DEFAULT = 1\n"""属性说明（裸字符串表达式，非 UI 文案）。"""\n',
        encoding="utf-8",
    )
    assert _run(gate) == 0


def test_docstring_next_code_still_reported(sandbox) -> None:
    """判别力：docstring 排除不得顺带放过紧随其后的普通字符串。"""
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        'def f():\n    """中文说明。"""\n    return "中文值"\n', encoding="utf-8"
    )
    assert _run(gate) == 1


def test_translation_wrapped_is_exempt(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text(
        'from pilotstd.i18n import _\nfrom pilotstd.i18n import _ as tr\n'
        'A = _("btn_save")\nB = tr("toolbar_query")\nC = _("msg").format(count=1)\n',
        encoding="utf-8",
    )
    assert _run(gate) == 0


def test_exempt_file_baseline(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline, {"pilotstd/ui/_self_check.py": "仅开发自检打印"})
    (ui / "_self_check.py").write_text('print("[SELF_CHECK] 全部通过")\n', encoding="utf-8")
    (ui / "b.py").write_text('X = "未翻译"\n', encoding="utf-8")
    assert _run(gate) == 1, "豁免文件之外的违规仍必须报"
    (ui / "b.py").unlink()
    assert _run(gate) == 0


def test_report_mode_returns_zero(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "a.py").write_text('X = "未翻译"\n', encoding="utf-8")
    assert _run(gate, ["--report"]) == 0, "--report 只报告不判失败"


def test_missing_root_exits_2(sandbox) -> None:
    gate, ui, _baseline = sandbox
    ui.rmdir()
    assert _run(gate) == 2


def test_syntax_error_exits_2(sandbox) -> None:
    gate, ui, baseline = sandbox
    _write_baseline(baseline)
    (ui / "broken.py").write_text("def f(:\n", encoding="utf-8")
    assert _run(gate) == 2


def test_corrupt_baseline_exits_2(sandbox) -> None:
    gate, ui, baseline = sandbox
    baseline.write_text("{not json", encoding="utf-8")
    (ui / "a.py").write_text("X = 1\n", encoding="utf-8")
    assert _run(gate) == 2


def test_missing_baseline_still_blocks(sandbox) -> None:
    """基线文件缺失（未生成）不得让门禁静默放过违规。"""
    gate, ui, baseline = sandbox
    _no_baseline(baseline)
    (ui / "a.py").write_text('X = "中文"\n', encoding="utf-8")
    assert _run(gate) == 1


def test_repository_is_clean() -> None:
    """真实仓库判据：`pilotstd/ui/**` 0 违规（本 lane 的交付验收）。"""
    gate = _load_gate()
    assert gate.DEFAULT_BASELINE.is_file(), "基线文件必须入库"
    assert gate.main([]) == 0, "真实仓库必须 0 违规"


def test_repository_exempt_files_exist() -> None:
    """基线豁免文件必须真实存在，防止改名后豁免静默失效。"""
    gate = _load_gate()
    exempt = gate._load_baseline(gate.DEFAULT_BASELINE)
    missing = [rel for rel in exempt if not (gate.PROJECT_ROOT / rel).is_file()]
    assert not missing, f"基线豁免文件不存在：{missing}"


def test_repository_all_py_files_scanned() -> None:
    """扫描面覆盖 `pilotstd/ui/**` 全量 .py（防止 UI_ROOT 指错目录时静默 0 文件）。"""
    gate = _load_gate()
    files = gate.collect_files([])
    assert len(files) >= 100, f"仅收集到 {len(files)} 个 UI 文件，扫描面异常"
    assert all("pilotstd" in p.as_posix() and "ui" in p.as_posix() for p in files)
