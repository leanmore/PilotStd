"""Release 自动记录生成器与 workflow 的回归测试（不联网）。"""
from __future__ import annotations

import base64
import importlib.util
import sys
from datetime import datetime
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "release_record.py"
WORKFLOW = ROOT / ".github" / "workflows" / "release-record.yml"
# release_record.py 从同目录导入纯渲染模块；测试按脚本运行方式把 scripts/ 加入导入路径。
sys.path.insert(0, str(ROOT / "scripts"))
REPO = "leanmore/PilotStd"
TAG = "v0.285.0"
HEAD = "a" * 40
TAG_OBJ = "b" * 40
RUN_ID = 999


def _load_script():
    spec = importlib.util.spec_from_file_location("release_record", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["release_record"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rr():
    return _load_script()


class FakeClient:
    """按路径返回预设响应的假客户端；未知 GET 视为测试夹具缺口。"""

    def __init__(self, gets=None, posts=None, puts=None, patches=None, graphql=None):
        self.gets = gets or {}
        self.posts = posts or {}
        self.puts = puts or {}
        self.patches = patches or {}
        self.graphql_result = graphql
        self.calls: list[tuple] = []

    def get(self, path, *, allow_404=False):
        self.calls.append(("GET", path))
        if path in self.gets:
            return self.gets[path]
        if allow_404:
            return None
        raise AssertionError(f"unexpected GET {path}")

    def post(self, path, payload):
        self.calls.append(("POST", path, payload))
        return self.posts.get(path, {})

    def put(self, path, payload):
        self.calls.append(("PUT", path, payload))
        return self.puts.get(path, {})

    def patch(self, path, payload):
        self.calls.append(("PATCH", path, payload))
        return self.patches.get(path, {})

    def graphql(self, query, variables):
        self.calls.append(("GRAPHQL", variables))
        if isinstance(self.graphql_result, Exception):
            raise self.graphql_result
        return self.graphql_result or {"data": {}}


def release_fixture(**overrides):
    data = {
        "tag_name": TAG,
        "draft": False,
        "prerelease": False,
        "published_at": "2027-01-02T03:04:05Z",
        "html_url": f"https://github.com/{REPO}/releases/tag/{TAG}",
        "assets": [
            {
                "name": f"PilotStd-{TAG}-win64.zip",
                "size": 1234567,
                "digest": "sha256:abc123",
                "browser_download_url": f"https://github.com/{REPO}/releases/download/{TAG}/PilotStd-{TAG}-win64.zip",
            }
        ],
    }
    data.update(overrides)
    return data


RUN_FIXTURE = {
    "id": RUN_ID,
    "name": "CI/CD",
    "event": "push",
    "head_sha": HEAD,
    "head_branch": "main",
    "status": "completed",
    "conclusion": "success",
    "html_url": f"https://github.com/{REPO}/actions/runs/{RUN_ID}",
}
JOBS_FIXTURE = [
    {"name": "version (release gate)", "conclusion": "success", "status": "completed"},
    {"name": "test-backend", "conclusion": "success", "status": "completed"},
]
COMMIT_FIXTURE = {
    "sha": HEAD,
    "html_url": f"https://github.com/{REPO}/commit/{HEAD}",
    "commit": {"message": "feat(web): add example\n\nbody"},
}


def read_gets(rr, *, release=None, evidence=None, prs=None):
    release = release if release is not None else release_fixture()
    version_b64 = base64.b64encode(b"0.285.0").decode("ascii")
    return {
        f"/repos/{REPO}/git/ref/tags/{TAG}": {"object": {"type": "tag", "sha": TAG_OBJ}},
        f"/repos/{REPO}/git/tags/{TAG_OBJ}": {"object": {"type": "commit", "sha": HEAD}},
        f"/repos/{REPO}/releases/tags/{TAG}": release,
        f"/repos/{REPO}/contents/VERSION?ref={HEAD}": {"type": "file", "encoding": "base64", "content": version_b64},
        f"/repos/{REPO}/contents/docs/audits/evidence?ref=main": evidence if evidence is not None else [],
        (
            f"/repos/{REPO}/pulls?head=leanmore:release-record%2Fv0.285.0&state=all&per_page=100"
        ): prs if prs is not None else [],
        f"/repos/{REPO}/actions/runs/{RUN_ID}": RUN_FIXTURE,
        (
            f"/repos/{REPO}/actions/runs/{RUN_ID}/jobs?per_page=100&page=1"
        ): {"jobs": JOBS_FIXTURE, "total_count": len(JOBS_FIXTURE)},
        f"/repos/{REPO}/commits/{HEAD}": COMMIT_FIXTURE,
    }


def write_client(rr, *, graphql_result=None):
    return FakeClient(
        gets={
            f"/repos/{REPO}/git/ref/heads/main": {"object": {"sha": HEAD}},
        },
        posts={
            f"/repos/{REPO}/git/refs": {},
            f"/repos/{REPO}/pulls": {
                "html_url": f"https://github.com/{REPO}/pull/300",
                "number": 300,
                "node_id": "PR_node",
            },
        },
        puts={
            f"/repos/{REPO}/contents/docs/audits/evidence/2027-01-02-release-v0.285.0.md": {"content": {}},
        },
        graphql=graphql_result,
    )


def test_record_path_uses_shanghai_date(rr):
    now = datetime(2027, 1, 2, 12, 0, tzinfo=rr.LOCAL_TZ)
    # UTC 16:30 已是上海次日；记录日期按上海本地日期，避免跨日记录落到前一天的直觉错误。
    assert rr.record_path_for({"published_at": "2027-01-01T16:30:00Z"}, "0.285.0", now) == (
        "docs/audits/evidence/2027-01-02-release-v0.285.0.md"
    )
    assert rr.record_path_for({"published_at": "2027-01-01T03:41:50Z"}, "0.284.0", now) == (
        "docs/audits/evidence/2027-01-01-release-v0.284.0.md"
    )


def test_build_record_contains_release_assets_and_ci_facts(rr):
    now = datetime(2027, 1, 2, 12, 0, tzinfo=rr.LOCAL_TZ)
    text = rr.build_record(
        repo=REPO,
        release=release_fixture(),
        commit=COMMIT_FIXTURE,
        run=RUN_FIXTURE,
        jobs=JOBS_FIXTURE,
        tag_commit=HEAD,
        version="0.285.0",
        generated_at=now,
    )
    assert "# Release v0.285.0 发布记录（自动生成）" in text
    assert "draft=False" in text and "prerelease=False" in text
    assert f"PilotStd-{TAG}-win64.zip" in text
    assert "1,234,567" in text and "sha256:abc123" in text
    assert f"`{TAG}` → commit" in text and HEAD[:12] in text
    assert "version (release gate)" in text and "test-backend" in text
    assert f"actions/runs/{RUN_ID}" in text
    assert "不修改 VERSION、tag、Release 资产或生产环境" in text
    # 自动记录不声称已部署生产或已完成回填。
    assert "不代表已部署生产" in text


def test_resolve_tag_commit_handles_annotated_lightweight_and_missing(rr):
    annotated = FakeClient(
        gets={
            f"/repos/{REPO}/git/ref/tags/{TAG}": {"object": {"type": "tag", "sha": TAG_OBJ}},
            f"/repos/{REPO}/git/tags/{TAG_OBJ}": {"object": {"type": "commit", "sha": HEAD}},
        }
    )
    assert rr.resolve_tag_commit(annotated, REPO, TAG) == HEAD
    lightweight = FakeClient(gets={f"/repos/{REPO}/git/ref/tags/{TAG}": {"object": {"type": "commit", "sha": HEAD}}})
    assert rr.resolve_tag_commit(lightweight, REPO, TAG) == HEAD
    assert rr.resolve_tag_commit(FakeClient(), REPO, TAG) is None


def test_dry_run_bypasses_existing_record_for_rehearsal(rr):
    existing = [{"name": "2027-01-02-release-v0.285.0.md"}]
    read = FakeClient(gets=read_gets(rr, evidence=existing))
    result = rr.execute(
        read,
        None,
        repo=REPO,
        tag=TAG,
        expected_head=HEAD,
        run_id=str(RUN_ID),
        dry_run=True,
        now=datetime(2027, 1, 2, 12, 0, tzinfo=rr.LOCAL_TZ),
    )
    assert result["status"] == "dry_run"
    assert result["record_path"] == "docs/audits/evidence/2027-01-02-release-v0.285.0.md"
    assert "sha256:abc123" in result["content"]
    assert not any(call[0] in {"POST", "PUT", "PATCH", "GRAPHQL"} for call in read.calls)


def test_prerelease_is_skipped(rr):
    read = FakeClient(gets=read_gets(rr, release=release_fixture(prerelease=True)))
    result = rr.execute(read, None, repo=REPO, tag=TAG, expected_head=HEAD, dry_run=False)
    assert result["status"] == "skipped"
    assert "预发布" in result["reason"]
    # 预发布在读取 CI/创建资源前就停止，避免为测试版开记录 PR。
    assert not any("actions/runs" in str(call) for call in read.calls)


def test_tag_commit_mismatch_is_skipped(rr):
    read = FakeClient(gets=read_gets(rr))
    result = rr.execute(read, None, repo=REPO, tag=TAG, expected_head="c" * 40, dry_run=False)
    assert result["status"] == "skipped"
    assert "不是本次提交" in result["reason"]


def test_existing_record_is_skipped_without_creating_pr(rr):
    existing = [{"name": "2027-01-02-release-v0.285.0.md"}]
    read = FakeClient(gets=read_gets(rr, evidence=existing))
    write = write_client(rr)
    result = rr.execute(read, write, repo=REPO, tag=TAG, expected_head=HEAD, run_id=str(RUN_ID), dry_run=False)
    assert result["status"] == "skipped"
    assert "记录已存在" in result["reason"]
    assert write.calls == []


def test_existing_pr_is_skipped(rr):
    read = FakeClient(
        gets=read_gets(rr, prs=[{"html_url": f"https://github.com/{REPO}/pull/299"}])
    )
    write = write_client(rr)
    result = rr.execute(read, write, repo=REPO, tag=TAG, expected_head=HEAD, run_id=str(RUN_ID), dry_run=False)
    assert result["status"] == "skipped"
    assert "PR 已存在" in result["reason"]
    assert write.calls == []


def test_creates_branch_file_pr_and_enables_auto_merge(rr):
    read = FakeClient(gets=read_gets(rr))
    write = write_client(rr)
    result = rr.execute(
        read,
        write,
        repo=REPO,
        tag=TAG,
        expected_head=HEAD,
        run_id=str(RUN_ID),
        dry_run=False,
        now=datetime(2027, 1, 2, 12, 0, tzinfo=rr.LOCAL_TZ),
    )
    assert result["status"] == "created"
    assert result["pr_url"] == f"https://github.com/{REPO}/pull/300"
    assert result["warning"] == ""
    posts = [call for call in write.calls if call[0] == "POST"]
    refs_call = next(call for call in posts if call[1] == f"/repos/{REPO}/git/refs")
    assert refs_call[2] == {"ref": "refs/heads/release-record/v0.285.0", "sha": HEAD}
    pr_call = next(call for call in posts if call[1] == f"/repos/{REPO}/pulls")
    assert pr_call[2]["title"] == "docs(release): record v0.285.0 release"
    assert pr_call[2]["head"] == "release-record/v0.285.0"
    assert pr_call[2]["base"] == "main"
    put_call = next(call for call in write.calls if call[0] == "PUT")
    assert put_call[1] == f"/repos/{REPO}/contents/docs/audits/evidence/2027-01-02-release-v0.285.0.md"
    encoded = put_call[2]["content"]
    assert "v0.285.0" in base64.b64decode(encoded).decode("utf-8")
    graphql_call = next(call for call in write.calls if call[0] == "GRAPHQL")
    assert graphql_call[1] == {"pullRequestId": "PR_node", "mergeMethod": "MERGE"}


def test_auto_merge_failure_keeps_pr_and_reports_warning(rr):
    read = FakeClient(gets=read_gets(rr))
    err = rr.ReleaseRecordError("auto-merge disabled")
    write = write_client(rr, graphql_result=err)
    result = rr.execute(read, write, repo=REPO, tag=TAG, expected_head=HEAD, run_id=str(RUN_ID), dry_run=False)
    assert result["status"] == "created"
    assert result["pr_url"] == f"https://github.com/{REPO}/pull/300"
    assert "auto-merge 未启用" in result["warning"]


def test_workflow_contract():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    events = workflow.get("on") or workflow.get(True) or {}
    # CI 用 GITHUB_TOKEN 发 Release 不会触发 release 事件，因此必须监听 CI/CD 完成。
    ready = events["workflow_run"]
    assert ready["workflows"] == ["CI/CD"]
    assert ready["types"] == ["completed"]
    assert ready["branches"] == ["main"]
    assert events["workflow_dispatch"]["inputs"]["dry_run"]["default"] is True

    job = workflow["jobs"]["record"]
    assert "workflow_run.conclusion == 'success'" in job["if"]
    assert "workflow_run.event == 'push'" in job["if"]
    assert "workflow_run.head_branch == 'main'" in job["if"]
    steps = job["steps"]
    token_step = next(step for step in steps if step.get("id") == "app-token")
    assert token_step["uses"] == "actions/create-github-app-token@v3"
    assert token_step["with"]["app-id"] == "${{ secrets.RELEASE_RECORD_APP_ID }}"
    assert token_step["with"]["private-key"] == "${{ secrets.RELEASE_RECORD_APP_PRIVATE_KEY }}"
    run_step = next(step for step in steps if step.get("name") == "Generate release record")
    assert "python scripts/release_record.py" in run_step["run"]
    assert run_step["env"]["RELEASE_RECORD_TOKEN"] == "${{ steps.app-token.outputs.token }}"
    # 审计记录 PR 用 App 身份创建（默认 GITHUB_TOKEN 创建的 PR 不会触发 CI）。
    assert run_step["env"]["GITHUB_TOKEN"] == "${{ secrets.GITHUB_TOKEN }}"
