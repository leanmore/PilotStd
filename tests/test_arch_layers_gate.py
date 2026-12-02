# tests/test_arch_layers_gate.py
"""`scripts/check_arch_layers.py`（架构层边界门禁，B0.5 V6）的受控测试。

覆盖：
1. **正例**：真实仓库扫描通过（仅剩已登记的 V2 基线豁免），且仓库本身无未豁免越界；
2. **判别力**：Core/UI/platform 各自的禁止项都能被识别，`docker → pilotstd` 允许；
3. **相对导入**：Core 内 `from ...platform import` 也能被识别（不能靠绝对导入绕过）；
4. **基线**：已登记豁免不再出现时判 FAIL（修复后必须清空基线），未登记违规直接 FAIL。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE_PATH = ROOT / "scripts" / "check_arch_layers.py"


def _load_gate():
    """按文件路径加载门禁模块（scripts/ 不是包，不能用常规 import）。"""
    spec = importlib.util.spec_from_file_location("check_arch_layers", GATE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(root: Path, rel: str, text: str) -> Path:
    """在沙箱根下写入 Python 文件并返回路径。"""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class TestRepoPasses:
    """真实仓库：B0.5 修复后只允许 V2 单条基线，禁止出现未豁免越界。"""

    def test_repo_scan_has_no_unexempted_violation(self):
        gate = _load_gate()
        violations = gate.scan(ROOT)
        active, exempted, stale = gate._split_baseline(violations)
        assert active == [], [v.render() for v in active]
        # V2（query → docker.manager）由 B0.6 修复；当前应恰好命中一条基线
        assert len(exempted) == 1
        assert "defense_probe_report.py" in exempted[0].path
        assert stale == []

    def test_main_exit_code_zero(self):
        gate = _load_gate()
        assert gate.main([]) == 0


class TestDetection:
    """沙箱判别力：各层禁止项与允许项。"""

    def test_core_forbids_qt_fastapi_docker_ui_platform(self, tmp_path):
        gate = _load_gate()
        _write(tmp_path, "pilotstd/core/bad_qt.py", "import PyQt6.QtCore\n")
        _write(tmp_path, "pilotstd/core/bad_fastapi.py", "from fastapi import FastAPI\n")
        _write(tmp_path, "pilotstd/core/bad_docker.py", "import docker.manager\n")
        _write(tmp_path, "pilotstd/core/bad_ui.py", "from pilotstd.ui.main_window import MainWindow\n")
        _write(tmp_path, "pilotstd/core/bad_platform.py", "from pilotstd.platform.notify import NotifyService\n")
        modules = {v.module for v in gate.scan(tmp_path)}
        assert "PyQt6.QtCore" in modules
        assert "fastapi" in modules
        assert "docker.manager" in modules
        assert "pilotstd.ui.main_window" in modules
        assert "pilotstd.platform.notify" in modules

    def test_core_allows_pure_stdlib_and_own_submodules(self, tmp_path):
        gate = _load_gate()
        _write(
            tmp_path,
            "pilotstd/core/ok.py",
            "import os\nfrom pilotstd.core.db import Database\nfrom .logger import LoggerManager\n",
        )
        assert gate.scan(tmp_path) == []

    def test_ui_forbids_docker_and_fastapi(self, tmp_path):
        gate = _load_gate()
        _write(tmp_path, "pilotstd/ui/bad.py", "import docker\nimport fastapi\n")
        modules = {v.module for v in gate.scan(tmp_path)}
        assert {"docker", "fastapi"} <= modules

    def test_platform_allows_qt_but_forbids_docker(self, tmp_path):
        gate = _load_gate()
        _write(
            tmp_path,
            "pilotstd/platform/bad.py",
            "from PyQt6.QtCore import QTimer\nfrom docker.manager import get_manager\n",
        )
        modules = {v.module for v in gate.scan(tmp_path)}
        assert "docker.manager" in modules
        assert "PyQt6.QtCore" not in modules

    def test_docker_may_import_pilotstd(self, tmp_path):
        gate = _load_gate()
        _write(tmp_path, "docker/api/ok.py", "from pilotstd.core.config import get_db_path\n")
        assert gate.scan(tmp_path) == []

    def test_relative_import_resolved_to_platform(self, tmp_path):
        gate = _load_gate()
        _write(tmp_path, "pilotstd/core/config/bad_rel.py", "from ...platform import notify\n")
        modules = {v.module for v in gate.scan(tmp_path)}
        # 相对导入被还原为绝对模块名；命中 pilotstd.platform 前缀即违规
        assert "pilotstd.platform" in modules


class TestBaselineSemantics:
    """基线棘轮：未登记即阻断、失效即提示清空。"""

    def test_unregistered_violation_is_active(self, tmp_path, monkeypatch):
        gate = _load_gate()
        monkeypatch.setattr(gate, "BASELINE_EXEMPTIONS", {})
        _write(tmp_path, "pilotstd/core/x.py", "import PyQt6\n")
        active, exempted, stale = gate._split_baseline(gate.scan(tmp_path))
        assert len(active) == 1 and exempted == [] and stale == []

    def test_registered_violation_is_exempted(self, tmp_path, monkeypatch):
        gate = _load_gate()
        rel = "pilotstd/core/x.py"
        _write(tmp_path, rel, "import PyQt6\n")
        monkeypatch.setattr(gate, "BASELINE_EXEMPTIONS", {(rel, "PyQt6"): "测试豁免"})
        active, exempted, stale = gate._split_baseline(gate.scan(tmp_path))
        assert active == [] and len(exempted) == 1 and stale == []

    def test_stale_baseline_fails(self, tmp_path, monkeypatch):
        gate = _load_gate()
        monkeypatch.setattr(gate, "BASELINE_EXEMPTIONS", {("pilotstd/core/gone.py", "PyQt6"): "已修复"})
        _write(tmp_path, "pilotstd/core/ok.py", "import os\n")
        active, _exempted, stale = gate._split_baseline(gate.scan(tmp_path))
        assert active == []
        assert stale == [("pilotstd/core/gone.py", "PyQt6")]
