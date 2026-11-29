"""NEW-47 回归：`junit` 报告 → `pytest` nodeid 的还原规则。

背景：后端 CI 首跑失败后只重跑失败用例一次；旧实现用 shell `cat` 展开 nodeid 文件，
本仓约 250 个参数化用例的 nodeid 含空格（`test_x[API 610-2004]`）会被词分割 →
重跑命令报错、真 flake 仍判红。本测试锁定 `scripts/ci_failed_nodes.py` 的三类还原规则：

1. 模块级函数（`classname` 无大写片段）；
2. 测试类（`classname` 末尾片段首字母大写）；
3. 参数化用例（`name` 含 `[...]` 与空格，必须原样保留）。

另锁定退出码契约：报告缺失 → 1（真失败不掩盖）；参数错误 → 2；正常 → 0。
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "ci_failed_nodes.py"


def _load():
    """按路径加载被测脚本（`scripts/` 不是包）。"""
    spec = importlib.util.spec_from_file_location("ci_failed_nodes", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mod = _load()


def _write_report(path: Path, cases: list[tuple[str, str, str]]) -> Path:
    """写一份最小 `junit` 报告；`cases` 元素为 (classname, name, status)。"""
    body = []
    for classname, name, status in cases:
        inner = ""
        if status == "failure":
            inner = "<failure message='boom'/>"
        elif status == "error":
            inner = "<error message='boom'/>"
        elif status == "skipped":
            inner = "<skipped/>"
        body.append(
            f'<testcase classname="{classname}" name="{name}">{inner}</testcase>'
        )
    path.write_text(
        "<?xml version='1.0' encoding='utf-8'?><testsuites><testsuite>"
        + "".join(body)
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return path


# ── nodeid 还原规则 ────────────────────────────────────────────────


def test_module_level_function() -> None:
    """模块级函数：`classname` 即模块路径。"""
    got = mod.node_id("tests.test_cli", "test_cmd_move")
    assert got == "tests/test_cli.py::test_cmd_move"


def test_class_based_test() -> None:
    """测试类：末尾首字母大写片段还原为 `::TestClass`。"""
    got = mod.node_id("tests.test_core.TestFileUtils", "test_sanitize")
    assert got == "tests/test_core.py::TestFileUtils::test_sanitize"


def test_nested_package_path() -> None:
    """多级包路径：只把末尾类片段切开，其余按目录拼接。"""
    got = mod.node_id("tests.unit.manager.organize.test_mirror.TestMirror", "test_copy")
    assert got == "tests/unit/manager/organize/test_mirror.py::TestMirror::test_copy"


def test_parametrized_name_keeps_spaces() -> None:
    """参数化 nodeid 的空格是 nodeid 的一部分，必须原样保留。"""
    got = mod.node_id(
        "tests.test_adapter_site_conformance.TestRouteChainConformance",
        "test_api_numbers_route_to_api_webstore[API 610-2004]",
    )
    assert got == (
        "tests/test_adapter_site_conformance.py::TestRouteChainConformance::"
        "test_api_numbers_route_to_api_webstore[API 610-2004]"
    )
    assert " " in got


def test_empty_classname_falls_back_to_name() -> None:
    """`classname` 缺失时兜底返回 `name`，不生成畸形路径。"""
    assert mod.node_id("", "test_x") == "test_x"


# ── 报告解析 ──────────────────────────────────────────────────────


def test_only_failure_and_error_are_collected(tmp_path: Path) -> None:
    """通过/跳过不重跑；`failure` 与 `error` 都要收集。"""
    report = _write_report(
        tmp_path / "report.xml",
        [
            ("tests.test_a", "test_ok", "passed"),
            ("tests.test_a", "test_fail", "failure"),
            ("tests.test_a", "test_err", "error"),
            ("tests.test_a", "test_skip", "skipped"),
        ],
    )
    assert mod.failed_node_ids(report) == [
        "tests/test_a.py::test_fail",
        "tests/test_a.py::test_err",
    ]


def test_duplicate_failures_are_deduped(tmp_path: Path) -> None:
    """同一 nodeid 出现多次（如重试记录）只保留一条。"""
    report = _write_report(
        tmp_path / "report.xml",
        [
            ("tests.test_a", "test_fail", "failure"),
            ("tests.test_a", "test_fail", "failure"),
        ],
    )
    assert mod.failed_node_ids(report) == ["tests/test_a.py::test_fail"]


def test_empty_report_has_no_nodeids(tmp_path: Path) -> None:
    """全部通过时返回空列表（调用方据此判定「重试不适用」）。"""
    report = _write_report(tmp_path / "report.xml", [("tests.test_a", "test_ok", "passed")])
    assert mod.failed_node_ids(report) == []


# ── 入口与退出码契约 ──────────────────────────────────────────────


def test_main_prints_nodeids(tmp_path: Path, capsys) -> None:
    """正常路径：逐行打印 nodeid，退出码 0。"""
    report = _write_report(tmp_path / "report.xml", [("tests.test_a", "test_fail", "failure")])
    assert mod.main(["ci_failed_nodes.py", str(report)]) == 0
    assert capsys.readouterr().out == "tests/test_a.py::test_fail\n"


def test_main_missing_report_exits_1(tmp_path: Path, capsys) -> None:
    """报告缺失必须显式失败并打注解，不得静默放过（不掩盖真失败）。"""
    assert mod.main(["ci_failed_nodes.py", str(tmp_path / "missing.xml")]) == 1
    assert "::error" in capsys.readouterr().err


def test_main_wrong_argv_exits_2() -> None:
    """参数个数不对 → 2（与脚本约定一致）。"""
    assert mod.main(["ci_failed_nodes.py"]) == 2


def test_end_to_end_with_real_pytest_junit(tmp_path: Path) -> None:
    """真实 `pytest --junitxml` 产物能被解析：类 + 含空格参数化用例。"""
    sample = tmp_path / "test_sample_nodes.py"
    sample.write_text(
        "import pytest\n"
        "\n"
        "class TestRoute:\n"
        "    @pytest.mark.parametrize('number', ['API 610-2004'])\n"
        "    def test_route(self, number):\n"
        "        assert number == 'never'\n",
        encoding="utf-8",
    )
    junit = tmp_path / "real.xml"
    # 隔离父进程 pytest 环境：CI 以 -n auto 运行父套件，子进程继承 PYTEST_* 变量会让内层
    # pytest 行为不可控（xdist/randomly/cache/插件插桩）；这里清掉 PYTEST_* 并用最小插件集。
    child_env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST")}
    child_env.pop("PYTEST_ADDOPTS", None)
    proc = subprocess.run(
        [
            sys.executable, "-m", "pytest", str(sample), "-q",
            "-p", "no:cacheprovider", "-p", "no:randomly", "-p", "no:xdist", "-p", "no:pytest-qt",
            f"--junitxml={junit}",
        ],
        cwd=str(tmp_path),
        env=child_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode == 0 or not junit.exists():
        # 转检查注解：CI 日志不可读时也能定位内层 pytest 的真实失败原因
        detail = (
            f"rc={proc.returncode} junit_exists={junit.exists()} "
            f"stdout={proc.stdout[-300:]} stderr={proc.stderr[-300:]}"
        ).replace(chr(10), " | ")
        print(f"::error title=ci-failed-nodes-e2e::{detail}")
    assert proc.returncode != 0, (
        f"样例用例应失败，用于生成失败报告；rc={proc.returncode}"
        f"\nstdout={proc.stdout[-500:]}\nstderr={proc.stderr[-500:]}"
    )
    nodes = mod.failed_node_ids(junit)
    if (
        len(nodes) != 1
        or "::TestRoute::test_route[" not in (nodes[0] if nodes else "")
        or "API 610-2004]" not in (nodes[0] if nodes else "")
    ):
        print(f"::error title=ci-failed-nodes-e2e-nodes::nodes={nodes}")
    assert len(nodes) == 1
    assert "::TestRoute::test_route[" in nodes[0]
    assert "API 610-2004]" in nodes[0]
