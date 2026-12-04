"""G-058 Win 视觉字面量门禁的受控测试（真实仓库 + 临时树判别力）。

背景：`pilotstd/ui/themes.py` 曾手写 76 hex / 4 rgba 的 QSS 配色，另有约 22 处控件内联
色值。v0.263.0 收敛到生成令牌后，本门禁防止回潮：`pilotstd/ui/**` 与 `main.py` 的
**字符串常量**不得出现 hex/rgba/rgb/hsl。

测试点：
1. 真实仓库 A=0（防止门禁本身写错导致假绿/假红）；
2. 字符串里的 hex / rgb / f-string 片段 → 命中；
3. 注释、docstring 里的 `#17a` 类文字 → 不误报；
4. 允许清单（生成产物 tokens_generated.py）跳过；
5. 语法错误文件 → 不可验证即失败（不静默跳过）；扫描根缺失 → exit 2。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_win_visual_literals.py"


def _load_gate():
    """按文件路径加载门禁脚本（scripts/ 不是包）。"""
    spec = importlib.util.spec_from_file_location("_chk_win_visual_literals", SCRIPT)
    assert spec and spec.loader, f"无法加载 {SCRIPT}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclass 定义需要模块已注册（否则 __dict__ 为 None）
    spec.loader.exec_module(module)
    return module


GATE = _load_gate()


@pytest.fixture(autouse=True)
def _seed_scan_targets(tmp_path: Path) -> None:
    """门禁要求扫描目标存在；临时树先建出 `pilotstd/ui/` 与 `main.py` 再按用例覆盖。"""
    (tmp_path / "pilotstd" / "ui").mkdir(parents=True, exist_ok=True)
    (tmp_path / "main.py").write_text("X = 1\n", encoding="utf-8")


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


class TestRealRepo:
    def test_repo_has_zero_visual_literals(self) -> None:
        findings, unparsable = GATE.collect(ROOT)
        assert not unparsable, f"有文件无法解析：{unparsable}"
        assert findings == [], f"pilotstd/ui 仍有硬编码颜色：{findings[:5]}"


class TestDetection:
    def test_hex_in_string_is_reported(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", 'COLOR = "#ff0000"\n')
        findings, unparsable = GATE.collect(tmp_path)
        assert not unparsable
        assert [(f.file, f.literal) for f in findings] == [("main.py", "#ff0000")]

    def test_rgb_and_hsl_are_reported(self, tmp_path: Path) -> None:
        _write(tmp_path, "pilotstd/ui/x.py", 'A = "rgba(0, 0, 0, 0.5)"\nB = "hsl(0, 0%, 0%)"\n')
        findings, _ = GATE.collect(tmp_path)
        literals = {f.literal for f in findings}
        assert literals == {"rgba(", "hsl("}

    def test_fstring_fragment_is_reported(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", 'def f(c):\n    return f"color: {c} #fff;"\n')
        findings, _ = GATE.collect(tmp_path)
        assert any(f.literal == "#fff" for f in findings)

    def test_short_hex_reported(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", 'X = "#abc"\n')
        findings, _ = GATE.collect(tmp_path)
        assert [f.literal for f in findings] == ["#abc"]


class TestExemptions:
    def test_comment_literal_not_reported(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", "# 旧债 #17a / #ff0000 只是注释\nX = 1\n")
        findings, _ = GATE.collect(tmp_path)
        assert findings == []

    def test_docstring_literal_not_reported(self, tmp_path: Path) -> None:
        _write(
            tmp_path,
            "pilotstd/ui/x.py",
            '"""技术债 #17a，历史色 #ff0000 仅说明。"""\n\n\ndef g():\n    """函数文档 #abc。"""\n    return 1\n',
        )
        findings, _ = GATE.collect(tmp_path)
        assert findings == []

    def test_generated_module_is_allowlisted(self, tmp_path: Path) -> None:
        _write(tmp_path, "pilotstd/ui/tokens_generated.py", 'A = "#001122"\nB = "rgba(1, 2, 3, 0.4)"\n')
        findings, _ = GATE.collect(tmp_path)
        assert findings == []


class TestFailureModes:
    def test_syntax_error_is_not_silently_skipped(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", "def broken(:\n")
        _, unparsable = GATE.collect(tmp_path)
        assert unparsable, "语法错误必须报告中止，不得跳过"

    def test_missing_scan_root_returns_2(self, tmp_path: Path) -> None:
        assert GATE.main(["--root", str(tmp_path / "nope")]) == 2

    def test_clean_tree_passes(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", "X = 1\n")
        _write(tmp_path, "pilotstd/ui/x.py", 'X = "ok"\n')
        assert GATE.main(["--root", str(tmp_path)]) == 0

    def test_dirty_tree_fails(self, tmp_path: Path) -> None:
        _write(tmp_path, "main.py", 'X = "#ff0000"\n')
        _write(tmp_path, "pilotstd/ui/x.py", "Y = 2\n")
        assert GATE.main(["--root", str(tmp_path)]) == 1


def test_gate_script_exit_code_on_repo() -> None:
    """入口级：真实仓库执行 exit 0。"""
    assert GATE.main(["--root", str(ROOT)]) == 0


if __name__ == "__main__":  # pragma: no cover - 手动运行便利
    sys.exit(pytest.main([__file__, "-q"]))
