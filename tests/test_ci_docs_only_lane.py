"""文档-only 快速通道的回归测试（2027-01-02，CI 审计 P0）。

背景：纯文档合并此前也跑完整后端/GUI/E2E，一次 PR+main 约 30–34 分钟。P0 新增
``scripts/ci_change_scope.py`` 判定 docs_only，并让代码测试任务在纯文档时跳过。

本文件锁住三类风险：
1. **误判为文档**：代码/配置/脚本/工作流/测试路径、空变更、无法判定、改名互跨、
   ``ci:full`` 标签都必须回退全量；否则门禁会被静默绕过；
2. **必需检查消失**：``test-backend`` / ``repo-compliance`` / ``deep-gate-check`` 在纯文档时
   仍要运行并报绿；``test-frontend`` 允许 job 级跳过（GitHub 将 skipped 视为成功）；
3. **契约漂移**：scope job 的 outputs、各 job 的 needs/if、后端分层决议必须与 ci.yml 一致。
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"
DEEP_GATE_YML = ROOT / ".github" / "workflows" / "deep-gate.yml"
SCOPE = ROOT / "scripts" / "ci_change_scope.py"
ZERO_SHA = "0" * 40


def _load_scope():
    """按文件路径加载 scripts/ci_change_scope.py（scripts 不是包）。"""
    spec = importlib.util.spec_from_file_location("ci_change_scope", SCOPE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["ci_change_scope"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def scope():
    return _load_scope()


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(CI_YML.read_text(encoding="utf-8"))


def _git(repo: Path, *args: str) -> str:
    """在临时仓库执行 git；显式 utf-8 避免中文文件名在 Windows 下解码失败。"""
    proc = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    assert proc.returncode == 0, f"git {' '.join(args)} 失败: {proc.stderr}"
    return proc.stdout.strip()


def _commit(repo: Path, message: str) -> str:
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", message)
    return _git(repo, "rev-parse", "HEAD")


def _init_repo(tmp_path: Path) -> Path:
    """建一个含文档与代码的最小仓库，供 diff 范围与分类测试使用。"""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "CI Scope Test")
    _git(repo, "config", "user.email", "ci-scope@example.com")
    (repo / "README.md").write_text("base\n", encoding="utf-8")
    (repo / "docs").mkdir()
    (repo / "docs" / "guide.md").write_text("base\n", encoding="utf-8")
    (repo / "pilotstd").mkdir()
    (repo / "pilotstd" / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    _commit(repo, "init")
    return repo


# ── 1. 纯文档口径（路径分类） ──────────────────────────────────
@pytest.mark.parametrize(
    "path",
    [
        "docs/plans/x.md",
        "docs/audits/evidence/a.txt",
        "docs/a.png",
        "CHANGELOG.md",
        "README.md",
        "AGENTS.md",
        "docs/README",
    ],
)
def test_docs_only_paths(scope, path: str) -> None:
    assert scope.is_docs_only_path(path) is True, path


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        ".github/PULL_REQUEST_TEMPLATE.md",
        "web/README.md",
        "tests/README.md",
        "scripts/ci_change_scope.py",
        "VERSION",
        "docsx/a.md",
        "docs",
        "pilotstd/app.py",
        "CHANGELOG",
    ],
)
def test_non_docs_paths(scope, path: str) -> None:
    """工作流/配置/脚本/测试/子目录 md 与 VERSION 一律不算纯文档（保守）。"""
    assert scope.is_docs_only_path(path) is False, path


def test_empty_or_mixed_change_is_not_docs_only(scope) -> None:
    assert scope.classify_paths([]) == (False, [])
    docs_only, non_docs = scope.classify_paths(["docs/a.md", "pilotstd/app.py"])
    assert docs_only is False and non_docs == ["pilotstd/app.py"]


# ── 2. git 范围：push / PR / 失败回退 ─────────────────────────
def test_push_docs_only_detected(scope, tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "docs" / "guide.md").write_text("changed\n", encoding="utf-8")
    (repo / "CHANGELOG.md").write_text("entry\n", encoding="utf-8")
    head = _commit(repo, "docs: update guide")
    docs_only, reason, files = scope.detect_docs_only("push", base, head, "", repo)
    assert docs_only is True, reason
    assert sorted(files) == ["CHANGELOG.md", "docs/guide.md"]


def test_push_code_change_is_full(scope, tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "pilotstd" / "app.py").write_text("VALUE = 2\n", encoding="utf-8")
    (repo / "docs" / "guide.md").write_text("changed\n", encoding="utf-8")
    head = _commit(repo, "feat: change code")
    docs_only, reason, _ = scope.detect_docs_only("push", base, head, "", repo)
    assert docs_only is False and "非文档" in reason


def test_ci_full_label_forces_full(scope, tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "docs" / "guide.md").write_text("changed\n", encoding="utf-8")
    head = _commit(repo, "docs: update guide")
    docs_only, reason, _ = scope.detect_docs_only("pull_request", base, head, "ci:full", repo)
    assert docs_only is False and "ci:full" in reason


def test_github_managed_markdown_is_not_docs_only(scope, tmp_path: Path) -> None:
    """.github/ 下的 md 可能改变工作流/PR 行为，不在纯文档口径内。"""
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / ".github").mkdir()
    (repo / ".github" / "PULL_REQUEST_TEMPLATE.md").write_text("template\n", encoding="utf-8")
    head = _commit(repo, "chore: template")
    docs_only, reason, _ = scope.detect_docs_only("push", base, head, "", repo)
    assert docs_only is False and "非文档" in reason


def test_rename_between_docs_and_code_is_full(scope, tmp_path: Path) -> None:
    """--no-renames 让改名同时列出旧/新路径，文档→代码改名不会被误判为纯文档。"""
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "scripts").mkdir()
    _git(repo, "mv", "docs/guide.md", "scripts/guide.md")
    head = _commit(repo, "chore: move doc into scripts")
    docs_only, _, files = scope.detect_docs_only("push", base, head, "", repo)
    assert docs_only is False
    assert "scripts/guide.md" in files


def test_pr_uses_three_dot_diff(scope, tmp_path: Path) -> None:
    """PR 用三点（merge-base→head）：目标分支后续的代码提交不算进 PR 的文档-only 判定。"""
    repo = _init_repo(tmp_path)
    base0 = _git(repo, "rev-parse", "HEAD")
    default_branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / "docs" / "guide.md").write_text("docs only\n", encoding="utf-8")
    feature_head = _commit(repo, "docs: update guide")
    _git(repo, "checkout", "-q", default_branch)
    (repo / "pilotstd" / "app.py").write_text("VALUE = 3\n", encoding="utf-8")
    base_advanced = _commit(repo, "feat: advance main")
    assert base_advanced != base0
    docs_only, reason, files = scope.detect_docs_only("pull_request", base_advanced, feature_head, "", repo)
    assert docs_only is True, reason
    assert files == ["docs/guide.md"]
    # 对照：同一对 sha 用 push 两点会把目标分支的代码变更算进来，因此不会误判纯文档
    push_only, _, _ = scope.detect_docs_only("push", base_advanced, feature_head, "", repo)
    assert push_only is False


def test_unresolved_or_empty_range_falls_back_full(scope, tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    head = _git(repo, "rev-parse", "HEAD")
    # 新分支/首次推送的 before 是全零 sha；空范围（同一 sha）也不能当作纯文档
    assert scope.detect_docs_only("push", ZERO_SHA, head, "", repo)[0] is False
    assert scope.detect_docs_only("push", head, head, "", repo)[0] is False
    assert scope.detect_docs_only("push", "deadbeef" * 5, head, "", repo)[0] is False
    # schedule/dispatch 没有事件级 base/head，一律全量
    assert scope.detect_docs_only("schedule", "", "", "", repo)[0] is False
    assert scope.detect_docs_only("workflow_dispatch", "", "", "", repo)[0] is False


def test_cli_writes_github_output(scope, tmp_path: Path) -> None:
    """CI 通过 GITHUB_OUTPUT 读取 docs_only；失败时也必须写 false 并退出 0（回退全量）。"""
    repo = _init_repo(tmp_path)
    base = _git(repo, "rev-parse", "HEAD")
    (repo / "docs" / "guide.md").write_text("changed\n", encoding="utf-8")
    head = _commit(repo, "docs: update guide")
    out = tmp_path / "gh-output.txt"
    env = dict(os.environ, GITHUB_OUTPUT=str(out), GITHUB_EVENT_NAME="push")
    proc = subprocess.run(
        [sys.executable, str(SCOPE), "--event", "push", "--base", base, "--head", head],
        cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc.returncode == 0, proc.stderr
    assert "docs_only=true" in out.read_text(encoding="utf-8")
    assert "full_tier=false" in out.read_text(encoding="utf-8")
    assert "changed_count=1" in out.read_text(encoding="utf-8")

    bad_out = tmp_path / "gh-output-bad.txt"
    env_bad = dict(os.environ, GITHUB_OUTPUT=str(bad_out))
    proc_bad = subprocess.run(
        [sys.executable, str(SCOPE), "--event", "push", "--base", "not-a-sha", "--head", head],
        cwd=repo, env=env_bad, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert proc_bad.returncode == 0, proc_bad.stderr
    assert "docs_only=false" in bad_out.read_text(encoding="utf-8")
    assert "full_tier=true" in bad_out.read_text(encoding="utf-8")


def test_full_tier_flags(scope) -> None:
    """full_tier（P1）：PR 默认 fast、ci:full 才 full；文档-only 永不算 full；其余事件 full。"""
    assert scope.detect_full_tier("pull_request", False, "") is False
    assert scope.detect_full_tier("pull_request", False, "ci:full") is True
    assert scope.detect_full_tier("push", False, "") is True
    assert scope.detect_full_tier("schedule", False, "") is True
    assert scope.detect_full_tier("workflow_dispatch", False, "") is True
    # 文档-only 即使 push/schedule 也只是 fast 档；加 ci:full 时 docs_only 本身为 false
    assert scope.detect_full_tier("push", True, "") is False
    assert scope.detect_full_tier("pull_request", True, "ci:full") is False


# ── 3. ci.yml 契约 ───────────────────────────────────────────
def _resolve_tier_run(workflow: dict) -> str:
    for step in workflow["jobs"]["test-backend"]["steps"]:
        if "Resolve test tier" in (step.get("name") or ""):
            return step["run"]
    raise AssertionError("test-backend 缺少 Resolve test tier")


def test_scope_job_wired(workflow: dict) -> None:
    """scope 必须是首个 job（无运行条件、始终产出 docs_only），且跑 ci_change_scope.py。"""
    assert tuple(workflow["jobs"])[0] == "scope"
    job = workflow["jobs"]["scope"]
    assert job["name"] == "change-scope"
    assert job.get("if") is None, "scope 必须每个事件都运行，不能跳过"
    assert job["outputs"]["docs_only"] == "${{ steps.scope.outputs.docs_only }}"
    assert job["outputs"]["full_tier"] == "${{ steps.scope.outputs.full_tier }}"
    runs = "\n".join((step.get("run") or "") for step in job["steps"])
    assert "scripts/ci_change_scope.py" in runs
    checkout = next(step for step in job["steps"] if "actions/checkout" in (step.get("uses") or ""))
    assert checkout["with"]["fetch-depth"] == 0, "三点/两点 diff 需要完整历史"


def test_heavy_jobs_skip_on_docs_only(workflow: dict) -> None:
    """文档-only 时跳过代码测试任务；GUI 覆盖率按 full_tier 跳过（PR 默认档也跳过）。"""
    heavy = (
        "test-gui-unit", "test-e2e", "e2e-coverage", "frontend-e2e", "security-scan", "test-frontend",
    )
    for job in heavy:
        cond = workflow["jobs"][job].get("if") or ""
        assert "needs.scope.outputs.docs_only != 'true'" in cond, f"{job} 缺少 docs_only 跳过条件"
        assert "scope" in workflow["jobs"][job]["needs"], f"{job} 未声明 needs scope"
        assert "github.event_name != 'schedule'" in cond, f"{job} 丢失 schedule 跳过条件"
    cov = workflow["jobs"]["test-gui-coverage"]
    assert "needs.scope.outputs.full_tier == 'true'" in (cov.get("if") or "")
    assert "scope" in cov["needs"]


def test_required_core_jobs_run_on_docs_only(workflow: dict) -> None:
    """必需 job 在文档-only 时照常运行：test-backend 跑 fast；repo-compliance 保留 docs-only push。"""
    assert "docs_only" not in (workflow["jobs"]["test-backend"].get("if") or "")
    assert workflow["jobs"]["test-backend"]["needs"] == ["scope", "lint-fast"]
    repo_cond = workflow["jobs"]["repo-compliance"].get("if") or ""
    assert "(github.event_name != 'push' || needs.scope.outputs.docs_only == 'true')" in repo_cond
    assert workflow["jobs"]["repo-compliance"]["needs"] == ["scope", "lint-fast"]
    # deep-gate 是独立 workflow（PR 总是运行），不参与文档-only 跳过
    deep = yaml.safe_load(DEEP_GATE_YML.read_text(encoding="utf-8"))
    assert "docs_only" not in (deep["jobs"]["deep-gate-check"].get("if") or "")


def test_test_backend_runs_fast_tier_for_docs_only(workflow: dict) -> None:
    """文档-only（含 push main）后端只跑 fast 档；ci:full 仍强制全量。"""
    run = _resolve_tier_run(workflow)
    assert "needs.scope.outputs.docs_only" in run
    assert 'docs_only }}" = "true"' in run
    assert run.find("docs_only") < run.find("ci:full"), "docs_only 判定必须先于 PR/ci:full 分支"
    assert '"tier=fast"' in run and '"tier=full"' in run
    assert "ci:full" in run and "pull_request" in run and "github.event_name" in run
