"""CI 流水线 P1/P2 优化回归（2027-01-02 CI 审计：A1/B1/C1/D1 的 P1、P2 部分）。

锁住以下行为（都来自 2027-01-02 审计 + 用户决定，见 docs/audits/evidence/2027-01-02-ci-pipeline-audit.md）：
1. **B1**：main push 只保留 main 独有职责（lint-fast + 全量后端 + 合并覆盖率 + version/build），
   不再重复 PR 已验的前端/GUI/E2E/安全/合规 fast 层；docs-only push 仍跑 repo-compliance；
   version 只等 main 独有 job，避免依赖被跳过导致发版被静默跳过；
2. **C1**：合并覆盖率只在 full 档计算；GUI 覆盖率与后端 full 并行，由 coverage-gate 合并并
   保留 51/58 与 handler 95/20 阈值；PR 默认 fast 档不再重跑 Linux GUI 覆盖率；
3. **P1**：Windows GUI 单元分片按历史耗时均衡（覆盖全部非 e2e 文件、互不重叠、负载接近），
   `-m "not e2e"` 让 e2e 只由 test-e2e 执行（原 --ignore-glob 对显式文件列表不生效）；
4. **P2**：Ruff/Mypy/G-038/Vulture 只在 lint-fast 单一执行；deep-gate 只跑治理守护；
   repo-compliance/test-backend 不再重复 Ruff/Vulture。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"
DEEP_GATE_YML = ROOT / ".github" / "workflows" / "deep-gate.yml"
# 2027-01-02 P1（B1）：PR 非文档、push 一律跳过的 fast 层任务共用条件（避免逐条重复超长行）
_PUSH_SKIP = "github.event_name != 'schedule' && github.event_name != 'push' && needs.scope.outputs.docs_only != 'true'"


def _load_script(name: str):
    """按文件路径加载 scripts/ 下脚本（scripts 不是包）。"""
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(CI_YML.read_text(encoding="utf-8"))


def _steps(workflow: dict, job: str) -> list[dict]:
    return workflow["jobs"][job]["steps"]


def _step(workflow: dict, job: str, name_part: str) -> dict:
    for step in _steps(workflow, job):
        if name_part in (step.get("name") or ""):
            return step
    raise AssertionError(f"{job} 缺少步骤: {name_part}")


def _all_runs(workflow: dict, job: str) -> str:
    return "\n".join(step.get("run") or "" for step in _steps(workflow, job))


def _all_names(workflow: dict, job: str) -> str:
    return "\n".join(step.get("name") or "" for step in _steps(workflow, job))


def test_schedule_still_skips_event_scoped_jobs(workflow: dict) -> None:
    """schedule 只跑 lint + 后端 full；事件范围/PR-only 任务都必须显式跳过（含新 coverage-gate）。"""
    expected_if = {
        "e2e-coverage": _PUSH_SKIP,
        "security-scan": _PUSH_SKIP,
        "test-frontend": _PUSH_SKIP,
        "test-e2e": _PUSH_SKIP,
        "frontend-e2e": _PUSH_SKIP,
        "test-gui-unit": _PUSH_SKIP,
        "test-gui-coverage": "github.event_name != 'schedule' && needs.scope.outputs.full_tier == 'true'",
        "repo-compliance": (
            "github.event_name != 'schedule' && github.event_name != 'workflow_dispatch' && "
            "(github.event_name != 'push' || needs.scope.outputs.docs_only == 'true')"
        ),
    }
    for job, expected in expected_if.items():
        assert workflow["jobs"][job].get("if") == expected, f"{job} 的 if 与预期不符"
    # schedule 下 test-backend/lint-fast 必须照常运行；coverage-gate 依赖的 GUI 覆盖率被跳过→也不运行
    assert "if" not in workflow["jobs"]["test-backend"], "test-backend 在定时任务里必须照常运行"
    assert "if" not in workflow["jobs"]["lint-fast"]
    assert "needs.test-gui-coverage.result == 'success'" in workflow["jobs"]["coverage-gate"]["if"]


def test_main_push_does_not_repeat_pr_fast_jobs(workflow: dict) -> None:
    """B1：main push 不再重复 PR 已验的 fast 层；保留 lint-fast + full 后端 + 覆盖率 + 发版。"""
    for job in ("test-frontend", "test-gui-unit", "test-e2e", "e2e-coverage", "frontend-e2e", "security-scan"):
        cond = workflow["jobs"][job].get("if") or ""
        assert "github.event_name != 'push'" in cond, f"{job} 在 main push 应跳过（PR 已验 fast 层）"
    repo_cond = workflow["jobs"]["repo-compliance"].get("if") or ""
    assert "github.event_name != 'push' || needs.scope.outputs.docs_only == 'true'" in repo_cond
    for job in ("lint-fast", "test-backend"):
        assert "if" not in workflow["jobs"][job], f"{job} 在 main push 必须照常运行"


def test_version_waits_only_for_main_unique_work(workflow: dict) -> None:
    """B1：version 不再依赖 push 时会被跳过的 fast job；否则发版会被静默跳过。"""
    version = workflow["jobs"]["version"]
    assert version["needs"] == ["scope", "lint-fast", "test-backend", "test-gui-coverage", "coverage-gate"]
    assert version["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    removed = ("test-frontend", "security-scan", "repo-compliance", "test-e2e", "test-gui-unit", "frontend-e2e")
    for job in removed:
        assert job not in version["needs"], f"version 不应再依赖 push 时跳过的 {job}"


def test_gui_coverage_runs_parallel_in_full_tier_only(workflow: dict) -> None:
    """C1：GUI 覆盖率只在 full 档运行、与后端并行（不再依赖 test-backend、不再下载后端数据）。"""
    job = workflow["jobs"]["test-gui-coverage"]
    assert job["needs"] == ["scope", "lint-fast"], "GUI 覆盖率必须与后端 full 并行，不能串行等待 test-backend"
    assert job.get("if") == "github.event_name != 'schedule' && needs.scope.outputs.full_tier == 'true'"
    assert "Download backend coverage" not in _all_names(workflow, "test-gui-coverage")
    run = _step(workflow, "test-gui-coverage", "Run GUI tests with xvfb")["run"]
    assert "tests/gui/" in run and "--cov=pilotstd" in run and "--cov-fail-under=0" in run
    assert "--cov-append" not in run, "不再向已下载的后端数据追加，避免与并行任务抢同一份 .coverage"
    upload = _step(workflow, "test-gui-coverage", "Upload GUI coverage data")
    assert upload["with"]["name"] == "gui-coverage-data"


def test_coverage_gate_merges_and_enforces_thresholds(workflow: dict) -> None:
    """C1：coverage-gate 合并两份数据并保留原 full 档阈值；只在 full 且两者成功时运行。"""
    job = workflow["jobs"]["coverage-gate"]
    assert job["needs"] == ["scope", "lint-fast", "test-backend", "test-gui-coverage"]
    cond = job.get("if") or ""
    for token in (
        "always()",
        "needs.scope.outputs.full_tier == 'true'",
        "needs.test-backend.result == 'success'",
        "needs.test-gui-coverage.result == 'success'",
    ):
        assert token in cond, f"coverage-gate if 缺少 {token}"
    assert _step(workflow, "coverage-gate", "Download backend coverage")["with"]["name"] == "coverage-data"
    assert _step(workflow, "coverage-gate", "Download GUI coverage")["with"]["name"] == "gui-coverage-data"
    combine = _step(workflow, "coverage-gate", "Combine coverage data")["run"]
    assert "coverage combine" in combine and "--fail-under=51" in combine
    handlers = _step(workflow, "coverage-gate", "GUI handler coverage thresholds")["run"]
    for token in ("--fail-under=95", "--fail-under=20", "--fail-under=58"):
        assert token in handlers, f"handler/overall 阈值缺少 {token}"


def test_static_checks_have_single_authority(workflow: dict) -> None:
    """P2：Ruff/Mypy/G-038/Vulture 只在 lint-fast 执行；deep-gate 只跑治理守护。"""
    lint = _all_runs(workflow, "lint-fast")
    assert "pip install ruff mypy vulture" in lint
    assert "python scripts/check_g_038_legacy_errors.py" in lint
    assert "python -m vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100" in lint
    repo_runs = _all_runs(workflow, "repo-compliance")
    assert "check_g_038_legacy_errors.py" not in repo_runs, "repo-compliance 不应重复 G-038"
    assert "G-038" not in _all_names(workflow, "repo-compliance")
    tb_names = _all_names(workflow, "test-backend")
    tb_runs = _all_runs(workflow, "test-backend")
    assert "Ruff check" not in tb_names and "Check dead Python code" not in tb_names
    assert "ruff check pilotstd/" not in tb_runs
    assert "vulture pilotstd/ docker/ tests/ scripts/ whitelist.py" not in tb_runs
    deep = DEEP_GATE_YML.read_text(encoding="utf-8")
    deep_doc = yaml.safe_load(deep)
    guard_run = next(
        step.get("run") or ""
        for step in deep_doc["jobs"]["deep-gate-check"]["steps"]
        if (step.get("name") or "").startswith("Run governance guards")
    )
    assert "bash scripts/check_all.sh --guards" in guard_run
    assert "--deep" not in guard_run, "deep-gate 的可执行命令不得含 --deep（静态检查已在 lint-fast 单一执行）"
    assert "pip install ruff" not in deep and "pip install vulture" not in deep


def test_gui_shards_cover_all_non_e2e_files_once() -> None:
    """P1：GUI 分片覆盖全部非 e2e 文件、互不重叠、按历史耗时接近均衡（不丢测/不重复）。"""
    shards = _load_script("ci_gui_shards")
    files = shards.gui_unit_files()
    expected = sorted(
        f"tests/gui/{p.name}"
        for p in (ROOT / "tests" / "gui").glob("test_*.py")
        if not p.name.startswith("test_e2e_")
    )
    assert files == expected, "分片清单必须等于 tests/gui 下全部非 e2e 测试文件"
    assert len(files) >= 100
    assert not any(Path(f).name.startswith("test_e2e_") for f in files)
    weights = shards.load_weights()
    assert weights, "历史耗时权重文件不得为空"
    assert all(Path(f).is_file() for f in files)
    buckets, totals = shards.assign(files, weights, 3)
    assert set(buckets) == {0, 1, 2}
    union = [f for group in buckets.values() for f in group]
    assert sorted(union) == sorted(files), "分片必须覆盖且仅覆盖全部文件一次"
    assert len(set(union)) == len(union), "同一文件不得出现在两个分片"
    assert min(totals.values()) > 0
    assert max(totals.values()) / min(totals.values()) <= 1.15, f"分片不均衡: {totals}"
    # 新文件缺权重时仍必须被分到某组（用中位数兜底），不能静默丢测
    extra = files + ["tests/gui/test_brand_new_file.py"]
    buckets2, _ = shards.assign(extra, weights, 3)
    assert any("tests/gui/test_brand_new_file.py" in g for g in buckets2.values())
    # 权重文件每个值都应为正数秒；0/负值会让均衡退化
    assert all(value > 0 for value in weights.values())


def test_gui_shard_workflow_wiring(workflow: dict) -> None:
    """P1：测试任务改用分片脚本 + -m "not e2e"；e2e 只由 test-e2e 跑；shard 0 仍带回归架构测试。"""
    run = _step(workflow, "test-gui-unit", "Run GUI unit tests")["run"]
    assert "scripts/ci_gui_shards.py --group ${{ matrix.group }} --groups 3" in run
    assert '-m "not e2e"' in run
    assert "test_regression_architecture.py" in run
    run_code = "\n".join(line for line in run.splitlines() if not line.lstrip().startswith("#"))
    assert "IndexOf" not in run_code and "--ignore-glob" not in run_code, "旧取模/失效的 ignore-glob 不应保留"
    assert "-m e2e" in _step(workflow, "test-e2e", "Run E2E tests")["run"]
