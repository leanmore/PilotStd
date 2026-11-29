#!/usr/bin/env python3
"""从 commit message 自动计算语义化版本号（CI `version` job 的唯一计算实现）。

## 版本号前跳语义（2026-11-29 修复）

并行车道集成时，`main` 的 `VERSION` 会**前跳**（实测最后 tag 为 `v0.215.0`、`VERSION` 已是
`0.224.0`）。而按提交类型逐级 +1 只能算出 `0.216.0`。旧 CI 要求「VERSION == 按提交计算的期望值」，
把合法的前跳判成失败 → `main` 无法打 tag / 发镜像。

现语义（仓库 `VERSION` 为权威）：

1. 仓库 `VERSION` 语义化**大于**最后 tag → 前跳合法，直接采用仓库值；
2. 否则沿用按提交类型的计算结果（与旧行为一致）；
3. 版本**回退**（小于最后 tag）与「同版本无变更」由 `bump_version.py --check` 判失败。

判定抽成纯函数 `resolve_release_version()`，单测见 `tests/test_version_forward_jump.py`。

用法（CI `version` job 的 Bump 步骤）：

    BASE_VERSION=0.215.0 COMMIT_MSGS='feat(x): a|fix(y): b' \\
        python scripts/version.py --release
    # 输出两行，可直接追加到 $GITHUB_OUTPUT：
    #   version=0.224.0
    #   bumped=true

不带 `--release` 时保持旧行为：只在按提交计算出版本时打印该版本号（供本地预览）。
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

VERSION_FILE = Path(__file__).parent.parent / "VERSION"

# `X.Y.Z`（容忍前导 `v` 与空白；不接受预发布/构建元数据后缀）
_SEMVER_RE = re.compile(r"^\s*v?(\d+)\.(\d+)\.(\d+)\s*$")


def parse_version(value: str) -> tuple[int, int, int] | None:
    """解析 `X.Y.Z`，返回可比较的整数三元组；非法/空值返回 None。"""
    match = _SEMVER_RE.match(value or "")
    if not match:
        return None
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)))


def is_version_greater(candidate: str, base: str) -> bool:
    """`candidate` 在语义化上是否严格大于 `base`；任一侧非法返回 False。"""
    parsed_candidate = parse_version(candidate)
    parsed_base = parse_version(base)
    if parsed_candidate is None or parsed_base is None:
        return False
    return parsed_candidate > parsed_base


def resolve_release_version(
    repo_version: str,
    base_version: str,
    computed_version: str | None,
    override_version: str | None = None,
) -> tuple[str, bool]:
    """决定本次发布的权威版本，返回 `(版本号, 是否 bump)`。

    优先级（`repo_version` = 仓库 `VERSION` 文件的实际内容）：
    1. `override_version`：`workflow_dispatch` 人工指定，最高优先级；
    2. 仓库 VERSION 语义化大于最后 tag → **前跳合法**，采用仓库值（并行集成导致）；
    3. 否则沿用 `computed_version`（按提交类型计算的下一版本，与旧行为一致）；
    4. 都没有 → 不 bump，返回 `base_version`。
    """
    base = (base_version or "").strip()
    override = (override_version or "").strip()
    if override:
        return override, override != base
    repo = (repo_version or "").strip()
    if is_version_greater(repo, base):
        return repo, True
    computed = (computed_version or "").strip()
    if computed and computed != base:
        return computed, True
    return base, False


def get_base_version() -> str:
    """优先从环境变量获取基准版本（用于跨端对齐），否则读取本地 VERSION 文件。"""
    base = os.environ.get("BASE_VERSION")
    if base:
        return base.strip()
    return VERSION_FILE.read_text().strip()


def bump_version(version: str, commit_messages: list[str]) -> str | None:
    """根据 commit 规范计算新版本号。"""
    major, minor, patch = map(int, version.split("."))

    # 剥离-8（+），防止/前缀被吞导致版本号不升
    cleaned = [msg.removeprefix("\ufeff") for msg in commit_messages]

    # 基础设施类 scope（CI/文档/测试/构建/运维脚本）不触发行版本 bump —— 与
    # `scripts/check_version_bump.py` 的 INFRA_SCOPES 保持同一口径，否则会出现
    # 「version job 想 bump、门禁豁免不 bump」的互相矛盾（main 实测：feat(ops) 让发布停摆）。
    infra = re.compile(r"^(@ )?(feat|fix)\((ci|docs|test|build|ops)\):")
    cleaned = [msg for msg in cleaned if not infra.match(msg)]

    has_breaking = any("BREAKING CHANGE:" in msg for msg in cleaned)
    # 兼容'@'前缀（残留）和标准格式
    has_feat = any(re.search(r"^(@ )?feat(\(.+\))?:", msg) for msg in cleaned)
    has_fix = any(re.search(r"^(@ )?fix(\(.+\))?:", msg) for msg in cleaned)

    if has_breaking:
        return f"{major + 1}.0.0"
    elif has_feat:
        return f"{major}.{minor + 1}.0"
    elif has_fix:
        return f"{major}.{minor}.{patch + 1}"
    else:
        return None


def commit_messages_from_env() -> list[str]:
    """读取 CI 传来的提交标题列表（`COMMIT_MSGS`，用 `|` 或换行分隔）。"""
    messages = os.environ.get("COMMIT_MSGS", "")
    separator = "|" if "|" in messages else "\n"
    return [msg.strip() for msg in messages.split(separator) if msg.strip()]


def read_repo_version() -> str:
    """读取仓库 `VERSION` 文件的实际内容（发布版本的权威来源）。"""
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def main(argv: list[str] | None = None) -> int:
    """入口：`--release` 输出权威版本与 bump 判定；否则打印按提交计算的版本。"""
    parser = argparse.ArgumentParser(description="语义化版本计算（CI bump 步骤）")
    parser.add_argument(
        "--release",
        action="store_true",
        help="输出 version=/bumped= 两行（供 $GITHUB_OUTPUT；仓库 VERSION 前跳时以仓库为准）",
    )
    parser.add_argument("--base", default="", help="基线版本（默认取 BASE_VERSION 环境变量或 VERSION 文件）")
    args = parser.parse_args(argv)

    base = (args.base or "").strip() or get_base_version()

    if args.release:
        computed = bump_version(base, commit_messages_from_env())
        version, bumped = resolve_release_version(
            read_repo_version(), base, computed, os.environ.get("OVERRIDE_VERSION")
        )
        print(f"version={version}")
        print(f"bumped={str(bumped).lower()}")
        return 0

    # 旧行为：只在按提交计算出版本时打印（无 bump 静默退出）
    new_version = bump_version(base, commit_messages_from_env())
    if new_version:
        print(new_version)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
