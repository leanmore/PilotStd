#!/usr/bin/env python3
"""CI 可观测性：阶段计时 + `test-backend` 慢测试/耗时归因，写 `$GITHUB_STEP_SUMMARY`。

为什么单独成脚本（而不是 workflow 内联 heredoc）
------------------------------------------------
1. 可单测：解析 junit / 阶段文件都是纯函数，``tests/test_ci_workflow_contract.py`` 直接覆盖；
2. 失败不阻断：可观测性步骤不允许因为报告解析失败把绿 run 判红（任何异常都降级为
   ``[obs] WARN``，exit 0）；
3. 本地可复现：``python scripts/ci_timing_summary.py summary --junit C:\\tmp\\report.xml``
   即可在本地出同一份报告。

用法
----
::

    python scripts/ci_timing_summary.py mark "deps+guards"   # 记一个阶段边界
    python scripts/ci_timing_summary.py summary --junit /tmp/backend-report.xml \
        --tier fast --budget-seconds 360

阶段文件默认 ``/tmp/ci-phases.tsv``（可用 ``CI_PHASE_FILE`` 覆盖；格式 ``epoch<TAB>名称``）。
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

DEFAULT_PHASE_FILE = Path(os.environ.get("CI_PHASE_FILE", "/tmp/ci-phases.tsv"))
SLOW_TEST_LIMIT = 20


def mark(name: str, phase_file: Path, now: float | None = None) -> None:
    """追加一个阶段边界（epoch + 名称）；文件写失败不阻断（可观测性非门禁）。

    ``now`` 只在测试里注入固定时间戳用，生产路径取当前时间。
    """
    # 阶段文件格式：``epoch<TAB>名称``，追加写；读取端按出现顺序计算相邻耗时。
    stamp = f"{int(now if now is not None else time.time())}\t{name}"
    try:
        phase_file.parent.mkdir(parents=True, exist_ok=True)
        with phase_file.open("a", encoding="utf-8") as fh:
            fh.write(stamp + "\n")
    except OSError as exc:  # pragma: no cover - 只在 runner 文件系统异常时触发
        print(f"[obs] WARN: 无法写阶段文件 {phase_file}: {exc}")


def read_phases(phase_file: Path) -> list[tuple[int, str]]:
    """读取阶段边界；文件缺失/行格式错误直接跳过（不抛）。"""
    # 文件可能被多次 run 追加（本地复用），故只认格式正确的两列行，其余静默忽略。
    if not phase_file.exists():
        return []
    phases: list[tuple[int, str]] = []
    for line in phase_file.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or not parts[0].strip().isdigit():
            continue
        phases.append((int(parts[0]), parts[1].strip()))
    return phases


def phase_durations(phases: list[tuple[int, str]]) -> list[tuple[str, int]]:
    """相邻边界的耗时（秒），标签形如 ``prev → cur``。"""
    # 只做相邻差分：相位标签用「上一跳 → 当前跳」表达，避免维护相位起止配对。
    out: list[tuple[str, int]] = []
    for (prev_t, prev_name), (cur_t, cur_name) in zip(phases, phases[1:]):
        out.append((f"{prev_name} → {cur_name}", cur_t - prev_t))
    return out


def parse_junit(path: Path) -> dict:
    """解析 junit xml：tally + 慢用例 + 目录聚合。解析失败返回 ``{"error": ...}``。

    xdist 下 junit 的 ``classname`` 是点分模块路径（``tests.test_x.TestY``），
    这里取前两段做目录归因维度；慢用例排序用 ``time`` 属性。
    """
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        return {"error": f"{path}: {exc}"}

    # 汇总计数与总耗时：``testsuite`` 可能有多个（xdist 每 worker 一个）。
    tests = failures = errors = skipped = 0
    total_seconds = 0.0
    cases: list[tuple[float, str]] = []
    by_group: dict[str, float] = {}
    for suite in root.iter("testsuite"):
        tests += int(suite.get("tests") or 0)
        failures += int(suite.get("failures") or 0)
        errors += int(suite.get("errors") or 0)
        skipped += int(suite.get("skipped") or 0)
        total_seconds += float(suite.get("time") or 0.0)
        for case in suite.iter("testcase"):
            seconds = float(case.get("time") or 0.0)
            cls = case.get("classname") or ""
            name = case.get("name") or ""
            cases.append((seconds, f"{cls}::{name}" if cls else name))
            # 目录聚合：classname 是点分路径，取「tests/子目录」两级做归因维度
            parts = cls.split(".")
            group = "/".join(parts[:2]) if len(parts) >= 2 else (cls or "(unknown)")
            by_group[group] = by_group.get(group, 0.0) + seconds

    cases.sort(reverse=True)
    return {
        "tests": tests,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "seconds": total_seconds,
        "slow": cases[:SLOW_TEST_LIMIT],
        "by_group": sorted(by_group.items(), key=lambda kv: kv[1], reverse=True),
    }


def render_summary(
    *,
    tier: str,
    junit: Path,
    phases: list[tuple[int, str]],
    budget_seconds: int,
) -> str:
    """生成 markdown 报告（阶段耗时 / 慢测试 top20 / 目录归因 / 预算判定）。

    返回完整 markdown 文本；调用方负责写 ``$GITHUB_STEP_SUMMARY`` 或 stdout。
    """
    # 报告分四段：头部（层/junit 路径）→ 阶段表 → 结果/预算 → 慢用例与目录归因。
    lines: list[str] = ["## test-backend 耗时报告", ""]
    lines.append(f"- 测试层：**{tier}**" + (f"（PR fast 预算 {budget_seconds}s）" if tier == "fast" else ""))
    lines.append(f"- junit：`{junit}`")

    durations = phase_durations(phases)
    if durations:
        lines += ["", "### 各阶段耗时", "", "| 阶段 | 秒 |", "|---|---|"]
        for label, seconds in durations:
            lines.append(f"| {label} | {seconds} |")
        lines.append(f"| 合计 | {sum(s for _, s in durations)} |")
    else:
        lines.append("- 阶段计时：无记录（未调用 mark 或文件丢失）")

    report = parse_junit(junit)
    if "error" in report:
        lines += ["", f"> ⚠ junit 报告不可读：{report['error']}"]
        return "\n".join(lines) + "\n"

    lines += [
        "",
        "### 结果汇总",
        "",
        f"- 用例：{report['tests']}；失败 {report['failures']}；错误 {report['errors']}；跳过 {report['skipped']}",
        f"- pytest 累计耗时：**{report['seconds']:.1f}s**",
    ]
    if tier == "fast":
        over = report["seconds"] > budget_seconds
        lines.append(
            f"- fast 预算：{budget_seconds}s → "
            + (f"❌ 超出 {report['seconds'] - budget_seconds:.1f}s" if over else "✅ 达标")
        )

    if report["slow"]:
        lines += ["", f"### 慢测试 top {SLOW_TEST_LIMIT}（junit 口径；日志内另有 `--durations=20`）", ""]
        lines.append("| 秒 | 用例 |")
        lines.append("|---:|---|")
        for seconds, node in report["slow"]:
            lines.append(f"| {seconds:.2f} | `{node}` |")

    if report["by_group"]:
        lines += ["", "### 按目录归因（前 15）", "", "| 目录 | 秒 |", "|---|---:|"]
        for group, seconds in report["by_group"][:15]:
            lines.append(f"| {group} | {seconds:.1f} |")

    return "\n".join(lines) + "\n"


def _emit(text: str) -> None:
    """把报告写入 ``$GITHUB_STEP_SUMMARY``（若存在）并同时打到日志；写失败只告警。"""
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:  # pragma: no cover
            print(f"[obs] WARN: 无法写 GITHUB_STEP_SUMMARY: {exc}")
    print(text)


def main() -> int:
    """命令行入口：``mark`` 记边界 / ``summary`` 出报告；任何异常都降级为告警（exit 0）。"""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    mark_parser = sub.add_parser("mark", help="记录一个阶段边界")
    mark_parser.add_argument("name")
    mark_parser.add_argument("--phase-file", default=str(DEFAULT_PHASE_FILE))

    summary_parser = sub.add_parser("summary", help="生成并输出耗时报告（含 step summary）")
    summary_parser.add_argument("--junit", default="/tmp/backend-report.xml")
    summary_parser.add_argument("--tier", default="full", choices=("fast", "full"))
    summary_parser.add_argument("--budget-seconds", type=int, default=360)
    summary_parser.add_argument("--phase-file", default=str(DEFAULT_PHASE_FILE))

    args = parser.parse_args()
    if args.command == "mark":
        mark(args.name, Path(args.phase_file))
        return 0

    try:
        text = render_summary(
            tier=args.tier,
            junit=Path(args.junit),
            phases=read_phases(Path(args.phase_file)),
            budget_seconds=args.budget_seconds,
        )
    except Exception as exc:  # noqa: BLE001 - 可观测性步骤绝不阻断流水线
        print(f"[obs] WARN: 耗时报告生成失败（不阻断）: {exc}")
        return 0
    _emit(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
