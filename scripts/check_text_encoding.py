#!/usr/bin/env python3
"""repo-compliance 文本编码门禁。

检查三类会静默污染内容的编码事故：
1. 所有 git 跟踪文件不得以 UTF-8 BOM（EF BB BF）开头；
2. PR 标题/正文（来自 GITHUB_EVENT_PATH 或 --event-file）不得含连续 3 个以上
   半角问号或 U+FFFD；
3. --commit-range 范围内的 commit message 不得含同类连续问号或 U+FFFD。

只读 git 索引/日志与文本，不 import 业务代码；任一命中 exit 1。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BOM = b"\xef\xbb\xbf"
BAD_TEXT = re.compile(r"\?{3,}|\ufffd")

# 本脚本只读检查，不在门禁内自动改文件；清理由提交者在本地完成。

def _git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """在指定仓库执行只读 git 命令；返回字节输出避免二次编码损失。"""
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=False,
    )


def check_tracked_bom(root: Path) -> list[str]:
    """扫描全部 git 跟踪文件首 3 字节，返回含 BOM 的相对路径。"""
    result = _git(root, "ls-files", "-z")
    if result.returncode != 0:
        return [f"git ls-files failed: {result.stderr.decode('utf-8', 'replace').strip()}"]
    offenders: list[str] = []
    # 只看每个路径首 3 字节，避免为了查 BOM 把大文件整读进内存。
    for raw in result.stdout.split(b"\0"):
        if not raw:
            continue
        name = os.fsdecode(raw)
        path = root / name
        head = b""
        try:
            with path.open("rb") as handle:
                head = handle.read(3)
        except OSError:
            # 读不到的跟踪项不判 BOM，避免把权限/临时缺失混同为编码违规。
            head = b""
        if head == BOM:
            offenders.append(name)
    return offenders


def _describe_bad_text(label: str, text: str) -> str | None:
    """若文本含连续问号或替换字符，返回可读问题描述。"""
    match = BAD_TEXT.search(text or "")
    if match is None:
        return None
    if "\ufffd" in match.group(0):
        return f"{label}: 含 U+FFFD 替换字符"
    return f"{label}: 含连续 3 个以上半角问号"


def check_pr_text(event_file: Path | None) -> list[str]:
    """检查 PR 标题/正文；事件非 PR 或未提供事件文件时跳过。"""
    if event_file is None:
        return []
    try:
        event: Any = json.loads(event_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [f"PR 事件文件读取失败: {event_file} ({exc})"]
    pull_request = event.get("pull_request") if isinstance(event, dict) else None
    if not isinstance(pull_request, dict):
        return []
    problems: list[str] = []
    for field in ("title", "body"):
        value = pull_request.get(field)
        if not isinstance(value, str):
            continue
        problem = _describe_bad_text(f"PR {field}", value)
        if problem:
            problems.append(problem)
    return problems


def check_commit_messages(root: Path, range_spec: str) -> list[str]:
    """检查 git log 范围内每条 commit message 的编码事故。"""
    if not range_spec:
        return []
    result = _git(root, "log", "--format=%H%x00%B%x00", range_spec)
    if result.returncode != 0:
        return [f"git log {range_spec} failed: {result.stderr.decode('utf-8', 'replace').strip()}"]
    text = result.stdout.decode("utf-8", "replace")
    parts = text.split("\0")
    problems: list[str] = []
    # 格式 %H%x00%B%x00 产生 sha/正文 成对 token。
    for index in range(0, len(parts) - 1, 2):
        sha = parts[index].strip()
        body = parts[index + 1]
        problem = _describe_bad_text(f"commit {sha[:12]}", body)
        if problem:
            problems.append(problem)
    return problems


def _resolve_event_file(path_arg: str) -> Path | None:
    """优先显式 --event-file，其次 GITHUB_EVENT_PATH；都不存在则跳过 PR 检查。"""
    raw = path_arg or os.environ.get("GITHUB_EVENT_PATH", "")
    if not raw:
        return None
    return Path(raw)


def main(argv: list[str] | None = None) -> int:
    """入口：执行三类检查，输出违规并返回退出码。"""
    parser = argparse.ArgumentParser(description="文本编码门禁")
    parser.add_argument("--repo", default=str(ROOT), help="仓库根目录")
    parser.add_argument("--event-file", default="", help="GitHub event JSON 路径")
    parser.add_argument("--commit-range", default="", help="git log 范围（如 base..head）")
    args = parser.parse_args(argv)
    root = Path(args.repo).resolve()
    failures: list[str] = []
    # 三类违规合并输出，便于一次提交修完。
    bom = check_tracked_bom(root)
    failures.extend(f"{item}: 文件以 UTF-8 BOM（EF BB BF）开头" for item in bom)
    failures.extend(check_pr_text(_resolve_event_file(args.event_file)))
    failures.extend(check_commit_messages(root, args.commit_range))
    if failures:
        print("FAIL: 文本编码门禁不通过")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("PASS: 文本编码门禁通过（tracked BOM=0，PR/commit 乱码=0）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
