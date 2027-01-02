#!/usr/bin/env python3
"""CI 变更范围判定：识别「纯文档改动」，供文档-only 快速通道使用。

背景（2027-01-02 CI 审计）：纯文档合并（发布记录、台账回写等）此前也会跑完整后端/GUI/E2E，
一次 PR+main 合计约 30–34 分钟。本脚本只做一件事：算出本次变更是否只碰文档（docs_only），
供 ci.yml 跳过代码测试；不判断文档质量、不修改仓库，只读 git 与事件参数。

口径保守（防止误跳过门禁）：
- 只有全部变更都落在 ``docs/**`` 或仓库根 ``*.md`` 才算纯文档；``.github/``、``tests/``、
  ``web/`` 等目录下的 md 不算（它们可能改变工作流/测试/前端行为）；
- 空变更集、PR 打 ``ci:full`` 标签、schedule/dispatch、base 无法解析、git diff 失败
  一律回退 ``docs_only=false``（全量流水线）。

同时输出 ``full_tier``（P1，2027-01-02）：PR 默认 fast 档、仅 ``ci:full`` 标签才 full；
push/schedule/dispatch 的非文档变更 full；文档-only 永不算 full。供覆盖率等 full 档任务使用。
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ZERO_SHA = "0" * 40
# 仅 PR / push 有可比较的变更范围；其它事件没有事件级 base/head，必须全量（保守）。
SCOPED_EVENTS = ("pull_request", "push")


def is_docs_only_path(path: str) -> bool:
    """判断单个变更路径是否属于纯文档口径。"""
    normalized = path.replace("\\", "/")
    # 仅清掉 git 偶发的 "./" 前缀，避免 lstrip 误伤以点开头的目录名
    if normalized.startswith("./"):
        normalized = normalized[2:]
    # docs/ 子树整棵算文档（含图片/证据文件）；其它目录只在仓库根允许 *.md
    if normalized.startswith("docs/"):
        return True
    # 根级 Markdown（CHANGELOG/README/AGENTS 等）算纯文档；子目录 md 不在口径内（保守）
    if "/" not in normalized and normalized.lower().endswith(".md"):
        return True
    return False


def classify_paths(paths: list[str]) -> tuple[bool, list[str]]:
    """返回 (是否纯文档, 非文档路径列表)；空列表不算纯文档。"""
    # 空变更集无法证明“只改文档”，回退全量（保守）
    if not paths:
        return False, []
    non_docs = [path for path in paths if not is_docs_only_path(path)]
    return (not non_docs), non_docs


def _git(args: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """执行只读 git 命令；编码显式 utf-8，避免中文文件名在 Windows 下解码失败。"""
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def _resolve_commit(ref: str, cwd: Path) -> str | None:
    """把 ref 解析成 commit sha；空值/全零/解析失败返回 None（调用方回退全量）。"""
    # 新分支/首次推送的 before 是全零 sha，无法做 diff；宁可全量，不能误判为纯文档
    if not ref or ref == ZERO_SHA:
        return None
    proc = _git(["rev-parse", "--verify", f"{ref}^{{commit}}"], cwd)
    # 解析失败不能当作纯文档：返回 None 让调用方回退全量（保守）
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def list_changed_files(event: str, base: str, head: str, cwd: Path) -> tuple[list[str] | None, str]:
    """列出本次变更文件；返回 (文件列表或 None, 原因说明)。None 表示无法判定。"""
    # schedule/dispatch 等事件不按范围裁剪，直接走全量
    if event not in SCOPED_EVENTS:
        return None, f"事件 {event or '<empty>'} 不使用变更范围裁剪"
    base_sha = _resolve_commit(base, cwd)
    if base_sha is None:
        return None, f"base 无法解析（{base!r}），回退全量"
    head_sha = _resolve_commit(head, cwd)
    if head_sha is None:
        # PR head 对象可能因 fetch 策略缺失；当前 checkout 是 merge commit，可代表 PR 结果
        fallback = _git(["rev-parse", "--verify", "HEAD^{commit}"], cwd)
        # HEAD 也无法解析时不能猜范围：回退全量，防止误跳过门禁
        if fallback.returncode != 0:
            return None, "head 与 HEAD 都无法解析，回退全量"
        head_sha = fallback.stdout.strip()
    # PR 用三点（merge-base→head，排除目标分支后续提交）；push 用两点（before..sha，含合并带入的变更）
    diff_range = f"{base_sha}...{head_sha}" if event == "pull_request" else f"{base_sha}..{head_sha}"
    # --no-renames 确保改名同时列出旧路径与新路径：代码↔文档互改改名不会被误判成纯文档
    proc = _git(["diff", "--name-only", "--no-renames", diff_range], cwd)
    # diff 失败说明范围不可信：回退全量，避免把无法判定的变更误当成纯文档
    if proc.returncode != 0:
        detail = proc.stderr.strip().splitlines()[-1] if proc.stderr.strip() else "unknown"
        return None, f"git diff 失败（{detail[:160]}），回退全量"
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()], ""


def detect_docs_only(event: str, base: str, head: str, labels: str, cwd: Path) -> tuple[bool, str, list[str]]:
    """综合事件/标签/变更文件给出最终判定；任何不确定都回退全量。"""
    label_set = {item.strip() for item in labels.split(",") if item.strip()}
    # 显式 ci:full 标签要求全量（含文档-only PR）；尊重人工覆盖，不能用快速通道省掉
    if event == "pull_request" and "ci:full" in label_set:
        return False, "PR 标记 ci:full，强制全量", []
    files, reason = list_changed_files(event, base, head, cwd)
    if files is None:
        return False, reason, []
    # 空范围可能是同一 sha/事件异常；不能因“没文件”就当作纯文档跳过代码测试（保守）
    if not files:
        return False, "变更文件为空，回退全量", []
    docs_only, non_docs = classify_paths(files)
    if docs_only:
        return True, f"仅文档变更（{len(files)} 个文件）", files
    return False, f"含非文档变更（{len(non_docs)}/{len(files)} 个），走全量", files


def detect_full_tier(event: str, docs_only: bool, labels: str) -> bool:
    """是否 full 档（全量后端/合并覆盖率口径）：PR 仅 ci:full 才 full；文档-only 永不算。"""
    # 文档-only 只跑 fast（A1）；即使 push/schedule 也不进 full 档，避免覆盖率空跑
    if docs_only:
        return False
    # PR 默认 fast；只有显式 ci:full 标签才按 full 档（与 test-backend Resolve tier 一致）
    if event == "pull_request":
        label_set = {item.strip() for item in labels.split(",") if item.strip()}
        return "ci:full" in label_set
    # push / schedule / workflow_dispatch 的非文档变更（或无法判定回退的全量）按 full 档
    return True


def write_github_output(path: str, docs_only: bool, full_tier: bool, changed_count: int) -> None:
    """把判定写进 GITHUB_OUTPUT；本地运行没有该文件时不写。"""
    # 本地运行没有 GITHUB_OUTPUT：仅跳过写入，不影响判定结果
    if not path:
        return
    # 追加写入是 GitHub Actions 的约定；值均为单行布尔/整数，无需转义
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"docs_only={'true' if docs_only else 'false'}\n")
        handle.write(f"full_tier={'true' if full_tier else 'false'}\n")
        handle.write(f"changed_count={changed_count}\n")


def main(argv: list[str] | None = None) -> int:
    """入口：只读判定并打印可观测摘要，永远退出 0（无法判定时回退全量）。"""
    parser = argparse.ArgumentParser(description="CI 文档-only 变更范围判定（只读）")
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    parser.add_argument("--base", default="", help="PR base sha 或 push before sha")
    parser.add_argument("--head", default="", help="PR head sha 或 push sha")
    parser.add_argument("--labels", default="", help="PR 标签逗号分隔（ci:full 强制全量）")
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)

    docs_only, reason, files = detect_docs_only(
        args.event, args.base, args.head, args.labels, args.repo_root
    )
    full_tier = detect_full_tier(args.event, docs_only, args.labels)
    # 可观测：把判定原因与改动清单写进日志，便于事后核对是否被误判
    flag = "true" if docs_only else "false"
    print(
        f"[change-scope] event={args.event or '<empty>'} docs_only={flag} "
        f"full_tier={'true' if full_tier else 'false'} files={len(files)} reason={reason}"
    )
    for path in files[:30]:
        print(f"[change-scope] changed: {path}")
    # 最多展示 30 个，避免大 PR 刷屏；总数仍由 files= 汇总给出
    if len(files) > 30:
        print(f"[change-scope] ... 其余 {len(files) - 30} 个文件省略")
    write_github_output(os.environ.get("GITHUB_OUTPUT", ""), docs_only, full_tier, len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
