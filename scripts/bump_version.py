#!/usr/bin/env python3
"""版本号 bump 工具（本地/PR 内使用）。

## 背景（2026-11-25 修复版本号不升级缺陷）

仓库 `main` 受 ruleset `main-protection` 保护（**必须走 PR**）。原 CI `version` job 用
`GITHUB_TOKEN` **直推 bump 提交到 main** → 被规则拒绝；脚本吞掉 push 失败后仍打 tag，
于是 tag 指向未推送的本地提交 ⇒ **孤儿 tag**（实测 `v0.206.1`/`v0.207.0`），
而 main 的 `VERSION` 永不递增、镜像 `/api/system/version` 永远停在旧值。

新流程：**bump 在 PR 内完成**（本脚本），CI `version` job 只做「校验 + 打 tag」，不再推送。

## 版本号前跳语义（2026-11-29 修复真实 CI 红）

并行车道集成会让 `main` 的 `VERSION` **前跳**（实测最后 tag 为 `v0.215.0`、`VERSION` 已是
`0.224.0`），而按提交类型逐级 +1 只能算出 `0.216.0`。旧 `--check` 要求「VERSION == 按提交
计算的期望值」，把合法前跳判失败 → main 无法打 tag / 发镜像。

现语义（仓库 `VERSION` 为权威）：**前跳合法、回退非法、同版本无变更不算 bump**。`--check`
校验三要素：① VERSION 语义化 > 最后 tag；② `CHANGELOG.md` 顶部有 `## v<VERSION>`；
③ `pilotstd/__init__.py` 的 `__version__` == VERSION。

## 用法

```bash
python scripts/bump_version.py            # 预览将要 bump 到的版本（不写文件）
python scripts/bump_version.py --apply    # 写入 VERSION / __init__.py / CHANGELOG
python scripts/bump_version.py --check    # CI 用：发布三要素校验（前跳合法/回退非法）
```

规则（与 `scripts/version.py` 同一实现）：
- `BREAKING CHANGE:` → major+1；
- `feat:` → minor+1；
- `fix:` → patch+1；
- 都没有 → 不 bump（`--check` 通过，`--apply` 打印无变化）。
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

# scripts/ 目录即脚本运行目录（CI 与本地都按 `python scripts/bump_version.py` 调用），
# 故可直接导入同目录的 version 模块，复用唯一一套版本计算/比较实现。
from version import bump_version as compute_bump_version
from version import is_version_greater, parse_version

ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT / "VERSION"
INIT_FILE = ROOT / "pilotstd" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"

# CHANGELOG 顶部版本条目（`## v0.224.0 (2026-11-29)` / `## 0.224.0`）
_CHANGELOG_BLOCK_RE = re.compile(r"^##[ \t]+v?(\d+\.\d+\.\d+)", re.MULTILINE)
_INIT_VERSION_RE = re.compile(r"__version__\s*=\s*[\"']([^\"']+)[\"']")


def _git(*args: str) -> str:
    """跑只读 git 命令并返回 stdout（双通道：受限环境退化到文件重定向）。"""
    proc = subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False)
    if proc.stdout is not None:
        return proc.stdout.strip()
    with tempfile.TemporaryDirectory() as tmp:
        out_path = Path(tmp) / "out.txt"
        with out_path.open("w", encoding="utf-8") as out:
            subprocess.run(["git", *args], cwd=str(ROOT), stdout=out, stderr=subprocess.DEVNULL, check=False)
        return out_path.read_text(encoding="utf-8", errors="replace").strip()


def last_tag() -> str:
    """最近一个**可从 HEAD 到达**的 tag（含 v 前缀；孤儿 tag 不会污染基准版本）。"""
    return _git("describe", "--tags", "--abbrev=0")


def commit_messages_since(tag: str) -> list[str]:
    """取基准 tag 之后到 HEAD 的提交标题。"""
    out = _git("log", f"{tag}..HEAD", "--format=%s") if tag else _git("log", "--format=%s")
    return [line for line in out.splitlines() if line.strip()]


def read_version() -> str:
    return VERSION_FILE.read_text(encoding="utf-8").strip()


def _read_text_or_none(path: Path) -> str | None:
    """读文件；不存在返回 None（由校验函数给出明确失败原因，不静默跳过）。"""
    return path.read_text(encoding="utf-8") if path.exists() else None


def read_version_at(root: Path) -> str:
    """读取 `root/VERSION`（`root` 可指到临时仓库，便于单测）。"""
    version_file = Path(root) / "VERSION"
    return version_file.read_text(encoding="utf-8").strip() if version_file.exists() else ""


def read_changelog_top_version(changelog_text: str) -> str | None:
    """CHANGELOG **顶部**（首个 `## vX.Y.Z`）版本号；没有版本条目返回 None。"""
    match = _CHANGELOG_BLOCK_RE.search(changelog_text or "")
    return match.group(1) if match else None


def read_init_version(init_text: str) -> str | None:
    """从 `pilotstd/__init__.py` 文本提取 `__version__`。"""
    match = _INIT_VERSION_RE.search(init_text or "")
    return match.group(1) if match else None


def verify_release(
    repo_version: str,
    base_version: str,
    changelog_text: str | None,
    init_text: str | None,
) -> list[str]:
    """校验发布三要素，返回失败原因列表（空列表 = 通过）。

    1. 仓库 VERSION 语义化**大于**最后 tag（前跳合法；回退/同版本非法）；
    2. `CHANGELOG.md` 顶部存在 `## v<VERSION>` 条目；
    3. `pilotstd/__init__.py` 的 `__version__` 与 VERSION 一致。
    """
    failures: list[str] = []
    repo = (repo_version or "").strip()
    base = (base_version or "").strip()

    parsed_repo = parse_version(repo)
    parsed_base = parse_version(base)
    if parsed_repo is None:
        failures.append(f"VERSION={repo!r} 不是合法语义化版本（期望 X.Y.Z）")
    if parsed_base is None:
        failures.append(f"基线版本 {base!r} 不是合法语义化版本，无法判定前跳/回退")
    elif parsed_repo is not None:
        if parsed_repo == parsed_base:
            failures.append(f"VERSION={repo} 与最后 tag v{base} 相同：同版本无变更不算 bump")
        elif parsed_repo < parsed_base:
            failures.append(f"版本回退：VERSION={repo} 小于最后 tag v{base}（回退非法，前跳才合法）")

    if changelog_text is None:
        failures.append("CHANGELOG.md 不存在，无法校验版本条目")
    else:
        top_version = read_changelog_top_version(changelog_text)
        if top_version is None:
            failures.append("CHANGELOG.md 中没有 `## vX.Y.Z` 版本条目")
        elif top_version != repo:
            failures.append(
                f"CHANGELOG.md 顶部版本条目为 v{top_version}，与 VERSION={repo} 不一致（需补 `## v{repo}`）"
            )

    if init_text is None:
        failures.append("pilotstd/__init__.py 不存在，无法校验 __version__")
    else:
        init_version = read_init_version(init_text)
        if init_version is None:
            failures.append("pilotstd/__init__.py 中找不到 `__version__`")
        elif init_version != repo:
            failures.append(f"pilotstd/__init__.py 的 __version__={init_version} 与 VERSION={repo} 不一致")

    return failures


def verify_release_files(root: Path, base_version: str) -> list[str]:
    """按仓库文件校验发布三要素（`root` 可指到临时仓库，便于单测）。"""
    root = Path(root)
    return verify_release(
        read_version_at(root),
        base_version,
        _read_text_or_none(root / "CHANGELOG.md"),
        _read_text_or_none(root / "pilotstd" / "__init__.py"),
    )


def _non_forward_reason(current: str, base: str) -> str:
    """构造「未前跳」的失败说明（区分回退 / 同版本无变更）。"""
    parsed_current = parse_version(current)
    parsed_base = parse_version(base)
    if parsed_current is not None and parsed_base is not None and parsed_current < parsed_base:
        return f"版本回退：VERSION={current} 小于最后 tag v{base}（回退非法）"
    return f"VERSION={current} 未相对最后 tag v{base} 递增（同版本无变更不算 bump）"


def compute_next(base: str, messages: list[str]) -> str | None:
    """按语义化规则计算下一版本；无需 bump 返回 None（复用 `scripts/version.py` 的实现）。"""
    return compute_bump_version(base, messages)


def write_version(new_version: str) -> None:
    """写入 VERSION、`pilotstd/__init__.py` 与 CHANGELOG 新条目。"""
    VERSION_FILE.write_text(new_version + "\n", encoding="utf-8")
    init_text = INIT_FILE.read_text(encoding="utf-8")
    init_text = re.sub(
        r'^__version__\s*=\s*"[^"]*"',
        f'__version__ = "{new_version}"',
        init_text,
        count=1,
        flags=re.MULTILINE,
    )
    INIT_FILE.write_text(init_text, encoding="utf-8")
    if CHANGELOG.exists():
        content = CHANGELOG.read_text(encoding="utf-8")
        if f"## v{new_version} " not in content:
            entry = (
                f"## v{new_version} ({date.today().isoformat()})\n\n"
                "### Fixed\n- 版本号随 PR 递增（发布流程修复）\n\n"
            )
            idx = content.find("\n")
            content = content[: idx + 1] + entry + content[idx + 1 :] if idx >= 0 else entry + content
            CHANGELOG.write_text(content, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    """入口：预览 / 写入 / 发布校验（`--apply` / `--check`）。"""
    # 解析命令行参数：默认预览，不写任何文件
    ap = argparse.ArgumentParser(description="版本号 bump（PR 内执行）")
    ap.add_argument("--apply", action="store_true", help="写入 VERSION/__init__.py/CHANGELOG")
    ap.add_argument("--check", action="store_true", help="校验发布三要素（CI 用；前跳合法/回退非法）")
    ap.add_argument("--base", default="", help="基线版本（默认取最近可到达 tag；CI 显式传入）")
    args = ap.parse_args(argv)

    tag = last_tag()
    base = (args.base or "").strip() or (tag[1:] if tag.startswith("v") else tag) or "0.0.0"
    current = read_version()
    messages = commit_messages_since(tag)
    expected = compute_next(base, messages)
    repo_is_forward = is_version_greater(current, base)

    if args.check:
        if repo_is_forward:
            failures = verify_release_files(ROOT, base)
            if not failures:
                print(
                    f"[OK] VERSION={current} 相对最后 tag v{base} 为合法递增/前跳；"
                    "CHANGELOG 顶部条目与 __version__ 均一致"
                )
                return 0
            print(f"[FAIL] 发布版本校验未通过（VERSION={current}，基线 v{base}）：", file=sys.stderr)
            for failure in failures:
                print(f"       - {failure}", file=sys.stderr)
            return 1
        if expected is None and current == base:
            print(f"[OK] 自 v{base} 起无 feat/fix/BREAKING，无需 bump（当前 VERSION={current}）")
            return 0
        expected_hint = f" 按提交计算的下一版本：{expected}" if expected else ""
        print(
            f"[FAIL] {_non_forward_reason(current, base)}\n"
            f"       前跳合法（并行集成导致）、回退非法；请确认 VERSION 语义化 > 最后 tag v{base}。"
            f"{expected_hint}",
            file=sys.stderr,
        )
        return 1

    # 仓库 VERSION 已前跳：视为已 bump，绝不再按「基线 + 逐级 +1」写回（否则会把版本号回退）
    if repo_is_forward:
        print(f"[SKIP] VERSION={current} 已相对最后 tag v{base} 前跳（并行集成），无需再 bump")
        return 0
    if expected is None:
        print(f"[SKIP] 自 v{base} 起无 feat/fix/BREAKING，无需 bump（当前 VERSION={current}）")
        return 0
    if expected == current:
        print(f"[SKIP] VERSION 已是 {current}（基准 v{base}），无需再 bump")
        return 0

    print(f"[BUMP] v{base} → {expected}（当前 VERSION={current}，提交 {len(messages)} 条）")
    if args.apply:
        write_version(expected)
        print("[已写入] VERSION / pilotstd/__init__.py / CHANGELOG.md")
    else:
        print("[预览] 加 --apply 才会写入文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
