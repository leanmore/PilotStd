"""CI 提速分层的静态契约（2026-11-29，lane ci-speed）。

背景：``test-backend`` 全量约 18 分钟，PR 反馈等不起。本次改造把它拆成 fast（PR 必跑，
≤6min）与 full（main push / 每日定时 / PR ``ci:full`` 标签）两层，并补缓存/可观测性。
分层最容易出的事故有两类，本文件把它们钉成回归：

1. **靠改名/砍门禁"提速"**：分支保护的必需 check 依赖 job 名，``test-backend`` 一旦改名或
   去掉 ``--cov-fail-under=45`` / G-034，分支保护就会静默失效 —— 这里锁死 job 名集合与
   full 层的门禁参数；
2. **两处清单漂移**：CI 的 ``--ignore`` 集与 ``scripts/ci_test_tiers.py`` 的常量各写一份，
   漂移的后果是 fast 层收集到需要 PyQt6 的文件（Linux 红）或 full 层静默少跑 —— 这里逐项比对。

另外覆盖 ``scripts/ci_timing_summary.py`` 的解析/渲染纯函数：它是 step summary 的唯一数据源，
解析错会让"耗时优化"变成盲飞。
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"


def _load_script(name: str):
    """按文件路径加载 scripts/ 下的脚本（scripts 不是包，不能 import）。"""
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader, f"无法加载 {path}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tiers():
    return _load_script("ci_test_tiers")


@pytest.fixture(scope="module")
def timing():
    return _load_script("ci_timing_summary")


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(CI_YML.read_text(encoding="utf-8"))


def _events(workflow: dict) -> dict:
    """``on:`` 在 YAML 1.1 里可能被解析成布尔 True。"""
    return workflow.get(True) or workflow.get("on") or {}


def _step(workflow: dict, job: str, name_part: str) -> dict:
    for step in workflow["jobs"][job]["steps"]:
        if name_part in (step.get("name") or ""):
            return step
    raise AssertionError(f"{job} 缺少步骤: {name_part}")


def _step_index(workflow: dict, job: str, name_part: str) -> int:
    for index, step in enumerate(workflow["jobs"][job]["steps"]):
        if name_part in (step.get("name") or ""):
            return index
    raise AssertionError(f"{job} 缺少步骤: {name_part}")


def _code_only(run: str) -> str:
    """去掉注释行（注释里会出现反例说明，不能当成真实参数）。"""
    return "\n".join(line for line in run.splitlines() if not line.lstrip().startswith("#"))


def _extract_ignores(run: str) -> set[str]:
    """抽取 run 文本里的 --ignore / --ignore-glob 值（去掉行尾续行符与数组收尾括号）。"""
    found: set[str] = set()
    for line in run.splitlines():
        for match in re.finditer(r'--ignore(?:-glob)?=(?:"([^"]+)"|([^\s)\]\\]+))', line):
            found.add(next(g for g in match.groups() if g))
    return found


# ────────────────────────────────────────────────────────────────
# 1. 必需 check 名不变（分支保护依赖 job 名）
# ────────────────────────────────────────────────────────────────
EXPECTED_JOBS = (
    "scope",
    "lint-fast",
    "test-backend",
    "test-gui-coverage",
    "e2e-coverage",
    "security-scan",
    "test-frontend",
    "test-e2e",
    "frontend-e2e",
    "test-gui-unit",
    "repo-compliance",
    "version",
    "docker",
    "exe",
)


def test_required_check_job_names_unchanged(workflow: dict) -> None:
    """job 集合与顺序不得变：分支保护的必需 check 名来自 job id，改名=保护静默失效。"""
    assert tuple(workflow["jobs"]) == EXPECTED_JOBS
    # test-backend 显式 name 若被改为别名，check-run 名称同样会变，故必须没有 name 覆盖。
    assert "name" not in workflow["jobs"]["test-backend"]


# ────────────────────────────────────────────────────────────────
# 2. 分层真实落地 + full 层门禁强度不降
# ────────────────────────────────────────────────────────────────
def test_pr_fast_tier_wired(workflow: dict) -> None:
    """PR 默认层必须真的走 scripts/ci_test_tiers.py 的 fast 清单，且打 ci:full 可切全量。"""
    resolve = _step(workflow, "test-backend", "Resolve test tier")
    run = resolve["run"]
    assert "ci:full" in run, "必须支持用 ci:full 标签在合并前跑全量"
    assert "pull_request" in run and "github.event_name" in run
    run_step = _step(workflow, "test-backend", "Run backend tests")
    assert "scripts/ci_test_tiers.py --tier fast" in run_step["run"]
    assert "-lt 50" in run_step["run"], "fast 清单异常时必须显式失败，不得退化成无参运行"


def test_full_tier_keeps_coverage_gate(workflow: dict) -> None:
    """full 层必须保留改造前的覆盖率阻断（--cov-fail-under=45 + G-034），分层不得降强度。"""
    run = _step(workflow, "test-backend", "Run backend tests")["run"]
    assert "--cov-fail-under=45" in run
    assert "tests/" in run
    assert "-n auto" in run, "xdist 并行必须保留（分片/并行是提速手段，不是砍执行）"
    g034 = _step(workflow, "test-backend", "G-034")
    assert "steps.tier.outputs.tier == 'full'" == g034.get("if"), (
        "G-034 覆盖率阈值只能在 full 层断言：fast 是子集，用全量阈值判它属结构性假红"
    )


def test_fast_tier_does_not_assert_coverage_threshold(workflow: dict) -> None:
    """fast 分支不得带覆盖率：子集覆盖率必然低于全量阈值（结构性假红），且 cov 插桩吃掉 PR 预算。"""
    run = _code_only(_step(workflow, "test-backend", "Run backend tests")["run"])
    fast_branch = run.split("else", 1)[0]
    assert "--cov" not in fast_branch
    assert "--cov-fail-under" not in fast_branch
    # 覆盖率产物只在 full 层产出，GUI 合并作业按 job output 判断是否下载
    assert _step(workflow, "test-backend", "Upload coverage data").get("if") == ("steps.tier.outputs.tier == 'full'")
    assert workflow["jobs"]["test-backend"]["outputs"]["tier"] == "${{ steps.tier.outputs.tier }}"
    download = _step(workflow, "test-gui-coverage", "Download backend coverage")
    assert download.get("if") == "needs.test-backend.outputs.tier == 'full'"


def test_full_tier_collects_coverage_and_fast_skips_collection_step(workflow: dict) -> None:
    """full 层必须带 --cov（阈值依赖它）；fast 层的 fail-fast collect 步骤可省（pytest 自身即暴露）。"""
    run = _code_only(_step(workflow, "test-backend", "Run backend tests")["run"])
    full_branch = run.split("else", 1)[1]
    assert "--cov=pilotstd" in full_branch and "--cov-report=xml" in full_branch
    assert _step(workflow, "test-backend", "Backend test collection").get("if") == ("steps.tier.outputs.tier == 'full'")


def test_tier_contract_step_exists(workflow: dict) -> None:
    """分层静态契约（--check）必须在装依赖前 fail-fast。"""
    check_index = _step_index(workflow, "test-backend", "Tier contract check")
    install_index = _step_index(workflow, "test-backend", "Install dependencies")
    assert check_index < install_index
    assert "scripts/ci_test_tiers.py --check" in _step(workflow, "test-backend", "Tier contract check")["run"]


# ────────────────────────────────────────────────────────────────
# 3. ci.yml 的 --ignore 集 == scripts/ci_test_tiers.py 常量
# ────────────────────────────────────────────────────────────────
def test_ci_ignore_set_matches_tier_module(workflow: dict, tiers) -> None:
    """两处忽略集必须逐项一致；漂移会让 fast 层收集到 PyQt6 依赖文件（Linux 红）。"""
    found: set[str] = set()
    for name_part in ("Run backend tests", "Backend test collection"):
        found |= _extract_ignores(_step(workflow, "test-backend", name_part)["run"])
    expected = set(tiers.IGNORED_FILES) | set(tiers.IGNORED_DIRS) | set(tiers.IGNORED_GLOBS)
    assert found == expected, (
        f"ci.yml 忽略集与 ci_test_tiers 常量不一致：\n"
        f"  仅 ci.yml: {sorted(found - expected)}\n"
        f"  仅脚本: {sorted(expected - found)}"
    )


def test_deselected_nodeids_kept_in_both_tiers(workflow: dict) -> None:
    """两条 --deselect 是既有平台性豁免，两层都必须保留（改造前口径）。"""
    run = _step(workflow, "test-backend", "Run backend tests")["run"]
    assert "tests/test_core.py::TestFileUtils::test_safe_move_and_copy" in run
    assert "tests/test_cli.py::TestCLIMove::test_cmd_move" in run


# ────────────────────────────────────────────────────────────────
# 4. 触发/并发：定时跑 full，且不得 cancel 发布 run
# ────────────────────────────────────────────────────────────────
def test_schedule_runs_full_backend(workflow: dict) -> None:
    """每日定时必须存在且真正跑 full 后端层（否则 fast 层的全量缺口无人补）。"""
    schedule = _events(workflow).get("schedule")
    assert schedule, "缺少 schedule 触发：fast 只在 PR 跑，全量需要定时补覆盖"
    assert any("cron" in entry for entry in schedule)
    assert "if" not in workflow["jobs"]["test-backend"], "test-backend 在定时任务里必须照常运行"


def test_schedule_skips_event_scoped_jobs(workflow: dict) -> None:
    """定时任务只跑 lint+后端 full；依赖 push/PR 事件范围的作业必须显式跳过（否则假红）。"""
    skipped = (
        "test-gui-coverage",
        "e2e-coverage",
        "security-scan",
        "test-frontend",
        "test-e2e",
        "frontend-e2e",
        "test-gui-unit",
        "repo-compliance",
    )
    for job in skipped:
        expected = "github.event_name != 'schedule'"
        if job == "repo-compliance":
            # 手动dispatch是schedule等价的full测试复验，没有push/PR范围字段，也必须跳过范围型合规作业。
            expected = "github.event_name != 'schedule' && github.event_name != 'workflow_dispatch'"
        else:
            # 2027-01-02 文档-only 快速通道：这些任务在纯文档 PR 也跳过（skipped 视为成功）。
            expected += " && needs.scope.outputs.docs_only != 'true'"
        assert workflow["jobs"][job].get("if") == expected, (
            f"{job} 在 schedule 下必须跳过：其输入来自 push/PR 事件字段"
        )


def test_concurrency_isolates_schedule_from_release(workflow: dict) -> None:
    """并发组必须并入事件类型：schedule 与 main push 同 ref，共组会 cancel 发布 run。"""
    group = workflow["concurrency"]["group"]
    assert "github.event_name" in group
    assert "github.ref" in group
    assert workflow["concurrency"]["cancel-in-progress"] is True


# ────────────────────────────────────────────────────────────────
# 5. 缓存 / 可观测性接线
# ────────────────────────────────────────────────────────────────
def test_pip_cache_key_covers_installed_requirement_files(workflow: dict) -> None:
    """test-backend 的 pip 缓存键必须覆盖它真正安装的 requirements（否则依赖变更不刷新）。"""
    setup = _step(workflow, "test-backend", "Setup Python")
    cache_path = setup["with"]["cache-dependency-path"]
    assert "docker/requirements-docker.txt" in cache_path
    assert "requirements-dev.txt" in cache_path
    assert "pyproject.toml" in cache_path


def test_frontend_e2e_gets_pip_and_pnpm_cache(workflow: dict) -> None:
    """frontend-e2e 原先两头都冷装；现在必须同时有 pip 缓存与 pnpm store 缓存。"""
    setup_python = _step(workflow, "frontend-e2e", "Set up Python")
    assert setup_python["with"].get("cache") == "pip"
    setup_node = _step(workflow, "frontend-e2e", "Set up Node.js")
    assert setup_node["with"].get("cache") == "pnpm"
    assert "web/pnpm-lock.yaml" in setup_node["with"]["cache-dependency-path"]
    # setup-node 的 pnpm 缓存要求 pnpm 已安装，顺序不能反
    assert _step_index(workflow, "frontend-e2e", "Install pnpm") < _step_index(
        workflow, "frontend-e2e", "Set up Node.js"
    )


def test_docker_job_caches_pnpm_store(workflow: dict) -> None:
    """docker 作业的 `pnpm install` 也要吃 store 缓存（发布路径唯一的前端构建成本）。"""
    setup_node = _step(workflow, "docker", "Setup Node.js")
    assert setup_node["with"].get("cache") == "pnpm"
    assert _step_index(workflow, "docker", "Install pnpm") < _step_index(workflow, "docker", "Setup Node.js")


def test_backend_observability_wired(workflow: dict) -> None:
    """慢测试 top20 必须进日志，并且阶段耗时/预算判定必须写 step summary（always）。"""
    run = _step(workflow, "test-backend", "Run backend tests")["run"]
    assert "--durations=20" in run
    report = _step(workflow, "test-backend", "Test timing report")
    assert report.get("if") == "always()"
    assert "ci_timing_summary.py summary" in report["run"]
    assert "--budget-seconds 360" in report["run"]


def test_job_has_timeout(workflow: dict) -> None:
    """后端全量层需要兜底超时（改造前无 timeout，挂死会占 6h 默认上限）。"""
    assert workflow["jobs"]["test-backend"]["timeout-minutes"] == 35


# ────────────────────────────────────────────────────────────────
# 6. fast 分层自身不变量
# ────────────────────────────────────────────────────────────────
def test_tier_module_contract_passes(tiers) -> None:
    assert tiers.verify() == []


def test_fast_is_strict_subset_of_full(tiers) -> None:
    fast = set(tiers.fast_files())
    full = set(tiers.full_files())
    assert fast, "fast 层不得为空"
    assert fast <= full
    assert len(fast) < len(full), "fast 必须是真的子集，不能退化成 full"
    assert len(fast) <= tiers.FAST_MAX_FILES


def test_fast_excludes_gui_and_ci_ignored(tiers) -> None:
    """fast 层不得包含 GUI/CI 忽略文件（Linux 后端作业不装 PyQt6，收集即红）。"""
    for rel in tiers.fast_files():
        assert not rel.startswith("tests/gui/")
        assert rel not in tiers.IGNORED_FILES
        assert "test_ui" not in rel, f"fast 层混入 UI 测试: {rel}"
        assert (ROOT / rel).is_file(), f"fast 层引用不存在的文件: {rel}"


def test_required_anchors_remain_in_fast(tiers) -> None:
    """高风险模块锚点必须留在 fast：分层不得静默削减关键回归的 PR 覆盖。"""
    fast = set(tiers.fast_files())
    for rel in tiers.REQUIRED_FAST_FILES:
        assert rel in fast, f"关键回归被移出 fast: {rel}"


def test_budget_is_documented_in_module(tiers) -> None:
    """fast 预算必须显式写死（≤6min），防止后续"顺手放宽"变成隐性变慢。"""
    assert tiers.FAST_BUDGET_SECONDS == 360
    assert all(group.rationale for group in tiers.GROUPS), "每个分组必须写明入选依据"


# ────────────────────────────────────────────────────────────────
# 7. ci_timing_summary 纯函数（step summary 的唯一数据源）
# ────────────────────────────────────────────────────────────────
def test_phase_mark_and_durations(timing, tmp_path: Path) -> None:
    phase_file = tmp_path / "phases.tsv"
    timing.mark("job start", phase_file, now=100)
    timing.mark("deps", phase_file, now=130)
    timing.mark("pytest", phase_file, now=200)
    phases = timing.read_phases(phase_file)
    assert phases == [(100, "job start"), (130, "deps"), (200, "pytest")]
    assert timing.phase_durations(phases) == [("job start → deps", 30), ("deps → pytest", 70)]


def test_parse_junit_orders_slow_tests(timing, tmp_path: Path) -> None:
    junit = tmp_path / "report.xml"
    junit.write_text(
        "<?xml version='1.0'?><testsuites><testsuite tests='3' failures='1' errors='0' "
        "skipped='1' time='12.5'>"
        "<testcase classname='tests.test_a' name='test_fast' time='0.1'/>"
        "<testcase classname='tests.test_b' name='test_slow' time='9.0'/>"
        "<testcase classname='tests.unit.core.test_c' name='test_mid' time='3.4'>"
        "<failure message='boom'/></testcase>"
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    report = timing.parse_junit(junit)
    assert "error" not in report
    assert (report["tests"], report["failures"], report["skipped"]) == (3, 1, 1)
    assert report["seconds"] == pytest.approx(12.5)
    assert report["slow"][0][1].endswith("test_slow"), "慢测试必须按耗时降序"
    assert set(dict(report["by_group"])) == {"tests/test_a", "tests/test_b", "tests/unit"}


def test_render_summary_reports_budget(timing, tmp_path: Path) -> None:
    junit = tmp_path / "report.xml"
    junit.write_text(
        "<?xml version='1.0'?><testsuites><testsuite tests='1' failures='0' errors='0' "
        "skipped='0' time='200.0'><testcase classname='tests.test_a' name='t' time='200.0'/>"
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    phase_file = tmp_path / "phases.tsv"
    timing.mark("job start", phase_file, now=0)
    timing.mark("pytest", phase_file, now=150)
    text = timing.render_summary(tier="fast", junit=junit, phases=timing.read_phases(phase_file), budget_seconds=360)
    assert "fast 预算" in text
    assert "200.0s" in text
    assert "慢测试 top 20" in text


def test_render_summary_survives_missing_junit(timing, tmp_path: Path) -> None:
    """junit 缺失（collection/覆盖率阈值失败）时报告仍要能出，且不抛异常。"""
    text = timing.render_summary(tier="full", junit=tmp_path / "missing.xml", phases=[], budget_seconds=360)
    assert "junit 报告不可读" in text


def test_gui_coverage_threshold_is_tier_conditional() -> None:
    """fast 层没有后端 coverage 产物 → GUI 覆盖率不得按全量 51% 阈值判红。"""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    text = (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    gui = text[text.find("test-gui-coverage:") :]
    gui = gui[: gui.find("e2e-coverage:")]
    assert "needs.test-backend.outputs.tier" in gui, "GUI 覆盖率必须按分层条件化"
    assert "--cov-fail-under=$COV_FAIL_UNDER" in gui
    assert "--fail-under=$COV_REPORT_FAIL" in gui
    assert "COV_FAIL_UNDER=51" in gui


# ────────────────────────────────────────────────────────────────
# 8. CI 失败可取证（2026-12-01，lane ci-failure-forensics）
#    历史失败 run 的注解只有测试名、没有断言内容 → 无法定位；这里锁死
#    「junit 固定文件名 + always 上传 artifact + 注解带 file/line 与消息」。
# ────────────────────────────────────────────────────────────────
def test_backend_junit_reports_are_named_and_uploaded_always(workflow: dict) -> None:
    """首跑/重跑 junit 落固定文件名，并总是上传为 `pytest-junit-failures` artifact。"""
    run = _step(workflow, "test-backend", "Run backend tests")["run"]
    assert "--junitxml=/tmp/junit-full.xml" in run
    retry = _step(workflow, "test-backend", "Retry failed backend tests once")["run"]
    assert "--junitxml=/tmp/junit-retry.xml" in retry
    upload = _step(workflow, "test-backend", "Upload pytest junit reports")
    assert upload.get("if") == "always()", "junit 上传必须 always（失败 run 才能取下报告）"
    assert upload["with"]["name"] == "pytest-junit-failures"
    paths = upload["with"]["path"]
    assert "/tmp/junit-full.xml" in paths and "/tmp/junit-retry.xml" in paths
    assert upload["with"]["if-no-files-found"] == "ignore", "报告不存在时跳过上传，不把 job 弄红"
    # 上传必须在恢复网络之后：iptables 阻断窗口内 artifact 服务不可达（实测
    # `Failed to CreateArtifact: ECONNREFUSED` 会把绿 job 判红，run 46462265574）
    assert _step_index(workflow, "test-backend", "Upload pytest junit reports") > _step_index(
        workflow, "test-backend", "Restore network"
    ), "junit 上传必须排在 Restore network 之后（阻断窗口内 artifact 服务不可达）"
    # 摘要/耗时报告读同一份首跑报告，避免多处路径各自漂移
    assert "/tmp/junit-full.xml" in _step(workflow, "test-backend", "Test timing report")["run"]


def test_backend_summary_annotates_failure_message_with_location(workflow: dict) -> None:
    """失败注解必须带 file/line 与断言首行（历史注解只有测试名，无法定位）。"""
    summary = _step(workflow, "test-backend", "Backend failures summary")
    run = summary["run"]
    assert "failure_details" in run, "必须复用 scripts/ci_failed_nodes.failure_details 解析消息"
    assert "format_annotation" in run
    assert "MAX_ANNOTATIONS = 20" in run, "注解必须限流（一次失败很多时不刷屏）"
    assert "RETRY_OUTCOME" in (summary.get("env") or {}), "摘要必须区分 flake 与真失败"


# ────────────────────────────────────────────────────────────────
# 9. exe 发布形态：默认 onefile 发布 + onedir 调试（2026-12-03，v0.260.0）
#    v0.259.0 Release exe 启动即 `ModuleNotFoundError: _builders_monitor`：CI 未
#    `pip install -e .`（collect_submodules 隔离子进程 import 失败 → []）、spec 路径
#    注入错目录、动态模块裸奔。这里锁死四道防线：
#      ① 构建前 `pip install -e .`；② 构建期 spec 自证 + verify_win_bundle 产物 PYZ 断言；
#      ③ 产物 --selfcheck（退出码 + JSON 报告）；④ 发布 zip 根目录只有一个 exe，
#       onedir 仅作调试 artifact，绝不进 Release。
# ────────────────────────────────────────────────────────────────
def test_exe_job_installs_project_before_build(workflow: dict) -> None:
    """CI exe job 必须 `pip install -e .`（collect_submodules 隔离子进程需要已安装的包）。"""
    install = _step(workflow, "exe", "Install dependencies")
    assert "pip install -e ." in install["run"]
    assert "requirements-win.txt" in install["run"]
    assert "pyinstaller" in install["run"]


def test_exe_builds_onefile_and_verifies_pyz(workflow: dict) -> None:
    """默认 onefile 构建 → 产物 PYZ 14/14 断言 → selfcheck；onedir 只是调试分支。"""
    build = _step(workflow, "exe", "Build onefile with PyInstaller")
    assert "desktop/PilotStd.spec" in build["run"]
    assert "--noconfirm" in build["run"] and "--clean" in build["run"]

    verify = _step(workflow, "exe", "Verify onefile PYZ")
    assert "scripts/verify_win_bundle.py" in verify["run"]
    assert "dist/PilotStd.exe" in verify["run"], "必须对 **onefile exe** 做 PYZ 断言"
    assert "--expect-builders 14" in verify["run"]

    selfcheck = _step(workflow, "exe", "Run packaged selfcheck")
    assert "--selfcheck" in selfcheck["run"] and "--report" in selfcheck["run"]
    assert "selfcheck.json" in selfcheck["run"]
    assert "ExitCode" in selfcheck["run"], "windowed exe 以退出码为判据"
    assert "ConvertFrom-Json" in selfcheck["run"], "必须校验 JSON 报告 ok 字段"


def test_exe_packages_onefile_zip_with_root_exe(workflow: dict) -> None:
    """发布 zip 根目录只有一个 `PilotStd.exe`（用户要求单文件发布物）。"""
    package = _step(workflow, "exe", "Package onefile zip")
    assert package.get("shell") == "pwsh", "Compress-Archive 必须在 PowerShell 步骤执行"
    run = package["run"]
    assert "Compress-Archive" in run
    assert "PilotStd.exe" in run
    assert "PilotStd-v$version-win64.zip" in run, "发布包命名必须带版本号"
    assert "Get-Item $exe" in run, "必须校验 onefile 产物 exe 存在"


def test_exe_onedir_is_debug_artifact_only(workflow: dict) -> None:
    """onedir 只由 PILOTSTD_ONEDIR=1 额外构建、上传调试 artifact，绝不进 Release。"""
    debug_build = _step(workflow, "exe", "Build onedir debug with PyInstaller")
    assert debug_build.get("env", {}).get("PILOTSTD_ONEDIR") == "1"
    assert "--distpath dist-onedir" in debug_build["run"], "onedir 必须独立 dist 目录，不覆盖 onefile 产物"

    debug_verify = _step(workflow, "exe", "Verify onedir PYZ")
    assert "dist-onedir/PilotStd/PilotStd.exe" in debug_verify["run"]
    assert "--expect-builders 14" in debug_verify["run"]

    debug_artifact = _step(workflow, "exe", "Upload onedir debug artifact")
    assert debug_artifact["with"]["name"] == "PilotStd-onedir-debug-win64"
    assert debug_artifact["with"]["if-no-files-found"] == "error"

    release = _step(workflow, "exe", "Upload zip to Release")
    files = release["with"]["files"]
    assert "dist-onedir" not in files, "onedir 调试产物不得进 Release"
    assert "PilotStd-v${{ needs.version.outputs.version }}-win64.zip" in files


def test_exe_release_uploads_onefile_zip_only(workflow: dict) -> None:
    """Release 只传 onefile zip（内含单个 exe），说明文案按单文件口径。"""
    release = _step(workflow, "exe", "Upload zip to Release")
    assert release.get("if") == "needs.version.outputs.bumped == 'true'"
    files = release["with"]["files"]
    assert "PilotStd-v${{ needs.version.outputs.version }}-win64.zip" in files
    assert "dist/PilotStd.exe" not in files, "发布物是 zip，不是裸 exe"
    body = release["with"]["body"]
    assert "onefile" in body and "PilotStd.exe" in body, "Release 说明必须写单文件 exe"
    assert "不在 zip 内" in body, "必须说明数据目录不在 zip 内（升级不丢数据）"
    assert "解压" in body


def test_exe_onefile_zip_kept_as_troubleshooting_artifact(workflow: dict) -> None:
    artifact = _step(workflow, "exe", "Upload onefile zip artifact")
    assert artifact["with"]["name"] == "PilotStd-onefile-win64"
    assert "PilotStd-v${{ needs.version.outputs.version }}-win64.zip" in artifact["with"]["path"]
    assert artifact["with"]["if-no-files-found"] == "error", "zip 缺失必须显式失败，不能静默绿"


# ────────────────────────────────────────────────────────────────
# 10. tag 可复现：发版后的 docs-only 合并不得重建镜像（2026-12-15，0.274.22）
# ────────────────────────────────────────────────────────────────
def test_release_build_jobs_only_run_on_version_bump(workflow: dict) -> None:
    """docker/exe 只在 version job 判定 bumped=true 时运行；否则 docs 合并会覆盖同版本镜像 tag。"""
    for job in ("docker", "exe"):
        condition = workflow["jobs"][job].get("if", "")
        assert "github.ref == 'refs/heads/main'" in condition, f"{job} 必须仅 main 构建"
        assert "needs.version.result == 'success'" in condition, f"{job} 必须等待 version 成功"
        assert "needs.version.outputs.bumped == 'true'" in condition, (
            f"{job} 缺少 bumped 条件：发版后文档合并会以同一 vX.Y.Z tag 重建并推送镜像"
        )


def test_version_job_exports_bumped_output(workflow: dict) -> None:
    """`bumped` 必须是 version job 的正式 output（docker/exe 的 if 依赖它）。"""
    outputs = workflow["jobs"]["version"].get("outputs") or {}
    assert outputs.get("bumped") == "${{ steps.bump.outputs.bumped }}"
    bump_run = _step(workflow, "version", "Bump version")["run"]
    assert "scripts/version.py --release" in bump_run
    tag_step = _step(workflow, "version", "Create and push tag")
    assert tag_step.get("if") == "steps.bump.outputs.bumped == 'true'"
