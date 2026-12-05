"""G-062 门禁只读源码硬规则：自测（真实仓库 0 违规 + 判别力 + exit 2 + 不误报）。

门禁本体：`scripts/check_gate_ast_only.py`（纯标准库 AST，不 import 被测业务代码）。
测试可以通过 `--root` 指向临时受控仓库树，构造「违规/干净/语法错误/非门禁脚本」样本。
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import check_gate_ast_only as gate  # noqa: E402


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _run(root: Path) -> int:
    return gate.main(["--root", str(root)])


def test_real_repo_has_no_business_import_in_gate_scripts():
    """真实仓库：所有 scripts/check_*.py 均不运行期 import pilotstd/docker。"""
    violations, errors, file_count = gate.scan(ROOT)
    assert errors == []
    assert violations == [], "\n".join(violations)
    assert file_count >= 50  # 仓库现有门禁脚本数量；防止扫描集合被意外缩成空


def test_clean_ast_only_gate_passes(tmp_path):
    """干净的纯 AST 门禁（只读源码）→ exit 0。"""
    _write(
        tmp_path,
        "scripts/check_clean.py",
        "import ast\nimport json\nfrom pathlib import Path\n\n"
        "def main():\n    tree = ast.parse(Path('x.py').read_text())\n    return json.dumps({'ok': bool(tree)})\n",
    )
    assert _run(tmp_path) == 0


def test_direct_business_import_is_violation(tmp_path):
    """构造一个 import 业务模块的门禁 → 被判违规 exit 1。"""
    _write(tmp_path, "scripts/check_bad.py", "from pilotstd.core.db import Database\n")
    assert _run(tmp_path) == 1
    violations, _, _ = gate.scan(tmp_path)
    assert any("check_bad.py" in item and "pilotstd" in item for item in violations)


def test_function_level_and_docker_imports_are_violations(tmp_path):
    """函数级 import 与 docker.* 同样违规（不允许“藏进函数里”）。"""
    _write(
        tmp_path,
        "scripts/check_bad2.py",
        "def load():\n    import docker.api.routes\n    return docker.api.routes\n",
    )
    violations, errors, _ = gate.scan(tmp_path)
    assert errors == []
    assert len(violations) == 1
    assert "docker" in violations[0]


def test_importlib_dynamic_business_load_is_violation(tmp_path):
    """`importlib.import_module("pilotstd...")` 属间接加载 → 违规。"""
    _write(
        tmp_path,
        "scripts/check_dynamic.py",
        "import importlib\n\ndef load():\n    return importlib.import_module('pilotstd.core.status')\n",
    )
    assert _run(tmp_path) == 1
    violations, _, _ = gate.scan(tmp_path)
    assert any("间接加载" in item for item in violations)


def test_importlib_with_variable_argument_is_violation(tmp_path):
    """实参是变量（无法静态判定目标）→ 保守判违规。"""
    _write(
        tmp_path,
        "scripts/check_unknown.py",
        "import importlib\n\ndef load(module_name):\n    return importlib.import_module(module_name)\n",
    )
    assert _run(tmp_path) == 1


def test_exec_with_obvious_non_business_constant_is_allowed(tmp_path):
    """明显常量且非业务路径的 exec 放行（规则写明“除非参数是明显常量非业务路径”）。"""
    _write(tmp_path, "scripts/check_exec_ok.py", "exec('value = 1 + 1')\n")
    assert _run(tmp_path) == 0


def test_exec_with_business_path_is_violation(tmp_path):
    _write(tmp_path, "scripts/check_exec_bad.py", "exec('import pilotstd.core.status')\n")
    assert _run(tmp_path) == 1


def test_literal_eval_and_json_are_not_flagged(tmp_path):
    """`ast.literal_eval` / `json.loads` 不是 import 机制，不得误报。"""
    _write(
        tmp_path,
        "scripts/check_literal.py",
        "import ast\nimport json\n\n"
        "def parse(text):\n    return json.loads(json.dumps(ast.literal_eval(text)))\n",
    )
    assert _run(tmp_path) == 0


def test_syntax_error_returns_exit_2(tmp_path):
    """门禁脚本无法解析 → 无法判定 exit 2（不得静默放行）。"""
    _write(tmp_path, "scripts/check_broken.py", "def broken(:\n    pass\n")
    assert _run(tmp_path) == 2


def test_missing_scripts_root_returns_exit_2(tmp_path):
    """扫描根缺 scripts/ → exit 2。"""
    assert _run(tmp_path) == 2


def test_non_gate_generator_is_not_scanned(tmp_path):
    """判别力：普通 generator（非 check_*.py）不属门禁，不扫描也不误报。"""
    _write(tmp_path, "scripts/gen_something.py", "import pilotstd.core.db\n")
    _write(tmp_path, "scripts/check_clean.py", "import ast\n")
    violations, errors, file_count = gate.scan(tmp_path)
    assert file_count == 1
    assert violations == []
    assert errors == []
    assert _run(tmp_path) == 0


def test_ops_check_scripts_are_scanned(tmp_path):
    """`scripts/ops/check_*.py`（若存在）同属门禁扫描集合。"""
    _write(tmp_path, "scripts/check_clean.py", "import ast\n")
    _write(tmp_path, "scripts/ops/check_ops_bad.py", "from docker.auth import get_user\n")
    violations, errors, file_count = gate.scan(tmp_path)
    assert file_count == 2
    assert errors == []
    assert any("ops" in item and "check_ops_bad.py" in item for item in violations)


@pytest.mark.parametrize(
    "filename",
    [
        "check_docs_drift.py",
        "check_g_012_sql_schema.py",
        "check_schema_consistency.py",
        "check_g_025_adapters.py",
        "check_channel_schema_parity.py",
    ],
)
def test_refactored_gates_are_ast_only(filename):
    """5 个本批改造的门禁逐个复核：零业务 import / 零间接加载。"""
    path = ROOT / "scripts" / filename
    assert gate.scan_gate_file(path, ROOT) == []
