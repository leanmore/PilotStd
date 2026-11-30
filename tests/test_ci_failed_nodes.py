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
    # Python 3.14 的 dataclass 处理依赖 `sys.modules[cls.__module__]`（frozen dataclass 的
    # KW_ONLY 类型检查）；未注册会让 import 阶段抛 `'NoneType' object has no attribute __dict__`。
    sys.modules[spec.name] = module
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


# ── 失败消息与位置（2026-12-01 CI 失败可取证）──────────────────────
# 背景：历史失败 run 的注解只有测试名。`failure_details()` 从 junit 取断言首行，
# 并还原 file/line 供 `::error file=...,line=...::<test>: <message>` 使用。


def _write_raw(path: Path, cases: str) -> Path:
    """写一份带任意 testcase 内容的 junit 报告。"""
    path.write_text(
        "<?xml version='1.0' encoding='utf-8'?><testsuites><testsuite>"
        + cases
        + "</testsuite></testsuites>",
        encoding="utf-8",
    )
    return path


def test_failure_details_parse_message_and_location(tmp_path: Path) -> None:
    """有 file/line 属性时直接用；消息取 `<failure message>` 首行。"""
    report = _write_raw(
        tmp_path / "r.xml",
        '<testcase classname="tests.test_a" name="test_fail" file="tests/test_a.py" line="42">'
        '<failure message="AssertionError: expected 1&#10;assert 0">traceback</failure>'
        "</testcase>",
    )
    details = mod.failure_details(report)
    assert len(details) == 1
    detail = details[0]
    assert detail.node_id == "tests/test_a.py::test_fail"
    assert (detail.file, detail.line) == ("tests/test_a.py", 42)
    assert detail.message == "AssertionError: expected 1", "只取首行断言，避免注解刷屏"


def test_failure_details_derive_file_and_line_without_attributes(tmp_path: Path) -> None:
    """junit 缺 file/line 属性时：file 由 classname 还原，line 取 traceback 末行行号。"""
    report = _write_raw(
        tmp_path / "r.xml",
        '<testcase classname="tests.test_b.TestB" name="test_boom">'
        "<failure message='RuntimeError: boom'>trace\n"
        "tests/test_b.py:17: RuntimeError</failure></testcase>",
    )
    detail = mod.failure_details(report)[0]
    assert detail.file == "tests/test_b.py"
    assert detail.line == 17
    assert detail.message == "RuntimeError: boom"


def test_failure_details_empty_message_has_placeholder(tmp_path: Path) -> None:
    """`<error>` 无 message 时给显式占位，不产生 `node: ` 的空白注解。"""
    report = _write_raw(
        tmp_path / "r.xml",
        '<testcase classname="tests.test_c" name="test_err"><error/></testcase>',
    )
    detail = mod.failure_details(report)[0]
    assert detail.message == "（junit 未记录失败消息）"
    assert detail.line == 1, "无任何位置信息时兜底 line=1（否则注解不合语法）"


def test_failure_details_message_is_truncated(tmp_path: Path) -> None:
    """超长断言消息截断到上限（保留省略号），避免单条注解淹没其它失败。"""
    long_message = "X" * (mod.MAX_MESSAGE_CHARS + 50)
    report = _write_raw(
        tmp_path / "r.xml",
        f'<testcase classname="tests.test_d" name="test_long">'
        f'<failure message="{long_message}"/></testcase>',
    )
    detail = mod.failure_details(report)[0]
    assert len(detail.message) == mod.MAX_MESSAGE_CHARS
    assert detail.message.endswith("…")


def test_format_annotation_includes_file_line_and_message() -> None:
    """注解格式：`::error file=...,line=...::<nodeid>: <message>`（GitHub workflow command）。"""
    detail = mod.FailureDetail(
        node_id="tests/test_a.py::TestA::test_x[API 610-2004]",
        file="tests/test_a.py",
        line=7,
        message="AssertionError: boom",
    )
    annotation = mod.format_annotation(detail)
    assert annotation.startswith("::error file=tests/test_a.py,line=7::")
    assert "tests/test_a.py::TestA::test_x[API 610-2004]: AssertionError: boom" in annotation
    assert "::warning" in mod.format_annotation(detail, level="warning")


def test_format_annotation_escapes_workflow_command_payload() -> None:
    """消息/属性里的 `%`、换行与属性分隔符必须转义，否则注解会被截断或解析失败。"""
    detail = mod.FailureDetail(
        node_id="tests/test_a.py::test_x",
        file="tests/test_a.py",
        line=1,
        message="100% failed\r\nnext line",
    )
    annotation = mod.format_annotation(detail)
    assert "%25" in annotation, "% 必须转义为 %25（GitHub workflow command 约定）"
    assert "%0A" in annotation, "换行必须转义，否则注解只显示第一行"
    assert "\n" not in annotation and "\r" not in annotation
    # file 属性里的 `:` / `,` 若出现也必须转义；正常文件路径无这些字符
    escaped = mod.FailureDetail(
        node_id="tests/test_a.py::test_x", file="tests/a:b.py", line=1, message="m"
    )
    assert "file=tests/a%3Ab.py" in mod.format_annotation(escaped)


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
