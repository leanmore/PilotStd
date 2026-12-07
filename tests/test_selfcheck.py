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
    """源码态：数据文件/14 构建器/关键 import/主题产物/DPI manifest 全部通过。"""
    report = selfcheck.collect_selfcheck_results()
    assert report["ok"] is True
    assert len(report["builder_modules"]) == 14
    assert report["missing_builder_refs"] == []
    names = {check["name"] for check in report["checks"]}
    assert "builders:refs" in names
    assert "import:pilotstd.manager.settings_manager" in names
    assert "import:ctypes.wintypes" in names


def test_selfcheck_covers_theme_artifacts_and_manifest() -> None:
    """v0.263.0 增补项：主题/QSS 生成产物 + Windows manifest DPI 必须被自检覆盖。"""
    report = selfcheck.collect_selfcheck_results()
    checks = {check["name"]: check for check in report["checks"]}
    for name in ("theme:qss-keys", "theme:qss-render", "theme:dark-names", "manifest:dpi"):
        assert name in checks, f"自检缺少 {name}"
        assert checks[name]["ok"], f"{name} 未通过: {checks[name]['detail']}"
    assert "PerMonitorV2" in checks["manifest:dpi"]["detail"]


def test_check_manifest_detects_per_monitor_v2(tmp_path: Path) -> None:
    """manifest 检查：有 PerMonitorV2 声明 → 通过；缺失/未声明 → 失败。"""
    (tmp_path / "PilotStd.manifest").write_text(
        '<assembly><application><windowsSettings>'
        '<dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>'
        '<dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>'
        "</windowsSettings></application></assembly>",
        encoding="utf-8",
    )
    [check] = selfcheck._check_manifest(tmp_path)
    assert check["ok"] is True, check["detail"]

    (tmp_path / "PilotStd.manifest").write_text("<assembly/>", encoding="utf-8")
    [check] = selfcheck._check_manifest(tmp_path)
    assert check["ok"] is False
    assert "PerMonitorV2" in check["detail"]


def test_check_manifest_missing_fails(tmp_path: Path) -> None:
    """包内没有 manifest → 自检失败（不允许产出无 DPI 声明的发布包）。"""
    [check] = selfcheck._check_manifest(tmp_path)
    assert check["ok"] is False
    assert "未找到 manifest" in check["detail"]


def test_check_theme_artifacts_consistent() -> None:
    """主题产物检查：4 主题 × 20 键、模板占位符全覆盖、四主题 QSS 可渲染。"""
    checks, _warnings = selfcheck._check_theme_artifacts()
    by_name = {check["name"]: check for check in checks}
    assert by_name["theme:qss-keys"]["ok"], by_name["theme:qss-keys"]["detail"]
    assert by_name["theme:qss-render"]["ok"], by_name["theme:qss-render"]["detail"]
    assert by_name["theme:dark-names"]["ok"], by_name["theme:dark-names"]["detail"]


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


# ── #7（2026-12-07）：能力书 book_version 自检（Win 启动比对的包内一侧） ──


def _write_book(root: Path, version: str | None) -> Path:
    path = root / "config" / "site_capabilities.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['schema_version: "3.0"']
    if version is not None:
        lines.append(f'book_version: "{version}"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_capability_book_version_check_passes(tmp_path: Path) -> None:
    """合法 book_version → 自检项通过且显示版本。"""
    _write_book(tmp_path, "20261207.1")
    checks = selfcheck._check_capability_book_version(tmp_path)
    assert checks[0]["name"] == "capability_book:version"
    assert checks[0]["ok"] is True
    assert "20261207.1" in checks[0]["detail"]


def test_capability_book_version_check_missing_file(tmp_path: Path) -> None:
    """包内能力书缺失 → 自检失败（打包产物损坏必须在发布前红）。"""
    checks = selfcheck._check_capability_book_version(tmp_path)
    assert checks[0]["ok"] is False


def test_capability_book_version_check_invalid_version(tmp_path: Path) -> None:
    """book_version 缺失/非法 → 自检失败。"""
    _write_book(tmp_path, None)
    assert selfcheck._check_capability_book_version(tmp_path)[0]["ok"] is False
    _write_book(tmp_path, "2026-12-07")
    assert selfcheck._check_capability_book_version(tmp_path)[0]["ok"] is False


def test_selfcheck_covers_capability_book_version() -> None:
    """源码态自检报告必须包含能力书版本项且通过（repo config 带合法 book_version）。"""
    report = selfcheck.collect_selfcheck_results()
    checks = {check["name"]: check for check in report["checks"]}
    assert "capability_book:version" in checks
    assert checks["capability_book:version"]["ok"], checks["capability_book:version"]["detail"]
