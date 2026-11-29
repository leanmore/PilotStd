#!/usr/bin/env python3
"""NEW-47：从 `junit` 报告解析失败用例的 `pytest` nodeid，供 CI 只重跑失败用例。

背景：`.github/workflows/ci.yml` 的 `test-backend` 首跑失败后，需要把**只失败的用例**
精确重跑一次，以消化间歇性 flake、并区分「真 flake」与「环境相关真失败」。
旧实现把 nodeid 写进文件后用 shell `cat` 展开；本仓约 250 个参数化用例的 nodeid 含空格
（如 `test_x[API 610-2004]`），会被 shell 词分割 → 重跑命令直接报错，真 flake 仍判红。

用法：

    python scripts/ci_failed_nodes.py /tmp/backend-report.xml

输出：失败/错误用例的 nodeid，每行一个（保留空格，调用方须按行读取、不得按空格展开）。
退出码：0 = 已解析（可能 0 条）；1 = 报告缺失（打印 GitHub Actions 注解）；2 = 参数错误。

为什么单独成脚本：解析逻辑原先内嵌在 workflow 的 `heredoc` 里，无法被单测覆盖；
抽取后由 `tests/test_ci_failed_nodes.py` 锁定「类路径/参数化/含空格 nodeid」三类还原规则。
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from pathlib import Path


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


def failed_node_ids(report: Path) -> list[str]:
    """读取 `junit` 报告，返回失败/错误用例的 nodeid（保持报告顺序、去重）。"""
    root = ET.parse(report).getroot()
    node_ids: list[str] = []
    for case in root.iter("testcase"):
        # 只有 `failure` / `error` 算失败；`skipped` 与通过均不重跑
        if case.find("failure") is None and case.find("error") is None:
            continue
        node = node_id(case.get("classname") or "", case.get("name") or "")
        if node and node not in node_ids:
            node_ids.append(node)
    return node_ids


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
    for node in failed_node_ids(report):
        print(node)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
