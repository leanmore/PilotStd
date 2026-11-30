#!/usr/bin/env python3
"""NEW-47：从 `junit` 报告解析失败用例的 `pytest` nodeid / 断言消息，供 CI 重跑与注解。

背景：`.github/workflows/ci.yml` 的 `test-backend` 首跑失败后，需要把**只失败的用例**
精确重跑一次，以消化间歇性 flake、并区分「真 flake」与「环境相关真失败」。
旧实现把 nodeid 写进文件后用 shell `cat` 展开；本仓约 250 个参数化用例的 nodeid 含空格
（如 `test_x[API 610-2004]`），会被 shell 词分割 → 重跑命令直接报错，真 flake 仍判红。

2026-12-01（CI 失败可取证）扩展：历史失败 run 的 check-run 注解只有测试名
（`::error title=Pytest failure::<nodeid>`），**没有断言消息**，无法定位。现在
`failure_details()` 同时解析 `<failure message=...>`/`<error message=...>` 首行与
文件/行号，由 summary 步骤写成带 `file=...,line=...` 的注解（限 20 条），完整
traceback 由 workflow 上传 `pytest-junit-failures` artifact 保留。

用法：

    python scripts/ci_failed_nodes.py /tmp/junit-full.xml

输出：失败/错误用例的 nodeid，每行一个（保留空格，调用方须按行读取、不得按空格展开）。
退出码：0 = 已解析（可能 0 条）；1 = 报告缺失（打印 GitHub Actions 注解）；2 = 参数错误。

为什么单独成脚本：解析逻辑原先内嵌在 workflow 的 `heredoc` 里，无法被单测覆盖；
抽取后由 `tests/test_ci_failed_nodes.py` 锁定「类路径/参数化/含空格 nodeid」三类还原规则，
`tests/test_ci_workflow_contract.py` 锁定注解的 `file=/line=` 与消息格式。
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

# 注解消息上限：GitHub 单条 annotation 会展示全文，断言消息可能带整个参数化矩阵，
# 截断到一行 + 上限字符数，避免 20 条注解互相淹没（完整内容见 junit artifact）。
MAX_MESSAGE_CHARS = 300

# traceback 末行形如 `tests/foo.py:42: AssertionError`，用于 junit 缺 `line` 属性时兜底
_TRACEBACK_LOCATION = re.compile(r"(?P<file>[\w./\\-]+\.py):(?P<line>\d+)(?::|$)")


@dataclass(frozen=True)
class FailureDetail:
    """一条失败/错误用例的可注解信息。"""

    node_id: str  # pytest nodeid（可直接用于重跑）
    file: str  # 仓库相对路径（junit 有 file 属性用属性，否则由 classname 还原）
    line: int  # 断言所在行（junit 有 line 用属性，否则解析 traceback；兜底 1）
    message: str  # <failure message> 首行（已截断/单行化）


def node_id(classname: str, name: str) -> str:
    """把 `junit` 的 `classname`/`name` 还原为 `pytest` nodeid。

    `junit` 的 `classname` 是点号分隔的模块路径，末尾若干「首字母大写」的片段是测试类
    （`pytest` 的测试类命名约定）；模块路径片段均为小写。
    """
    parts = [part for part in (classname or "").split(".") if part]
    if not parts:
        # 兜底：`junit` 缺 `classname` 时只靠 `name`，至少保留可读信息
        return name or ""
    # 从第一个首字母大写的片段起视为测试类
    split_at = next((i for i, part in enumerate(parts) if part[:1].isupper()), len(parts))
    module = "/".join(parts[:split_at]) + ".py"
    class_path = "::".join(parts[split_at:])
    return f"{module}::{class_path}::{name}" if class_path else f"{module}::{name}"


def _failure_element(case: ET.Element) -> ET.Element | None:
    """返回失败/错误节点（只有这两个算失败；`skipped` 与通过均不重跑）。"""
    element = case.find("failure")
    if element is None:
        element = case.find("error")
    return element


def _first_line(text: str) -> str:
    """取文本首个非空行（junit 的 `message` 里可能塞多条断言/多行 traceback）。"""
    for line in (text or "").splitlines():
        stripped = line.strip()
        if stripped:
            return stripped
    return ""


def _message(element: ET.Element | None) -> str:
    """从 `<failure>`/`<error>` 取**首行**消息；空消息给显式占位（不留白）。"""
    if element is None:
        return ""
    text = element.get("message") or ""
    if not text:
        text = element.text or ""
    message = _first_line(text) or "（junit 未记录失败消息）"
    if len(message) > MAX_MESSAGE_CHARS:
        message = message[: MAX_MESSAGE_CHARS - 1] + "…"
    return message


def _location(case: ET.Element, element: ET.Element | None, test_node_id: str) -> tuple[str, int]:
    """解析失败位置：优先 junit 的 `file`/`line` 属性，其次 traceback 末行，最后模块路径 + 1。"""
    file_path = case.get("file") or ""
    if not file_path and "::" in test_node_id:
        file_path = test_node_id.split("::", 1)[0]
    try:
        line_no = int(case.get("line") or 0)
    except (TypeError, ValueError):
        line_no = 0
    if line_no <= 0 and element is not None and element.text:
        matches = _TRACEBACK_LOCATION.findall(element.text)
        if matches:
            try:
                line_no = int(matches[-1][1])
            except (TypeError, ValueError):
                line_no = 0
    return file_path, line_no or 1


def failure_details(report: Path) -> list[FailureDetail]:
    """读取 `junit` 报告，返回失败/错误用例详情（保持报告顺序、按 nodeid 去重）。"""
    root = ET.parse(report).getroot()
    details: list[FailureDetail] = []
    seen: set[str] = set()
    for case in root.iter("testcase"):
        element = _failure_element(case)
        if element is None:
            continue
        node = node_id(case.get("classname") or "", case.get("name") or "")
        if not node or node in seen:
            continue
        seen.add(node)
        file_path, line_no = _location(case, element, node)
        details.append(
            FailureDetail(
                node_id=node,
                file=file_path,
                line=line_no,
                message=_message(element),
            )
        )
    return details


def failed_node_ids(report: Path) -> list[str]:
    """读取 `junit` 报告，返回失败/错误用例的 nodeid（保持报告顺序、去重）。"""
    return [detail.node_id for detail in failure_details(report)]


def _escape_property(value: str) -> str:
    """GitHub annotation 属性值转义（`,`/`:`/`%`/换行，见 workflow commands 文档）。"""
    for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A"), (":", "%3A"), (",", "%2C")):
        value = value.replace(raw, escaped)
    return value


def _escape_message(value: str) -> str:
    """GitHub annotation 消息转义（只转义 `%`/换行，保留 nodeid 里的 `::` 可读性）。"""
    for raw, escaped in (("%", "%25"), ("\r", "%0D"), ("\n", "%0A")):
        value = value.replace(raw, escaped)
    return value


def format_annotation(detail: FailureDetail, level: str = "error") -> str:
    """把失败详情渲染为 GitHub Actions annotation（check-run 页面可直接看到断言首行）。"""
    file_prop = _escape_property(detail.file or "")
    message = f"{detail.node_id}: {detail.message}"
    return f"::{level} file={file_prop},line={detail.line}::{_escape_message(message)}"


def main(argv: list[str]) -> int:
    """入口：解析报告并把 nodeid 逐行写到 stdout。"""
    if len(argv) != 2:
        print("用法: python scripts/ci_failed_nodes.py <junit-report.xml>", file=sys.stderr)
        return 2
    report = Path(argv[1])
    if not report.exists():
        # 报告缺失说明失败不在用例层（collection/覆盖率阈值等），重试不适用，必须显式红
        print(
            f"::error title=Backend tests::`junit` 报告缺失（{report}），"
            "collection/覆盖率等非用例失败无法重试",
            file=sys.stderr,
        )
        return 1
    for detail in failure_details(report):
        print(detail.node_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
