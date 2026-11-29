"""版本号**前跳**语义的回归测试（2026-11-29 真实 CI 红）。

## 事故

`main` push 的 CI/CD `version` job 在「Verify VERSION bumped in PR」步骤失败：

    [FAIL] VERSION=0.224.0，但自 v0.215.0 起的提交应 bump 到 0.216.0

并行车道集成导致版本号**前跳**（0.221/0.222/0.224），而旧 `bump_version.py --check` 只接受
「按提交类型逐级 +1 的期望值」（0.216.0），把合法前跳判失败 → main 无法打 tag / 发镜像。

## 新语义（本文件锁定）

- **前跳合法**：仓库 VERSION 语义化大于最后 tag 即视为已 bump（仓库 VERSION 为权威）；
- **回退非法**：VERSION 小于最后 tag → `--check` 失败；
- **同版本无变更不算 bump**：VERSION == 最后 tag → `--check` 失败；
- 发布校验三要素：① VERSION 前跳；② CHANGELOG 顶部有 `## v<VERSION>`；③ `__init__.__version__` 一致。

覆盖对象：
1. `scripts/version.py`：`parse_version` / `is_version_greater` / `resolve_release_version` / `--release` CLI；
2. `scripts/bump_version.py`：`verify_release` / `verify_release_files` / `--check` 三要素；
3. `.github/workflows/ci.yml`：Bump 用 `--release --base`、Verify 用 `--check --base`。
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
CI = ROOT / ".github" / "workflows" / "ci.yml"
sys.path.insert(0, str(SCRIPTS))

import bump_version  # noqa: E402
import version  # noqa: E402


def _ci_text() -> str:
    return CI.read_text(encoding="utf-8")


# ──────────────────────────────────────────────────────────────
# 1. 纯函数：语义化解析与比较
# ──────────────────────────────────────────────────────────────
class TestParseVersion:
    def test_parses_plain_and_v_prefixed(self) -> None:
        assert version.parse_version("0.224.0") == (0, 224, 0)
        assert version.parse_version("v0.224.0") == (0, 224, 0)
        assert version.parse_version("  1.2.3  ") == (1, 2, 3)

    def test_rejects_non_semver(self) -> None:
        assert version.parse_version("0.224") is None
        assert version.parse_version("0.224.0-rc1") is None
        assert version.parse_version("abc") is None
        assert version.parse_version("") is None


class TestIsVersionGreater:
    def test_forward_jump_is_greater(self) -> None:
        # 真实事故形态：v0.215.0 之后仓库已到 0.224.0（前跳 9 个 minor）
        assert version.is_version_greater("0.224.0", "0.215.0") is True
        assert version.is_version_greater("0.221.0", "0.215.0") is True

    def test_equal_and_rollback_are_not_greater(self) -> None:
        assert version.is_version_greater("0.215.0", "0.215.0") is False
        assert version.is_version_greater("0.214.0", "0.215.0") is False

    def test_invalid_side_is_not_greater(self) -> None:
        assert version.is_version_greater("abc", "0.215.0") is False
        assert version.is_version_greater("0.224.0", "") is False


# ──────────────────────────────────────────────────────────────
# 2. 纯函数：发布版本决策（仓库 VERSION 为权威）
# ──────────────────────────────────────────────────────────────
class TestResolveReleaseVersion:
    def test_forward_jump_uses_repo_version(self) -> None:
        """前跳通过：仓库 VERSION > 基线 tag → 采用仓库值，不再按提交计算值回退。"""
        assert version.resolve_release_version("0.224.0", "0.215.0", "0.216.0") == ("0.224.0", True)

    def test_same_version_falls_back_to_computed(self) -> None:
        """VERSION 尚未 bump（== 基线）→ 沿用按提交计算结果（旧行为）。"""
        assert version.resolve_release_version("0.215.0", "0.215.0", "0.216.0") == ("0.216.0", True)

    def test_rollback_falls_back_to_computed(self) -> None:
        """版本回退不当作前跳；沿用计算值，由 --check 判失败（回退非法）。"""
        assert version.resolve_release_version("0.214.0", "0.215.0", "0.216.0") == ("0.216.0", True)

    def test_no_bump_when_nothing_to_release(self) -> None:
        """同版本无变更不算 bump。"""
        assert version.resolve_release_version("0.215.0", "0.215.0", None) == ("0.215.0", False)

    def test_override_has_priority(self) -> None:
        assert version.resolve_release_version("0.224.0", "0.215.0", "0.216.0", "9.9.9") == ("9.9.9", True)
        assert version.resolve_release_version("0.215.0", "0.215.0", "0.216.0", "0.215.0") == ("0.215.0", False)


# ──────────────────────────────────────────────────────────────
# 3. 纯函数：发布三要素校验
# ──────────────────────────────────────────────────────────────
_OK_CHANGELOG = "# CHANGELOG\n## v0.224.0 (2026-11-29)\n\n### Added\n- 某功能\n"
_OK_INIT = '# 应用版本号\n\n__version__ = "0.224.0"\nFRONTEND_VERSION = __version__\n'


class TestVerifyRelease:
    def test_forward_jump_with_consistent_docs_passes(self) -> None:
        assert bump_version.verify_release("0.224.0", "0.215.0", _OK_CHANGELOG, _OK_INIT) == []

    def test_rollback_fails(self) -> None:
        failures = bump_version.verify_release("0.214.0", "0.215.0", _OK_CHANGELOG, _OK_INIT)
        assert any("版本回退" in f for f in failures), failures

    def test_same_version_fails(self) -> None:
        changelog = _OK_CHANGELOG.replace("0.224.0", "0.215.0")
        init = _OK_INIT.replace("0.224.0", "0.215.0")
        failures = bump_version.verify_release("0.215.0", "0.215.0", changelog, init)
        assert any("同版本无变更不算 bump" in f for f in failures), failures

    def test_changelog_top_entry_mismatch_fails(self) -> None:
        failures = bump_version.verify_release("0.224.0", "0.215.0", "# CHANGELOG\n## v0.223.0\n", _OK_INIT)
        assert any("顶部版本条目为 v0.223.0" in f for f in failures), failures

    def test_changelog_missing_entry_fails(self) -> None:
        failures = bump_version.verify_release("0.224.0", "0.215.0", "# CHANGELOG\n无版本条目\n", _OK_INIT)
        assert any("没有 `## vX.Y.Z` 版本条目" in f for f in failures), failures

    def test_changelog_file_missing_fails(self) -> None:
        failures = bump_version.verify_release("0.224.0", "0.215.0", None, _OK_INIT)
        assert any("CHANGELOG.md 不存在" in f for f in failures), failures

    def test_init_version_mismatch_fails(self) -> None:
        failures = bump_version.verify_release("0.224.0", "0.215.0", _OK_CHANGELOG, '__version__ = "0.223.0"\n')
        assert any("__version__=0.223.0" in f for f in failures), failures

    def test_init_missing_file_or_attr_fails(self) -> None:
        missing_file = bump_version.verify_release("0.224.0", "0.215.0", _OK_CHANGELOG, None)
        assert any("__init__.py 不存在" in f for f in missing_file), missing_file
        failures = bump_version.verify_release("0.224.0", "0.215.0", _OK_CHANGELOG, "# 无版本号\n")
        assert any("找不到 `__version__`" in f for f in failures), failures

    def test_invalid_repo_version_and_base_fail(self) -> None:
        failures = bump_version.verify_release("abc", "0.215.0", _OK_CHANGELOG, _OK_INIT)
        assert any("不是合法语义化版本" in f for f in failures), failures
        failures = bump_version.verify_release("0.224.0", "abc", _OK_CHANGELOG, _OK_INIT)
        assert any("基线版本" in f for f in failures), failures

    def test_multiple_failures_all_reported(self) -> None:
        """任一不满足才失败，但必须把全部原因一次打印出来（不藏着第二轮才报）。"""
        failures = bump_version.verify_release("0.214.0", "0.215.0", "# CHANGELOG\n", None)
        assert len(failures) >= 3, failures


# ──────────────────────────────────────────────────────────────
# 4. 文件系统层校验（verify_release_files，可指向临时仓库）
# ──────────────────────────────────────────────────────────────
def _make_repo(
    root: Path,
    repo_version: str = "0.224.0",
    changelog: str | None = "# CHANGELOG\n## v0.224.0 (2026-11-29)\n",
    init: str | None = '__version__ = "0.224.0"\n',
) -> Path:
    (root / "VERSION").write_text(repo_version + "\n", encoding="utf-8")
    if changelog is not None:
        (root / "CHANGELOG.md").write_text(changelog, encoding="utf-8")
    if init is not None:
        (root / "pilotstd").mkdir(parents=True, exist_ok=True)
        (root / "pilotstd" / "__init__.py").write_text(init, encoding="utf-8")
    return root


class TestVerifyReleaseFiles:
    def test_forward_jump_passes_from_files(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path)
        assert bump_version.verify_release_files(repo, "0.215.0") == []

    def test_rollback_fails_from_files(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, repo_version="0.214.0")
        assert any("版本回退" in f for f in bump_version.verify_release_files(repo, "0.215.0"))

    def test_changelog_missing_fails_from_files(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, changelog=None)
        assert any("CHANGELOG.md 不存在" in f for f in bump_version.verify_release_files(repo, "0.215.0"))

    def test_init_inconsistent_fails_from_files(self, tmp_path: Path) -> None:
        repo = _make_repo(tmp_path, init='__version__ = "0.223.0"\n')
        assert any("不一致" in f for f in bump_version.verify_release_files(repo, "0.215.0"))


# ──────────────────────────────────────────────────────────────
# 5. CLI：`version.py --release` 的 CI 契约（两行输出，可直接进 $GITHUB_OUTPUT）
# ──────────────────────────────────────────────────────────────
def _run_release_cli(base: str, messages: str) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["COMMIT_MSGS"] = messages
    env.pop("OVERRIDE_VERSION", None)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "version.py"), "--release", "--base", base],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )


class TestReleaseCli:
    def test_forward_jump_uses_repo_version(self) -> None:
        """真实事故形态：基线远小于仓库 VERSION → 输出仓库值，bumped=true。"""
        repo_version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        proc = _run_release_cli("0.0.1", "fix(x): 某修复")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == [f"version={repo_version}", "bumped=true"], proc.stdout

    def test_same_version_without_change_is_not_bumped(self) -> None:
        repo_version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        proc = _run_release_cli(repo_version, "docs: 只改文档")
        assert proc.returncode == 0, proc.stderr
        assert proc.stdout.splitlines() == [f"version={repo_version}", "bumped=false"], proc.stdout


# ──────────────────────────────────────────────────────────────
# 6. workflow 静态契约：CI 必须走上面的可测实现，而不是旧的严格相等
# ──────────────────────────────────────────────────────────────
class TestWorkflowContract:
    def test_bump_step_uses_authoritative_release_resolver(self) -> None:
        text = _ci_text()
        assert "python scripts/version.py --release --base" in text, (
            "version job 的 Bump 步骤必须用 --release（仓库 VERSION 前跳时以仓库为权威）"
        )
        assert 'OVERRIDE_VERSION: ${{ github.event.inputs.override_version }}' in text, (
            "workflow_dispatch 的人工指定版本必须仍生效"
        )

    def test_verify_step_uses_forward_bump_check(self) -> None:
        text = _ci_text()
        assert "Verify VERSION is a valid release (forward bump)" in text
        assert "python scripts/bump_version.py --check --base" in text, (
            "Verify 步骤必须用发布三要素校验（前跳合法），不得要求与按提交计算值严格相等"
        )
        assert "python scripts/bump_version.py --check\n" not in text, "旧的无 --base 严格相等校验不应再出现在 workflow"
